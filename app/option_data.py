import math
import random
from datetime import date, datetime

from .models import Instrument, OptionContract


# Demo expiries.
#
# These are only for testing the application architecture.
# We will replace them with actual Dhan expiries later.
DEMO_EXPIRIES = [
    "2026-10-06",
    "2026-10-13",
    "2026-10-27",
]


def option_price(
    spot: float,
    strike: float,
    expiry: str,
    option_type: str,
) -> float:
    """
    Very simple demo option-pricing approximation.

    This is NOT intended to represent real market pricing.

    Dhan live data will replace this later.
    """

    days = max(
        (
            date.fromisoformat(expiry)
            - date.today()
        ).days,
        1,
    )

    t = days / 365.0

    if option_type == "CE":
        intrinsic = max(
            spot - strike,
            0,
        )
    else:
        intrinsic = max(
            strike - spot,
            0,
        )

    time_value = (
        max(
            8.0,
            spot * 0.004 * math.sqrt(t),
        )
        * math.exp(
            -abs(strike - spot)
            / max(spot * 0.035, 1)
        )
    )

    return round(
        max(
            0.05,
            intrinsic + time_value,
        ),
        2,
    )


def calculate_demo_delta(
    spot: float,
    strike: float,
    option_type: str,
) -> float:
    """
    Approximate delta for UI/testing.
    """

    if option_type == "CE":
        delta = 0.5

        delta += max(
            -0.45,
            min(
                0.45,
                (spot - strike)
                / max(spot * 0.12, 1),
            ),
        )

    else:
        delta = -0.5

        delta -= max(
            -0.45,
            min(
                0.45,
                (strike - spot)
                / max(spot * 0.12, 1),
            ),
        )

    return round(delta, 4)


def seed_options(
    db,
    underlying,
    strikes,
    expiries=DEMO_EXPIRIES,
    lot_size=1,
):
    """
    Creates demo CE/PE contracts for testing.
    """

    for expiry in expiries:

        for strike in strikes:

            for option_type in ("CE", "PE"):

                symbol = (
                    f"{underlying.symbol}-"
                    f"{expiry}-"
                    f"{int(strike)}-"
                    f"{option_type}"
                )

                existing = (
                    db.query(Instrument)
                    .filter_by(symbol=symbol)
                    .first()
                )

                if existing:
                    continue

                price = option_price(
                    underlying.last_price,
                    strike,
                    expiry,
                    option_type,
                )

                instrument = Instrument(
                    symbol=symbol,
                    name=(
                        f"{underlying.symbol} "
                        f"{strike:g} "
                        f"{option_type}"
                    ),
                    exchange="NSE",
                    asset_type="option",
                    last_price=price,
                    previous_close=round(
                        price
                        * (
                            1
                            + random.uniform(
                                -0.08,
                                0.08,
                            )
                        ),
                        2,
                    ),
                )

                db.add(instrument)
                db.flush()

                delta = calculate_demo_delta(
                    underlying.last_price,
                    strike,
                    option_type,
                )

                days_to_expiry = max(
                    (
                        date.fromisoformat(expiry)
                        - date.today()
                    ).days,
                    1,
                )

                option = OptionContract(
                    instrument_id=instrument.id,

                    underlying_instrument_id=underlying.id,

                    expiry=expiry,

                    strike=float(strike),

                    option_type=option_type,

                    lot_size=lot_size,

                    implied_volatility=18.0,

                    delta=delta,

                    gamma=0.01,

                    theta=-max(
                        0.5,
                        price / days_to_expiry,
                    ),

                    vega=round(
                        price * 0.08,
                        4,
                    ),

                    oi=random.randint(
                        10000,
                        500000,
                    ),

                    previous_oi=random.randint(
                        9000,
                        490000,
                    ),

                    volume=random.randint(
                        1000,
                        1000000,
                    ),

                    top_bid_price=round(
                        max(
                            0.01,
                            price - 0.05,
                        ),
                        2,
                    ),

                    top_ask_price=round(
                        price + 0.05,
                        2,
                    ),

                    top_bid_quantity=random.randint(
                        1,
                        500,
                    ),

                    top_ask_quantity=random.randint(
                        1,
                        500,
                    ),
                )

                db.add(option)


def refresh_option_prices(db):
    """
    Refreshes demo option prices.

    Later this function will be replaced by Dhan WebSocket updates.
    """

    options = (
        db.query(OptionContract)
        .all()
    )

    now = datetime.utcnow()

    for option in options:

        spot = option.underlying.last_price

        old_price = option.instrument.last_price

        base_price = option_price(
            spot,
            option.strike,
            option.expiry,
            option.option_type,
        )

        price = round(
            max(
                0.05,
                base_price
                + random.uniform(
                    -0.5,
                    0.5,
                ),
            ),
            2,
        )

        option.instrument.previous_close = old_price

        option.instrument.last_price = price

        option.instrument.updated_at = now

        option.top_bid_price = round(
            max(
                0.01,
                price - 0.05,
            ),
            2,
        )

        option.top_ask_price = round(
            price + 0.05,
            2,
        )

        option.volume += random.randint(
            0,
            1000,
        )