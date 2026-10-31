"""
Approximate Indian brokerage + statutory charges per executed order.

Modelled on a discount broker (Zerodha-style) schedule. These are close
approximations for a realistic paper-trading net P&L, not a guarantee of any
specific broker's exact billing. Rates are easy to adjust in one place.

Returned breakdown is per fill (one order leg), in rupees.
"""


# Rate table (fractions, not percents).
BROKERAGE_FNO_FLAT = 20.0          # Rs per order, F&O
BROKERAGE_EQUITY_DELIVERY = 0.0    # Rs per order, equity delivery
STT_EQUITY_DELIVERY = 0.001        # 0.1% both sides
STT_OPTION_SELL = 0.001            # 0.1% on sell premium
EXCH_TXN_OPTION = 0.0003503        # 0.03503% on premium
EXCH_TXN_EQUITY = 0.0000297        # 0.00297%
GST_RATE = 0.18                    # on (brokerage + txn charge)
SEBI_RATE = 10.0 / 1e7             # Rs 10 per crore of turnover
STAMP_EQUITY_BUY = 0.00015         # 0.015% buy side (delivery)
STAMP_OPTION_BUY = 0.00003         # 0.003% buy side


def compute_charges(is_option: bool, side: str, price: float, qty: int) -> dict:
    """
    Return a per-order charge breakdown and total for a single fill.

    is_option : True for an option contract, False for equity.
    side      : "BUY" or "SELL".
    price     : fill price per unit (premium for options).
    qty       : number of units (already lot-adjusted for options).
    """

    side = side.upper()
    turnover = price * qty
    is_buy = side == "BUY"

    brokerage = BROKERAGE_FNO_FLAT if is_option else BROKERAGE_EQUITY_DELIVERY

    if is_option:
        stt = STT_OPTION_SELL * turnover if not is_buy else 0.0
        exch = EXCH_TXN_OPTION * turnover
        stamp = STAMP_OPTION_BUY * turnover if is_buy else 0.0
    else:
        stt = STT_EQUITY_DELIVERY * turnover
        exch = EXCH_TXN_EQUITY * turnover
        stamp = STAMP_EQUITY_BUY * turnover if is_buy else 0.0

    sebi = SEBI_RATE * turnover
    gst = GST_RATE * (brokerage + exch)

    total = brokerage + stt + exch + gst + sebi + stamp

    return {
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange_txn": round(exch, 2),
        "gst": round(gst, 2),
        "sebi": round(sebi, 2),
        "stamp_duty": round(stamp, 2),
        "total": round(total, 2),
    }
