from fastapi import HTTPException
import pytest

from .db import SessionLocal
from .models import User, Instrument, Order, Position
from .config import settings
from .trading import (
    execute_market_order,
    place_pending_order,
    match_pending_orders,
    execute_basket,
    portfolio_summary,
)


@pytest.fixture(autouse=True)
def _market_open(monkeypatch):
    # Engine tests exercise order logic, not trading-hours gating, so force
    # the market open regardless of the wall clock they happen to run at.
    monkeypatch.setattr("app.trading.is_exchange_open", lambda exchange: True)


def _fresh_user(db, email):
    db.query(User).filter_by(email=email).delete()
    db.commit()
    user = User(
        email=email,
        password_hash="x",
        name="Engine Test",
        virtual_cash=settings.starting_capital,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _equity(db):
    return (
        db.query(Instrument)
        .filter_by(symbol="RELIANCE")
        .first()
    )


def _two_equities(db):
    a = db.query(Instrument).filter_by(symbol="RELIANCE").first()
    b = db.query(Instrument).filter_by(symbol="TCS").first()
    return a, b


def test_basket_executes_all_legs():
    db = SessionLocal()
    user = _fresh_user(db, "basket1@test.local")
    a, b = _two_equities(db)
    a.last_price = 1000.0
    b.last_price = 500.0
    db.commit()

    orders = execute_basket(
        db,
        user,
        [
            {"instrument_id": a.id, "side": "BUY", "quantity": 2},
            {"instrument_id": b.id, "side": "BUY", "quantity": 3},
        ],
    )
    assert len(orders) == 2
    db.refresh(user)
    # 2*1000 + 3*500 = 3500 notional, plus small charges.
    spent = settings.starting_capital - user.virtual_cash
    assert spent >= 3500.0
    assert spent < 3500.0 + 100.0
    db.close()


def test_basket_rolls_back_when_a_leg_fails():
    db = SessionLocal()
    user = _fresh_user(db, "basket2@test.local")
    user.virtual_cash = 2500.0  # enough for leg 1 only
    a, b = _two_equities(db)
    a.last_price = 1000.0
    b.last_price = 1000.0
    db.commit()
    before = user.virtual_cash

    try:
        execute_basket(
            db,
            user,
            [
                {"instrument_id": a.id, "side": "BUY", "quantity": 2},  # 2000 ok
                {"instrument_id": b.id, "side": "BUY", "quantity": 2},  # +2000 fails
            ],
        )
        assert False, "basket should reject when a leg can't fill"
    except HTTPException as exc:
        assert exc.status_code == 400
    db.refresh(user)
    assert user.virtual_cash == before  # fully rolled back
    pos = db.query(Position).filter_by(user_id=user.id).filter(
        Position.quantity != 0).count()
    assert pos == 0
    db.close()


def test_market_buy_then_sell_realizes_pnl():
    db = SessionLocal()
    user = _fresh_user(db, "engine1@test.local")
    inst = _equity(db)
    inst.last_price = 1000.0
    db.commit()

    execute_market_order(db, user, inst, "BUY", 10)
    db.refresh(user)
    # Cash = starting - cost - charges. Assert cost was deducted and some
    # charges were taken, without hardcoding the exact fee.
    spent = settings.starting_capital - user.virtual_cash
    assert spent >= 10000.0
    assert spent < 10000.0 + 100.0  # charges are small relative to notional

    inst.last_price = 1100.0
    db.commit()
    execute_market_order(db, user, inst, "SELL", 10)
    db.refresh(user)

    pos = db.query(Position).filter_by(user_id=user.id, instrument_id=inst.id).first()
    assert pos.quantity == 0
    assert round(pos.realized_pnl, 2) == 1000.0
    db.close()


def test_equity_short_is_blocked():
    db = SessionLocal()
    user = _fresh_user(db, "engine2@test.local")
    inst = _equity(db)
    inst.last_price = 1000.0
    db.commit()

    try:
        execute_market_order(db, user, inst, "SELL", 5)
        assert False, "equity short should be rejected"
    except HTTPException as exc:
        assert exc.status_code == 400
        assert "short" in exc.detail.lower()
    db.close()


def test_insufficient_cash_blocked():
    db = SessionLocal()
    user = _fresh_user(db, "engine3@test.local")
    user.virtual_cash = 100.0
    db.commit()
    inst = _equity(db)
    inst.last_price = 1000.0
    db.commit()

    try:
        execute_market_order(db, user, inst, "BUY", 10)
        assert False, "should reject on insufficient cash"
    except HTTPException as exc:
        assert exc.status_code == 400
    db.close()


def test_limit_buy_fills_when_price_drops():
    db = SessionLocal()
    user = _fresh_user(db, "engine4@test.local")
    inst = _equity(db)
    inst.last_price = 1000.0
    db.commit()

    order = place_pending_order(
        db, user, inst, "BUY", 5, "LIMIT", limit_price=950.0
    )
    assert order.status == "PENDING"

    # Price above limit -> no fill.
    inst.last_price = 980.0
    db.commit()
    match_pending_orders(db)
    db.refresh(order)
    assert order.status == "PENDING"

    # Price crosses limit -> fill at current price.
    inst.last_price = 940.0
    db.commit()
    match_pending_orders(db)
    db.refresh(order)
    assert order.status == "FILLED"
    assert order.fill_price == 940.0
    db.close()


def test_market_order_rejected_when_closed(monkeypatch):
    monkeypatch.setattr("app.trading.is_exchange_open", lambda exchange: False)
    db = SessionLocal()
    user = _fresh_user(db, "engine6@test.local")
    inst = _equity(db)
    inst.last_price = 1000.0
    db.commit()
    try:
        execute_market_order(db, user, inst, "BUY", 1)
        assert False, "order should be rejected when market is closed"
    except HTTPException as exc:
        assert exc.status_code == 403
        assert "market is closed" in exc.detail.lower()
    db.close()


def test_stop_loss_sell_triggers_on_drop():
    db = SessionLocal()
    user = _fresh_user(db, "engine5@test.local")
    inst = _equity(db)
    inst.last_price = 1000.0
    db.commit()

    # Establish a long position to protect.
    execute_market_order(db, user, inst, "BUY", 10)

    sl = place_pending_order(
        db, user, inst, "SELL", 10, "SL", trigger_price=950.0
    )
    assert sl.status == "PENDING"

    inst.last_price = 970.0
    db.commit()
    match_pending_orders(db)
    db.refresh(sl)
    assert sl.status == "PENDING"

    inst.last_price = 945.0
    db.commit()
    match_pending_orders(db)
    db.refresh(sl)
    assert sl.status == "FILLED"

    pos = db.query(Position).filter_by(user_id=user.id, instrument_id=inst.id).first()
    assert pos.quantity == 0
    db.close()
