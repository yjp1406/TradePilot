from datetime import datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .db import Base
from .dhan_rest import COMMODITIES, UNDERLYINGS, fno_segment, lot_size_for, parse_commodities
from .market_hours import IST, SESSION_EQUITY, SESSION_MCX, is_session_open, mcx_close_time
from .models import Instrument, OptionContract, Position, User
from .tick_feed import SEGMENT_BY_CODE, feed_segment
from .trading import _validate_order, close_all_positions, open_positions_in_session


def _ist(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=IST)


def test_mcx_close_follows_us_daylight_saving():
    assert mcx_close_time(_ist(2027, 1, 4, 0, 0).date()).strftime("%H:%M") == "23:55"
    assert mcx_close_time(_ist(2027, 3, 13, 0, 0).date()).strftime("%H:%M") == "23:55"
    assert mcx_close_time(_ist(2027, 3, 14, 0, 0).date()).strftime("%H:%M") == "23:30"
    assert mcx_close_time(_ist(2027, 11, 6, 0, 0).date()).strftime("%H:%M") == "23:30"
    assert mcx_close_time(_ist(2027, 11, 7, 0, 0).date()).strftime("%H:%M") == "23:55"


def test_sessions_open_independently():
    monday_evening = _ist(2027, 1, 4, 21, 0)
    assert is_session_open(SESSION_MCX, monday_evening)
    assert not is_session_open(SESSION_EQUITY, monday_evening)
    assert is_session_open(SESSION_MCX, _ist(2027, 1, 4, 23, 50))
    assert not is_session_open(SESSION_MCX, _ist(2027, 7, 5, 23, 45))
    assert not is_session_open(SESSION_MCX, _ist(2027, 1, 4, 8, 59))
    assert not is_session_open(SESSION_MCX, _ist(2027, 1, 2, 12, 0))


HEADER = "EXCH_ID,SEGMENT,SECURITY_ID,ISIN,INSTRUMENT,UNDERLYING_SECURITY_ID,UNDERLYING_SYMBOL,SYMBOL_NAME,DISPLAY_NAME,INSTRUMENT_TYPE,SERIES,LOT_SIZE,SM_EXPIRY_DATE"


def test_parse_commodities_picks_nearest_unexpired_future():
    text = "\n".join([
        HEADER,
        "MCX,M,500,NA,FUTCOM,114,GOLD,X,X,FUT,NA,1.0,2026-12-04",
        "MCX,M,559933,NA,FUTCOM,114,GOLD,X,X,FUT,NA,1.0,2027-02-05",
        "MCX,M,569424,NA,FUTCOM,114,GOLD,X,X,FUT,NA,1.0,2027-04-05",
        "MCX,M,1,NA,OPTFUT,114,GOLD,X,X,OP,NA,1.0,2027-01-29",
        "MCX,M,580377,NA,FUTCOM,294,CRUDEOIL,X,X,FUT,NA,1.0,2027-01-19",
        "NSE,D,2,NA,FUTIDX,26000,GOLD,X,X,FUT,NA,1.0,2027-01-28",
    ])
    info = parse_commodities(text, "2027-01-01")
    assert info["GOLD"] == {"future_id": 559933, "future_expiry": "2027-02-05", "option_underlying_id": 114}
    assert info["CRUDEOIL"]["future_id"] == 580377
    assert info["CRUDEOIL"]["option_underlying_id"] is None
    assert "SILVER" not in info


def test_commodity_lot_sizes_are_rupee_multipliers():
    assert {s: UNDERLYINGS[s]["lot_size"] for s in COMMODITIES} == {
        "GOLD": 100, "GOLDM": 10, "SILVER": 30, "CRUDEOIL": 100,
    }
    assert lot_size_for({}, "GOLD", "2027-01-29") == 100


def test_mcx_segments():
    assert fno_segment("MCX") == "MCX_COMM"
    assert feed_segment("option", "MCX") == "MCX_COMM"
    assert feed_segment("commodity", "MCX") == "MCX_COMM"
    assert SEGMENT_BY_CODE[5] == "MCX_COMM"


def test_commodity_futures_row_cannot_be_traded():
    gold = Instrument(symbol="GOLD", name="Gold", exchange="MCX", asset_type="commodity")
    with pytest.raises(HTTPException) as exc:
        _validate_order(gold, "BUY", 100, None)
    assert exc.value.status_code == 400


@pytest.fixture
def scratch_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'sq.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _position(db, user, symbol, exchange, qty, price):
    inst = Instrument(symbol=symbol, name=symbol, exchange=exchange,
                      asset_type="option", last_price=price, previous_close=price)
    db.add(inst)
    db.flush()
    db.add(OptionContract(instrument_id=inst.id, underlying_instrument_id=inst.id,
                          expiry="2027-12-31", strike=1.0, option_type="CE", lot_size=1))
    db.add(Position(user_id=user.id, instrument_id=inst.id, quantity=qty, avg_price=price))
    db.commit()


def test_square_off_closes_only_the_closed_session(scratch_db):
    db = scratch_db
    user = User(email="sq@test.local", password_hash="x", name="Sq", virtual_cash=100000.0)
    db.add(user)
    db.commit()
    _position(db, user, "NIFTY-X-CE", "NSE", 10, 50.0)
    _position(db, user, "GOLD-X-CE", "MCX", 100, 500.0)

    assert open_positions_in_session(db, SESSION_EQUITY)
    assert close_all_positions(db, session=SESSION_EQUITY) == 1
    assert not open_positions_in_session(db, SESSION_EQUITY)
    assert open_positions_in_session(db, SESSION_MCX)


def test_square_off_closes_short_even_without_cash(scratch_db):
    db = scratch_db
    user = User(email="sq2@test.local", password_hash="x", name="Sq", virtual_cash=10.0)
    db.add(user)
    db.commit()
    _position(db, user, "NIFTY-Y-CE", "NSE", -10, 50.0)
    _position(db, user, "NIFTY-Z-CE", "NSE", 10, 50.0)

    assert close_all_positions(db, session=SESSION_EQUITY) == 2
    assert not open_positions_in_session(db, SESSION_EQUITY)
