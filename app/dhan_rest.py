"""
Dhan REST snapshot ingestion.

Unlike the WebSocket feed (silent when the market is closed), the Dhan
option-chain REST endpoint returns the LAST TRADED snapshot — real LTP, OI,
greeks, IV and bid/ask from the previous session — at any hour. This module
pulls that snapshot and upserts it into the local DB so the app always shows
real NSE data, with the live WebSocket layering fresh ticks on top during
market hours.
"""

import asyncio
import logging

import httpx

from .config import settings
from .market_hours import today_ist
from .models import BasketLeg, Instrument, OptionContract, Position


logger = logging.getLogger(__name__)

DHAN_API = "https://api.dhan.co/v2"

# Dhan underlying scrip ids. Lot sizes are resolved from Dhan's published
# scrip master (see fetch_lot_sizes) so they stay correct across NSE
# revisions; the values here are only a fallback if that fetch fails.
UNDERLYINGS = {
    "NIFTY": {"scrip": 13, "seg": "IDX_I", "lot_size": 65, "exchange": "NSE", "fno_seg": "NSE_FNO"},
    "BANKNIFTY": {"scrip": 25, "seg": "IDX_I", "lot_size": 30, "exchange": "NSE", "fno_seg": "NSE_FNO"},
    "SENSEX": {"scrip": 51, "seg": "IDX_I", "lot_size": 20, "exchange": "BSE", "fno_seg": "BSE_FNO"},
}


def fno_segment(exchange: str | None) -> str:
    """Dhan exchange segment for an option contract listed on `exchange`."""
    return "BSE_FNO" if (exchange or "").upper() == "BSE" else "NSE_FNO"

# Indices priced by quote only (no option chain is ingested for them).
# Security ids are from Dhan's scrip master (EXCH_ID=BSE, SEGMENT=I).
QUOTE_INDICES = {
    "SENSEX": {"scrip": 51, "name": "BSE Sensex", "exchange": "BSE"},
}


def ensure_quote_indices(db) -> None:
    """Create any QUOTE_INDICES instrument missing from an existing DB."""
    for symbol, meta in QUOTE_INDICES.items():
        inst = db.query(Instrument).filter_by(symbol=symbol).first()
        if inst is None:
            db.add(Instrument(
                symbol=symbol,
                name=meta["name"],
                exchange=meta["exchange"],
                asset_type="index",
                security_id=str(meta["scrip"]),
                last_price=0,
                previous_close=0,
            ))
        elif not inst.security_id:
            inst.security_id = str(meta["scrip"])
    db.commit()

# Dhan's public scrip master (no auth). Authoritative LOT_SIZE per contract.
SCRIP_MASTER_URL = (
    "https://images.dhan.co/api-data/api-scrip-master-detailed.csv"
)

# Resolved option lot sizes per expiry: {"SENSEX": {"2026-12-31": 20, ...}}.
# The exchange can revise a lot size for later expiries only, so one
# underlying can carry different lot sizes at the same time.
_lot_size_cache: dict[str, dict[str, int]] = {}

# Resolved NSE equity security ids: {"RELIANCE": 2885, ...}. First-use cache.
_equity_sid_cache: dict[str, int] = {}


async def _load_scrip_master() -> str | None:
    """Fetch the raw scrip-master CSV text (follows redirects). None on failure."""
    try:
        async with httpx.AsyncClient(timeout=90, follow_redirects=True) as c:
            r = await c.get(SCRIP_MASTER_URL)
        r.raise_for_status()
        return r.text
    except Exception as exc:
        logger.warning("Could not fetch Dhan scrip master: %s", exc)
        return None


