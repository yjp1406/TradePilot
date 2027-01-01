import logging

from fastapi import HTTPException

from .models import (
    Instrument,
    Position,
    Order,
    Trade,
    Notification,
    OptionContract,
    User,
)
from .market_hours import is_exchange_open, session_for
from .config import settings
from .charges import compute_charges


def _apply_signed_position(
    pos,
    side,
    qty,
    price,
):
    """
    Apply BUY / SELL to a signed position.

    Positive quantity = LONG
    Negative quantity = SHORT

    Examples:

        BUY 10
        quantity = +10

        SELL 10
        quantity = -10

        BUY 10 while short 10
        quantity = 0

    Returns realized P&L from the transaction.
    """

    side = side.upper()

    if side not in ("BUY", "SELL"):
        raise HTTPException(
            400,
            "side must be BUY or SELL",
        )

    delta = (
        qty
        if side == "BUY"
        else -qty
    )

    old_quantity = pos.quantity

    old_average = pos.avg_price

    realized = 0.0

    # No existing position.
    if old_quantity == 0:

        pos.quantity = delta

        pos.avg_price = price

        return realized

    same_direction = (
        (old_quantity > 0 and delta > 0)
        or
        (old_quantity < 0 and delta < 0)
    )

    # Adding to an existing long/short.
    if same_direction:

        new_quantity = (
            old_quantity
            + delta
        )

        pos.avg_price = (
            (
                abs(old_quantity)
                * old_average
            )
            +
            (
                abs(delta)
                * price
            )
        ) / abs(new_quantity)

        pos.quantity = new_quantity

        return realized

    # We are closing an existing position.
    closing_quantity = min(
        abs(old_quantity),
        abs(delta),
    )

    # Closing a LONG with SELL.
    if old_quantity > 0:

        realized = (
            price
            - old_average
        ) * closing_quantity

    # Closing a SHORT with BUY.
    else:

        realized = (
            old_average
            - price
        ) * closing_quantity

    pos.realized_pnl += realized

    remaining = (
        old_quantity
        + delta
    )

    pos.quantity = remaining

    # Position completely closed.
    if remaining == 0:

        pos.avg_price = 0.0

    # Order crossed through zero and created
    # a new position in the opposite direction.
    elif (
        (old_quantity > 0 and remaining < 0)
        or
        (old_quantity < 0 and remaining > 0)
    ):

        pos.avg_price = price

    return realized


def _resolve_option(db, instrument):
    return (
        db.query(OptionContract)
        .filter_by(instrument_id=instrument.id)
        .first()
    )


def _require_open(instrument):
    if not is_exchange_open(instrument.exchange):
        raise HTTPException(403, f"{instrument.exchange or 'NSE'} market is closed")


def _validate_order(instrument, side, qty, option):
    """Shared validation for any order type. Returns normalized side."""

    side = side.upper()

    # A commodity row shows its near-month futures price; futures trading is
    # not modelled, so only its options can be traded.
    if instrument.asset_type == "commodity":
        raise HTTPException(
            400,
            f"{instrument.symbol} futures cannot be traded here; "
            "trade its options from the option chain",
        )

    if side not in ("BUY", "SELL"):
        raise HTTPException(400, "side must be BUY or SELL")

    if qty <= 0:
        raise HTTPException(400, "quantity must be positive")

    # Options must respect lot size.
    if option and qty % option.lot_size != 0:
        raise HTTPException(
            400,
            (
                "Option quantity must be a multiple of "
                f"lot size {option.lot_size}"
            ),
        )

    return side


def _get_or_create_position(db, user, instrument):
    position = (
        db.query(Position)
        .filter_by(
            user_id=user.id,
            instrument_id=instrument.id,
        )
        .first()
    )

    if not position:
        position = Position(
            user_id=user.id,
            instrument_id=instrument.id,
            quantity=0,
            avg_price=0,
            realized_pnl=0,
        )
        db.add(position)
        db.flush()

    return position


