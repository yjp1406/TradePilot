import asyncio

from app.dhan_market_data import DhanMarketData


async def main():

    dhan = DhanMarketData()

    print("Dhan enabled:", dhan.enabled)

    if not dhan.enabled:
        print("Dhan credentials are missing.")
        return

    print("\nFetching NIFTY expiries...")

    expiries = await dhan.get_expiries(
        underlying_security_id=13,
        underlying_segment="IDX_I",
    )

    print("Expiries:")
    for expiry in expiries:
        print(" ", expiry)

    if not expiries:
        print("No expiries returned.")
        return

    expiry = expiries[0]

    print("\nFetching option chain:")
    print("Expiry:", expiry)

    chain = await dhan.get_option_chain(
        underlying_security_id=13,
        expiry=expiry,
        underlying_segment="IDX_I",
    )

    print("\nUnderlying LTP:")
    print(chain.get("last_price"))

    print("\nNumber of strikes:")
    print(len(chain.get("oc", {})))

    print("\nFirst 5 strikes:")

    for strike, data in list(
        chain.get("oc", {}).items()
    )[:5]:

        print(
            strike,
            "CE:",
            data.get("ce"),
            "PE:",
            data.get("pe"),
        )


if __name__ == "__main__":
    asyncio.run(main())