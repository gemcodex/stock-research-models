"""HKEX Official Universe, Batch Quote Metadata & 2,000-Bar Daily K-Line Loader.

Pure Python 3.12 standard library implementation that:
  1. Parses the official HKEX ``ListOfSecurities_c.xlsx`` (HKD Main Board equities
     and REITs, excluding ``8xxxx`` / non-HKD counters, NEVER excluding primary HKD
     blue chips whose column ``R`` carries a paired RMB dual-counter code).
  2. Batch-enriches the universe via ``qt.gtimg.cn`` decoded with ``gb18030``.
  3. Fetches up to 2,000 daily trading bars (~8 years) for equities and the 5 HKEX
     benchmarks (``hkHSI``, ``hkHSCEI``, ``hkHSTECH``, ``hk02800``, ``hk03033``) from
     ``https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get`` with
     atomic external disk caching and corrupt-cache self-healing.
  4. Preserves zero-volume bars (for downstream M2 entry cancellation and suspension
     hold-through) while accurately tagging stale/suspended symbols.
  5. Enforces ZERO share-price floor (2A amendment: sub-1 HKD and sub-0.25 HKD Main
     Board stocks are unconditionally retained).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import io
import json
import math
import os
from pathlib import Path
import random
import re
import threading
import time
from typing import Any
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from .corporate_actions import (
    AdjustedBar,
    RawBar,
    build_multiplicative_adjusted_bars,
)

TENCENT_KLINE_URL = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
HKEX_LIST_URL = "https://www.hkex.com.hk/chi/services/trading/securities/securitieslists/ListOfSecurities_c.xlsx"
QT_QUOTE_URL = "https://qt.gtimg.cn/q="
HKEX_BENCHMARKS: tuple[str, ...] = ("hkHSI", "hkHSCEI", "hkHSTECH", "hk02800", "hk03033")

MAX_KLINE_COUNT = 2000
DEFAULT_STALE_DAYS = 7
DEFAULT_CACHE_DIR = "/home/antigravity/.cache/hkex_backtest_2000d"

_HEADERS = {"User-Agent": "Mozilla/5.0"}
_QT_CHUNK_SIZE = 60
_QT_WORKERS = 6
_RETRY_BACKOFFS = (0.4, 1.2, 2.5)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_NAMED_BENCHMARKS: dict[str, str] = {
    "HSI": "hkHSI",
    "HKHSI": "hkHSI",
    "HSCEI": "hkHSCEI",
    "HKHSCEI": "hkHSCEI",
    "HSTECH": "hkHSTECH",
    "HKHSTECH": "hkHSTECH",
}

_QT_DEFAULT_FIELDS: dict[str, Any] = {
    "price": None,
    "prevClose": None,
    "chg1d": None,
    "vol": None,
    "turnover": None,
    "turnoverM": None,
    "pe": None,
    "floatMcapYi": None,
    "mcapYi": None,
    "divYield": None,
    "high52w": None,
    "low52w": None,
    "pb": None,
}


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp_path, "wb") as fh:
            fh.write(data)
            fh.flush()
        os.replace(tmp_path, path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def _atomic_write_json(path: Path, obj: Any) -> None:
    encoded = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    _atomic_write_bytes(path, encoded)


def _http_get_bytes(url: str, *, timeout: float = 15.0, attempts: int = 3) -> bytes:
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            req = urllib.request.Request(url, headers=_HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last_exc = exc
            if idx + 1 < attempts:
                base = _RETRY_BACKOFFS[min(idx, len(_RETRY_BACKOFFS) - 1)]
                time.sleep(base + random.uniform(0.0, 0.2 * base))
    assert last_exc is not None
    raise last_exc


def _is_ascii_digits(s: str) -> bool:
    return bool(s) and s.isascii() and s.isdigit()


_VALID_DATE_CACHE: set[str] = set()


def _is_valid_iso_date(dt: str) -> bool:
    if dt in _VALID_DATE_CACHE:
        return True
    if not _DATE_RE.match(dt):
        return False
    try:
        datetime.strptime(dt, "%Y-%m-%d")
        if len(_VALID_DATE_CACHE) < 10000:
            _VALID_DATE_CACHE.add(dt)
        return True
    except ValueError:
        return False


def _extract_si_text(el: ET.Element, ns: dict[str, str]) -> str:
    """Extract text from OpenXML <si>/<is>, excluding phonetic <rPh> runs."""
    parts: list[str] = []
    for child in el:
        tag = child.tag
        if tag == f"{{{ns['a']}}}t":
            parts.append(child.text or "")
        elif tag == f"{{{ns['a']}}}r":
            t_el = child.find("a:t", ns)
            if t_el is not None and t_el.text:
                parts.append(t_el.text)
    return "".join(parts)


def normalize_hk_symbol(symbol: str) -> str:
    """Normalize an HKEX stock code or benchmark alias into Tencent symbol format.

    Examples:
      - ``"700"``, ``"00700"``, ``"00700.HK"``, ``"hk00700"`` -> ``"hk00700"``
      - ``"HSI"``, ``"hkHSI"`` -> ``"hkHSI"``
      - ``"02800"``, ``"hk02800"`` -> ``"hk02800"``
    """
    if not isinstance(symbol, str):
        raise ValueError(f"symbol must be a non-empty string, got {symbol!r}")
    raw = symbol.strip()
    if not raw:
        raise ValueError("symbol must be a non-empty string")
    if raw.upper().endswith(".HK"):
        raw = raw[:-3].strip()
    upper = raw.upper()
    if upper in _NAMED_BENCHMARKS:
        return _NAMED_BENCHMARKS[upper]
    if upper.startswith("HK"):
        rest = raw[2:].strip()
        if _is_ascii_digits(rest) and 1 <= len(rest) <= 5 and int(rest) > 0:
            return f"hk{rest.zfill(5)}"
    if _is_ascii_digits(raw) and 1 <= len(raw) <= 5 and int(raw) > 0:
        return f"hk{raw.zfill(5)}"
    raise ValueError(f"Unsupported HKEX symbol format: {symbol!r}")


def _normalize_code5(code: str) -> str:
    norm = normalize_hk_symbol(code)
    if norm.startswith("hk") and _is_ascii_digits(norm[2:]):
        return norm[2:].zfill(5)
    raise ValueError(f"Expected numeric HKEX stock code, got {code!r}")


def parse_hkex_xlsx(data: bytes) -> tuple[str, list[dict[str, Any]]]:
    """Parse HKEX ``ListOfSecurities_c.xlsx`` bytes into ``(list_date, universe)``.

    Includes HKD Main Board equities (``股本`` + ``股本證券(主板)``) and HKD REITs
    (``房地產投資信託基金``). Excludes ``8xxxx`` and non-HKD counters. NEVER excludes
    primary HKD stocks that carry a paired RMB dual-counter code in column ``R``, and
    NEVER applies a share-price floor.
    """
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.findall("a:si", ns):
                shared_strings.append(_extract_si_text(si, ns))

        sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        list_date = ""
        universe: list[dict[str, Any]] = []
        seen: set[str] = set()

        for row_idx, row in enumerate(sheet.findall(".//a:sheetData/a:row", ns)):
            vals: dict[str, str] = {}
            for cell in row.findall("a:c", ns):
                ref = cell.attrib.get("r", "")
                col = "".join(ch for ch in ref if ch.isalpha())
                cell_type = cell.attrib.get("t")
                v_el = cell.find("a:v", ns)
                if cell_type == "s" and v_el is not None and v_el.text is not None:
                    idx = int(v_el.text)
                    vals[col] = shared_strings[idx] if 0 <= idx < len(shared_strings) else ""
                elif cell_type == "inlineStr":
                    is_el = cell.find("a:is", ns)
                    vals[col] = _extract_si_text(is_el, ns) if is_el is not None else ""
                elif v_el is not None and v_el.text is not None:
                    vals[col] = v_el.text

            if not list_date and row_idx <= 4 and vals.get("A"):
                m_dt = re.search(r"(\d{2}/\d{2}/\d{4})", vals["A"])
                if m_dt:
                    list_date = m_dt.group(1)

            code_raw = vals.get("A", "").strip()
            curr = (vals.get("Q", "").strip() or "HKD").upper()
            if not _is_ascii_digits(code_raw) or not (1 <= len(code_raw) <= 5) or int(code_raw) <= 0:
                continue
            code = code_raw.zfill(5)
            if code.startswith("8") or curr != "HKD":
                continue

            cat = vals.get("C", "").strip()
            sub = vals.get("D", "").strip()
            is_mb_eq = cat == "股本" and sub == "股本證券(主板)"
            is_reit = cat == "房地產投資信託基金"
            if not (is_mb_eq or is_reit):
                continue

            if code in seen:
                continue
            seen.add(code)

            lot_raw = vals.get("E", "").replace(",", "").strip()
            lot = int(lot_raw) if _is_ascii_digits(lot_raw) and int(lot_raw) > 0 else None

            universe.append({
                "code": code,
                "name": vals.get("B", "").strip() or code,
                "category": "REIT" if is_reit else "EQ",
                "lot": lot,
                "stampDuty": vals.get("H", "").strip().upper() == "Y",
                "shortSell": vals.get("I", "").strip().upper() == "Y",
                "spreadTable": vals.get("P", "").strip(),
                "currency": "HKD",
                "rmbCounter": vals.get("R", "").strip() or None,
            })

    return list_date, universe


def _safe_float(token: str) -> float | None:
    s = token.strip()
    if not s or s in {"--", "-", "N/A", "null", "None"}:
        return None
    try:
        val = float(s)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def parse_qt_response(raw_bytes: bytes) -> dict[str, dict[str, Any]]:
    """Parse ``qt.gtimg.cn`` response bytes (``gb18030``) into a 5-digit code map.

    Preserves full floating-point precision (crucial for sub-1 HKD stocks) and
    extracts ``floatMcapYi`` (``[44]``), ``mcapYi`` (``[45]``), ``pb`` (``[58]``),
    and board ``lot`` (``[60]`` fallback).
    """
    text = raw_bytes.decode("gb18030", errors="replace")
    out: dict[str, dict[str, Any]] = {}

    for line in text.strip().splitlines():
        if "=" not in line:
            continue
        lhs, rhs = line.split("=", 1)
        sym = lhs.strip()
        if sym.startswith("v_"):
            sym = sym[2:]
        if not sym.startswith("hk"):
            continue
        code_raw = sym[2:].strip()
        if not _is_ascii_digits(code_raw) or not (1 <= len(code_raw) <= 5) or int(code_raw) <= 0:
            continue
        code = code_raw.zfill(5)

        body = rhs.strip().rstrip(";").strip().strip('"')
        if not body:
            continue
        parts = body.split("~")
        if len(parts) < 46:
            continue

        def fnum(idx: int) -> float | None:
            if idx >= len(parts):
                return None
            return _safe_float(parts[idx])

        price = fnum(3)
        prev_close = fnum(4)
        chg1d = fnum(32)
        vol = fnum(36)
        turnover = fnum(37)
        pe = fnum(39)
        float_yi = fnum(44)
        total_yi = fnum(45)
        div_yield = fnum(47)
        high_52w = fnum(48)
        low_52w = fnum(49)
        pb = fnum(58)
        lot_raw = fnum(60)

        mcap_yi = (
            total_yi
            if (total_yi is not None and total_yi > 0)
            else (float_yi if (float_yi is not None and float_yi > 0) else None)
        )

        out[code] = {
            "price": price if (price is not None and price > 0) else None,
            "prevClose": prev_close if (prev_close is not None and prev_close > 0) else None,
            "chg1d": chg1d,
            "vol": int(round(vol)) if (vol is not None and vol >= 0) else None,
            "turnover": turnover if (turnover is not None and turnover >= 0) else None,
            "turnoverM": (turnover / 1e6) if (turnover is not None and turnover >= 0) else None,
            "pe": pe if (pe is not None and pe > 0) else None,
            "floatMcapYi": float_yi if (float_yi is not None and float_yi > 0) else None,
            "mcapYi": mcap_yi,
            "divYield": div_yield if (div_yield is not None and div_yield >= 0) else None,
            "high52w": high_52w if (high_52w is not None and high_52w > 0) else None,
            "low52w": low_52w if (low_52w is not None and low_52w > 0) else None,
            "pb": pb if (pb is not None and pb > 0) else None,
            "lot": int(round(lot_raw)) if (lot_raw is not None and lot_raw > 0) else None,
        }

    return out


def _fetch_qt_chunk(codes: list[str]) -> dict[str, dict[str, Any]]:
    syms = ",".join(f"hk{c}" for c in codes)
    url = f"{QT_QUOTE_URL}{syms}"
    try:
        raw = _http_get_bytes(url, timeout=12.0, attempts=2)
        return parse_qt_response(raw)
    except Exception:
        return {}


def _fetch_qt_metadata(codes: list[str]) -> dict[str, dict[str, Any]]:
    if not codes:
        return {}
    chunks = [codes[i : i + _QT_CHUNK_SIZE] for i in range(0, len(codes), _QT_CHUNK_SIZE)]
    merged: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=_QT_WORKERS) as pool:
        for res in pool.map(_fetch_qt_chunk, chunks):
            merged.update(res)
    return merged


def parse_kline_payload(payload: dict[str, Any], symbol: str) -> list[RawBar]:
    """Parse a Tencent ``newfqkline/get`` JSON payload into sorted ``RawBar`` instances.

    Respects the exact Tencent 11-column order ``[date, open, close, high, low, volume,
    corp_action, turnover_pct, amount_10k_hkd, ...]``, preserves zero-volume bars, and
    keeps exact HKD turnover (``col[8] * 10000.0`` with ``close * volume`` fallback).
    """
    if not isinstance(payload, dict):
        return []
    data_map = payload.get("data")
    if not isinstance(data_map, dict):
        return []

    norm_sym = normalize_hk_symbol(symbol)
    node = data_map.get(norm_sym)
    if node is None:
        node = data_map.get(symbol)
    if not isinstance(node, dict):
        return []

    day_rows = node.get("day")
    qfq_rows = node.get("qfqday")
    if isinstance(day_rows, list) and day_rows:
        rows = day_rows
    elif isinstance(qfq_rows, list) and qfq_rows:
        rows = qfq_rows
    else:
        rows = []
    if not rows:
        return []

    by_date: dict[str, RawBar] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 6:
            continue
        dt = str(row[0]).strip()
        if not dt or not _is_valid_iso_date(dt):
            continue
        try:
            o = float(row[1])
            c = float(row[2])
            h_raw = float(row[3])
            l_raw = float(row[4])
        except (TypeError, ValueError):
            continue
        if not (
            math.isfinite(o)
            and math.isfinite(c)
            and math.isfinite(h_raw)
            and math.isfinite(l_raw)
            and o > 0
            and c > 0
            and h_raw > 0
            and l_raw > 0
        ):
            continue

        h = max(h_raw, l_raw, o, c)
        l = min(h_raw, l_raw, o, c)

        try:
            v = float(row[5] if row[5] not in (None, "") else 0.0)
            if not math.isfinite(v) or v < 0:
                v = 0.0
        except (TypeError, ValueError):
            v = 0.0

        ca = dict(row[6]) if (len(row) > 6 and isinstance(row[6], dict)) else {}

        turnover_pct = 0.0
        if len(row) > 7 and row[7] not in (None, ""):
            parsed_tp = _safe_float(str(row[7]))
            if parsed_tp is not None and parsed_tp >= 0:
                turnover_pct = parsed_tp

        col8_val: float | None = None
        if len(row) > 8 and row[8] not in (None, ""):
            col8_val = _safe_float(str(row[8]))

        if col8_val is not None and col8_val > 0:
            amount_hkd = col8_val * 10000.0
        elif v > 0:
            amount_hkd = c * v
        else:
            amount_hkd = 0.0

        by_date[dt] = RawBar(
            date=dt,
            open=o,
            close=c,
            high=h,
            low=l,
            volume=v,
            amount_hkd=amount_hkd,
            turnover_pct=turnover_pct,
            corp_action=ca,
        )

    return [by_date[dt] for dt in sorted(by_date)]


def assess_bar_staleness(
    bars: list[RawBar],
    market_latest_date: str,
    stale_days: int = DEFAULT_STALE_DAYS,
) -> dict[str, Any]:
    """Classify whether a symbol's bar series is stale/suspended without false-flagging.

    Flags ``is_stale=True`` strictly when:
      - ``bars`` is empty (``"empty"``), OR
      - ``latest_bar_date`` lags ``market_latest_date`` by ``> stale_days`` calendar
        days (``"stale_bar_date"``), OR
      - All trailing bars (up to last 20) have zero volume (``"zero_volume_tail"``).

    Historical severe-weather zero-volume bars, past suspensions that have resumed
    active trading, recent IPOs, and thinly traded active stocks remain ``is_stale=False``.
    """
    bar_count = len(bars)
    if bar_count == 0:
        return {
            "bar_count": 0,
            "latest_bar_date": "",
            "latest_active_bar_date": "",
            "zero_volume_days": 0,
            "active_days_20": 0,
            "trailing_zero_volume_days": 0,
            "is_stale": True,
            "stale_reason": "empty",
        }

    latest_bar_date = bars[-1].date
    latest_active_bar_date = ""
    zero_volume_days = 0
    for b in bars:
        if b.volume <= 0:
            zero_volume_days += 1
        else:
            latest_active_bar_date = b.date

    tail_20 = bars[-20:]
    active_days_20 = sum(1 for b in tail_20 if b.volume > 0)

    trailing_zero_volume_days = 0
    for b in reversed(bars):
        if b.volume <= 0:
            trailing_zero_volume_days += 1
        else:
            break

    is_stale = False
    stale_reason = ""

    if market_latest_date and _is_valid_iso_date(market_latest_date) and _is_valid_iso_date(latest_bar_date):
        market_dt = datetime.strptime(market_latest_date, "%Y-%m-%d").date()
        latest_dt = datetime.strptime(latest_bar_date, "%Y-%m-%d").date()
        if (market_dt - latest_dt).days > stale_days:
            is_stale = True
            stale_reason = "stale_bar_date"

    if not is_stale and active_days_20 == 0:
        is_stale = True
        stale_reason = "zero_volume_tail"

    return {
        "bar_count": bar_count,
        "latest_bar_date": latest_bar_date,
        "latest_active_bar_date": latest_active_bar_date,
        "zero_volume_days": zero_volume_days,
        "active_days_20": active_days_20,
        "trailing_zero_volume_days": trailing_zero_volume_days,
        "is_stale": is_stale,
        "stale_reason": stale_reason,
    }


def load_hkex_universe(
    cache_dir: str = DEFAULT_CACHE_DIR,
    refresh: bool = False,
) -> list[dict[str, Any]]:
    """Load and enrich the full HKEX Main Board HKD equity + REIT universe.

    Caches ``hkex_list_of_securities.xlsx``, ``qt_metadata.json``, and
    ``hkex_universe.json`` atomically inside ``cache_dir``. NEVER applies a
    ``price >= 1.00 HKD`` exclusion (2A amendment).
    """
    root = Path(cache_dir)
    universe_cache = root / "hkex_universe.json"
    xlsx_cache = root / "hkex_list_of_securities.xlsx"
    qt_cache = root / "qt_metadata.json"

    if not refresh and universe_cache.exists():
        try:
            cached = json.loads(universe_cache.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and isinstance(cached.get("items"), list) and cached["items"]:
                return cached["items"]
        except (OSError, ValueError):
            pass

    raw_xlsx = _http_get_bytes(HKEX_LIST_URL, timeout=25.0, attempts=3)
    _atomic_write_bytes(xlsx_cache, raw_xlsx)
    list_date, items = parse_hkex_xlsx(raw_xlsx)

    codes = [item["code"] for item in items]
    qt_map = _fetch_qt_metadata(codes)
    _atomic_write_json(qt_cache, qt_map)

    enriched: list[dict[str, Any]] = []
    for item in items:
        merged = dict(item)
        for k, default_val in _QT_DEFAULT_FIELDS.items():
            merged[k] = default_val
        qt_info = qt_map.get(item["code"])
        if qt_info:
            for k in _QT_DEFAULT_FIELDS:
                merged[k] = qt_info.get(k)
            if merged.get("lot") is None and qt_info.get("lot") is not None:
                merged["lot"] = qt_info["lot"]
        enriched.append(merged)

    _atomic_write_json(
        universe_cache,
        {
            "listDate": list_date,
            "cachedAtUtc": datetime.now(timezone.utc).isoformat(),
            "count": len(enriched),
            "items": enriched,
        },
    )
    return enriched


def _is_valid_kline_payload(payload: Any) -> bool:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        return False
    if "code" in payload and payload["code"] != 0:
        return False
    return True


def fetch_kline_2000d(
    symbol: str,
    cache_dir: str = DEFAULT_CACHE_DIR,
    count: int = 2000,
    refresh: bool = False,
) -> list[RawBar]:
    """Fetch up to 2,000 daily raw bars via ``proxy.finance.qq.com`` with atomic caching.

    Args:
        symbol: HKEX code (e.g. ``"00700"``, ``"00020"``, ``"hk01211"``) or benchmark
            (e.g. ``"hkHSI"``, ``"hkHSTECH"``, ``"hk02800"``, ``"hk03033"``).
        cache_dir: External cache root directory (NEVER inside git repo).
        count: Desired number of bars (must be a positive int; clamped to ``2000``).
        refresh: When ``True``, bypasses disk cache and refreshes from live endpoint.
    """
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise ValueError(f"count must be a positive integer, got {count!r}")
    req_count = min(count, MAX_KLINE_COUNT)
    norm_sym = normalize_hk_symbol(symbol)

    cache_path = Path(cache_dir) / "klines" / f"{norm_sym}_{req_count}.json"
    if not refresh and cache_path.exists():
        try:
            cached_payload = json.loads(cache_path.read_text(encoding="utf-8"))
            if _is_valid_kline_payload(cached_payload):
                return parse_kline_payload(cached_payload, norm_sym)
        except (OSError, ValueError):
            pass

    url = f"{TENCENT_KLINE_URL}?param={norm_sym},day,,,{req_count},qfq"
    raw_bytes = _http_get_bytes(url, timeout=15.0, attempts=3)
    payload = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    if not _is_valid_kline_payload(payload):
        raise ValueError(f"Unexpected kline response structure for {norm_sym}: {payload!r}")

    _atomic_write_json(cache_path, payload)
    return parse_kline_payload(payload, norm_sym)


def _derive_market_latest_date(
    raw_benchmarks: dict[str, list[RawBar]],
    raw_stocks: dict[str, list[RawBar]],
) -> str:
    hsi_bars = raw_benchmarks.get("hkHSI") or []
    for b in reversed(hsi_bars):
        if b.volume > 0:
            return b.date
    if hsi_bars:
        return hsi_bars[-1].date

    latest = ""
    for series in (*raw_benchmarks.values(), *raw_stocks.values()):
        if series and series[-1].date > latest:
            latest = series[-1].date
    return latest


def load_full_dataset(
    cache_dir: str = DEFAULT_CACHE_DIR,
    max_workers: int = 16,
    refresh: bool = False,
    limit_codes: list[str] | None = None,
) -> dict[str, Any]:
    """Load benchmarks, HKEX Main Board universe, and multiplicatively adjusted bars.

    Enforces ZERO share-price floor (``meta["price_floor_hkd"] = None`` and
    ``meta["price_floor_removed"] = True`` per amended 2A policy) so all active sub-1
    HKD and sub-0.25 HKD Main Board equities are included cleanly.
    """
    return load_full_dataset_with_delisted(
        cache_dir=cache_dir,
        max_workers=max_workers,
        refresh=refresh,
        limit_codes=limit_codes,
        delisted_archive_path=None,
    )


def load_full_dataset_with_delisted(
    cache_dir: str = DEFAULT_CACHE_DIR,
    max_workers: int = 16,
    refresh: bool = False,
    limit_codes: list[str] | None = None,
    delisted_archive_path: str | Path | None = None,
) -> dict[str, Any]:
    """Load full dataset with optional archived non-reused delisted stocks included."""
    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers <= 0:
        raise ValueError(f"max_workers must be a positive integer, got {max_workers!r}")

    # Step 1: Fetch all 5 HKEX benchmarks concurrently
    raw_benchmarks: dict[str, list[RawBar]] = {}
    benchmarks: dict[str, list[AdjustedBar]] = {}
    anomalies: dict[str, list[dict[str, Any]]] = {}

    with ThreadPoolExecutor(max_workers=min(max_workers, len(HKEX_BENCHMARKS))) as pool:
        bm_futures = {
            pool.submit(fetch_kline_2000d, bm, cache_dir, MAX_KLINE_COUNT, refresh): bm
            for bm in HKEX_BENCHMARKS
        }
        for fut in as_completed(bm_futures):
            bm = bm_futures[fut]
            try:
                raw_bm = fut.result()
            except Exception:
                raw_bm = []
            raw_benchmarks[bm] = raw_bm

    for bm in HKEX_BENCHMARKS:
        adj_bm, bm_anoms = build_multiplicative_adjusted_bars(raw_benchmarks.get(bm, []))
        benchmarks[bm] = adj_bm
        anomalies[bm] = bm_anoms

    # Step 2: Load HKEX universe & apply optional limit_codes filter (NO price floor!)
    full_universe = load_hkex_universe(cache_dir=cache_dir, refresh=refresh)
    uni_by_code: dict[str, dict[str, Any]] = {item["code"]: dict(item) for item in full_universe}

    if limit_codes is not None:
        target_codes: list[str] = []
        seen_codes: set[str] = set()
        for raw_code in limit_codes:
            c5 = _normalize_code5(raw_code)
            if c5 in seen_codes:
                continue
            seen_codes.add(c5)
            target_codes.append(c5)
            if c5 not in uni_by_code:
                stub: dict[str, Any] = {
                    "code": c5,
                    "name": c5,
                    "category": "EQ",
                    "lot": None,
                    "stampDuty": True,
                    "shortSell": False,
                    "spreadTable": "1",
                    "currency": "HKD",
                    "rmbCounter": None,
                }
                for k, default_val in _QT_DEFAULT_FIELDS.items():
                    stub[k] = default_val
                uni_by_code[c5] = stub
    else:
        target_codes = [item["code"] for item in full_universe]

    # Step 2b: Optionally include archived non-reused delisted stocks (survivorship mitigation)
    delisted_codes: set[str] = set()
    if delisted_archive_path is not None:
        arch_p = Path(delisted_archive_path)
        if arch_p.exists():
            try:
                arch_data = json.loads(arch_p.read_text(encoding="utf-8"))
                active_set = set(target_codes)
                reused_set = {str(c).zfill(5) for c in (arch_data.get("reusedCodes") or [])}
                for rec in arch_data.get("delisted") or []:
                    if not isinstance(rec, dict) or not rec.get("inBacktestWindow"):
                        continue
                    if rec.get("reusedByActive"):
                        continue
                    c5 = str(rec.get("code") or "").zfill(5)
                    if not c5 or c5 in active_set or c5 in reused_set or c5 in uni_by_code:
                        continue
                    stub = {
                        "code": c5,
                        "name": str(rec.get("nameZh") or c5),
                        "category": "EQ",
                        "lot": None,
                        "stampDuty": True,
                        "shortSell": False,
                        "spreadTable": "",
                        "currency": "HKD",
                        "rmbCounter": None,
                        "isDelisted": True,
                        "delistedLastDate": rec.get("lastTradingDate"),
                    }
                    for k, default_val in _QT_DEFAULT_FIELDS.items():
                        stub[k] = default_val
                    stub["price"] = rec.get("lastClose")
                    uni_by_code[c5] = stub
                    target_codes.append(c5)
                    active_set.add(c5)
                    delisted_codes.add(c5)
            except (OSError, ValueError):
                pass

    delisted_included_count = len(delisted_codes)
    active_mainboard_count = len(full_universe) if limit_codes is None else (len(target_codes) - delisted_included_count)

    # Step 3: Fetch up to 2,000 daily raw bars concurrently across target stocks
    raw_stocks: dict[str, list[RawBar]] = {}
    failed_codes: list[str] = []

    if target_codes:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            stock_futures = {
                pool.submit(fetch_kline_2000d, f"hk{code}", cache_dir, MAX_KLINE_COUNT, refresh): code
                for code in target_codes
            }
            for fut in as_completed(stock_futures):
                code = stock_futures[fut]
                try:
                    raw_stocks[code] = fut.result()
                except Exception:
                    failed_codes.append(code)
                    raw_stocks[code] = []

    failed_codes.sort()
    market_latest_date = _derive_market_latest_date(raw_benchmarks, raw_stocks)

    # Step 4: Multiplicative adjustment, staleness assessment & metadata assembly
    universe_out: dict[str, dict[str, Any]] = {}
    stocks_out: dict[str, list[AdjustedBar]] = {}
    stocks_loaded = 0
    delisted_loaded_count = 0
    active_stocks_count = 0
    stale_stocks_count = 0
    sub1_hkd_count = 0

    for code in target_codes:
        raw_bars = raw_stocks.get(code, [])
        adj_bars, stock_anoms = build_multiplicative_adjusted_bars(raw_bars)
        staleness = assess_bar_staleness(raw_bars, market_latest_date)

        info = dict(uni_by_code[code])
        info.update(staleness)
        universe_out[code] = info
        stocks_out[code] = adj_bars
        anomalies[code] = stock_anoms

        if raw_bars:
            stocks_loaded += 1
            if code in delisted_codes:
                delisted_loaded_count += 1
        if staleness["is_stale"]:
            stale_stocks_count += 1
        else:
            active_stocks_count += 1

        ref_price = info.get("price")
        if ref_price is None and raw_bars:
            ref_price = raw_bars[-1].close
        if isinstance(ref_price, (int, float)) and not isinstance(ref_price, bool) and 0 < ref_price < 1.0:
            sub1_hkd_count += 1

    total_anomalies = sum(len(v) for v in anomalies.values())

    return {
        "meta": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "data_source": TENCENT_KLINE_URL,
            "adjustment_method": "multiplicative_total_return",
            "market_latest_date": market_latest_date,
            "universe_count": len(target_codes),
            "active_mainboard_count": active_mainboard_count,
            "delisted_included_count": delisted_included_count,
            "delisted_loaded_count": delisted_loaded_count,
            "stocks_loaded": stocks_loaded,
            "active_stocks_count": active_stocks_count,
            "stale_stocks_count": stale_stocks_count,
            "sub1_hkd_count": sub1_hkd_count,
            "price_floor_hkd": None,
            "price_floor_removed": True,
            "failed_codes": failed_codes,
            "total_anomalies": total_anomalies,
        },
        "universe": universe_out,
        "stocks": stocks_out,
        "raw_stocks": {code: raw_stocks.get(code, []) for code in target_codes},
        "benchmarks": benchmarks,
        "anomalies": anomalies,
    }