async def fetch_equity_security_ids(symbols: list[str]) -> dict[str, int]:
    """
    Resolve NSE cash-segment security ids for the given equity symbols from
    Dhan's scrip master. Cached after first success. Symbols already resolved
    are served from cache; only missing ones trigger a (cached) CSV parse.
    """
    import csv
    import io

    wanted = {s.upper() for s in symbols}
    missing = wanted - _equity_sid_cache.keys()
    if not missing:
        return {s: _equity_sid_cache[s] for s in wanted if s in _equity_sid_cache}

    text = await _load_scrip_master()
    if text:
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            if (row.get("EXCH_ID") or "").strip() != "NSE":
                continue
            if (row.get("SEGMENT") or "").strip() != "E":
                continue
            if (row.get("INSTRUMENT") or "").strip().upper() != "EQUITY":
                continue
            sym = (row.get("UNDERLYING_SYMBOL") or "").strip().upper()
            if sym in missing and sym not in _equity_sid_cache:
                try:
                    _equity_sid_cache[sym] = int(row.get("SECURITY_ID"))
                except (TypeError, ValueError):
                    continue
        if _equity_sid_cache:
            logger.info(
                "Dhan equity security ids resolved: %d symbols",
                len(_equity_sid_cache),
            )

    return {s: _equity_sid_cache[s] for s in wanted if s in _equity_sid_cache}


def parse_lot_sizes(text: str) -> dict[str, dict[str, int]]:
    """Index-option lot sizes per (underlying, expiry) from scrip-master CSV."""
    import csv
    import io

    result: dict[str, dict[str, int]] = {}
    for row in csv.DictReader(io.StringIO(text)):
        us = (row.get("UNDERLYING_SYMBOL") or "").strip().upper()
        meta = UNDERLYINGS.get(us)
        if meta is None:
            continue
        if (row.get("INSTRUMENT") or "").strip().upper() != "OPTIDX":
            continue
        if (row.get("EXCH_ID") or "").strip().upper() != meta["exchange"]:
            continue
        expiry = (row.get("SM_EXPIRY_DATE") or "").strip()[:10]
        lot = row.get("LOT_SIZE")
        if not expiry or not lot:
            continue
        try:
            result.setdefault(us, {}).setdefault(expiry, int(float(lot)))
        except ValueError:
            continue
    return result


async def fetch_lot_sizes() -> dict[str, dict[str, int]]:
    """
    Read index-option lot sizes per expiry from Dhan's public scrip master.
    Cached after the first successful fetch. Callers fall back to the
    UNDERLYINGS defaults for any expiry missing here.
    """

    if _lot_size_cache:
        return _lot_size_cache

    text = await _load_scrip_master()
    if text:
        try:
            result = parse_lot_sizes(text)
            if result:
                _lot_size_cache.update(result)
                logger.info(
                    "Dhan lot sizes resolved: %s",
                    {s: sorted(set(v.values())) for s, v in result.items()},
                )
        except Exception as exc:
            logger.warning("Could not parse Dhan scrip master lots: %s", exc)

    return _lot_size_cache


def lot_size_for(lots: dict[str, dict[str, int]], symbol: str, expiry: str) -> int:
    by_expiry = lots.get(symbol) or {}
    if expiry in by_expiry:
        return by_expiry[expiry]
    if by_expiry:
        # An expiry the cached master does not list yet: use the lot of the
        # latest expiry it does list, since revisions apply going forward.
        return by_expiry[max(by_expiry)]
    return UNDERLYINGS[symbol]["lot_size"]


