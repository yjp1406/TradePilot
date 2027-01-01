from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)

# MCX non-agri contracts (bullion, energy, base metals): 09:00 until 23:30
# while US daylight saving time is in force, 23:55 the rest of the year.
MCX_OPEN = time(9, 0)
MCX_CLOSE_US_DST = time(23, 30)
MCX_CLOSE_US_STANDARD = time(23, 55)

SESSION_EQUITY = "equity"
SESSION_MCX = "mcx"
SESSIONS = (SESSION_EQUITY, SESSION_MCX)


def session_for(exchange) -> str:
    """Trading session an instrument on `exchange` follows."""
    return SESSION_MCX if (exchange or "").upper() == "MCX" else SESSION_EQUITY


def _nth_sunday(year: int, month: int, n: int) -> date:
    first = date(year, month, 1)
    first_sunday = first + timedelta(days=(6 - first.weekday()) % 7)
    return first_sunday + timedelta(weeks=n - 1)


def us_dst_in_effect(day: date) -> bool:
    """US daylight saving: second Sunday of March to first Sunday of November."""
    return _nth_sunday(day.year, 3, 2) <= day < _nth_sunday(day.year, 11, 1)


def mcx_close_time(day: date) -> time:
    return MCX_CLOSE_US_DST if us_dst_in_effect(day) else MCX_CLOSE_US_STANDARD


def is_session_open(session: str, now=None) -> bool:
    now_ist = (now or datetime.now(timezone.utc)).astimezone(IST)
    if now_ist.weekday() >= 5:  # Saturday / Sunday
        return False
    t = now_ist.time()
    if session == SESSION_MCX:
        return MCX_OPEN <= t <= mcx_close_time(now_ist.date())
    return MARKET_OPEN <= t <= MARKET_CLOSE


def is_exchange_open(exchange, now=None) -> bool:
    return is_session_open(session_for(exchange), now)


def is_market_open(now=None):
    """True only during NSE regular trading hours: Mon-Fri, 09:15-15:30 IST.

    When this is False, prices must stay frozen at their last value -- the
    real market is not moving, so neither should ours.
    """
    return is_session_open(SESSION_EQUITY, now)


def is_any_market_open(now=None) -> bool:
    return any(is_session_open(s, now) for s in SESSIONS)


def today_ist() -> str:
    """Current IST calendar date as an ISO string (YYYY-MM-DD).

    Option expiries are stored ISO, so a string compare against this is a
    correct date compare: an expiry < today_ist() has already passed.
    """
    return datetime.now(timezone.utc).astimezone(IST).date().isoformat()
