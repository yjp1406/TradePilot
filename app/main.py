import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime

from app.live_market import LiveMarketService
from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    WebSocket,
    WebSocketDisconnect,
)

from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy.orm import Session

from .config import settings
from .db import (
    Base,
    engine,
    get_db,
    SessionLocal,
)

from .models import (
    User,
    Instrument,
    WatchlistItem,
    Position,
    Trade,
    Notification,
    Order,
    OptionContract,
    Basket,
    BasketLeg,
)

from .schemas import *

from .auth import (
    hash_password,
    verify_password,
    create_token,
    current_user,
    admin_user,
    user_from_token,
)

from .trading import (
    execute_market_order,
    place_pending_order,
    match_pending_orders,
    close_all_positions,
    execute_basket,
    open_positions_in_session,
    portfolio_summary,
)

from .market_data import (
    DemoMarketDataProvider,
)

from .option_data import (
    refresh_option_prices,
)

from .dhan_rest import (
    COMMODITY_EXPIRIES,
    DhanRestProvider,
    UNDERLYINGS,
    ensure_quote_indices,
    resolve_commodities,
    fno_segment,
    ingest_underlying,
    ingest_equities,
)

from .market_hours import (
    SESSION_EQUITY,
    SESSIONS,
    is_session_open,
    session_for,
    today_ist,
)
from .charges import compute_charges
from .tick_feed import tick_hub


# Create all database tables.
Base.metadata.create_all(
    bind=engine
)


provider = DemoMarketDataProvider()

live_market = LiveMarketService()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The Dhan WebSocket live-tick service only yields data during market
    # hours. The REST snapshot poller in price_loop covers both open and
    # closed markets, so the WS service is opt-in (DHAN_WEBSOCKET=1) to
    # avoid hammering Dhan's socket when it would be silent anyway.
    import os
    feed_enabled = (
        settings.use_dhan
        and bool(settings.dhan_client_id and settings.dhan_access_token)
        and os.getenv("DHAN_WEBSOCKET", "1") != "0"
    )

    db = SessionLocal()
    try:
        ensure_quote_indices(db)
    finally:
        db.close()

    tick_hub.start(with_dhan_feed=feed_enabled)

    price_task = asyncio.create_task(price_loop())

    yield

    price_task.cancel()
    await tick_hub.stop()

app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
)


origins = (
    ["*"]
    if settings.cors_origins == "*"
    else [
        x.strip()
        for x in settings.cors_origins.split(",")
    ]
)


# Browsers reject allow_origins=["*"] together with
# allow_credentials=True. Auth here is a Bearer header, not a
# cookie, so credentials are unnecessary when origins is wildcard.
allow_credentials = origins != ["*"]


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# HEALTH
# ============================================================

@app.get("/health")
def health():
    return {
        "ok": True
    }


# ============================================================
# AUTH
# ============================================================

@app.post(
    "/auth/register",
    response_model=Token,
)
def register(
    body: UserCreate,
    db: Session = Depends(get_db),
):

    email = body.email.lower()

    existing = (
        db.query(User)
        .filter_by(email=email)
        .first()
    )

    if existing:

        raise HTTPException(
            409,
            "Email already registered",
        )

    user = User(
        email=email,
        password_hash=hash_password(
            body.password
        ),
        name=body.name,
    )

    db.add(user)

    db.commit()

    db.refresh(user)

    return {
        "access_token": create_token(
            user.id
        ),
        "token_type": "bearer",
    }


@app.post(
    "/auth/login",
    response_model=Token,
)
def login(
    body: LoginRequest,
    db: Session = Depends(get_db),
):

    user = (
        db.query(User)
        .filter_by(
            email=body.email.lower()
        )
        .first()
    )

    if (
        not user
        or not verify_password(
            body.password,
            user.password_hash,
        )
    ):

        raise HTTPException(
            401,
            "Invalid email or password",
        )

    return {
        "access_token": create_token(
            user.id
        ),
        "token_type": "bearer",
    }


@app.get(
    "/me",
    response_model=UserOut,
)
def me(
    user=Depends(current_user),
):
    return user