class DhanRestProvider:
    """Fetches Dhan REST option-chain snapshots."""

    def __init__(self):
        self.client_id = settings.dhan_client_id
        self.access_token = settings.dhan_access_token

    @property
    def enabled(self) -> bool:
        return bool(
            settings.use_dhan and self.client_id and self.access_token
        )

    def _headers(self):
        return {
            "Content-Type": "application/json",
            "access-token": self.access_token,
            "client-id": self.client_id,
        }

    async def get_expiries(self, scrip: int, seg: str) -> list[str]:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                f"{DHAN_API}/optionchain/expirylist",
                headers=self._headers(),
                json={"UnderlyingScrip": scrip, "UnderlyingSeg": seg},
            )
        r.raise_for_status()
        data = r.json()
        if data.get("status") != "success":
            raise RuntimeError(f"Dhan expirylist failed: {data}")
        return data.get("data", [])

    async def get_chain(self, scrip: int, seg: str, expiry: str) -> dict:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(
                f"{DHAN_API}/optionchain",
                headers=self._headers(),
                json={
                    "UnderlyingScrip": scrip,
                    "UnderlyingSeg": seg,
                    "Expiry": expiry,
                },
            )
        r.raise_for_status()
        data = r.json()
        if data.get("status") != "success":
            raise RuntimeError(f"Dhan optionchain failed: {data}")
        return data["data"]

    async def get_quotes(self, segments: dict[str, list[int]]) -> dict:
        """
        Batch-fetch quotes (LTP + OHLC/prev-close) for several segments in
        one call, e.g. {"NSE_EQ": [2885], "IDX_I": [51]}. Returns
        {segment: {security_id_str: {"last_price", "ohlc", ...}}}.
        """
        segments = {seg: ids for seg, ids in segments.items() if ids}
        if not segments:
            return {}
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(
                f"{DHAN_API}/marketfeed/quote",
                headers=self._headers(),
                json=segments,
            )
        r.raise_for_status()
        data = r.json()
        if data.get("status") != "success":
            raise RuntimeError(f"Dhan quote failed: {data}")
        return data.get("data", {})

    async def get_margin(
        self,
        security_id,
        side: str,
        qty: int,
        price: float,
        segment: str = "NSE_FNO",
        product: str = "INTRADAY",
    ) -> float:
        """
        Real SPAN+exposure margin for one order leg via Dhan's margin
        calculator. Returns totalMargin in rupees, or 0.0 on any failure
        (caller falls back to a notional estimate).
        """
        body = {
            "dhanClientId": self.client_id,
            "exchangeSegment": segment,
            "transactionType": side.upper(),
            "quantity": int(qty),
            "productType": product,
            "securityId": str(security_id),
            "price": float(price),
        }
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(
                    f"{DHAN_API}/margincalculator",
                    headers=self._headers(),
                    json=body,
                )
            r.raise_for_status()
            data = r.json()
            return float(data.get("totalMargin") or 0.0)
        except Exception as exc:
            logger.warning("Dhan margin calc failed: %s", exc)
            return 0.0

    async def get_basket_margin(self, legs: list[dict]) -> dict | None:
        """
        Portfolio (netted) margin for a whole basket via Dhan's multi-order
        margin calculator. `legs` is a list of dicts, each with keys
        security_id, side ("BUY"/"SELL"), qty, price. Returns a dict with
        the net margin and its SPAN/exposure split, or None on any failure
        (caller falls back to summing per-leg margins).

        The returned `net_margin` already includes the exchange's hedge
        offset between legs; the broker's "Final Margin" is this figure.
        """
        if not legs:
            return None

        scrip_list = [
            {
                "exchangeSegment": leg.get("segment", "NSE_FNO"),
                "transactionType": leg["side"].upper(),
                "quantity": int(leg["qty"]),
                "productType": "MARGIN",
                "securityId": str(leg["security_id"]),
                "price": float(leg["price"]),
            }
            for leg in legs
        ]
        body = {
            "includePosition": False,
            "includeOrder": False,
            "dhanClientId": self.client_id,
            "scripList": scrip_list,
        }
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.post(
                    f"{DHAN_API}/margincalculator/multi",
                    headers={**self._headers(), "Accept": "application/json"},
                    json=body,
                )
            r.raise_for_status()
            data = r.json()
            span = float(data.get("spanMargin") or 0.0)
            exposure = float(data.get("exposure") or 0.0)
            # Net margin actually blocked = SPAN + exposure (matches the
            # broker's "Final Margin"). totalMargin equals this for F&O.
            net = span + exposure
            if net <= 0:
                net = float(data.get("totalMargin") or 0.0)
            return {
                "net_margin": round(net, 2),
                "span_margin": round(span, 2),
                "exposure_margin": round(exposure, 2),
                "total_margin": round(float(data.get("totalMargin") or 0.0), 2),
            }
        except Exception as exc:
            logger.warning("Dhan basket margin failed: %s", exc)
            return None


def _select_strikes(oc: dict, spot: float, each_side: int) -> list[float]:
    """Return ATM +/- each_side strikes, so the chain stays usable."""
    strikes = sorted(float(k) for k in oc.keys())
    if not strikes:
        return []
    atm_idx = min(
        range(len(strikes)),
        key=lambda i: abs(strikes[i] - spot),
    )
    start = max(0, atm_idx - each_side)
    end = min(len(strikes), atm_idx + each_side + 1)
    return strikes[start:end]


