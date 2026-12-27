from .dhan_rest import fno_segment, lot_size_for, parse_lot_sizes
from .tick_feed import SEGMENT_BY_CODE, feed_segment

HEADER = "EXCH_ID,SEGMENT,SECURITY_ID,ISIN,INSTRUMENT,UNDERLYING_SECURITY_ID,UNDERLYING_SYMBOL,SYMBOL_NAME,DISPLAY_NAME,INSTRUMENT_TYPE,SERIES,LOT_SIZE,SM_EXPIRY_DATE,STRIKE_PRICE,OPTION_TYPE"


def _row(exch, instrument, underlying, lot, expiry):
    return f"{exch},D,1,NA,{instrument},0,{underlying},X,X,OP,NA,{lot},{expiry},70000,CE"


MASTER = "\n".join([
    HEADER,
    _row("BSE", "OPTIDX", "SENSEX", "20.0", "2026-12-31"),
    _row("BSE", "OPTIDX", "SENSEX", "25.0", "2027-01-07"),
    _row("BSE", "FUTIDX", "SENSEX", "99.0", "2027-01-28"),
    _row("NSE", "OPTIDX", "NIFTY", "65.0", "2026-12-29"),
    _row("NSE", "OPTSTK", "RELIANCE", "500.0", "2026-12-29"),
])


def test_lot_sizes_are_per_expiry():
    lots = parse_lot_sizes(MASTER)
    assert lots["SENSEX"] == {"2026-12-31": 20, "2027-01-07": 25}
    assert lots["NIFTY"] == {"2026-12-29": 65}
    assert "RELIANCE" not in lots


def test_lot_size_lookup_and_fallbacks():
    lots = parse_lot_sizes(MASTER)
    assert lot_size_for(lots, "SENSEX", "2026-12-31") == 20
    assert lot_size_for(lots, "SENSEX", "2027-01-07") == 25
    assert lot_size_for(lots, "SENSEX", "2027-03-25") == 25
    assert lot_size_for({}, "BANKNIFTY", "2026-12-30") == 30


def test_bse_options_use_bse_fno_segment():
    assert fno_segment("BSE") == "BSE_FNO"
    assert fno_segment("NSE") == "NSE_FNO"
    assert fno_segment(None) == "NSE_FNO"
    assert feed_segment("option", "BSE") == "BSE_FNO"
    assert feed_segment("option", "NSE") == "NSE_FNO"
    assert feed_segment("index", "BSE") == "IDX_I"
    assert SEGMENT_BY_CODE[8] == "BSE_FNO"