def _fill(
    db,
    user,
    instrument,
    side,
    qty,
    price,
    option,
    order,
    margin=None,
    force=False,
):
    """
    Apply a confirmed fill at `price`: move cash, update the signed
    position, record the trade and notification, and mark `order` filled.

    Equity cannot be shorted (no margin model in this MVP): an equity SELL
    is capped at the quantity currently held long. Options may be long or
    short, since the premium model supports writing contracts.

    `margin`, when provided, is the broker margin required to HOLD the
    resulting short position (real SPAN from Dhan, resolved by the async
    caller). It is blocked against available funds; closing releases it.
    Charges (brokerage + statutory) are computed per fill and deducted from
    cash so realized P&L is net of costs.
    """

    is_equity = option is None

    position = _get_or_create_position(db, user, instrument)

    if is_equity and side == "SELL":
        held_long = max(position.quantity, 0)
        if qty > held_long:
            raise HTTPException(
                400,
                (
                    "Cannot sell more than held: "
                    f"holding {held_long}, tried to sell {qty}. "
                    "Equity short selling is not supported."
                ),
            )

    cash_amount = price * qty

    # Charges for this fill (approximate broker + statutory schedule).
    fee = compute_charges(not is_equity, side, price, qty)
    charge_total = fee["total"]

    # Available funds = cash minus margin already blocked by other positions.
    available = user.virtual_cash - user.margin_used

    if side == "BUY":
        # A forced square-off closes the position even if it drives cash
        # negative, as a broker's auto square-off would.
        if not force and available < cash_amount + charge_total:
            raise HTTPException(400, "Insufficient available funds")
        user.virtual_cash -= cash_amount
    else:
        user.virtual_cash += cash_amount

    # Charges always leave cash.
    user.virtual_cash -= charge_total

    realized_pnl = _apply_signed_position(position, side, qty, price)

    # Recompute margin blocked by the resulting position. A short option
    # position blocks `margin` (real SPAN); anything else blocks nothing
    # beyond the premium/value already paid.
    new_margin = 0.0
    if position.quantity < 0 and not is_equity and margin:
        new_margin = float(margin)

    # If a resolved margin would exceed available funds, reject (can't hold).
    if new_margin > position.margin_blocked:
        extra = new_margin - position.margin_blocked
        if (user.virtual_cash - user.margin_used) < extra:
            raise HTTPException(
                400, "Insufficient funds for required margin"
            )

    user.margin_used += new_margin - position.margin_blocked
    if user.margin_used < 0:
        user.margin_used = 0.0
    position.margin_blocked = new_margin

    order.status = "FILLED"
    order.fill_price = price

    trade = Trade(
        user_id=user.id,
        instrument_id=instrument.id,
        side=side,
        quantity=qty,
        price=price,
        pnl=realized_pnl,
        charges=charge_total,
    )

    option_label = ""
    if option:
        option_label = (
            f" {option.option_type}"
            f" {option.strike:g}"
            f" {option.expiry}"
        )

    notification = Notification(
        user_id=user.id,
        title=f"{side} filled",
        body=(
            f"{qty} {instrument.symbol}{option_label} @ {price:.2f}"
            f" · charges {charge_total:.2f}"
        ),
    )

    db.add(trade)
    db.add(notification)

    return order


def _market_fill_price(instrument, option, side):
    """
    Price a MARKET fill the way a real exchange does: cross the spread.

    A BUY lifts the ask, a SELL hits the bid, so the trader actually pays
    the bid-ask spread. Only options carry a book here; when the option has
    no valid two-sided quote, or for equities, fall back to last_price.
    """
    last = float(instrument.last_price)
    if option is None:
        return last
    bid = float(option.top_bid_price or 0)
    ask = float(option.top_ask_price or 0)
    if bid <= 0 or ask <= 0 or ask < bid:
        return last
    return ask if side == "BUY" else bid