def _upsert_instrument(db, symbol: str, name: str, asset_type: str, security_id):
    inst = db.query(Instrument).filter_by(symbol=symbol).first()
    if not inst:
        inst = Instrument(
            symbol=symbol,
            name=name,
            exchange="NSE",
            asset_type=asset_type,
            security_id=str(security_id) if security_id is not None else None,
        )
        db.add(inst)
        db.flush()
    return inst


async def ingest_underlying(
    db,
    provider: DhanRestProvider,
    symbol: str,
    max_expiries: int = 1,
    is_live=None,
) -> bool:
    """
    Pull Dhan snapshots for one underlying and upsert the index LTP plus
    ATM-band CE/PE contracts. Fetches `max_expiries` nearest expiries
    (default 1 to stay well under Dhan's option-chain rate limit; the
    startup ingest uses a higher value to populate the expiry selector).
    Returns True on success.
    """

    meta = UNDERLYINGS.get(symbol)
    if not meta:
        return False

    lot_sizes = await fetch_lot_sizes()

    expiries = await provider.get_expiries(meta["scrip"], meta["seg"])
    if not expiries:
        return False

    def live(segment, security_id):
        return bool(is_live and is_live(segment, security_id))

    ingested_any = False
    for idx, expiry in enumerate(expiries[:max_expiries]):
        # Dhan's option-chain endpoint is rate-limited to ~1 request / 3s.
        # Space out successive chain calls to stay under that ceiling.
        if idx > 0:
            await asyncio.sleep(3.2)
        chain = await provider.get_chain(meta["scrip"], meta["seg"], expiry)
        spot = float(chain.get("last_price") or 0)
        oc = chain.get("oc", {})
        if not oc or spot <= 0:
            continue

        lot_size = lot_size_for(lot_sizes, symbol, expiry)

        # Update the underlying index instrument.
        underlying = _upsert_instrument(
            db, symbol, symbol, "index", meta["scrip"]
        )
        if not live(meta["seg"], meta["scrip"]):
            underlying.previous_close = underlying.last_price or spot
            underlying.last_price = spot

        legs = []
        for strike in _select_strikes(oc, spot, settings.dhan_strikes_each_side):
            key = next(
                (k for k in oc.keys() if float(k) == strike), None
            )
            if key is None:
                continue
            for ot in ("ce", "pe"):
                leg = oc[key].get(ot)
                if leg and leg.get("security_id"):
                    option_type = ot.upper()
                    legs.append((
                        strike,
                        option_type,
                        f"{symbol}-{expiry}-{int(strike)}-{option_type}",
                        leg,
                    ))

        symbols = [opt_symbol for _, _, opt_symbol, _ in legs]
        insts = {
            i.symbol: i
            for i in db.query(Instrument).filter(Instrument.symbol.in_(symbols)).all()
        } if symbols else {}
        new_insts = []
        for strike, option_type, opt_symbol, leg in legs:
            if opt_symbol not in insts:
                inst = Instrument(
                    symbol=opt_symbol,
                    name=f"{symbol} {int(strike)} {option_type}",
                    exchange=meta["exchange"],
                    asset_type="option",
                    security_id=str(leg.get("security_id")),
                )
                db.add(inst)
                insts[opt_symbol] = inst
                new_insts.append(inst)
        if new_insts:
            db.flush()
        contracts = {
            c.instrument_id: c
            for c in db.query(OptionContract).filter(
                OptionContract.instrument_id.in_([i.id for i in insts.values()])
            ).all()
        } if insts else {}

        for strike, option_type, opt_symbol, leg in legs:
            greeks = leg.get("greeks", {}) or {}
            inst = insts[opt_symbol]
            if not live(meta["fno_seg"], leg.get("security_id")):
                inst.previous_close = float(
                    leg.get("previous_close_price") or inst.last_price or 0
                )
                inst.last_price = float(leg.get("last_price") or 0)

            oc_row = contracts.get(inst.id)
            if not oc_row:
                oc_row = OptionContract(
                    instrument_id=inst.id,
                    underlying_instrument_id=underlying.id,
                    expiry=expiry,
                    strike=float(strike),
                    option_type=option_type,
                    lot_size=lot_size,
                )
                db.add(oc_row)
            else:
                # Keep lot size in sync if the exchange revised it.
                oc_row.lot_size = lot_size

            oc_row.implied_volatility = float(
                leg.get("implied_volatility") or 0
            )
            oc_row.delta = float(greeks.get("delta") or 0)
            oc_row.gamma = float(greeks.get("gamma") or 0)
            oc_row.theta = float(greeks.get("theta") or 0)
            oc_row.vega = float(greeks.get("vega") or 0)
            oc_row.oi = int(leg.get("oi") or 0)
            oc_row.previous_oi = int(leg.get("previous_oi") or 0)
            oc_row.volume = int(leg.get("volume") or 0)
            oc_row.top_bid_price = float(leg.get("top_bid_price") or 0)
            oc_row.top_ask_price = float(leg.get("top_ask_price") or 0)
            oc_row.top_bid_quantity = int(leg.get("top_bid_quantity") or 0)
            oc_row.top_ask_quantity = int(leg.get("top_ask_quantity") or 0)

        ingested_any = True

    if ingested_any:
        _purge_expired_contracts(db, underlying.id)
        db.commit()
        logger.info("Dhan snapshot ingested for %s", symbol)
    return ingested_any


