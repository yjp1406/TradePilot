from .db import (
    Base,
    engine,
    SessionLocal,
)

from .models import (
    User,
    Instrument,
    Position,
    Order,
    Trade,
    Notification,
    Basket,
    BasketLeg,
)

from .auth import hash_password

from .option_data import seed_options


# ============================================================
# DATABASE
# ============================================================

Base.metadata.create_all(
    bind=engine
)


db = SessionLocal()


# ============================================================
# RESET TRADING STATE
#
# Clear per-user trading data so a reseed is a clean slate. Users and
# instruments are preserved/upserted below; only the mutable trading
# records are wiped.
# ============================================================

for _model in (BasketLeg, Basket, Trade, Order, Position, Notification):
    db.query(_model).delete()
db.commit()

# Reset every existing user's cash to the current starting capital, so a
# reseed is a true clean slate (new users already default to it).
from .config import settings as _settings

for _u in db.query(User).all():
    _u.virtual_cash = _settings.starting_capital
db.commit()


# ============================================================
# UNDERLYINGS
# ============================================================

items = [
    (
        "NIFTY",
        "NIFTY 50",
        "index",
        25000,
    ),

    (
        "BANKNIFTY",
        "NIFTY Bank",
        "index",
        56000,
    ),

    (
        "RELIANCE",
        "Reliance Industries",
        "equity",
        1400,
    ),

    (
        "TCS",
        "Tata Consultancy Services",
        "equity",
        3200,
    ),

    (
        "INFY",
        "Infosys",
        "equity",
        1500,
    ),

    (
        "HDFCBANK",
        "HDFC Bank",
        "equity",
        1750,
    ),

    (
        "ICICIBANK",
        "ICICI Bank",
        "equity",
        1400,
    ),

    ("SBIN", "State Bank of India", "equity", 820),
    ("AXISBANK", "Axis Bank", "equity", 1180),
    ("KOTAKBANK", "Kotak Mahindra Bank", "equity", 1760),
    ("ITC", "ITC Limited", "equity", 480),
    ("LT", "Larsen & Toubro", "equity", 3650),
    ("BHARTIARTL", "Bharti Airtel", "equity", 1620),
    ("HINDUNILVR", "Hindustan Unilever", "equity", 2440),
    ("BAJFINANCE", "Bajaj Finance", "equity", 7200),
    ("MARUTI", "Maruti Suzuki", "equity", 12800),
    ("ASIANPAINT", "Asian Paints", "equity", 2900),
    ("WIPRO", "Wipro", "equity", 540),
    ("HCLTECH", "HCL Technologies", "equity", 1820),
    ("SUNPHARMA", "Sun Pharmaceutical", "equity", 1760),
    ("TATAMOTORS", "Tata Motors", "equity", 980),
    ("TATASTEEL", "Tata Steel", "equity", 165),
    ("ADANIENT", "Adani Enterprises", "equity", 2550),
    ("TITAN", "Titan Company", "equity", 3380),
    ("ULTRACEMCO", "UltraTech Cement", "equity", 11500),
    ("NESTLEIND", "Nestle India", "equity", 2240),
    ("POWERGRID", "Power Grid Corporation", "equity", 320),
    ("NTPC", "NTPC Limited", "equity", 360),
    ("ONGC", "Oil & Natural Gas Corp", "equity", 260),
    ("COALINDIA", "Coal India", "equity", 410),
    ("JSWSTEEL", "JSW Steel", "equity", 920),
    ("TECHM", "Tech Mahindra", "equity", 1640),
    ("BAJAJFINSV", "Bajaj Finserv", "equity", 1620),
    ("DRREDDY", "Dr. Reddy's Laboratories", "equity", 1280),
    ("CIPLA", "Cipla", "equity", 1520),
    ("GRASIM", "Grasim Industries", "equity", 2680),
    ("EICHERMOT", "Eicher Motors", "equity", 4900),
    ("HEROMOTOCO", "Hero MotoCorp", "equity", 4720),
]


for (
    symbol,
    name,
    asset_type,
    price,
) in items:

    existing = (
        db.query(Instrument)
        .filter_by(
            symbol=symbol
        )
        .first()
    )

    if existing:
        continue

    db.add(
        Instrument(
            symbol=symbol,

            name=name,

            asset_type=asset_type,

            last_price=price,

            previous_close=price - 10,
        )
    )


db.commit()


# ============================================================
# DEMO ADMIN
# ============================================================

admin = (
    db.query(User)
    .filter_by(
        email="admin@example.com"
    )
    .first()
)

if not admin:

    db.add(
        User(
            email="admin@example.com",

            password_hash=hash_password(
                "admin123"
            ),

            name="Admin",

            is_admin=True,
        )
    )


# ============================================================
# DEMO TRADER
# ============================================================

trader = (
    db.query(User)
    .filter_by(
        email="trader@example.com"
    )
    .first()
)

if not trader:

    db.add(
        User(
            email="trader@example.com",

            password_hash=hash_password(
                "trader123"
            ),

            name="Demo Trader",
        )
    )


db.commit()


# ============================================================
# OPTION CONTRACTS
# ============================================================

# NIFTY
#
# Demo strikes around 25,000.
#
# CE + PE for every strike.

nifty = (
    db.query(Instrument)
    .filter_by(
        symbol="NIFTY"
    )
    .first()
)

seed_options(
    db=db,

    underlying=nifty,

    strikes=range(
        24700,
        25301,
        100,
    ),

    lot_size=65,
)


# BANKNIFTY
#
# Demo strikes around 56,000.

banknifty = (
    db.query(Instrument)
    .filter_by(
        symbol="BANKNIFTY"
    )
    .first()
)

seed_options(
    db=db,

    underlying=banknifty,

    strikes=range(
        55200,
        56801,
        200,
    ),

    lot_size=30,
)


db.commit()


# ============================================================
# REAL EQUITY PRICES
#
# The prices above are placeholders. Pull the real last-traded /
# last-session-close values from Dhan right here, so the seeded DB
# holds accurate prices immediately instead of waiting for the first
# server poll. Best-effort: if Dhan is disabled, the token is expired,
# or the network is unavailable, the placeholders remain and the price
# loop corrects them on the next successful poll.
# ============================================================

if _settings.use_dhan:
    import asyncio

    from .dhan_rest import DhanRestProvider, ingest_equities

    async def _seed_real_prices():
        provider = DhanRestProvider()
        if not provider.enabled:
            print("Dhan disabled/unconfigured; equity prices left as placeholders")
            return
        try:
            await ingest_equities(db, provider)
            print("Real equity prices ingested from Dhan")
        except Exception as exc:
            print(f"Equity price ingest skipped ({exc}); placeholders retained")

    asyncio.run(_seed_real_prices())


db.close()


print("Seed complete")