# ============================================================
# INSTRUMENTS
# ============================================================

@app.get(
    "/instruments",
    response_model=list[InstrumentOut],
)
def instruments(
    q: str | None = None,
    db: Session = Depends(get_db),
):

    query = (
        db.query(Instrument)
        .filter(
            Instrument.asset_type != "option"
        )
    )

    if q:

        like = f"%{q.upper()}%"

        query = query.filter(
            (
                Instrument.symbol.ilike(
                    like
                )
            )
            |
            (
                Instrument.name.ilike(
                    like
                )
            )
        )

    return (
        query
        .order_by(Instrument.symbol)
        .limit(100)
        .all()
    )


@app.get(
    "/instruments/{instrument_id}",
    response_model=InstrumentOut,
)
def instrument(
    instrument_id: int,
    db: Session = Depends(get_db),
):

    instrument = db.get(
        Instrument,
        instrument_id,
    )

    if not instrument:

        raise HTTPException(
            404,
            "Instrument not found",
        )

    return instrument


# ============================================================
# OPTION EXPIRIES
# ============================================================

@app.get(
    "/option-expiries/{underlying_symbol}"
)
def option_expiries(
    underlying_symbol: str,
    db: Session = Depends(get_db),
):

    underlying = (
        db.query(Instrument)
        .filter(
            Instrument.symbol
            == underlying_symbol.upper(),
            Instrument.asset_type != "option",
        )
        .first()
    )

    if not underlying:

        raise HTTPException(
            404,
            "Underlying not found",
        )

    rows = (
        db.query(
            OptionContract.expiry
        )
        .filter_by(
            underlying_instrument_id=underlying.id
        )
        .filter(
            OptionContract.expiry >= today_ist()
        )
        .distinct()
        .order_by(
            OptionContract.expiry
        )
        .all()
    )

    return {
        "underlying": underlying.symbol,
        "expiries": [
            row[0]
            for row in rows
        ],
    }


# ============================================================
# OPTION CHAIN
# ============================================================

@app.get(
    "/option-chain/{underlying_symbol}",
    response_model=OptionChainOut,
)
def option_chain(
    underlying_symbol: str,
    expiry: str | None = None,
    db: Session = Depends(get_db),
):

    underlying = (
        db.query(Instrument)
        .filter(
            Instrument.symbol
            == underlying_symbol.upper(),
            Instrument.asset_type != "option",
        )
        .first()
    )

    if not underlying:

        raise HTTPException(
            404,
            "Underlying not found",
        )

    expiry_rows = (
        db.query(
            OptionContract.expiry
        )
        .filter_by(
            underlying_instrument_id=underlying.id
        )
        .filter(
            OptionContract.expiry >= today_ist()
        )
        .distinct()
        .order_by(
            OptionContract.expiry
        )
        .all()
    )

    expiries = [
        row[0]
        for row in expiry_rows
    ]

    if not expiries:

        raise HTTPException(
            404,
            "No option contracts found",
        )

    expiry = expiry or expiries[0]

    if expiry not in expiries:

        raise HTTPException(
            400,
            "Expiry not available",
        )

    options = (
        db.query(OptionContract)
        .filter_by(
            underlying_instrument_id=underlying.id,
            expiry=expiry,
        )
        .order_by(
            OptionContract.strike
        )
        .all()
    )

    grouped = {}

    for option in options:

        data = {
            "instrument_id": option.instrument_id,

            "symbol": option.instrument.symbol,

            "underlying_symbol": underlying.symbol,

            "expiry": option.expiry,

            "strike": option.strike,

            "option_type": option.option_type,

            "lot_size": option.lot_size,

            "ltp": option.instrument.last_price,

            "previous_close": option.instrument.previous_close,

            "implied_volatility": option.implied_volatility,

            "delta": option.delta,

            "gamma": option.gamma,

            "theta": option.theta,

            "vega": option.vega,

            "oi": option.oi,

            "previous_oi": option.previous_oi,

            "volume": option.volume,

            "top_bid_price": option.top_bid_price,

            "top_ask_price": option.top_ask_price,

            "top_bid_quantity": option.top_bid_quantity,

            "top_ask_quantity": option.top_ask_quantity,
        }

        strike_key = str(
            int(option.strike)
        )

        if strike_key not in grouped:

            grouped[strike_key] = {}

        grouped[strike_key][
            option.option_type.lower()
        ] = data

    strikes = []

    for strike, contracts in grouped.items():

        strikes.append(
            {
                "strike": float(strike),
                **contracts,
            }
        )

    return {
        "underlying": underlying,

        "expiry": expiry,

        "expiries": expiries,

        "strikes": strikes,
    }


