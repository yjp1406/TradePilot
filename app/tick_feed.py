"""Tick-by-tick price pipeline: Dhan market-feed WebSocket -> TickHub ->
app clients over /ws/prices.

Dhan pushes binary packets as trades happen. TickHub keeps the latest price
per instrument in memory, coalesces bursts into one message per client every
FANOUT_SECONDS, and writes changed prices back to the database every
PERSIST_SECONDS so REST endpoints and the order matcher see the same values.
"""

import asyncio
import json
import logging
import struct
import time
from datetime import datetime

import websockets
from sqlalchemy import update

from .config import settings
from .db import SessionLocal
from .market_hours import is_any_market_open
from .models import Instrument

logger = logging.getLogger(__name__)

DHAN_WS = "wss://api-feed.dhan.co"

FANOUT_SECONDS = 0.25
PERSIST_SECONDS = 1.0
STATUS_SECONDS = 5.0
RESUBSCRIBE_SECONDS = 30.0
SEND_TIMEOUT_SECONDS = 2.0
LIVE_WINDOW_SECONDS = 20.0

SEGMENT_BY_CODE = {0: "IDX_I", 1: "NSE_EQ", 2: "NSE_FNO", 4: "BSE_EQ", 5: "MCX_COMM", 8: "BSE_FNO"}


def feed_segment(asset_type: str | None, exchange: str | None) -> str | None:
    if (exchange or "").upper() == "MCX":
        return "MCX_COMM"
    bse = (exchange or "").upper() == "BSE"
    if asset_type == "index":
        return "IDX_I"
    if asset_type == "equity":
        return "BSE_EQ" if bse else "NSE_EQ"
    if asset_type == "option":
        return "BSE_FNO" if bse else "NSE_FNO"
    return None

REQ_SUBSCRIBE_TICKER = 15
MAX_PER_SUBSCRIBE = 100
MAX_PER_CONNECTION = 5000

RESP_INDEX = 1
RESP_TICKER = 2
RESP_QUOTE = 4
RESP_OI = 5
RESP_PREV_CLOSE = 6
RESP_MARKET_STATUS = 7
RESP_FULL = 8
RESP_DISCONNECT = 50

PACKET_SIZES = {
    RESP_TICKER: 16,
    RESP_QUOTE: 50,
    RESP_OI: 12,
    RESP_PREV_CLOSE: 16,
    RESP_MARKET_STATUS: 8,
    RESP_FULL: 162,
}


def parse_packets(message: bytes):
    """Yield (code, segment, security_id, values) for each packet in a
    binary Dhan message. Layouts follow dhanhq.co/docs/v2/live-market-feed
    (little endian, 8-byte header: code, int16 length, segment, int32 id)."""
    offset = 0
    while len(message) - offset >= 8:
        code = message[offset]
        segment = SEGMENT_BY_CODE.get(message[offset + 3])
        security_id = struct.unpack_from("<i", message, offset + 4)[0]
        size = PACKET_SIZES.get(code)

        if code in (RESP_INDEX, RESP_TICKER, RESP_QUOTE, RESP_FULL):
            if len(message) - offset >= 12:
                ltp = struct.unpack_from("<f", message, offset + 8)[0]
                yield code, segment, security_id, {"ltp": ltp}
        elif code == RESP_PREV_CLOSE and len(message) - offset >= 12:
            prev_close = struct.unpack_from("<f", message, offset + 8)[0]
            yield code, segment, security_id, {"prev_close": prev_close}
        elif code == RESP_DISCONNECT and len(message) - offset >= 10:
            reason = struct.unpack_from("<h", message, offset + 8)[0]
            yield code, segment, security_id, {"reason": reason}

        if size is None:
            return
        offset += size