def _purge_expired_contracts(db, underlying_id: int) -> int:
    """Delete option contracts whose expiry has already passed, so the chain
    never carries yesterday's expiries.

    A contract still referenced by an open position or a saved basket leg is
    kept — deleting it would orphan that reference. Returns the count removed.
    """
    today = today_ist()
    expired = (
        db.query(OptionContract)
        .filter_by(underlying_instrument_id=underlying_id)
        .filter(OptionContract.expiry < today)
        .all()
    )
    removed = 0
    for oc in expired:
        referenced = (
            db.query(Position.id)
            .filter_by(instrument_id=oc.instrument_id)
            .first()
            or db.query(BasketLeg.id)
            .filter_by(instrument_id=oc.instrument_id)
            .first()
        )
        if referenced:
            continue
        inst = db.query(Instrument).filter_by(id=oc.instrument_id).first()
        db.delete(oc)
        if inst:
            db.delete(inst)
        removed += 1
    if removed:
        logger.info("Purged %d expired option contracts", removed)
    return removed


async def ingest_equities(db, provider: DhanRestProvider) -> bool:
    """
    Pull real NSE last-traded prices + previous close for every equity
    instrument in the DB and upsert them. One batched Dhan quote call covers
    all symbols, so this is a single request regardless of how many stocks
    there are. Returns True if any price was updated.
    """

    equities = (
        db.query(Instrument).filter_by(asset_type="equity").all()
    )
    indices = (
        db.query(Instrument)
        .filter(Instrument.symbol.in_(list(QUOTE_INDICES)))
        .all()
    )
    if not equities and not indices:
        return False

    sid_map = await fetch_equity_security_ids([e.symbol for e in equities])
    if equities and not sid_map:
        logger.warning("No Dhan equity security ids resolved")

    targets = [
        (inst, "NSE_EQ", sid_map[inst.symbol.upper()])
        for inst in equities
        if inst.symbol.upper() in sid_map
    ] + [
        (inst, "IDX_I", QUOTE_INDICES[inst.symbol]["scrip"])
        for inst in indices
    ]
    if not targets:
        return False

    segments: dict[str, list[int]] = {}
    for _, seg, sid in targets:
        segments.setdefault(seg, []).append(sid)
    quotes = await provider.get_quotes(
        {seg: sorted(set(ids)) for seg, ids in segments.items()}
    )
    if not quotes:
        return False

    updated = False
    for inst, seg, sid in targets:
        q = quotes.get(seg, {}).get(str(sid))
        if not q:
            continue
        ltp = float(q.get("last_price") or 0)
        if ltp <= 0:
            continue
        prev_close = float((q.get("ohlc") or {}).get("close") or ltp)
        inst.last_price = ltp
        inst.previous_close = prev_close
        if inst.security_id is None:
            inst.security_id = str(sid)
        updated = True

    if updated:
        db.commit()
        logger.info("Dhan quotes ingested for %d instruments", len(targets))
    return updated
