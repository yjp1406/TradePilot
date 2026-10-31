import asyncio
import json
import logging
import struct
from typing import Dict, List, Optional

import httpx
import websockets

from app.config import settings


logger = logging.getLogger(__name__)


DHAN_API = "https://api.dhan.co/v2"
DHAN_WS = "wss://api-feed.dhan.co"


class DhanMarketData:
    """
    Dhan market-data service.

    REST:
        - expiry discovery
        - option chain discovery

    WebSocket:
        - live ticker prices
    """

    def __init__(self):
        self.client_id = settings.dhan_client_id
        self.access_token = settings.dhan_access_token

        # key:
        #     "exchange_segment:security_id"
        #
        # value:
        #     latest market information
        self.market_data: Dict[str, dict] = {}

        self.websocket = None
        self.running = False

    # =========================================================
    # AUTH
    # =========================================================

    @property
    def enabled(self) -> bool:
        return bool(
            self.client_id
            and self.access_token
        )

    def headers(self):
        return {
            "Content-Type": "application/json",
            "access-token": self.access_token,
            "client-id": self.client_id,
        }

    # =========================================================
    # KEY
    # =========================================================

    @staticmethod
    def make_key(
        exchange_segment: str,
        security_id: int | str,
    ) -> str:

        return (
            f"{exchange_segment}:"
            f"{security_id}"
        )

    # =========================================================
    # OPTION EXPIRIES
    # =========================================================

    async def get_expiries(
        self,
        underlying_security_id: int,
        underlying_segment: str = "IDX_I",
    ) -> List[str]:

        url = (
            f"{DHAN_API}"
            f"/optionchain/expirylist"
        )

        payload = {
            "UnderlyingScrip": (
                underlying_security_id
            ),
            "UnderlyingSeg": (
                underlying_segment
            ),
        }

        async with httpx.AsyncClient(
            timeout=15
        ) as client:

            response = await client.post(
                url,
                headers=self.headers(),
                json=payload,
            )

        response.raise_for_status()

        result = response.json()

        if result.get("status") != "success":
            raise RuntimeError(
                f"Dhan expiry API failed: "
                f"{result}"
            )

        return result.get("data", [])

    # =========================================================
    # OPTION CHAIN
    # =========================================================

    async def get_option_chain(
        self,
        underlying_security_id: int,
        expiry: str,
        underlying_segment: str = "IDX_I",
    ) -> dict:

        url = (
            f"{DHAN_API}"
            f"/optionchain"
        )

        payload = {
            "UnderlyingScrip": (
                underlying_security_id
            ),
            "UnderlyingSeg": (
                underlying_segment
            ),
            "Expiry": expiry,
        }

        async with httpx.AsyncClient(
            timeout=15
        ) as client:

            response = await client.post(
                url,
                headers=self.headers(),
                json=payload,
            )

        response.raise_for_status()

        result = response.json()

        if result.get("status") != "success":
            raise RuntimeError(
                f"Dhan option chain API failed: "
                f"{result}"
            )

        return result["data"]

    # =========================================================
    # CACHE
    # =========================================================

    def update_market_data(
        self,
        exchange_segment: str,
        security_id: int | str,
        **values,
    ):

        key = self.make_key(
            exchange_segment,
            security_id,
        )

        if key not in self.market_data:
            self.market_data[key] = {
                "exchange_segment":
                    exchange_segment,
                "security_id":
                    int(security_id),
            }

        self.market_data[key].update(values)

    def get_market_data(
        self,
        exchange_segment: str,
        security_id: int | str,
    ) -> Optional[dict]:

        key = self.make_key(
            exchange_segment,
            security_id,
        )

        return self.market_data.get(key)

    def get_ltp(
        self,
        exchange_segment: str,
        security_id: int | str,
    ) -> Optional[float]:

        data = self.get_market_data(
            exchange_segment,
            security_id,
        )

        if not data:
            return None

        return data.get("ltp")

    # =========================================================
    # WEBSOCKET CONNECTION
    # =========================================================

    async def connect(self):

        if not self.enabled:
            raise RuntimeError(
                "Dhan credentials are not configured."
            )

        url = (
            f"{DHAN_WS}"
            f"?version=2"
            f"&token={self.access_token}"
            f"&clientId={self.client_id}"
            f"&authType=2"
        )

        logger.info(
            "Connecting to Dhan WebSocket..."
        )

        self.websocket = (
            await websockets.connect(
                url,
                ping_interval=None,
                ping_timeout=None,
                close_timeout=5,
            )
        )

        logger.info(
            "Connected to Dhan WebSocket."
        )

    # =========================================================
    # SUBSCRIBE
    # =========================================================

    async def subscribe(
        self,
        instruments: List[dict],
        request_code: int = 15,
    ):

        if not self.websocket:
            raise RuntimeError(
                "WebSocket is not connected."
            )

        if not instruments:
            return

        # Dhan allows max 100 instruments
        # per subscription JSON message.
        for start in range(
            0,
            len(instruments),
            100,
        ):

            batch = instruments[
                start:start + 100
            ]

            payload = {
                "RequestCode": request_code,
                "InstrumentCount": len(batch),
                "InstrumentList": batch,
            }

            await self.websocket.send(
                json.dumps(payload)
            )

            logger.info(
                "Subscribed to %d instruments.",
                len(batch),
            )

    # =========================================================
    # TICKER PACKET
    # =========================================================

    @staticmethod
    def parse_ticker_packet(
        packet: bytes,
    ) -> Optional[dict]:

        # Header = 8 bytes
        # Ticker packet:
        # header       0 - 7
        # LTP          8 - 11
        # LTT          12 - 15

        if len(packet) < 16:
            return None

        response_code = packet[0]

        if response_code != 2:
            return None

        message_length = struct.unpack_from(
            "<h",
            packet,
            1,
        )[0]

        exchange_segment_code = packet[3]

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

        return {
            "response_code":
                response_code,

            "message_length":
                message_length,

            "exchange_segment_code":
                exchange_segment_code,

            "security_id":
                security_id,

            "ltp":
                ltp,

            "last_trade_time":
                last_trade_time,
        }

    # =========================================================
    # RAW PACKET PROCESSING
    # =========================================================

    def process_packet(
        self,
        packet: bytes,
    ) -> Optional[dict]:

        data = self.parse_ticker_packet(
            packet
        )

        if not data:
            return None

        security_id = data[
            "security_id"
        ]

        # For this first implementation,
        # use the subscribed mapping to identify
        # the segment rather than relying only
        # on the binary enum.

        mapping = getattr(
            self,
            "_security_mapping",
            {},
        )

        exchange_segment = mapping.get(
            security_id,
            "UNKNOWN",
        )

        self.update_market_data(
            exchange_segment,
            security_id,
            ltp=data["ltp"],
            last_trade_time=data[
                "last_trade_time"
            ],
        )

        return data

    # =========================================================
    # LISTEN
    # =========================================================

    async def listen(
        self,
        duration: Optional[int] = None,
    ):

        if not self.websocket:
            raise RuntimeError(
                "WebSocket is not connected."
            )

        started = asyncio.get_running_loop().time()

        while self.running:

            if duration is not None:

                elapsed = (
                    asyncio.get_running_loop().time()
                    - started
                )

                if elapsed >= duration:
                    break

            try:

                message = (
                    await self.websocket.recv()
                )

                if isinstance(
                    message,
                    bytes,
                ):

                    data = self.process_packet(
                        message
                    )

                    if data:

                        print(
                            "TICK",
                            f"security_id="
                            f"{data['security_id']}",
                            f"ltp="
                            f"{data['ltp']}",
                        )

                else:

                    logger.info(
                        "Dhan WS message: %s",
                        message,
                    )

            except (
                websockets.ConnectionClosed,
            ):

                logger.warning(
                    "Dhan WebSocket closed."
                )

                break

    # =========================================================
    # SECURITY MAPPING
    # =========================================================

    def set_security_mapping(
        self,
        instruments: List[dict],
    ):

        self._security_mapping = {}

        for instrument in instruments:

            security_id = int(
                instrument["SecurityId"]
            )

            exchange_segment = (
                instrument[
                    "ExchangeSegment"
                ]
            )

            self._security_mapping[
                security_id
            ] = exchange_segment

    # =========================================================
    # START
    # =========================================================

    async def start(
        self,
        instruments: List[dict],
    ):

        if not instruments:
            raise ValueError(
                "No instruments supplied."
            )

        self.set_security_mapping(
            instruments
        )

        await self.connect()

        await self.subscribe(
            instruments
        )

        self.running = True

    # =========================================================
    # STOP
    # =========================================================

    async def stop(self):

        self.running = False

        if self.websocket:

            try:

                await self.websocket.close()

            finally:

                self.websocket = None

        logger.info(
            "Dhan WebSocket stopped."
        )