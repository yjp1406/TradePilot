from datetime import datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)


def is_market_open(now=None):
    """True only during NSE regular trading hours: Mon-Fri, 09:15-15:30 IST.

    When this is False, prices must stay frozen at their last value -- the
    real market is not moving, so neither should ours.
    """
    now_ist = (now or datetime.now(timezone.utc)).astimezone(IST)
    if now_ist.weekday() >= 5:  # Saturday / Sunday
        return False
    return MARKET_OPEN <= now_ist.time() <= MARKET_CLOSE


def today_ist() -> str:
    """Current IST calendar date as an ISO string (YYYY-MM-DD).

    Option expiries are stored ISO, so a string compare against this is a
    correct date compare: an expiry < today_ist() has already passed.
    """
    return datetime.now(timezone.utc).astimezone(IST).date().isoformat()