def execute_market_order(
    db,
    user,
    instrument,
    side,
    qty,
    margin=None,
):
    """
    Execute a paper MARKET order, crossing the spread at the ask (BUY) or
    bid (SELL) when a two-sided quote exists, else at last price.
    """

    _require_open(instrument)

    option = _resolve_option(db, instrument)

    side = _validate_order(instrument, side, qty, option)

    price = _market_fill_price(instrument, option, side)

    if price <= 0:
        raise HTTPException(400, "Instrument has no valid price")

    order = Order(
        user_id=user.id,
        instrument_id=instrument.id,
        side=side,
        quantity=qty,
        order_type="MARKET",
        status="FILLED",
        fill_price=price,
    )

    db.add(order)
    db.flush()

    _fill(db, user, instrument, side, qty, price, option, order, margin=margin)

    db.commit()
    db.refresh(order)

    return order


def execute_basket(db, user, legs):
    """
    Execute a multi-leg basket (e.g. an option strategy: several BUY/SELL
    CE/PE legs) as a single all-or-nothing MARKET action.

    `legs` is a list of {"instrument_id", "side", "quantity"}.

    All legs are validated and filled inside ONE transaction. If any leg
    fails (bad instrument, no price, lot-size violation, insufficient cash,
    equity short), the ENTIRE basket is rolled back so the user never ends
    up with a half-filled strategy. Returns the list of filled Order rows.
    """

    if not legs:
        raise HTTPException(400, "Basket has no legs")

    orders = []
    try:
        for leg in legs:
            instrument = db.get(Instrument, leg["instrument_id"])
            if not instrument:
                raise HTTPException(
                    400, f"Instrument {leg['instrument_id']} not found"
                )

            _require_open(instrument)
            option = _resolve_option(db, instrument)
            side = _validate_order(
                instrument, leg["side"], leg["quantity"], option
            )

            price = _market_fill_price(instrument, option, side)
            if price <= 0:
                raise HTTPException(
                    400, f"{instrument.symbol} has no valid price"
                )

            order = Order(
                user_id=user.id,
                instrument_id=instrument.id,
                side=side,
                quantity=leg["quantity"],
                order_type="MARKET",
                status="FILLED",
                fill_price=price,
            )
            db.add(order)
            db.flush()

            _fill(
                db, user, instrument, side, leg["quantity"], price, option,
                order, margin=leg.get("margin"),
            )
            orders.append(order)
    except HTTPException:
        db.rollback()
        raise

    db.add(
        Notification(
            user_id=user.id,
            title="Basket executed",
            body=f"{len(orders)} legs filled.",
        )
    )
    db.commit()
    for o in orders:
        db.refresh(o)
    return orders


def place_pending_order(
    db,
    user,
    instrument,
    side,
    qty,
    order_type,
    limit_price=None,
    trigger_price=None,
):
    """
    Place a resting LIMIT, SL (stop-loss market) or SL-L (stop-loss limit)
    order. The order is stored PENDING and matched against live prices by
    match_pending_orders on each price tick.

    Order types:
        LIMIT : fill when price crosses limit_price in the favorable direction
        SL    : trigger_price arms a MARKET fill once breached
        SL-L  : trigger_price arms, then behaves as a LIMIT at limit_price
    """

    order_type = order_type.upper()

    _require_open(instrument)

    option = _resolve_option(db, instrument)

    side = _validate_order(instrument, side, qty, option)

    if order_type == "LIMIT":
        if limit_price is None or limit_price <= 0:
            raise HTTPException(400, "LIMIT order requires a positive limit_price")

    elif order_type == "SL":
        if trigger_price is None or trigger_price <= 0:
            raise HTTPException(400, "SL order requires a positive trigger_price")

    elif order_type == "SL-L":
        if trigger_price is None or trigger_price <= 0:
            raise HTTPException(400, "SL-L order requires a positive trigger_price")
        if limit_price is None or limit_price <= 0:
            raise HTTPException(400, "SL-L order requires a positive limit_price")

    else:
        raise HTTPException(
            400,
            "order_type must be MARKET, LIMIT, SL or SL-L",
        )

    order = Order(
        user_id=user.id,
        instrument_id=instrument.id,
        side=side,
        quantity=qty,
        order_type=order_type,
        limit_price=limit_price,
        trigger_price=trigger_price,
        status="PENDING",
        fill_price=None,
    )

    db.add(order)
    db.commit()
    db.refresh(order)

    return order