# ============================================================
# OPTION DETAIL
# ============================================================

@app.get(
    "/options/{instrument_id}",
    response_model=OptionOut,
)
def option_detail(
    instrument_id: int,
    db: Session = Depends(get_db),
):

    option = (
        db.query(OptionContract)
        .filter_by(
            instrument_id=instrument_id
        )
        .first()
    )

    if not option:

        raise HTTPException(
            404,
            "Option contract not found",
        )

    return {
        "instrument_id": option.instrument_id,

        "symbol": option.instrument.symbol,

        "underlying_symbol": option.underlying.symbol,

        "expiry": option.expiry,

        "strike": option.strike,

        "option_type": option.option_type,

        "lot_size": option.lot_size,

        "ltp": option.instrument.last_price,

        "previous_close": option.instrument.previous_close,

        "implied_volatility": option.implied_volatility,

        "delta": option.delta,

        "gamma": option.gamma,

        "theta": option.theta,

        "vega": option.vega,

        "oi": option.oi,

        "previous_oi": option.previous_oi,

        "volume": option.volume,

        "top_bid_price": option.top_bid_price,

        "top_ask_price": option.top_ask_price,

        "top_bid_quantity": option.top_bid_quantity,

        "top_ask_quantity": option.top_ask_quantity,
    }


# ============================================================
# WATCHLIST
# ============================================================

