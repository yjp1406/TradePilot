from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserCreate(BaseModel):
    email: str
    password: str = Field(min_length=6)
    name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    is_admin: bool
    virtual_cash: float


class InstrumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    name: str
    exchange: str
    asset_type: str
    security_id: str | None
    last_price: float
    previous_close: float
    updated_at: datetime


class OptionOut(BaseModel):
    instrument_id: int
    symbol: str
    underlying_symbol: str

    expiry: str
    strike: float
    option_type: str
    lot_size: int

    ltp: float
    previous_close: float

    implied_volatility: float

    delta: float
    gamma: float
    theta: float
    vega: float

    oi: int
    previous_oi: int
    volume: int

    top_bid_price: float
    top_ask_price: float

    top_bid_quantity: int
    top_ask_quantity: int


class OptionChainOut(BaseModel):
    underlying: InstrumentOut

    expiry: str

    expiries: list[str]

    strikes: list[dict]


class OrderCreate(BaseModel):
    instrument_id: int

    side: str

    quantity: int = Field(gt=0)

    order_type: str = "MARKET"

    limit_price: float | None = None

    trigger_price: float | None = None


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    instrument_id: int

    side: str
    quantity: int

    order_type: str

    status: str

    limit_price: float | None = None

    trigger_price: float | None = None

    fill_price: float | None

    created_at: datetime


class PositionOut(BaseModel):
    id: int

    instrument_id: int

    symbol: str

    quantity: int

    avg_price: float

    ltp: float

    unrealized_pnl: float

    realized_pnl: float

    margin_blocked: float = 0.0


class TradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int

    instrument_id: int

    side: str

    quantity: int

    price: float

    pnl: float

    charges: float = 0.0

    created_at: datetime


class WatchlistAdd(BaseModel):
    instrument_id: int


class BasketLegIn(BaseModel):
    instrument_id: int
    side: str
    quantity: int = Field(gt=0)


class BasketExecute(BaseModel):
    legs: list[BasketLegIn] = Field(min_length=1)


class BasketSave(BaseModel):
    name: str = "Basket"
    legs: list[BasketLegIn] = Field(min_length=1)


class BasketLegOut(BaseModel):
    instrument_id: int
    symbol: str
    side: str
    quantity: int
    ltp: float
    lot_size: int | None = None
    option_type: str | None = None
    strike: float | None = None


class BasketOut(BaseModel):
    id: int
    name: str
    legs: list[BasketLegOut]
    created_at: datetime


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int

    title: str

    body: str

    read: bool

    created_at: datetime