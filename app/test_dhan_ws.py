import asyncio

from app.dhan_market_data import DhanMarketData


async def main():

    dhan = DhanMarketData()

    print("=" * 70)
    print("DHAN LIVE WEBSOCKET TEST")
    print("=" * 70)

    print(
        "Dhan enabled:",
        dhan.enabled,
    )

    if not dhan.enabled:
        print(
            "Dhan credentials are missing."
        )
        return

    # ---------------------------------------------------------
    # 1. Get NIFTY option chain
    # ---------------------------------------------------------

    print("\nFetching NIFTY expiries...")

    expiries = await dhan.get_expiries(
        underlying_security_id=13,
        underlying_segment="IDX_I",
    )

    if not expiries:
        print("No expiries returned.")
        return

    expiry = expiries[0]

    print(
        "Using expiry:",
        expiry,
    )

    # ---------------------------------------------------------
    # 2. Get option chain
    # ---------------------------------------------------------

    print(
        "\nFetching option chain..."
    )

    chain = await dhan.get_option_chain(
        underlying_security_id=13,
        expiry=expiry,
        underlying_segment="IDX_I",
    )

    underlying_ltp = chain.get(
        "last_price"
    )

    print(
        "NIFTY LTP:",
        underlying_ltp,
    )

    oc = chain.get(
        "oc",
        {}
    )

    if not oc:
        print(
            "No option-chain strikes returned."
        )
        return

    # ---------------------------------------------------------
    # 3. Find ATM strike
    # ---------------------------------------------------------

    strikes = [
        float(strike)
        for strike in oc.keys()
    ]

    atm = min(
        strikes,
        key=lambda x: abs(
            x - underlying_ltp
        ),
    )

    print(
        "ATM strike:",
        atm,
    )

    # ---------------------------------------------------------
    # 4. Select ATM CE / PE
    # ---------------------------------------------------------
    atm_key = min(
        oc.keys(),
        key=lambda key: abs(
            float(key) - underlying_ltp
        ),
    )

    atm = float(atm_key)

    atm_data = oc[atm_key]
    ce = atm_data.get("ce")
    pe = atm_data.get("pe")

    if not ce or not pe:
        print(
            "ATM CE/PE data missing."
        )
        return

    ce_security_id = int(
        ce["security_id"]
    )

    pe_security_id = int(
        pe["security_id"]
    )

    print(
        "\nATM CE security ID:",
        ce_security_id,
    )

    print(
        "ATM PE security ID:",
        pe_security_id,
    )

    print(
        "CE option-chain LTP:",
        ce["last_price"],
    )

    print(
        "PE option-chain LTP:",
        pe["last_price"],
    )

    # ---------------------------------------------------------
    # 5. Subscribe to NIFTY + ATM CE + ATM PE
    # ---------------------------------------------------------

    instruments = [
        {
            "ExchangeSegment": "IDX_I",
            "SecurityId": "13",
        },
        {
            "ExchangeSegment": "NSE_FNO",
            "SecurityId": str(
                ce_security_id
            ),
        },
        {
            "ExchangeSegment": "NSE_FNO",
            "SecurityId": str(
                pe_security_id
            ),
        },
    ]

    print(
        "\nSubscribing to:"
    )

    for instrument in instruments:
        print(
            " ",
            instrument,
        )

    await dhan.start(
        instruments
    )

    print(
        "\nListening for live ticks "
        "for 30 seconds..."
    )

    try:

        await dhan.listen(
            duration=30
        )

    finally:

        await dhan.stop()

    print(
        "\nWebSocket test finished."
    )


if __name__ == "__main__":
    asyncio.run(main())