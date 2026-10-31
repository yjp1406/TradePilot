from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .db import Base
from .config import settings


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(100), nullable=False)
    is_admin = Column(Boolean, default=False)
    virtual_cash = Column(Float, default=lambda: settings.starting_capital)
    margin_used = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    watchlists = relationship(
        "WatchlistItem",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    positions = relationship(
        "Position",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    trades = relationship(
        "Trade",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    notifications = relationship(
        "Notification",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class Instrument(Base):
    __tablename__ = "instruments"

    id = Column(Integer, primary_key=True)

    symbol = Column(
        String(120),
        unique=True,
        nullable=False,
        index=True,
    )

    name = Column(String(200), nullable=False)

    exchange = Column(
        String(20),
        default="NSE",
    )

    # equity / index / option
    asset_type = Column(
        String(30),
        default="equity",
    )

    security_id = Column(
        String(80),
        nullable=True,
    )

    last_price = Column(
        Float,
        default=0,
    )

    previous_close = Column(
        Float,
        default=0,
    )

    updated_at = Column(
        DateTime,
        default=datetime.utcnow,
    )


class OptionContract(Base):
    __tablename__ = "option_contracts"

    id = Column(Integer, primary_key=True)

    # Every option is also represented as an Instrument.
    instrument_id = Column(
        Integer,
        ForeignKey("instruments.id"),
        unique=True,
        nullable=False,
    )

    # The underlying NIFTY/BANKNIFTY instrument.
    underlying_instrument_id = Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    expiry = Column(
        String(10),
        nullable=False,
        index=True,
    )

    strike = Column(
        Float,
        nullable=False,
        index=True,
    )

    # CE / PE
    option_type = Column(
        String(2),
        nullable=False,
    )

    lot_size = Column(
        Integer,
        default=1,
    )

    # Greeks / option data
    implied_volatility = Column(
        Float,
        default=0,
    )

    delta = Column(
        Float,
        default=0,
    )

    gamma = Column(
        Float,
        default=0,
    )

    theta = Column(
        Float,
        default=0,
    )

    vega = Column(
        Float,
        default=0,
    )

    # Market statistics
    oi = Column(
        Integer,
        default=0,
    )

    previous_oi = Column(
        Integer,
        default=0,
    )

    volume = Column(
        Integer,
        default=0,
    )

    # Best bid/ask
    top_bid_price = Column(
        Float,
        default=0,
    )

    top_ask_price = Column(
        Float,
        default=0,
    )

    top_bid_quantity = Column(
        Integer,
        default=0,
    )

    top_ask_quantity = Column(
        Integer,
        default=0,
    )

    instrument = relationship(
        "Instrument",
        foreign_keys=[instrument_id],
    )

    underlying = relationship(
        "Instrument",
        foreign_keys=[underlying_instrument_id],
    )

    __table_args__ = (
        UniqueConstraint(
            "underlying_instrument_id",
            "expiry",
            "strike",
            "option_type",
            name="uq_option_contract",
        ),
    )


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"

    id = Column(Integer, primary_key=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )

    instrument_id = Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    user = relationship(
        "User",
        back_populates="watchlists",
    )

    instrument = relationship("Instrument")

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "instrument_id",
            name="uq_watchlist",
        ),
    )


class Position(Base):
    __tablename__ = "positions"

    id = Column(Integer, primary_key=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )

    instrument_id = Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    # IMPORTANT:
    #
    # positive = long
    # negative = short
    #
    # Example:
    # +50 = long 50
    # -50 = short 50
    quantity = Column(
        Integer,
        default=0,
    )

    avg_price = Column(
        Float,
        default=0,
    )

    realized_pnl = Column(
        Float,
        default=0,
    )

    # Margin currently blocked by this position (SPAN+exposure for shorts,
    # 0 for long options / already-paid equity).
    margin_blocked = Column(
        Float,
        default=0.0,
    )

    user = relationship(
        "User",
        back_populates="positions",
    )

    instrument = relationship("Instrument")


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )

    instrument_id = Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    side = Column(
        String(10),
        nullable=False,
    )

    quantity = Column(
        Integer,
        nullable=False,
    )

    price = Column(
        Float,
        nullable=False,
    )

    pnl = Column(
        Float,
        default=0,
    )

    charges = Column(
        Float,
        default=0.0,
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
    )

    user = relationship(
        "User",
        back_populates="trades",
    )

    instrument = relationship("Instrument")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )

    instrument_id = Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    side = Column(
        String(10),
        nullable=False,
    )

    quantity = Column(
        Integer,
        nullable=False,
    )

    order_type = Column(
        String(20),
        default="MARKET",
    )

    limit_price = Column(
        Float,
        nullable=True,
    )

    trigger_price = Column(
        Float,
        nullable=True,
    )

    status = Column(
        String(20),
        default="FILLED",
    )

    fill_price = Column(
        Float,
        nullable=True,
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
    )


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )

    title = Column(
        String(200),
        nullable=False,
    )

    body = Column(
        String(1000),
        nullable=False,
    )

    read = Column(
        Boolean,
        default=False,
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
    )

    user = relationship(
        "User",
        back_populates="notifications",
    )


class Basket(Base):
    """A named group of option/equity legs executed together (a strategy)."""

    __tablename__ = "baskets"

    id = Column(Integer, primary_key=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    name = Column(
        String(120),
        nullable=False,
        default="Basket",
    )

    created_at = Column(
        DateTime,
        default=datetime.utcnow,
    )

    legs = relationship(
        "BasketLeg",
        back_populates="basket",
        cascade="all, delete-orphan",
    )


class BasketLeg(Base):
    __tablename__ = "basket_legs"

    id = Column(Integer, primary_key=True)

    basket_id = Column(
        Integer,
        ForeignKey("baskets.id"),
        nullable=False,
        index=True,
    )

    instrument_id = Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    # BUY / SELL
    side = Column(
        String(10),
        nullable=False,
    )

    quantity = Column(
        Integer,
        nullable=False,
    )

    basket = relationship(
        "Basket",
        back_populates="legs",
    )

    instrument = relationship("Instrument")