def _limit_crossed(side, price, limit_price):
    # BUY limit fills at or below the limit; SELL limit at or above.
    if side == "BUY":
        return price <= limit_price
    return price >= limit_price


def _trigger_breached(side, price, trigger_price):
    # A protective SELL stop fires when price falls to/through the trigger;
    # a BUY stop fires when price rises to/through it.
    if side == "SELL":
        return price <= trigger_price
    return price >= trigger_price


def match_pending_orders(db):
    """
    Scan PENDING orders and fill any whose condition is met at the current
    last price. Called once per price tick. Each fill reuses the same cash /
    position / trade path as a market order via _fill.
    """

    pending = (
        db.query(Order)
        .filter_by(status="PENDING")
        .all()
    )

    for order in pending:

        instrument = db.get(Instrument, order.instrument_id)

        if not instrument:
            continue

        price = float(instrument.last_price)

        if price <= 0:
            continue

        if order.order_type == "SL":
            if not _trigger_breached(order.side, price, order.trigger_price):
                continue

        elif order.order_type == "SL-L":
            if not _trigger_breached(order.side, price, order.trigger_price):
                continue
            if not _limit_crossed(order.side, price, order.limit_price):
                continue

        elif order.order_type == "LIMIT":
            if not _limit_crossed(order.side, price, order.limit_price):
                continue

        else:
            continue

        user = db.get(User, order.user_id)

        if not user:
            continue

        option = _resolve_option(db, instrument)

        try:
            _fill(db, user, instrument, order.side, order.quantity, price, option, order)
        except HTTPException as exc:
            order.status = "REJECTED"
            db.add(
                Notification(
                    user_id=user.id,
                    title=f"{order.order_type} {order.side} rejected",
                    body=f"{instrument.symbol}: {exc.detail}",
                )
            )

    db.commit()



def close_all_positions(db, session=None):
    """
    Square off every open position (on `session`'s exchanges, or all when
    None) at the current last price, and cancel its resting PENDING orders,
    so nothing is carried past that session's close.

    Each square-off reuses the normal _fill path (cash, trade, notification),
    so realized P&L is booked at the closing price exactly as a manual close
    would be. Each position is closed inside its own savepoint, so one that
    fails never undoes the others.
    """

    def in_session(instrument):
        return session is None or session_for(instrument.exchange) == session

    pending = db.query(Order).filter_by(status="PENDING").all()
    for order in pending:
        instrument = db.get(Instrument, order.instrument_id)
        if instrument is None or not in_session(instrument):
            continue
        order.status = "CANCELLED"
        db.add(
            Notification(
                user_id=order.user_id,
                title="Order cancelled at market close",
                body=(
                    f"{order.order_type} {order.side} on "
                    f"{instrument.symbol} was cancelled "
                    "because the market closed."
                ),
            )
        )
    db.commit()

    positions = (
        db.query(Position).filter(Position.quantity != 0).all()
    )

    closed = 0
    for position in positions:
        instrument = db.get(Instrument, position.instrument_id)
        if not instrument or not in_session(instrument):
            continue
        price = float(instrument.last_price or 0)
        # Fall back to last known values so an unpriced instrument (e.g. an
        # option with no live quote) is still squared off rather than left
        # open — the guarantee is "no open positions after close".
        if price <= 0:
            price = float(instrument.previous_close or position.avg_price or 0)
        if price <= 0:
            continue
        user = db.get(User, position.user_id)
        if not user:
            continue

        close_side = "SELL" if position.quantity > 0 else "BUY"
        qty = abs(position.quantity)
        option = _resolve_option(db, instrument)

        savepoint = db.begin_nested()
        try:
            order = Order(
                user_id=user.id,
                instrument_id=instrument.id,
                side=close_side,
                quantity=qty,
                order_type="MARKET",
                status="FILLED",
                fill_price=price,
            )
            db.add(order)
            db.flush()
            _fill(
                db, user, instrument, close_side, qty, price, option, order,
                force=True,
            )
            db.add(
                Notification(
                    user_id=user.id,
                    title="Position squared off at market close",
                    body=(
                        f"{instrument.symbol}: closed {qty} @ "
                        f"{round(price, 2)} (auto square-off)."
                    ),
                )
            )
            savepoint.commit()
            closed += 1
        except HTTPException as exc:
            savepoint.rollback()
            logging.getLogger(__name__).warning(
                "Auto square-off skipped position %s: %s", position.id, exc.detail
            )

    db.commit()
    if closed:
        logging.getLogger(__name__).info(
            "Auto square-off closed %d positions at market close", closed
        )
    return closed