class TickHub:
    def __init__(self):
        self.key_to_id: dict[tuple[str, int], int] = {}
        self.ltp: dict[int, float] = {}
        self.prev_close: dict[int, float] = {}
        self.last_tick: dict[int, float] = {}
        self.pending_clients: set[int] = set()
        self.pending_db: set[int] = set()
        self.clients: dict = {}
        self.last_feed_tick = 0.0
        self.feed_connected = False
        self.tasks: list[asyncio.Task] = []

    @property
    def feed_live(self) -> bool:
        return (
            self.feed_connected
            and time.monotonic() - self.last_feed_tick < LIVE_WINDOW_SECONDS
        )

    def is_live(self, segment: str, security_id) -> bool:
        try:
            iid = self.key_to_id.get((segment, int(security_id)))
        except (TypeError, ValueError):
            return False
        if iid is None:
            return False
        return time.monotonic() - self.last_tick.get(iid, 0.0) < LIVE_WINDOW_SECONDS

    def sync_from_db(self, db) -> None:
        """Register instruments and pick up prices written by the REST
        snapshot or demo paths, for instruments the feed is not ticking."""
        rows = db.query(
            Instrument.id,
            Instrument.asset_type,
            Instrument.exchange,
            Instrument.security_id,
            Instrument.last_price,
            Instrument.previous_close,
        ).all()
        now = time.monotonic()
        for iid, asset_type, exchange, security_id, last_price, previous_close in rows:
            segment = feed_segment(asset_type, exchange)
            if segment and security_id:
                try:
                    self.key_to_id[(segment, int(security_id))] = iid
                except ValueError:
                    pass
            if now - self.last_tick.get(iid, 0.0) < LIVE_WINDOW_SECONDS:
                continue
            changed = False
            if last_price is not None and self.ltp.get(iid) != last_price:
                self.ltp[iid] = float(last_price)
                changed = True
            if previous_close is not None and self.prev_close.get(iid) != previous_close:
                self.prev_close[iid] = float(previous_close)
                changed = True
            if changed:
                self.pending_clients.add(iid)

    def set_price(self, iid: int, ltp: float | None = None, prev_close: float | None = None) -> None:
        """Push a price that is already persisted (demo simulator path)."""
        if ltp is not None:
            self.ltp[iid] = float(ltp)
        if prev_close is not None:
            self.prev_close[iid] = float(prev_close)
        self.pending_clients.add(iid)

    def on_feed_packet(self, segment, security_id, values) -> None:
        iid = self.key_to_id.get((segment, security_id))
        if iid is None:
            return
        ltp = values.get("ltp")
        prev_close = values.get("prev_close")
        now = time.monotonic()
        if ltp is not None and ltp > 0:
            ltp = round(float(ltp), 2)
            self.last_tick[iid] = now
            self.last_feed_tick = now
            if self.ltp.get(iid) != ltp:
                self.ltp[iid] = ltp
                self.pending_clients.add(iid)
                self.pending_db.add(iid)
        if prev_close is not None and prev_close > 0:
            prev_close = round(float(prev_close), 2)
            if self.prev_close.get(iid) != prev_close:
                self.prev_close[iid] = prev_close
                self.pending_clients.add(iid)
                self.pending_db.add(iid)

    def subscription_keys(self) -> list[tuple[str, int]]:
        return list(self.key_to_id.keys())[:MAX_PER_CONNECTION]

    # ---------------------------------------------------------------
    # App clients
    # ---------------------------------------------------------------

    def _tick_payload(self, ids) -> dict:
        return {
            str(i): [self.ltp.get(i), self.prev_close.get(i)]
            for i in ids
            if i in self.ltp
        }

    def _status_payload(self) -> dict:
        return {
            "type": "status",
            "market_open": is_any_market_open(),
            "feed_live": self.feed_live,
        }

    async def _send(self, ws, payload: dict) -> bool:
        try:
            await asyncio.wait_for(ws.send_text(json.dumps(payload)), SEND_TIMEOUT_SECONDS)
            return True
        except Exception:
            self.clients.pop(ws, None)
            return False

    async def add_client(self, ws) -> None:
        self.clients[ws] = None
        await self._send(ws, self._status_payload())
        await self._send(ws, {"type": "ticks", "ticks": self._tick_payload(self.ltp.keys())})

    def remove_client(self, ws) -> None:
        self.clients.pop(ws, None)

    async def set_client_filter(self, ws, ids) -> None:
        wanted = {int(i) for i in ids if isinstance(i, (int, str)) and str(i).isdigit()}
        self.clients[ws] = wanted
        await self._send(ws, {"type": "ticks", "ticks": self._tick_payload(wanted)})

    async def fanout_loop(self) -> None:
        last_status = 0.0
        while True:
            await asyncio.sleep(FANOUT_SECONDS)
            now = time.monotonic()
            sends = []
            if now - last_status >= STATUS_SECONDS:
                last_status = now
                status = self._status_payload()
                sends += [self._send(ws, status) for ws in list(self.clients)]
            if self.pending_clients:
                changed, self.pending_clients = self.pending_clients, set()
                for ws, wanted in list(self.clients.items()):
                    ids = changed if wanted is None else changed & wanted
                    if ids:
                        sends.append(self._send(ws, {"type": "ticks", "ticks": self._tick_payload(ids)}))
            if sends:
                await asyncio.gather(*sends)

    # ---------------------------------------------------------------
    # Persistence
    # ---------------------------------------------------------------

    def _persist(self, rows: list[dict]) -> None:
        db = SessionLocal()
        try:
            db.execute(update(Instrument), rows)
            db.commit()
        finally:
            db.close()

    async def persist_loop(self) -> None:
        while True:
            await asyncio.sleep(PERSIST_SECONDS)
            if not self.pending_db:
                continue
            ids, self.pending_db = self.pending_db, set()
            now = datetime.utcnow()
            rows = []
            for iid in ids:
                row = {"id": iid, "updated_at": now}
                if iid in self.ltp:
                    row["last_price"] = self.ltp[iid]
                if iid in self.prev_close:
                    row["previous_close"] = self.prev_close[iid]
                rows.append(row)
            try:
                await asyncio.to_thread(self._persist, rows)
            except Exception as exc:
                logger.warning("Tick persist failed: %s", exc)
                self.pending_db |= ids

    # ---------------------------------------------------------------
    # Dhan feed
    # ---------------------------------------------------------------

    async def _subscribe(self, ws, keys) -> None:
        for start in range(0, len(keys), MAX_PER_SUBSCRIBE):
            batch = keys[start:start + MAX_PER_SUBSCRIBE]
            await ws.send(json.dumps({
                "RequestCode": REQ_SUBSCRIBE_TICKER,
                "InstrumentCount": len(batch),
                "InstrumentList": [
                    {"ExchangeSegment": seg, "SecurityId": str(sid)}
                    for seg, sid in batch
                ],
            }))

    async def _resubscribe_loop(self, ws, subscribed: set) -> None:
        while True:
            await asyncio.sleep(RESUBSCRIBE_SECONDS)
            new = [k for k in self.subscription_keys() if k not in subscribed]
            if new:
                await self._subscribe(ws, new)
                subscribed.update(new)
                logger.info("Dhan feed: subscribed %d new instruments", len(new))

    async def dhan_feed_loop(self) -> None:
        url = (
            f"{DHAN_WS}?version=2&token={settings.dhan_access_token}"
            f"&clientId={settings.dhan_client_id}&authType=2"
        )
        backoff = 2
        while True:
            resub = None
            try:
                keys = self.subscription_keys()
                if not keys:
                    await asyncio.sleep(5)
                    continue
                async with websockets.connect(url, close_timeout=5, max_size=None) as ws:
                    self.feed_connected = True
                    subscribed = set(keys)
                    await self._subscribe(ws, keys)
                    print(f"Dhan feed connected, {len(keys)} instruments")
                    resub = asyncio.create_task(self._resubscribe_loop(ws, subscribed))
                    async for message in ws:
                        if not isinstance(message, bytes):
                            continue
                        backoff = 2
                        for code, segment, sid, values in parse_packets(message):
                            if code == RESP_DISCONNECT:
                                logger.warning("Dhan feed disconnect code %s", values["reason"])
                                backoff = 30
                                continue
                            self.on_feed_packet(segment, sid, values)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Dhan feed error: %s", type(exc).__name__)
            finally:
                self.feed_connected = False
                if resub:
                    resub.cancel()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)

    # ---------------------------------------------------------------
    # Lifecycle
    # ---------------------------------------------------------------

    def start(self, with_dhan_feed: bool) -> None:
        db = SessionLocal()
        try:
            self.sync_from_db(db)
        finally:
            db.close()
        self.tasks = [
            asyncio.create_task(self.fanout_loop()),
            asyncio.create_task(self.persist_loop()),
        ]
        if with_dhan_feed:
            self.tasks.append(asyncio.create_task(self.dhan_feed_loop()))

    async def stop(self) -> None:
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []


tick_hub = TickHub()
