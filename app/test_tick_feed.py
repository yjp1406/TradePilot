import asyncio
import json
import struct

from .tick_feed import (
    RESP_DISCONNECT,
    RESP_PREV_CLOSE,
    RESP_QUOTE,
    RESP_TICKER,
    TickHub,
    parse_packets,
)


def _header(code, segment_code, security_id, length):
    return struct.pack("<BhBi", code, length, segment_code, security_id)


def _ticker(segment_code, security_id, ltp, ltt=1_700_000_000):
    return _header(RESP_TICKER, segment_code, security_id, 16) + struct.pack("<fi", ltp, ltt)


def _prev_close(segment_code, security_id, close):
    return _header(RESP_PREV_CLOSE, segment_code, security_id, 16) + struct.pack("<fi", close, 0)


def test_parse_ticker_packet():
    packets = list(parse_packets(_ticker(1, 2885, 1236.5)))
    assert len(packets) == 1
    code, segment, sid, values = packets[0]
    assert (code, segment, sid) == (RESP_TICKER, "NSE_EQ", 2885)
    assert round(values["ltp"], 2) == 1236.5


def test_parse_concatenated_packets():
    message = _prev_close(0, 13, 25000.0) + _ticker(2, 45678, 101.25)
    packets = list(parse_packets(message))
    assert [(p[0], p[1], p[2]) for p in packets] == [
        (RESP_PREV_CLOSE, "IDX_I", 13),
        (RESP_TICKER, "NSE_FNO", 45678),
    ]
    assert packets[0][3]["prev_close"] == 25000.0


def test_parse_quote_packet_reads_ltp():
    body = struct.pack("<fhifiiiffff", 512.75, 10, 0, 512.0, 1000, 5, 6, 510.0, 0.0, 515.0, 505.0)
    message = _header(RESP_QUOTE, 1, 11536, 50) + body
    assert len(message) == 50
    (code, _, sid, values), = list(parse_packets(message))
    assert code == RESP_QUOTE and sid == 11536
    assert round(values["ltp"], 2) == 512.75


def test_parse_disconnect_packet():
    message = _header(RESP_DISCONNECT, 0, 0, 10) + struct.pack("<h", 805)
    (code, _, _, values), = list(parse_packets(message))
    assert code == RESP_DISCONNECT and values["reason"] == 805


def test_truncated_message_yields_nothing():
    assert list(parse_packets(b"\x02\x00")) == []


def test_hub_marks_feed_ticks_for_clients_and_db():
    hub = TickHub()
    hub.key_to_id[("NSE_EQ", 2885)] = 3
    hub.on_feed_packet("NSE_EQ", 2885, {"ltp": 1236.456})
    assert hub.ltp[3] == 1236.46
    assert hub.pending_clients == {3}
    assert hub.pending_db == {3}
    assert hub.is_live("NSE_EQ", "2885")
    assert not hub.is_live("NSE_EQ", "9999")


def test_hub_ignores_unknown_and_unchanged_ticks():
    hub = TickHub()
    hub.key_to_id[("NSE_EQ", 2885)] = 3
    hub.on_feed_packet("NSE_EQ", 1, {"ltp": 10.0})
    assert hub.pending_clients == set()
    hub.on_feed_packet("NSE_EQ", 2885, {"ltp": 50.0})
    hub.pending_clients.clear()
    hub.pending_db.clear()
    hub.on_feed_packet("NSE_EQ", 2885, {"ltp": 50.0})
    assert hub.pending_clients == set()
    assert hub.pending_db == set()


class _FakeWs:
    def __init__(self):
        self.sent = []

    async def send_text(self, text):
        self.sent.append(json.loads(text))


def test_client_filter_limits_ticks():
    hub = TickHub()
    hub.ltp.update({1: 10.0, 2: 20.0})
    ws = _FakeWs()

    async def run():
        await hub.add_client(ws)
        await hub.set_client_filter(ws, [2, "x"])

    asyncio.run(run())
    snapshot = ws.sent[1]["ticks"]
    filtered = ws.sent[2]["ticks"]
    assert set(snapshot) == {"1", "2"}
    assert filtered == {"2": [20.0, None]}
    assert hub.clients[ws] == {2}