def open_positions_in_session(db, session) -> bool:
    rows = (
        db.query(Instrument.exchange)
        .join(Position, Position.instrument_id == Instrument.id)
        .filter(Position.quantity != 0)
        .distinct()
        .all()
    )
    return any(session_for(exchange) == session for (exchange,) in rows)



def portfolio_summary(
    db,
    user,
):
    """
    Calculate portfolio including
    stocks and options.
    """

    positions = (
        db.query(Position)
        .filter_by(
            user_id=user.id
        )
        .all()
    )

    market_value = 0.0

    unrealized = 0.0

    realized = 0.0

    margin_used = 0.0

    rows = []

    for position in positions:

        if position.quantity == 0:
            continue

        ltp = float(
            position.instrument.last_price
        )

        quantity = position.quantity

        avg_price = position.avg_price

        # Signed market value.
        market_value += (
            quantity * ltp
        )

        # Works for both long and short:
        #
        # Long:
        #   +quantity
        #
        # Short:
        #   -quantity
        #
        # Example short:
        #
        # avg = 100
        # ltp = 90
        # qty = -10
        #
        # (90 - 100) * -10 = +100
        #
        unrealized_pnl = (
            ltp - avg_price
        ) * quantity

        unrealized += unrealized_pnl

        realized += (
            position.realized_pnl
        )

        # Margin actually blocked by this open position (SPAN for shorts,
        # 0 for longs / equity). Summing across open positions is the
        # authoritative "margin used" — not the stored user counter, which
        # can drift if positions change outside the fill path.
        margin_used += float(position.margin_blocked or 0.0)

        option = (
            db.query(OptionContract)
            .filter_by(
                instrument_id=position.instrument_id
            )
            .first()
        )

        option_info = None

        if option:

            option_info = {
                "expiry": option.expiry,
                "strike": option.strike,
                "option_type": option.option_type,
                "lot_size": option.lot_size,
                "delta": option.delta,
                "gamma": option.gamma,
                "theta": option.theta,
                "vega": option.vega,
                "oi": option.oi,
            }

        rows.append(
            {
                "id": position.id,
                "instrument_id": position.instrument_id,
                "symbol": position.instrument.symbol,
                "quantity": quantity,
                "avg_price": avg_price,
                "ltp": ltp,
                "unrealized_pnl": round(
                    unrealized_pnl,
                    2,
                ),
                "realized_pnl": round(
                    position.realized_pnl,
                    2,
                ),
                "margin_blocked": round(
                    position.margin_blocked or 0.0,
                    2,
                ),
                "option": option_info,
            }
        )

    equity = (
        user.virtual_cash
        + market_value
    )

    total_pnl = (
        unrealized
        + realized
    )

    return {
        "virtual_cash": round(
            user.virtual_cash,
            2,
        ),

        "market_value": round(
            market_value,
            2,
        ),

        "equity": round(
            equity,
            2,
        ),

        "unrealized_pnl": round(
            unrealized,
            2,
        ),

        "realized_pnl": round(
            realized,
            2,
        ),

        "total_pnl": round(
            total_pnl,
            2,
        ),

        "starting_capital": round(
            settings.starting_capital,
            2,
        ),

        "margin_used": round(
            margin_used,
            2,
        ),

        "available_funds": round(
            (user.virtual_cash or 0.0) - margin_used,
            2,
        ),

        "available_margin": round(
            (user.virtual_cash or 0.0) - margin_used,
            2,
        ),

        "positions": rows,
    }
