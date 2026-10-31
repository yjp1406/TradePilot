import asyncio
import logging
import struct
from typing import Dict, List, Optional

from app.dhan_market_data import DhanMarketData


logger = logging.getLogger(__name__)


class LiveMarketService:
    """
    Production market-data layer.

    Responsibilities:
    - Discover NIFTY option contracts
    - Select contracts around ATM
    - Subscribe to Dhan Full Packet stream
    - Maintain an in-memory live market cache
    - Automatically reconnect after disconnects
    """

    def __init__(self):
        self.dhan = DhanMarketData()

        self.running = False
        self.task = None

        self.lock = asyncio.Lock()

        # security_id -> metadata
        self.contracts: Dict[int, dict] = {}

        # security_id -> latest market data
        self.cache: Dict[int, dict] = {}

        self.underlying_security_id = 13
        self.underlying_segment = "IDX_I"

        self.expiry: Optional[str] = None

    # =========================================================
    # OPTION DISCOVERY
    # =========================================================

    async def discover_nifty(
        self,
        expiry: Optional[str] = None,
        strikes_each_side: int = 10,
    ):
        """
        Discover NIFTY option contracts from Dhan.

        Default:
            ATM +/- 10 strikes

        This gives approximately:
            21 strikes × 2 option types
            + NIFTY index
        """

        expiries = await self.dhan.get_expiries(
            underlying_security_id=13,
            underlying_segment="IDX_I",
        )

        if not expiries:
            raise RuntimeError(
                "Dhan returned no NIFTY expiries."
            )

        if expiry:
            if expiry not in expiries:
                raise ValueError(
                    f"Expiry {expiry} is not available."
                )

            selected_expiry = expiry
        else:
            selected_expiry = expiries[0]

        chain = await self.dhan.get_option_chain(
            underlying_security_id=13,
            expiry=selected_expiry,
            underlying_segment="IDX_I",
        )

        underlying_ltp = float(
            chain["last_price"]
        )

        option_chain = chain.get(
            "oc",
            {},
        )

        if not option_chain:
            raise RuntimeError(
                "Dhan returned an empty option chain."
            )

        strike_values = sorted(
            float(strike)
            for strike in option_chain.keys()
        )

        atm_index = min(
            range(len(strike_values)),
            key=lambda i: abs(
                strike_values[i]
                - underlying_ltp
            ),
        )

        start = max(
            0,
            atm_index - strikes_each_side,
        )

        end = min(
            len(strike_values),
            atm_index
            + strikes_each_side
            + 1,
        )

        selected_strikes = strike_values[
            start:end
        ]

        contracts = {}

        # Underlying index
        contracts[13] = {
            "security_id": 13,
            "exchange_segment": "IDX_I",
            "symbol": "NIFTY",
            "underlying": "NIFTY",
            "instrument_type": "INDEX",
        }

        for strike in selected_strikes:

            # Dhan's option-chain keys are strings
            # such as "22400.000000".
            strike_key = next(
                key
                for key in option_chain.keys()
                if float(key) == strike
            )

            strike_data = option_chain[
                strike_key
            ]

            for option_type in (
                "ce",
                "pe",
            ):

                option = strike_data.get(
                    option_type
                )

                if not option:
                    continue

                security_id = int(
                    option["security_id"]
                )

                contracts[security_id] = {
                    "security_id":
                        security_id,

                    "exchange_segment":
                        "NSE_FNO",

                    "symbol":
                        f"NIFTY {int(strike)} "
                        f"{option_type.upper()}",

                    "underlying":
                        "NIFTY",

                    "instrument_type":
                        "OPTION",

                    "expiry":
                        selected_expiry,

                    "strike":
                        strike,

                    "option_type":
                        option_type.upper(),

                    "lot_size":
                        None,

                    "iv":
                        option.get(
                            "implied_volatility"
                        ),

                    "delta":
                        option.get(
                            "greeks",
                            {},
                        ).get("delta"),

                    "gamma":
                        option.get(
                            "greeks",
                            {},
                        ).get("gamma"),

                    "theta":
                        option.get(
                            "greeks",
                            {},
                        ).get("theta"),

                    "vega":
                        option.get(
                            "greeks",
                            {},
                        ).get("vega"),
                }

        self.contracts = contracts
        self.expiry = selected_expiry

        logger.info(
            "NIFTY discovery complete: "
            "expiry=%s ATM=%.2f contracts=%d",
            selected_expiry,
            underlying_ltp,
            len(contracts),
        )

        return {
            "expiry": selected_expiry,
            "underlying_ltp": underlying_ltp,
            "atm": min(
                strike_values,
                key=lambda x: abs(
                    x - underlying_ltp
                ),
            ),
            "contracts": contracts,
        }

    # =========================================================
    # SUBSCRIPTION
    # =========================================================

    async def subscribe(self):

        instruments = [
            {
                "ExchangeSegment":
                    data["exchange_segment"],

                "SecurityId":
                    str(data["security_id"]),
            }

            for data in self.contracts.values()
        ]

        await self.dhan.start(
            instruments=instruments
        )

        # Override test service's default ticker
        # subscription with Full Packet.
        #
        # RequestCode 21 = Full Packet.
        await self.dhan.websocket.send(
            self._subscription_json(
                instruments
            )
        )

        logger.info(
            "Subscribed to %d Dhan instruments.",
            len(instruments),
        )

    @staticmethod
    def _subscription_json(
        instruments: List[dict],
    ):

        import json

        # The service initially subscribes with ticker.
        # Immediately unsubscribe is unnecessary for our
        # first connection because we'll instead create
        # a clean Full Packet subscription below.

        payload = {
            "RequestCode": 21,
            "InstrumentCount": len(
                instruments
            ),
            "InstrumentList": instruments,
        }

        return json.dumps(payload)

    # =========================================================
    # FULL PACKET PARSER
    # =========================================================

    def parse_full_packet(
        self,
        packet: bytes,
    ) -> Optional[dict]:

        # Full packet minimum:
        # 8 byte header
        # 54 bytes market data
        # 100 bytes depth
        #
        # total minimum = 162 bytes

        if len(packet) < 162:
            return None

        response_code = packet[0]

        if response_code != 8:
            return None

        security_id = struct.unpack_from(
            "<i",
            packet,
            4,
        )[0]

        ltp = struct.unpack_from(
            "<f",
            packet,
            8,
        )[0]

        last_trade_qty = struct.unpack_from(
            "<h",
            packet,
            12,
        )[0]

        last_trade_time = struct.unpack_from(
            "<i",
            packet,
            14,
        )[0]

        average_trade_price = (
            struct.unpack_from(
                "<f",
                packet,
                18,
            )[0]
        )

        volume = struct.unpack_from(
            "<i",
            packet,
            22,
        )[0]

        total_sell_qty = struct.unpack_from(
            "<i",
            packet,
            26,
        )[0]

        total_buy_qty = struct.unpack_from(
            "<i",
            packet,
            30,
        )[0]

        open_interest = struct.unpack_from(
            "<i",
            packet,
            34,
        )[0]

        day_open = struct.unpack_from(
            "<f",
            packet,
            46,
        )[0]

        day_close = struct.unpack_from(
            "<f",
            packet,
            50,
        )[0]

        day_high = struct.unpack_from(
            "<f",
            packet,
            54,
        )[0]

        day_low = struct.unpack_from(
            "<f",
            packet,
            58,
        )[0]

        # -----------------------------------------------------
        # Market depth
        # -----------------------------------------------------

        depth = []

        offset = 62

        for level in range(5):

            bid_quantity = struct.unpack_from(
                "<i",
                packet,
                offset,
            )[0]

            ask_quantity = struct.unpack_from(
                "<i",
                packet,
                offset + 4,
            )[0]

            bid_orders = struct.unpack_from(
                "<h",
                packet,
                offset + 8,
            )[0]

            ask_orders = struct.unpack_from(
                "<h",
                packet,
                offset + 10,
            )[0]

            bid_price = struct.unpack_from(
                "<f",
                packet,
                offset + 12,
            )[0]

            ask_price = struct.unpack_from(
                "<f",
                packet,
                offset + 16,
            )[0]

            depth.append({
                "level": level + 1,
                "bid_quantity":
                    bid_quantity,
                "ask_quantity":
                    ask_quantity,
                "bid_orders":
                    bid_orders,
                "ask_orders":
                    ask_orders,
                "bid_price":
                    bid_price,
                "ask_price":
                    ask_price,
            })

            offset += 20

        return {
            "security_id":
                security_id,

            "ltp":
                ltp,

            "last_trade_quantity":
                last_trade_qty,

            "last_trade_time":
                last_trade_time,

            "average_trade_price":
                average_trade_price,

            "volume":
                volume,

            "total_sell_quantity":
                total_sell_qty,

            "total_buy_quantity":
                total_buy_qty,

            "open_interest":
                open_interest,

            "day_open":
                day_open,

            "day_close":
                day_close,

            "day_high":
                day_high,

            "day_low":
                day_low,

            "depth":
                depth,
        }

    def parse_index_packet(
    self,
    packet: bytes,
    ) -> Optional[dict]:

        # Dhan Index Packet
        # Minimum packet size is 51 bytes.

        if len(packet) < 51:
            return None

        response_code = packet[0]

        if response_code != 1:
            return None

        security_id = struct.unpack_from(
            "<i",
            packet,
            4,
        )[0]

        ltp = struct.unpack_from(
            "<f",
            packet,
            8,
        )[0]

        last_trade_time = struct.unpack_from(
            "<i",
            packet,
            12,
        )[0]

        last_trade_qty = struct.unpack_from(
            "<h",
            packet,
            16,
        )[0]

        return {
            "security_id": security_id,
            "ltp": ltp,
            "last_trade_time": last_trade_time,
            "last_trade_quantity": last_trade_qty,
        }

    # =========================================================
    # CACHE UPDATE
    # =========================================================

    async def update_cache(
        self,
        data: dict,
    ):

        security_id = data[
            "security_id"
        ]

        metadata = self.contracts.get(
            security_id,
            {},
        )

        async with self.lock:

            current = self.cache.setdefault(
                security_id,
                {},
            )

            current.update(
                data
            )

            current.update({
                "security_id":
                    security_id,

                "symbol":
                    metadata.get(
                        "symbol"
                    ),

                "exchange_segment":
                    metadata.get(
                        "exchange_segment"
                    ),

                "underlying":
                    metadata.get(
                        "underlying"
                    ),

                "expiry":
                    metadata.get(
                        "expiry"
                    ),

                "strike":
                    metadata.get(
                        "strike"
                    ),

                "option_type":
                    metadata.get(
                        "option_type"
                    ),

                "lot_size":
                    metadata.get(
                        "lot_size"
                    ),

                "iv":
                    metadata.get(
                        "iv"
                    ),

                "delta":
                    metadata.get(
                        "delta"
                    ),

                "gamma":
                    metadata.get(
                        "gamma"
                    ),

                "theta":
                    metadata.get(
                        "theta"
                    ),

                "vega":
                    metadata.get(
                        "vega"
                    ),
            })

    # =========================================================
    # LISTEN
    # =========================================================

    async def listen(self):

        while self.running:

            try:

                message = (
                    await self.dhan.websocket.recv()
                )

                if not isinstance(
                    message,
                    bytes,
                ):
                    continue

                # The websocket message itself is the binary packet.
                packet = message

                # Temporary diagnostics for the NIFTY index packet.
                if packet and packet[0] == 1:
                    logger.info(
                        "INDEX PACKET RECEIVED: len=%d first_bytes=%s",
                        len(packet),
                        packet[:25].hex(),
                    )

                data = None

                # Dhan Full Packet (options / derivatives)
                if packet and packet[0] == 8:
                    data = self.parse_full_packet(packet)

                # Dhan Index Packet (NIFTY index)
                elif packet and packet[0] == 1:
                    data = self.parse_index_packet(packet)

                if data:
                    await self.update_cache(data)

            except Exception as exc:

                logger.exception(
                    "Dhan live feed error: %s",
                    exc,
                )

                break

    # =========================================================
    # GETTERS
    # =========================================================

    async def get_market(
        self,
        security_id: int,
    ) -> Optional[dict]:

        async with self.lock:

            data = self.cache.get(
                security_id
            )

            if not data:
                return None

            return dict(data)

    async def get_all_market_data(
        self,
    ) -> List[dict]:

        async with self.lock:

            return [
                dict(value)
                for value in self.cache.values()
            ]

    async def get_contracts(
        self,
    ) -> List[dict]:

        return [
            dict(value)
            for value in self.contracts.values()
        ]

    # =========================================================
    # START
    # =========================================================

    async def start_service(
        self,
        expiry: Optional[str] = None,
    ):

        if self.running:
            return

        # If contracts have already been discovered,
        # reuse them instead of calling Dhan Option Chain
        # API again immediately.
        if not self.contracts:

            await self.discover_nifty(
                expiry=expiry,
                strikes_each_side=10,
            )

        self.running = True

        self.task = asyncio.create_task(
            self._run_forever()
        )

    # =========================================================
    # BACKGROUND LOOP
    # =========================================================

    async def _run_forever(self):

        while self.running:

            try:

                instruments = [
                    {
                        "ExchangeSegment":
                            data[
                                "exchange_segment"
                            ],

                        "SecurityId":
                            str(
                                data[
                                    "security_id"
                                ]
                            ),
                    }

                    for data
                    in self.contracts.values()
                ]

                self.dhan.set_security_mapping(
                    instruments
                )

                await self.dhan.connect()

                # Full Packet subscription.
                await self.dhan.subscribe(
                    instruments,
                    request_code=21,
                )

                logger.info(
                    "Dhan live service connected."
                )

                await self.listen()

            except asyncio.CancelledError:

                break

            except Exception as exc:

                logger.exception(
                    "Dhan connection failed: %s",
                    exc,
                )

            if self.running:

                logger.warning(
                    "Dhan feed disconnected. "
                    "Reconnecting in 15 seconds..."
                )

                # Avoid repeatedly hammering the Dhan WebSocket endpoint
                # after a connection-level rejection such as HTTP 429.
                await asyncio.sleep(
                    15
                )

    # =========================================================
    # STOP
    # =========================================================

    async def stop_service(self):

        self.running = False

        if self.task:

            self.task.cancel()

            try:
                await self.task
            except asyncio.CancelledError:
                pass

            self.task = None

        await self.dhan.stop()

        logger.info(
            "Live market service stopped."
        )