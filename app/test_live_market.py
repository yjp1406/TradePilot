import asyncio

from app.live_market import LiveMarketService


async def main():

    service = LiveMarketService()

    print("=" * 70)
    print("LIVE MARKET SERVICE TEST")
    print("=" * 70)

    await service.discover_nifty(
        strikes_each_side=10
    )

    print(
        "Expiry:",
        service.expiry
    )

    print(
        "Contracts:",
        len(service.contracts)
    )

    print("\nSelected contracts:")

    for contract in list(
        service.contracts.values()
    )[:10]:

        print(
            contract
        )

    print(
        "\nStarting Dhan live service..."
    )

    await service.start_service()

    await asyncio.sleep(10)

    print(
        "\nCurrent market cache:"
    )

    nifty = await service.get_market(13)

    print("\nNIFTY INDEX:")
    print(nifty)

    data = (
        await service.get_all_market_data()
    )

    print(
        "Received instruments:",
        len(data)
    )

    for item in data:

        print(
            item["security_id"],
            item.get("symbol"),
            "LTP=",
            item.get("ltp"),
            "OI=",
            item.get("open_interest"),
        )

    await service.stop_service()

    print(
        "\nTest complete."
    )


if __name__ == "__main__":
    asyncio.run(main())