@app.post("/watchlist")
def add_watchlist(
    body: WatchlistAdd,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    instrument = db.get(
        Instrument,
        body.instrument_id,
    )

    if not instrument:

        raise HTTPException(
            404,
            "Instrument not found",
        )

    existing = (
        db.query(WatchlistItem)
        .filter_by(
            user_id=user.id,
            instrument_id=body.instrument_id,
        )
        .first()
    )

    if not existing:

        db.add(
            WatchlistItem(
                user_id=user.id,
                instrument_id=body.instrument_id,
            )
        )

        db.commit()

    return {
        "ok": True
    }


@app.delete(
    "/watchlist/{instrument_id}"
)
def remove_watchlist(
    instrument_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    item = (
        db.query(WatchlistItem)
        .filter_by(
            user_id=user.id,
            instrument_id=instrument_id,
        )
        .first()
    )

    if item:

        db.delete(item)

        db.commit()

    return {
        "ok": True
    }


@app.get(
    "/watchlist",
    response_model=list[InstrumentOut],
)
def watchlist(
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    return [
        item.instrument
        for item in (
            db.query(WatchlistItem)
            .filter_by(user_id=user.id)
            .all()
        )
    ]


# ============================================================
# ORDERS
# ============================================================

_margin_provider = DhanRestProvider()


async def _resolve_entry_margin(db, instrument, side, qty, price):
    """
    Resolve the broker margin to HOLD the position this order would create.

    Only a SHORT option/futures entry needs SPAN margin; a BUY (debit paid)
    and equity need none beyond the cash already moved. For a short option
    entry we ask Dhan's margin calculator for the real SPAN+exposure; if
    Dhan is unavailable we fall back to ~12% of notional so a margin is
    still blocked rather than nothing.
    """
    option = (
        db.query(OptionContract)
        .filter_by(instrument_id=instrument.id)
        .first()
    )
    if option is None or side.upper() != "SELL":
        return None

    if instrument.security_id and _margin_provider.enabled:
        m = await _margin_provider.get_margin(
            instrument.security_id, "SELL", qty, price,
            segment=fno_segment(instrument.exchange),
        )
        if m > 0:
            return m

    # Fallback notional estimate (SPAN proxy) when Dhan can't be reached.
    return round(0.12 * price * qty, 2)


@app.post(
    "/orders/preview",
)
async def order_preview(
    body: OrderCreate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """Estimate charges + margin for an order WITHOUT placing it."""
    instrument = db.get(Instrument, body.instrument_id)
    if not instrument:
        raise HTTPException(404, "Instrument not found")

    option = (
        db.query(OptionContract)
        .filter_by(instrument_id=instrument.id)
        .first()
    )
    price = (
        body.limit_price
        if body.order_type.upper() in ("LIMIT", "SL-L") and body.limit_price
        else float(instrument.last_price or 0)
    )
    fee = compute_charges(
        option is not None, body.side, price, body.quantity
    )
    margin = await _resolve_entry_margin(
        db, instrument, body.side, body.quantity, price
    )
    return {
        "price": round(price, 2),
        "turnover": round(price * body.quantity, 2),
        "charges": fee,
        "margin_required": round(margin or 0.0, 2),
    }


@app.post(
    "/orders",
    response_model=OrderOut,
)
async def order(
    body: OrderCreate,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    instrument = db.get(
        Instrument,
        body.instrument_id,
    )

    if not instrument:

        raise HTTPException(
            404,
            "Instrument not found",
        )

    order_type = body.order_type.upper()

    if order_type == "MARKET":

        margin = await _resolve_entry_margin(
            db,
            instrument,
            body.side,
            body.quantity,
            float(instrument.last_price or 0),
        )

        return execute_market_order(
            db,
            user,
            instrument,
            body.side,
            body.quantity,
            margin=margin,
        )

    return place_pending_order(
        db,
        user,
        instrument,
        body.side,
        body.quantity,
        order_type,
        limit_price=body.limit_price,
        trigger_price=body.trigger_price,
    )


@app.get(
    "/orders",
    response_model=list[OrderOut],
)
def list_orders(
    status: str | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    query = (
        db.query(Order)
        .filter_by(user_id=user.id)
    )

    if status:
        query = query.filter(
            Order.status == status.upper()
        )

    return (
        query
        .order_by(Order.created_at.desc())
        .limit(500)
        .all()
    )


@app.delete(
    "/orders/{order_id}",
    response_model=OrderOut,
)
def cancel_order(
    order_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    order = (
        db.query(Order)
        .filter_by(
            id=order_id,
            user_id=user.id,
        )
        .first()
    )

    if not order:
        raise HTTPException(404, "Order not found")

    if order.status != "PENDING":
        raise HTTPException(
            400,
            f"Only PENDING orders can be cancelled (status is {order.status})",
        )

    order.status = "CANCELLED"

    db.commit()
    db.refresh(order)

    return order


# ============================================================
# POSITIONS
# ============================================================

@app.get(
    "/positions",
    response_model=list[PositionOut],
)
def positions(
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    rows = (
        db.query(Position)
        .filter_by(
            user_id=user.id
        )
        .all()
    )

    result = []

    for position in rows:

        if not position.quantity:
            continue

        ltp = position.instrument.last_price

        unrealized = (
            ltp
            - position.avg_price
        ) * position.quantity

        result.append(
            {
                "id": position.id,

                "instrument_id": position.instrument_id,

                "symbol": position.instrument.symbol,

                "quantity": position.quantity,

                "avg_price": position.avg_price,

                "ltp": ltp,

                "unrealized_pnl": round(
                    unrealized,
                    2,
                ),

                "realized_pnl": round(
                    position.realized_pnl,
                    2,
                ),
            }
        )

    return result


@app.post(
    "/positions/{position_id}/close",
    response_model=OrderOut,
)
def close_position(
    position_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    position = db.get(
        Position,
        position_id,
    )

    if not position or position.user_id != user.id:

        raise HTTPException(
            404,
            "Position not found",
        )

    if not position.quantity:

        raise HTTPException(
            400,
            "Position is already flat",
        )

    instrument = position.instrument

    close_side = "SELL" if position.quantity > 0 else "BUY"

    return execute_market_order(
        db,
        user,
        instrument,
        close_side,
        abs(position.quantity),
    )


# ============================================================
# BASKETS (multi-leg option strategies)
# ============================================================

def _serialize_basket(db, basket):
    legs = []
    for leg in basket.legs:
        inst = db.get(Instrument, leg.instrument_id)
        if not inst:
            continue
        oc = (
            db.query(OptionContract)
            .filter_by(instrument_id=inst.id)
            .first()
        )
        legs.append(
            {
                "instrument_id": inst.id,
                "symbol": inst.symbol,
                "side": leg.side,
                "quantity": leg.quantity,
                "ltp": float(inst.last_price or 0),
                "lot_size": oc.lot_size if oc else None,
                "option_type": oc.option_type if oc else None,
                "strike": oc.strike if oc else None,
            }
        )
    return {
        "id": basket.id,
        "name": basket.name,
        "legs": legs,
        "created_at": basket.created_at,
    }


@app.post(
    "/baskets/execute",
    response_model=list[OrderOut],
)
async def basket_execute(
    body: BasketExecute,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    legs = []
    for leg in body.legs:
        d = leg.model_dump()
        inst = db.get(Instrument, d["instrument_id"])
        if inst:
            d["margin"] = await _resolve_entry_margin(
                db, inst, d["side"], d["quantity"],
                float(inst.last_price or 0),
            )
        legs.append(d)
    return execute_basket(db, user, legs)


@app.post(
    "/baskets/preview",
)
async def basket_preview(
    body: BasketExecute,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """
    Estimate charges + margin for a whole basket WITHOUT placing it.

    Returns the broker's three-number margin model:
      overall_margin  — sum of each leg's standalone margin (no netting)
      final_margin    — the real capital blocked, netted across legs via
                        Dhan's multi-order margin calculator (SPAN benefit
                        between a hedge's legs applied)
      hedge_benefit   — overall_margin − final_margin (margin given back)
    """
    total_charges = 0.0
    overall_margin = 0.0
    net_premium = 0.0
    legs_out = []
    # Legs eligible for the netted basket-margin call (short F&O legs with a
    # resolved Dhan security id). Longs/equity contribute no SPAN margin.
    basket_legs = []
    for leg in body.legs:
        d = leg.model_dump()
        inst = db.get(Instrument, d["instrument_id"])
        if not inst:
            continue
        option = (
            db.query(OptionContract)
            .filter_by(instrument_id=inst.id)
            .first()
        )
        price = float(inst.last_price or 0)
        qty = d["quantity"]
        side = d["side"].upper()
        fee = compute_charges(option is not None, side, price, qty)
        margin = await _resolve_entry_margin(db, inst, side, qty, price) or 0.0
        value = price * qty
        # BUY pays premium (debit), SELL receives premium (credit).
        net_premium += value if side == "SELL" else -value
        total_charges += fee["total"]
        overall_margin += margin
        if option is not None and inst.security_id:
            basket_legs.append(
                {
                    "security_id": inst.security_id,
                    "segment": fno_segment(inst.exchange),
                    "side": side,
                    "qty": qty,
                    "price": price,
                }
            )
        legs_out.append(
            {
                "instrument_id": inst.id,
                "symbol": inst.symbol,
                "side": side,
                "quantity": qty,
                "price": round(price, 2),
                "margin": round(margin, 2),
                "charges": fee["total"],
            }
        )

    # Netted basket margin (the broker's "Final Margin"). Ask Dhan for the
    # portfolio figure across all F&O legs; if unavailable, fall back to the
    # per-leg sum (no hedge benefit — conservative).
    final_margin = round(overall_margin, 2)
    basket_margin = None
    if basket_legs and _margin_provider.enabled:
        basket_margin = await _margin_provider.get_basket_margin(basket_legs)
    if basket_margin and basket_margin["net_margin"] > 0:
        final_margin = basket_margin["net_margin"]
    hedge_benefit = round(max(overall_margin - final_margin, 0.0), 2)

    return {
        "legs": legs_out,
        "net_premium": round(net_premium, 2),
        "total_charges": round(total_charges, 2),
        # Three-number margin model (broker-style).
        "overall_margin": round(overall_margin, 2),
        "hedge_benefit": hedge_benefit,
        "final_margin": round(final_margin, 2),
        # Backwards-compatible alias (old UI read total_margin).
        "total_margin": round(final_margin, 2),
    }


@app.post(
    "/baskets",
    response_model=BasketOut,
)
def basket_save(
    body: BasketSave,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    basket = Basket(user_id=user.id, name=body.name)
    db.add(basket)
    db.flush()
    for leg in body.legs:
        db.add(
            BasketLeg(
                basket_id=basket.id,
                instrument_id=leg.instrument_id,
                side=leg.side.upper(),
                quantity=leg.quantity,
            )
        )
    db.commit()
    db.refresh(basket)
    return _serialize_basket(db, basket)


@app.get(
    "/baskets",
    response_model=list[BasketOut],
)
def basket_list(
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    baskets = (
        db.query(Basket)
        .filter_by(user_id=user.id)
        .order_by(Basket.created_at.desc())
        .all()
    )
    return [_serialize_basket(db, b) for b in baskets]


@app.delete("/baskets/{basket_id}")
def basket_delete(
    basket_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    basket = db.get(Basket, basket_id)
    if not basket or basket.user_id != user.id:
        raise HTTPException(404, "Basket not found")
    db.delete(basket)
    db.commit()
    return {"ok": True}


@app.post(
    "/baskets/{basket_id}/execute",
    response_model=list[OrderOut],
)
async def basket_execute_saved(
    basket_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    """Execute a previously-saved basket by id, all legs atomically."""
    basket = db.get(Basket, basket_id)
    if not basket or basket.user_id != user.id:
        raise HTTPException(404, "Basket not found")

    legs = []
    for leg in basket.legs:
        inst = db.get(Instrument, leg.instrument_id)
        if not inst:
            raise HTTPException(
                400,
                f"Instrument for a saved leg no longer exists (id {leg.instrument_id})",
            )
        d = {
            "instrument_id": inst.id,
            "side": leg.side,
            "quantity": leg.quantity,
            "margin": await _resolve_entry_margin(
                db, inst, leg.side, leg.quantity,
                float(inst.last_price or 0),
            ),
        }
        legs.append(d)
    if not legs:
        raise HTTPException(400, "Basket has no legs")
    return execute_basket(db, user, legs)


# ============================================================
# PORTFOLIO
# ============================================================

@app.get("/portfolio")
def portfolio(
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    return portfolio_summary(
        db,
        user,
    )


# ============================================================
# TRADE HISTORY
# ============================================================

@app.get(
    "/trades",
    response_model=list[TradeOut],
)
def trades(
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    return (
        db.query(Trade)
        .filter_by(user_id=user.id)
        .order_by(
            Trade.created_at.desc()
        )
        .limit(500)
        .all()
    )


# ============================================================
# NOTIFICATIONS
# ============================================================

@app.get(
    "/notifications",
    response_model=list[NotificationOut],
)
def notifications(
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    return (
        db.query(Notification)
        .filter_by(user_id=user.id)
        .order_by(
            Notification.created_at.desc()
        )
        .limit(100)
        .all()
    )


@app.post(
    "/notifications/{notification_id}/read"
)
def notification_read(
    notification_id: int,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):

    notification = (
        db.query(Notification)
        .filter_by(
            id=notification_id,
            user_id=user.id,
        )
        .first()
    )

    if not notification:

        raise HTTPException(
            404,
            "Notification not found",
        )

    notification.read = True

    db.commit()

    return {
        "ok": True
    }


# ============================================================
# LEADERBOARD
# ============================================================

@app.get("/leaderboard")
def leaderboard(
    db: Session = Depends(get_db),
):

    output = []

    for user in db.query(User).all():

        summary = portfolio_summary(
            db,
            user,
        )

        output.append(
            {
                "user_id": user.id,

                "name": user.name,

                "total_pnl": summary[
                    "total_pnl"
                ],

                "return_pct": round(
                    (
                        summary["equity"]
                        - settings.starting_capital
                    )
                    / settings.starting_capital
                    * 100,
                    2,
                ),
            }
        )

    return sorted(
        output,
        key=lambda x: x["total_pnl"],
        reverse=True,
    )[:100]


# ============================================================
# ADMIN
# ============================================================

@app.get("/admin/users")
def admin_users(
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):

    return [
        {
            "id": user.id,

            "email": user.email,

            "name": user.name,

            "is_admin": user.is_admin,

            "cash": user.virtual_cash,
        }

        for user in db.query(User).all()
    ]


@app.get("/admin/orders")
def admin_orders(
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):

    return (
        db.query(Order)
        .order_by(
            Order.created_at.desc()
        )
        .limit(500)
        .all()
    )


# ============================================================
# WEBSOCKET
# ============================================================

@app.websocket("/ws/prices")
async def ws_prices(
    ws: WebSocket,
    token: str | None = None,
):

    db = SessionLocal()
    try:
        user = user_from_token(token, db) if token else None
    finally:
        db.close()

    if not user:
        await ws.close(code=1008)
        return

    await ws.accept()
    await tick_hub.add_client(ws)

    try:

        while True:

            message = await ws.receive_text()

            try:
                data = json.loads(message)
            except ValueError:
                continue

            if isinstance(data, dict) and isinstance(data.get("ids"), list):
                await tick_hub.set_client_filter(ws, data["ids"][:2000])

    except WebSocketDisconnect:

        pass

    finally:

        tick_hub.remove_client(ws)


# ============================================================
# DEMO LIVE PRICE LOOP
# ============================================================

async def price_loop():

    dhan_rest = DhanRestProvider()
    last_dhan_poll = 0.0

    while True:

        db = SessionLocal()

        try:

            session_open = {s: is_session_open(s) for s in SESSIONS}
            market_open = session_open[SESSION_EQUITY]
            any_open = any(session_open.values())

            if dhan_rest.enabled:
                try:
                    await resolve_commodities(db)
                except Exception as exc:
                    print(f"MCX futures lookup failed: {exc}")

            # ----------------------------------------------------
            # Real Dhan REST snapshot (works even when market is
            # closed). Polled on its own interval to respect Dhan's
            # option-chain rate limit. Updates index LTPs + option
            # contracts with real last-traded data.
            #
            # When the market is closed we poll Dhan ONCE (to pull the
            # last session's close) and then stop — the values don't
            # change off-hours, so there's nothing new to fetch.
            # ----------------------------------------------------
            # With Dhan configured, prices only ever come from Dhan. If a
            # call fails (e.g. an expired token) the last real price stays
            # frozen rather than being replaced by demo jitter.
            dhan_active = dhan_rest.enabled

            if dhan_rest.enabled:
                now = asyncio.get_event_loop().time()
                never_polled = last_dhan_poll == 0.0
                feed_live = tick_hub.feed_live
                interval = (
                    settings.dhan_chain_seconds_when_live
                    if feed_live
                    else settings.dhan_poll_seconds
                )
                due = now - last_dhan_poll >= interval
                if (any_open and due) or never_polled:
                    last_dhan_poll = now
                    symbols = [
                        symbol for symbol, meta in UNDERLYINGS.items()
                        if never_polled
                        or session_open[session_for(meta["exchange"])]
                    ]
                    for i, symbol in enumerate(symbols):
                        # Space the underlyings' chain calls apart to
                        # respect Dhan's ~1 request / 3s option-chain limit.
                        if i > 0:
                            await asyncio.sleep(3.2)
                        try:
                            await ingest_underlying(
                                db,
                                dhan_rest,
                                symbol,
                                max_expiries=(
                                    COMMODITY_EXPIRIES
                                    if UNDERLYINGS[symbol].get("commodity")
                                    else settings.dhan_expiries
                                ),
                                is_live=tick_hub.is_live,
                            )
                            dhan_active = True
                        except Exception as exc:
                            print(f"Dhan REST ingest failed for {symbol}: {exc}")
                else:
                    # Between Dhan polls (or whenever the market is
                    # closed), the DB already holds real data; treat Dhan
                    # as active so we don't overwrite it with demo jitter.
                    dhan_active = True

                # Equities use a single batched quote call (its own, higher
                # rate limit), so refresh them every cycle while the market
                # is open, and once at startup to pull the last close.
                if (any_open and not feed_live) or never_polled:
                    try:
                        await ingest_equities(db, dhan_rest)
                        dhan_active = True
                    except Exception as exc:
                        print(f"Dhan equity ingest failed: {exc}")

            # ----------------------------------------------------
            # Equities (and all instruments when Dhan is off) use
            # the demo simulator. Dhan index LTPs are left untouched
            # when Dhan is active.
            # ----------------------------------------------------
            instruments = (
                db.query(Instrument)
                .filter(
                    Instrument.asset_type
                    != "option"
                )
                .all()
            )

            for instrument in instruments:

                # Freeze prices when the market is closed, or when Dhan
                # owns this instrument's price (indices + equities are both
                # pulled from Dhan when it's active).
                frozen = (
                    not session_open[session_for(instrument.exchange)]
                    or instrument.asset_type == "commodity"
                    or (
                        dhan_active
                        and instrument.asset_type in ("index", "equity")
                    )
                )
                if frozen:
                    continue

                try:

                    instrument.last_price = (
                        await provider.get_ltp(
                            instrument.symbol
                        )
                    )

                    instrument.updated_at = (
                        datetime.utcnow()
                    )

                except Exception:

                    pass

            # Demo option prices only when Dhan is NOT providing them AND
            # the market is open. Closed market => options stay frozen.
            if not dhan_active and market_open:
                refresh_option_prices(db)

            # Fill any resting LIMIT / SL / SL-L orders whose
            # trigger or limit condition is now satisfied.
            match_pending_orders(db)

            db.commit()

            # ----------------------------------------------------
            # Auto square-off: no position is carried past its session's
            # close. Checked on state, not on the open->closed edge, so a
            # backend that was asleep or restarting at the close still
            # squares off on its next loop.
            # ----------------------------------------------------
            for session, is_open in session_open.items():
                if is_open or not open_positions_in_session(db, session):
                    continue
                try:
                    n = close_all_positions(db, session=session)
                    if n:
                        print(f"Auto square-off ({session}): closed {n} positions")
                except Exception as exc:
                    db.rollback()
                    print(f"Auto square-off failed ({session}): {exc}")

            # Hand prices written by the REST snapshot / demo paths to the
            # tick hub, and register any newly ingested option contracts
            # so the Dhan feed subscribes to them.
            tick_hub.sync_from_db(db)

        finally:

            db.close()

        await asyncio.sleep(1)


@app.get("/market/nifty")
async def get_live_nifty():
    data = await live_market.get_market(13)

    if not data:
        return {
            "ready": False,
            "message": "NIFTY live data not available yet",
        }

    return {
        "ready": True,
        "data": data,
    }


@app.get("/market/options/NIFTY")
async def get_live_nifty_options():
    data = await live_market.get_all_market_data()

    return {
        "ready": bool(data),
        "count": len(data),
        "data": data,
    }


@app.get("/market/option/{security_id}")
async def get_live_option(security_id: int):
    data = await live_market.get_market(security_id)

    if not data:
        return {
            "ready": False,
            "security_id": security_id,
            "message": "Live data not available",
        }

    return {
        "ready": True,
        "data": data,
    }

@app.get("/market/status")
async def get_live_market_status():
    return {
        "running": live_market.running,
        "task_done": live_market.task.done() if live_market.task else None,
        "task_exception": (
            str(live_market.task.exception())
            if live_market.task and live_market.task.done()
            else None
        ),
        "contracts": len(live_market.contracts),
        "cached_ticks": len(live_market.cache),
    }
