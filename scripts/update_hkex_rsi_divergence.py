#!/usr/bin/env python3
"""Full HKEX Main Board RSI Triple-Top / Triple-Bottom Divergence Scanner (Pure Python stdlib).

Downloads the official HKEX ListOfSecurities_c.xlsx (~2,466 HKD Main Board equities + REITs),
fetches batch market metadata from qt.gtimg.cn and 360-day forward-adjusted (qfq) K-lines
from proxy.finance.qq.com, detects Daily & Weekly RSI(14) Triple-Top (bearish) and
Triple-Bottom (bullish) divergences plus liquid Daily Double-Top/Bottom watchlist patterns,
and outputs:
  - data/hkex-rsi-divergence.json (all detected signals + history + breadth stats)
  - data/hkex-mainboard-index.json (compact index of ALL ~2,466 HKEX Main Board stocks)
"""

from __future__ import annotations

import io
import json
import math
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIV = ROOT / "data" / "hkex-rsi-divergence.json"
OUT_IDX = ROOT / "data" / "hkex-mainboard-index.json"
SCREENER_SCRIPT = ROOT / "scripts" / "update_tech_screener.py"

HKEX_LIST_URL = "https://www.hkex.com.hk/chi/services/trading/securities/securitieslists/ListOfSecurities_c.xlsx"
HEADERS = {"User-Agent": "Mozilla/5.0"}

INDEX_COLUMNS = [
    "code",
    "name",
    "price",
    "chg1d",
    "avgTo20M",
    "mcapYi",
    "rsi14",
    "rsi6",
    "wRsi14",
    "distMa200",
    "shortSell",
    "divMask",
    "modelLink",
]


def r2(val: float | None) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, 2)


def round3(val: float | None) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, 3)


def rp(val: float | None) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    if val < 1.0:
        return round(val, 4)
    if val < 10.0:
        return round(val, 3)
    return round(val, 2)


def load_hk_model_links() -> dict[str, str]:
    """Reuse verified HK modelLink mappings from scripts/update_tech_screener.py."""
    links: dict[str, str] = {}
    if not SCREENER_SCRIPT.exists():
        return links
    txt = SCREENER_SCRIPT.read_text(encoding="utf-8")
    for code_hk, link in re.findall(
        r'\("(\d{5})\.HK",\s*"[^"]+",\s*"HK",\s*"[^"]+",\s*"[^"]+",\s*"[^"]+",\s*"([^"]+)"\)',
        txt,
    ):
        target = (ROOT / "rsi-divergence" / link).resolve()
        if target.exists():
            links[code_hk] = link
    return links


def parse_hkex_xlsx(data: bytes) -> tuple[str, list[dict[str, Any]]]:
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        ss: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.findall("a:si", ns):
                ss.append("".join(t.text or "" for t in si.findall(".//a:t", ns)))
        sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        list_date = ""
        universe: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row_idx, row in enumerate(sheet.findall(".//a:sheetData/a:row", ns)):
            vals: dict[str, str] = {}
            for c in row.findall("a:c", ns):
                ref = c.attrib.get("r", "")
                col = "".join(ch for ch in ref if ch.isalpha())
                t = c.attrib.get("t")
                v = c.find("a:v", ns)
                if t == "s" and v is not None and v.text is not None:
                    vals[col] = ss[int(v.text)]
                elif t == "inlineStr":
                    is_el = c.find("a:is", ns)
                    vals[col] = (
                        "".join(x.text or "" for x in is_el.findall(".//a:t", ns))
                        if is_el is not None
                        else ""
                    )
                elif v is not None and v.text is not None:
                    vals[col] = v.text
            if row_idx == 1 and vals.get("A"):
                m = re.search(r"(\d{2}/\d{2}/\d{4})", vals["A"])
                if m:
                    list_date = m.group(1)
            cat = vals.get("C", "").strip()
            sub = vals.get("D", "").strip()
            code_raw = vals.get("A", "").strip()
            curr = vals.get("Q", "HKD").strip() or "HKD"
            if not code_raw.isdigit() or code_raw.startswith("8") or curr == "RMB":
                continue
            is_mb_eq = cat == "股本" and sub == "股本證券(主板)"
            is_reit = cat == "房地產投資信託基金"
            if not (is_mb_eq or is_reit):
                continue
            code = code_raw.zfill(5)
            if code in seen:
                continue
            seen.add(code)
            lot_raw = vals.get("E", "").replace(",", "").strip()
            lot = int(lot_raw) if lot_raw.isdigit() else None
            universe.append({
                "code": code,
                "name": vals.get("B", "").strip() or code,
                "category": "REIT" if is_reit else "EQ",
                "lot": lot,
                "shortSell": vals.get("I", "").strip().upper() == "Y",
                "currency": curr,
            })
    return list_date, universe


def load_hkex_mainboard() -> tuple[str, list[dict[str, Any]]]:
    try:
        req = urllib.request.Request(HKEX_LIST_URL, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=25) as r:
            raw = r.read()
        list_date, items = parse_hkex_xlsx(raw)
        if len(items) >= 2000:
            return list_date, items
        print(f"[warn] HKEX XLSX parsed only {len(items)} items; trying fallback index")
    except Exception as exc:
        print(f"[warn] HKEX XLSX download failed: {exc}; trying fallback index")

    if OUT_IDX.exists():
        try:
            idx = json.loads(OUT_IDX.read_text(encoding="utf-8"))
            rows = idx.get("rows") or []
            items = [
                {
                    "code": str(row[0]).zfill(5),
                    "name": str(row[1]),
                    "category": "EQ",
                    "lot": None,
                    "shortSell": bool(row[10]),
                    "currency": "HKD",
                }
                for row in rows
            ]
            if items:
                return str(idx.get("listDate") or ""), items
        except Exception as exc:
            print(f"[warn] Fallback index read failed: {exc}")
    raise RuntimeError("Unable to load HKEX Main Board securities list.")


def _fetch_qt_chunk(codes: list[str]) -> dict[str, dict[str, Any]]:
    syms = ",".join(f"hk{c}" for c in codes)
    url = f"https://qt.gtimg.cn/q={syms}"
    out: dict[str, dict[str, Any]] = {}
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=12) as r:
                raw = r.read().decode("gbk", errors="replace")
            for line in raw.strip().splitlines():
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                sym = k.strip().replace("v_", "")
                if not sym.startswith("hk"):
                    continue
                code = sym[2:].zfill(5)
                body = v.strip().strip('";')
                if not body:
                    continue
                parts = body.split("~")
                if len(parts) < 46:
                    continue
                def fnum(idx: int) -> float | None:
                    if idx >= len(parts) or not parts[idx]:
                        return None
                    try:
                        val = float(parts[idx])
                        return val if math.isfinite(val) else None
                    except ValueError:
                        return None
                price = fnum(3)
                prev = fnum(4)
                chg1d = fnum(32)
                vol = fnum(36)
                turnover = fnum(37)
                pe = fnum(39)
                float_yi = fnum(44)
                total_yi = fnum(45)
                div_y = fnum(47)
                h52 = fnum(48)
                l52 = fnum(49)
                pb = fnum(58)
                out[code] = {
                    "price": price if price and price > 0 else None,
                    "prevClose": prev,
                    "chg1d": r2(chg1d),
                    "vol": int(vol) if vol is not None and vol >= 0 else None,
                    "turnoverM": r2(turnover / 1e6) if turnover is not None and turnover >= 0 else None,
                    "mcapYi": r2(total_yi if total_yi and total_yi > 0 else float_yi),
                    "pe": r2(pe) if pe is not None and pe > 0 else None,
                    "pb": r2(pb) if pb is not None and pb > 0 else None,
                    "divYield": r2(div_y) if div_y is not None and div_y >= 0 else None,
                    "high52w": rp(h52) if h52 and h52 > 0 else None,
                    "low52w": rp(l52) if l52 and l52 > 0 else None,
                }
            return out
        except Exception:
            if attempt == 0:
                time.sleep(0.4)
    return out


def fetch_qt_metadata(universe: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    codes = [u["code"] for u in universe]
    chunks = [codes[i : i + 60] for i in range(0, len(codes), 60)]
    meta: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for res in pool.map(_fetch_qt_chunk, chunks):
            meta.update(res)
    return meta


def fetch_hk_kline(code: str, count: int = 360) -> list[list[Any]]:
    url = f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param=hk{code},day,,,{count},qfq"
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=11) as r:
                d = json.loads(r.read().decode("utf-8", errors="replace"))
            node = (d.get("data") or {}).get(f"hk{code}") or {}
            raw = node.get("qfqday") or node.get("day") or []
            bars: list[list[Any]] = []
            for row in raw:
                if not isinstance(row, list) or len(row) < 6:
                    continue
                try:
                    dt = str(row[0])
                    o = float(row[1])
                    c = float(row[2])
                    h = float(row[3])
                    l = float(row[4])
                    v = float(row[5] or 0)
                    if o > 0 and c > 0 and h > 0 and l > 0 and math.isfinite(c):
                        bars.append([dt, o, max(h, l), min(h, l), c, max(0, int(round(v)))])
                except Exception:
                    continue
            return bars
        except Exception:
            if attempt == 0:
                time.sleep(0.35)
    return []


# ===== Indicators (Mirrored verbatim in rsi-divergence/divergence-engine.js) =====

def calc_sma_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    rolling = sum(values[:period])
    out[period - 1] = rolling / period
    for i in range(period, len(values)):
        rolling += values[i] - values[i - period]
        out[i] = rolling / period
    return out


def calc_ema_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    k = 2.0 / (period + 1.0)
    ema = sum(values[:period]) / period
    out[period - 1] = ema
    for i in range(period, len(values)):
        ema = values[i] * k + ema * (1.0 - k)
        out[i] = ema
    return out


def calc_rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        if diff >= 0:
            gains += diff
        else:
            losses -= diff
    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, n):
        diff = closes[i] - closes[i - 1]
        gain = diff if diff > 0 else 0.0
        loss = -diff if diff < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def calc_macd_series(closes: list[float]) -> tuple[list[float | None], list[float | None], list[float | None]]:
    n = len(closes)
    ema12 = calc_ema_series(closes, 12)
    ema26 = calc_ema_series(closes, 26)
    dif: list[float | None] = [None] * n
    dea: list[float | None] = [None] * n
    hist: list[float | None] = [None] * n
    valid_vals: list[float] = []
    valid_idx: list[int] = []
    for i in range(n):
        if ema12[i] is not None and ema26[i] is not None:
            v = ema12[i] - ema26[i]  # type: ignore[operator]
            dif[i] = v
            valid_vals.append(v)
            valid_idx.append(i)
    dea_sub = calc_ema_series(valid_vals, 9)
    for idx, d_val in zip(valid_idx, dea_sub):
        if d_val is not None:
            dea[idx] = d_val
            hist[idx] = (dif[idx] - d_val) * 2.0  # type: ignore[operator]
    return dif, dea, hist


def calc_atr_series(bars: list[list[Any]], period: int = 14) -> list[float | None]:
    n = len(bars)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    trs = [bars[0][2] - bars[0][3]]
    for i in range(1, n):
        h, l, prev_c = bars[i][2], bars[i][3], bars[i - 1][4]
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    atr = sum(trs[1 : period + 1]) / period
    out[period] = atr
    for i in range(period + 1, n):
        atr = (atr * (period - 1) + trs[i]) / period
        out[i] = atr
    return out


def resample_weekly(bars: list[list[Any]]) -> list[list[Any]]:
    weeks: dict[tuple[int, int], list[Any]] = {}
    order: list[tuple[int, int]] = []
    for b in bars:
        iso = datetime.strptime(b[0], "%Y-%m-%d").isocalendar()
        key = (iso.year, iso.week)
        if key not in weeks:
            weeks[key] = [b[0], b[1], b[2], b[3], b[4], b[5]]
            order.append(key)
        else:
            w = weeks[key]
            w[0] = b[0]
            if b[2] > w[2]:
                w[2] = b[2]
            if b[3] < w[3]:
                w[3] = b[3]
            w[4] = b[4]
            w[5] += b[5]
    return [weeks[k] for k in order]


# ===== Institutional RSI Triple / Double Divergence Engine (v2 Early-Trigger + Dual-Speed + Anti-Chase) =====

def find_pivots(
    bars: list[list[Any]],
    rsi: list[float | None],
    kind: str = "high",
    left: int = 3,
    right: int = 2,
    min_idx: int = 25,
    r_win: int = 1,
) -> list[tuple[int, float, float, float, bool]]:
    """Return list of (bar_idx, extremum_price, close_price, rsi_extremum, confirmed)."""
    n = len(bars)
    pivots: list[tuple[int, float, float, float, bool]] = []
    start_i = max(left, min_idx)

    def _pick_rsi(idx: int) -> float | None:
        if r_win <= 0:
            return rsi[idx]
        cands = [rsi[k] for k in range(max(0, idx - r_win), min(n, idx + r_win + 1)) if rsi[k] is not None]
        if not cands:
            return None
        return max(cands) if kind == "high" else min(cands)

    for i in range(start_i, n - right):
        if rsi[i] is None:
            continue
        if kind == "high":
            val = bars[i][2]
            win_all = max(bars[j][2] for j in range(i - left, i + right + 1))
            win_left = max(bars[j][2] for j in range(i - left, i))
            if val >= win_all and val > win_left:
                rv = _pick_rsi(i)
                if rv is not None:
                    pivots.append((i, val, bars[i][4], rv, True))
        else:
            val = bars[i][3]
            win_all = min(bars[j][3] for j in range(i - left, i + right + 1))
            win_left = min(bars[j][3] for j in range(i - left, i))
            if val <= win_all and val < win_left:
                rv = _pick_rsi(i)
                if rv is not None:
                    pivots.append((i, val, bars[i][4], rv, True))

    # Allow rightmost forming pivot in last `right` bars for day-0 / day-1 triggering
    if n > start_i + 2:
        best: tuple[int, float, float, float, bool] | None = None
        for i in range(max(start_i, n - right), n):
            if rsi[i] is None:
                continue
            lo_win = max(0, i - left)
            if kind == "high":
                val = bars[i][2]
                if val >= max(bars[j][2] for j in range(lo_win, n)):
                    rv = _pick_rsi(i)
                    if rv is not None and (best is None or val >= best[1]):
                        best = (i, val, bars[i][4], rv, False)
            else:
                val = bars[i][3]
                if val <= min(bars[j][3] for j in range(lo_win, n)):
                    rv = _pick_rsi(i)
                    if rv is not None and (best is None or val <= best[1]):
                        best = (i, val, bars[i][4], rv, False)
        if best is not None and (not pivots or best[0] - pivots[-1][0] >= max(2, left)):
            pivots.append(best)
    return pivots


def line_clear(
    bars: list[list[Any]],
    rsi: list[float | None],
    i1: int,
    p1: float,
    r1: float,
    i2: int,
    p2: float,
    r2: float,
    kind: str,
    use_close: bool = False,
    p_tol: float = 0.022,
    r_tol: float = 4.0,
) -> bool:
    span = i2 - i1
    if span <= 1:
        return True
    px_col = 4 if use_close else (2 if kind == "top" else 3)
    for m in range(i1 + 1, i2):
        frac = (m - i1) / span
        p_line = p1 + (p2 - p1) * frac
        r_line = r1 + (r2 - r1) * frac
        if kind == "top":
            if bars[m][px_col] > p_line * (1.0 + p_tol):
                return False
            if rsi[m] is not None and rsi[m] > r_line + r_tol:  # type: ignore[operator]
                return False
        else:
            if bars[m][px_col] < p_line * (1.0 - p_tol):
                return False
            if rsi[m] is not None and rsi[m] < r_line - r_tol:  # type: ignore[operator]
                return False
    return True


def _avg_vol_around(bars: list[list[Any]], idx: int) -> float:
    lo = max(0, idx - 1)
    hi = min(len(bars), idx + 2)
    seg = [bars[m][5] for m in range(lo, hi)]
    return sum(seg) / len(seg) if seg else 0.0


def _macd_extremum(
    dif: list[float | None],
    hist: list[float | None],
    idx: int,
    kind: str,
) -> tuple[float | None, float | None]:
    lo = max(0, idx - 2)
    hi = min(len(dif), idx + 3)
    d_vals = [dif[m] for m in range(lo, hi) if dif[m] is not None]
    h_vals = [hist[m] for m in range(lo, hi) if hist[m] is not None]
    if kind == "top":
        return (max(d_vals) if d_vals else None, max(h_vals) if h_vals else None)
    return (min(d_vals) if d_vals else None, min(h_vals) if h_vals else None)


def _compute_grade(score: int) -> str:
    if score >= 82:
        return "S"
    if score >= 68:
        return "A"
    if score >= 54:
        return "B"
    return "C"


def _compute_entry_zone(tf: str, age: int, move_pct: float) -> str:
    if tf == "day":
        if age <= 2 and move_pct <= 4.0:
            return "sweet_spot"
        if age <= 4 and move_pct <= 6.5:
            return "early"
        return "chasing"
    if age <= 1 and move_pct <= 5.0:
        return "sweet_spot"
    if age <= 1 and move_pct <= 8.5:
        return "early"
    return "chasing"


def detect_triple(
    bars: list[list[Any]],
    rsi: list[float | None],
    dif: list[float | None],
    hist: list[float | None],
    kind: str,
    tf: str,
    avg_to_20m: float,
    rsi_period: int = 14,
    atr_pct: float = 2.5,
) -> dict[str, Any] | None:
    n = len(bars)
    if n < 3 or rsi[-1] is None:
        return None
    is_fast = rsi_period <= 9
    if tf == "day":
        left, right, min_idx, min_sep, max_sep, max_span, r_win, min_swing, close_wick_tol = (
            3, 2, max(20, rsi_period + 6), 4, 85, 180, 1, 0.02, 0.022
        )
        if is_fast:
            max_age, r1_bot_max, r1_top_min, r_step, min_rsi_spread, min_rsi_swing = (
                5, 36.0, 64.0, 1.5, 6.5, 5.0
            )
        else:
            max_age, r1_bot_max, r1_top_min, r_step, min_rsi_spread, min_rsi_swing = (
                6, 40.0, 60.0, 1.2, 5.5, 4.0
            )
        max_move = min(10.5, max(7.0, (atr_pct or 2.5) * 2.4))
        rsi_cap_bot, rsi_cap_top = 55.0, 45.0
    else:
        left, right, min_idx, min_sep, max_sep, max_span, r_win, min_swing, close_wick_tol = (
            2, 1, max(16, rsi_period + 4), 3, 30, 60, 0, 0.035, 0.035
        )
        max_age = 2
        if is_fast:
            r1_bot_max, r1_top_min, r_step, min_rsi_spread, min_rsi_swing = (
                36.0, 64.0, 1.5, 6.5, 5.0
            )
        else:
            r1_bot_max, r1_top_min, r_step, min_rsi_spread, min_rsi_swing = (
                40.0, 60.0, 1.2, 5.5, 4.5
            )
        max_move = min(13.0, max(9.0, (atr_pct or 2.5) * 3.2))
        rsi_cap_bot, rsi_cap_top = 54.0, 46.0

    close_now = bars[-1][4]
    rsi_now = float(rsi[-1])  # type: ignore[arg-type]
    if kind == "bottom" and rsi_now > rsi_cap_bot:
        return None
    if kind == "top" and rsi_now < rsi_cap_top:
        return None

    pivs = find_pivots(bars, rsi, "high" if kind == "top" else "low", left=left, right=right, min_idx=min_idx, r_win=r_win)
    if len(pivs) < 3:
        return None

    best: dict[str, Any] | None = None
    best_rank = -9999.0

    for k in range(len(pivs) - 1, 1, -1):
        i3, p3, c3, r3, conf3 = pivs[k]
        age = (n - 1) - i3
        if age > max_age:
            break

        for j in range(k - 1, 0, -1):
            i2, p2, c2, r2_val, _ = pivs[j]
            if i3 - i2 < min_sep:
                continue
            if i3 - i2 > max_sep:
                break

            for a in range(j - 1, -1, -1):
                i1, p1, c1, r1, _ = pivs[a]
                if i2 - i1 < min_sep:
                    continue
                if i2 - i1 > max_sep or i3 - i1 > max_span:
                    break

                span_bars = bars[i1 : i3 + 1]
                active_ratio = sum(1 for b in span_bars if b[5] > 0) / len(span_bars)
                if active_ratio < 0.70:
                    continue

                if kind == "top":
                    wick_ok = p2 >= p1 * 0.992 and p3 >= p2 * 0.992 and p3 > p1 * 1.008
                    close_ok = (not wick_ok) and (
                        c3 > c2 > c1 and c3 > c1 * 1.008 and p3 >= p1 * 0.995 and p3 >= p2 * (1.0 - close_wick_tol)
                    )
                    if not (wick_ok or close_ok):
                        continue
                    a1, a2, a3 = (p1, p2, p3) if wick_ok else (c1, c2, c3)
                    if close_now > a3 * 1.015:
                        continue
                    move_from_p3_pct = ((a3 - close_now) / a3 * 100.0) if a3 > 0 else 0.0
                    if move_from_p3_pct > max_move:
                        continue
                    if not (
                        r1 >= r1_top_min
                        and r2_val >= 45.0
                        and r3 >= 42.0
                        and r1 > r2_val + r_step
                        and r2_val > r3 + r_step
                        and (r1 - r3) >= min_rsi_spread
                    ):
                        continue
                    if rsi[i1] is None or rsi[i3] is None or (rsi[i1] - rsi[i3]) < min_rsi_spread * 0.45:  # type: ignore[operator]
                        continue
                    if not (
                        line_clear(bars, rsi, i1, a1, r1, i2, a2, r2_val, "top", use_close=(not wick_ok))
                        and line_clear(bars, rsi, i2, a2, r2_val, i3, a3, r3, "top", use_close=(not wick_ok))
                    ):
                        continue
                    t1_idx = min(range(i1 + 1, i2), key=lambda m: bars[m][3])
                    t2_idx = min(range(i2 + 1, i3), key=lambda m: bars[m][3])
                    t1_p, t2_p = bars[t1_idx][3], bars[t2_idx][3]
                    if (a1 - t1_p) / a1 < min_swing or (a2 - t2_p) / a2 < min_swing:
                        continue
                    rt1_vals = [rsi[m] for m in range(i1 + 1, i2) if rsi[m] is not None]
                    rt2_vals = [rsi[m] for m in range(i2 + 1, i3) if rsi[m] is not None]
                    if not rt1_vals or not rt2_vals:
                        continue
                    if (r1 - min(rt1_vals)) < min_rsi_swing or (r2_val - min(rt2_vals)) < min_rsi_swing:
                        continue
                    geometry = "strict" if (a3 > a2 > a1) else "plateau"
                    neckline = min(t1_p, t2_p)
                    neckline_broken = close_now < neckline
                    rsi_turned = rsi_now < r3 - 2.0
                    invalidation = a3 * 1.015
                    target = max(0.001, neckline - (max(a1, a2, a3) - neckline))
                    valleys = [
                        {"date": bars[t1_idx][0], "price": rp(t1_p), "rsi": r2(rsi[t1_idx])},
                        {"date": bars[t2_idx][0], "price": rp(t2_p), "rsi": r2(rsi[t2_idx])},
                    ]
                    rsi_spread = r1 - r3
                    extreme_origin = r1 >= 72.0
                    near_origin = r1 >= 67.0
                else:
                    wick_ok = p2 <= p1 * 1.008 and p3 <= p2 * 1.008 and p3 < p1 * 0.992
                    close_ok = (not wick_ok) and (
                        c3 < c2 < c1 and c3 < c1 * 0.992 and p3 <= p1 * 1.005 and p3 <= p2 * (1.0 + close_wick_tol)
                    )
                    if not (wick_ok or close_ok):
                        continue
                    a1, a2, a3 = (p1, p2, p3) if wick_ok else (c1, c2, c3)
                    if close_now < a3 * 0.985:
                        continue
                    move_from_p3_pct = ((close_now - a3) / a3 * 100.0) if a3 > 0 else 0.0
                    if move_from_p3_pct > max_move:
                        continue
                    if not (
                        r1 <= r1_bot_max
                        and r2_val <= 55.0
                        and r3 <= 58.0
                        and r2_val > r1 + r_step
                        and r3 > r2_val + r_step
                        and (r3 - r1) >= min_rsi_spread
                    ):
                        continue
                    if rsi[i1] is None or rsi[i3] is None or (rsi[i3] - rsi[i1]) < min_rsi_spread * 0.45:  # type: ignore[operator]
                        continue
                    if not (
                        line_clear(bars, rsi, i1, a1, r1, i2, a2, r2_val, "bottom", use_close=(not wick_ok))
                        and line_clear(bars, rsi, i2, a2, r2_val, i3, a3, r3, "bottom", use_close=(not wick_ok))
                    ):
                        continue
                    h1_idx = max(range(i1 + 1, i2), key=lambda m: bars[m][2])
                    h2_idx = max(range(i2 + 1, i3), key=lambda m: bars[m][2])
                    h1_p, h2_p = bars[h1_idx][2], bars[h2_idx][2]
                    if (h1_p - a1) / a1 < min_swing or (h2_p - a2) / a2 < min_swing:
                        continue
                    rh1_vals = [rsi[m] for m in range(i1 + 1, i2) if rsi[m] is not None]
                    rh2_vals = [rsi[m] for m in range(i2 + 1, i3) if rsi[m] is not None]
                    if not rh1_vals or not rh2_vals:
                        continue
                    if (max(rh1_vals) - r1) < min_rsi_swing or (max(rh2_vals) - r2_val) < min_rsi_swing:
                        continue
                    geometry = "strict" if (a3 < a2 < a1) else "plateau"
                    neckline = max(h1_p, h2_p)
                    neckline_broken = close_now > neckline
                    rsi_turned = rsi_now > r3 + 2.0
                    invalidation = a3 * 0.985
                    target = neckline + (neckline - min(a1, a2, a3))
                    valleys = [
                        {"date": bars[h1_idx][0], "price": rp(h1_p), "rsi": r2(rsi[h1_idx])},
                        {"date": bars[h2_idx][0], "price": rp(h2_p), "rsi": r2(rsi[h2_idx])},
                    ]
                    rsi_spread = r3 - r1
                    extreme_origin = r1 <= 28.0
                    near_origin = r1 <= 33.0

                status = "neckline_broken" if neckline_broken else ("confirmed" if (conf3 and rsi_turned) else "forming")
                entry_zone = _compute_entry_zone(tf, age, move_from_p3_pct)
                dist_neck_pct = ((close_now - neckline) / neckline * 100.0) if neckline > 0 else 0.0
                risk = max(abs(invalidation - close_now), close_now * 0.005)
                reward = abs(target - close_now)
                rr = round(reward / risk, 2) if risk > 0 else 0.0

                v1 = _avg_vol_around(bars, i1)
                v2 = _avg_vol_around(bars, i2)
                v3 = _avg_vol_around(bars, i3)
                vol_exhaustion = bool(v1 > 0 and v3 < v1)

                d1, h_m1 = _macd_extremum(dif, hist, i1, kind)
                d2, h_m2 = _macd_extremum(dif, hist, i2, kind)
                d3, h_m3 = _macd_extremum(dif, hist, i3, kind)
                if kind == "top":
                    macd_codiv = bool(
                        (d1 is not None and d3 is not None and d1 > d3 and (d2 is None or d1 >= d2 * 0.95 or d2 >= d3))
                        or (h_m1 is not None and h_m3 is not None and h_m1 > h_m3 and h_m1 > 0)
                    )
                else:
                    macd_codiv = bool(
                        (d1 is not None and d3 is not None and d3 > d1 and (d2 is None or d2 >= d1 * 0.95 or d3 >= d2))
                        or (h_m1 is not None and h_m3 is not None and h_m3 > h_m1 and h_m1 < 0)
                    )

                leg1 = i2 - i1
                leg2 = i3 - i2
                ratio = min(leg1, leg2) / max(leg1, leg2)
                balanced = ratio >= 0.35

                # Timely Quality Score (0..100 before dual-RSI +6 and mtfResonance +8 bonuses)
                pts_rsi = min(24.0, (rsi_spread / 22.0) * 24.0)
                pts_orig = 14 if extreme_origin else (10 if near_origin else 6)
                if tf == "day":
                    pts_fresh = 12 if age <= 1 else (9 if age <= 3 else (5 if age <= 5 else 2))
                    pts_entry = 10 if move_from_p3_pct <= 2.5 else (7 if move_from_p3_pct <= 4.5 else (3 if move_from_p3_pct <= 6.5 else -4))
                else:
                    pts_fresh = 12 if age == 0 else (8 if age == 1 else 3)
                    pts_entry = 10 if move_from_p3_pct <= 3.5 else (7 if move_from_p3_pct <= 6.5 else (3 if move_from_p3_pct <= 9.0 else -4))
                pts_fresh_entry = pts_fresh + pts_entry
                pts_struct = (
                    (5 if geometry == "strict" else 3)
                    + (5 if (status in ("confirmed", "neckline_broken") or rsi_turned) else (4 if age <= 1 else 2))
                    + (4 if balanced else 0)
                )
                pts_conf = (7 if macd_codiv else 0) + (5 if vol_exhaustion else 0)
                if avg_to_20m >= 10.0:
                    pts_liq = 8
                elif avg_to_20m >= 2.0:
                    pts_liq = 6
                elif avg_to_20m >= 1.0:
                    pts_liq = 4
                elif avg_to_20m < 0.3:
                    pts_liq = -6
                else:
                    pts_liq = 1
                score = int(round(max(0.0, min(100.0, pts_rsi + pts_orig + pts_fresh_entry + pts_struct + pts_conf + pts_liq))))

                rank = (
                    rsi_spread * 1.1
                    + (4.0 if extreme_origin else 0.0)
                    - age * 3.0
                    - max(0.0, move_from_p3_pct) * 1.2
                    + (2.0 if conf3 and age <= 3 else 0.0)
                )
                if rank > best_rank:
                    best_rank = rank
                    best = {
                        "pattern": f"triple_{kind}",
                        "direction": "bearish" if kind == "top" else "bullish",
                        "tf": tf,
                        "rsiPeriod": int(rsi_period),
                        "fastRsiConfirm": False,
                        "priceBasis": "wick" if wick_ok else "close",
                        "pivotWindow": [left, right],
                        "geometry": geometry,
                        "status": status,
                        "entryZone": entry_zone,
                        "moveFromP3Pct": r2(move_from_p3_pct),
                        "confirmed3": bool(conf3),
                        "age": int(age),
                        "spanBars": int(i3 - i1),
                        "pivots": [
                            {"date": bars[i1][0], "price": rp(a1), "rsi": r2(r1), "vol": int(round(v1)), "macdDif": round3(d1), "confirmed": True},
                            {"date": bars[i2][0], "price": rp(a2), "rsi": r2(r2_val), "vol": int(round(v2)), "macdDif": round3(d2), "confirmed": True},
                            {"date": bars[i3][0], "price": rp(a3), "rsi": r2(r3), "vol": int(round(v3)), "macdDif": round3(d3), "confirmed": bool(conf3)},
                        ],
                        "valleys": valleys,
                        "priceDeltaPct": r2((a3 - a1) / a1 * 100.0) if a1 > 0 else 0.0,
                        "rsiSpread": r2(r3 - r1),  # negative for top, positive for bottom
                        "absRsiSpread": r2(rsi_spread),
                        "neckline": rp(neckline),
                        "distNecklinePct": r2(dist_neck_pct),
                        "necklineBroken": bool(neckline_broken),
                        "rsiTurned": bool(rsi_turned),
                        "invalidation": rp(invalidation),
                        "target": rp(target),
                        "riskReward": rr,
                        "macdCoDiv": macd_codiv,
                        "volExhaustion": vol_exhaustion,
                        "mtfResonance": False,
                        "divScore": score,
                        "grade": _compute_grade(score),
                        "scoreBreakdown": {
                            "rsiSpread": round(pts_rsi, 1),
                            "origin": pts_orig,
                            "freshEntry": pts_fresh_entry,
                            "structure": pts_struct,
                            "confirm": pts_conf,
                            "liq": pts_liq,
                        },
                    }
    return best


def _merge_dual(s14: dict[str, Any] | None, s9: dict[str, Any] | None) -> dict[str, Any] | None:
    if s14 and s9:
        chosen = s14 if s14["age"] <= s9["age"] + 1 else s9
        chosen["fastRsiConfirm"] = True
        chosen["scoreBreakdown"]["confirm"] = chosen["scoreBreakdown"]["confirm"] + 6
        chosen["divScore"] = int(min(100, chosen["divScore"] + 6))
        chosen["grade"] = _compute_grade(chosen["divScore"])
        return chosen
    return s14 or s9


def detect_double(
    bars: list[list[Any]],
    rsi: list[float | None],
    dif: list[float | None],
    hist: list[float | None],
    kind: str,
    avg_to_20m: float,
    atr_pct: float = 2.5,
) -> dict[str, Any] | None:
    """Secondary Daily Double-Top / Double-Bottom divergence scanner (liquid watchlist, v2 timely)."""
    if avg_to_20m < 1.0 or len(bars) < 3 or rsi[-1] is None:
        return None
    n = len(bars)
    left, right, min_sep, max_age = 3, 2, 4, 4
    close_now = bars[-1][4]
    rsi_now = float(rsi[-1])  # type: ignore[arg-type]
    if kind == "bottom" and rsi_now > 52.0:
        return None
    if kind == "top" and rsi_now < 48.0:
        return None
    max_move = min(8.0, max(5.5, (atr_pct or 2.5) * 2.0))

    pivs = find_pivots(bars, rsi, "high" if kind == "top" else "low", left=left, right=right, min_idx=25, r_win=1)
    if len(pivs) < 2:
        return None
    best: dict[str, Any] | None = None
    best_rank = -9999.0

    for k in range(len(pivs) - 1, 0, -1):
        i2, p2, _, r2_val, conf2 = pivs[k]
        age = (n - 1) - i2
        if age > max_age:
            break
        if kind == "top":
            if close_now > p2 * 1.015:
                continue
            move_from_p3_pct = ((p2 - close_now) / p2 * 100.0) if p2 > 0 else 0.0
        else:
            if close_now < p2 * 0.985:
                continue
            move_from_p3_pct = ((close_now - p2) / p2 * 100.0) if p2 > 0 else 0.0
        if move_from_p3_pct > max_move:
            continue
        for j in range(k - 1, -1, -1):
            i1, p1, _, r1, _ = pivs[j]
            if i2 - i1 < min_sep:
                continue
            if i2 - i1 > 75:
                break
            span_bars = bars[i1 : i2 + 1]
            if sum(1 for b in span_bars if b[5] > 0) / len(span_bars) < 0.75:
                continue
            if kind == "top":
                if not (p2 >= p1 * 0.995 and p2 > p1 * 1.005):
                    continue
                if not (r1 >= 66.0 and r1 - r2_val >= 7.5):
                    continue
                if not line_clear(bars, rsi, i1, p1, r1, i2, p2, r2_val, "top"):
                    continue
                t_idx = min(range(i1 + 1, i2), key=lambda m: bars[m][3])
                tp = bars[t_idx][3]
                if (p1 - tp) / p1 < 0.03:
                    continue
                rt_vals = [rsi[m] for m in range(i1 + 1, i2) if rsi[m] is not None]
                if not rt_vals or r1 - min(rt_vals) < 6.0:
                    continue
                neckline = tp
                broken = close_now < neckline
                turned = rsi_now < r2_val - 2.0
                inv = p2 * 1.015
                tgt = max(0.001, neckline - (max(p1, p2) - neckline))
                spread = r1 - r2_val
                valleys = [{"date": bars[t_idx][0], "price": rp(tp), "rsi": r2(rsi[t_idx])}]
                extreme_origin = r1 >= 72.0
                near_origin = r1 >= 67.0
            else:
                if not (p2 <= p1 * 1.005 and p2 < p1 * 0.995):
                    continue
                if not (r1 <= 34.0 and r2_val - r1 >= 7.5):
                    continue
                if not line_clear(bars, rsi, i1, p1, r1, i2, p2, r2_val, "bottom"):
                    continue
                h_idx = max(range(i1 + 1, i2), key=lambda m: bars[m][2])
                hp = bars[h_idx][2]
                if (hp - p1) / p1 < 0.03:
                    continue
                rh_vals = [rsi[m] for m in range(i1 + 1, i2) if rsi[m] is not None]
                if not rh_vals or max(rh_vals) - r1 < 6.0:
                    continue
                neckline = hp
                broken = close_now > neckline
                turned = rsi_now > r2_val + 2.0
                inv = p2 * 0.985
                tgt = neckline + (neckline - min(p1, p2))
                spread = r2_val - r1
                valleys = [{"date": bars[h_idx][0], "price": rp(hp), "rsi": r2(rsi[h_idx])}]
                extreme_origin = r1 <= 28.0
                near_origin = r1 <= 33.0

            status = "neckline_broken" if broken else ("confirmed" if (conf2 and turned) else "forming")
            entry_zone = _compute_entry_zone("day", age, move_from_p3_pct)
            v1 = _avg_vol_around(bars, i1)
            v2 = _avg_vol_around(bars, i2)
            d1, _ = _macd_extremum(dif, hist, i1, kind)
            d2, _ = _macd_extremum(dif, hist, i2, kind)
            macd_codiv = bool(d1 is not None and d2 is not None and ((kind == "top" and d1 > d2) or (kind == "bottom" and d2 > d1)))
            vol_ex = bool(v1 > 0 and v2 < v1)
            risk = max(abs(inv - close_now), close_now * 0.005)
            rr = round(abs(tgt - close_now) / risk, 2) if risk > 0 else 0.0
            pts_rsi = min(24.0, (spread / 22.0) * 24.0)
            pts_orig = 14 if extreme_origin else (10 if near_origin else 6)
            pts_fresh = 12 if age <= 1 else (9 if age <= 3 else 5)
            pts_entry = 10 if move_from_p3_pct <= 2.5 else (7 if move_from_p3_pct <= 4.5 else (3 if move_from_p3_pct <= 6.5 else -4))
            pts_fresh_entry = pts_fresh + pts_entry
            pts_struct = 6 if status == "neckline_broken" else (4 if status == "confirmed" else 2)
            pts_conf = (7 if macd_codiv else 0) + (5 if vol_ex else 0)
            pts_liq = 8 if avg_to_20m >= 10 else (6 if avg_to_20m >= 2 else 4)
            score = int(round(max(0.0, min(100.0, pts_rsi + pts_orig + pts_fresh_entry + pts_struct + pts_conf + pts_liq))))
            rank = spread * 1.1 - age * 3.0 - max(0.0, move_from_p3_pct) * 1.2
            if rank > best_rank:
                best_rank = rank
                best = {
                    "pattern": f"double_{kind}",
                    "direction": "bearish" if kind == "top" else "bullish",
                    "tf": "day",
                    "rsiPeriod": 14,
                    "fastRsiConfirm": False,
                    "priceBasis": "wick",
                    "pivotWindow": [left, right],
                    "geometry": "double",
                    "status": status,
                    "entryZone": entry_zone,
                    "moveFromP3Pct": r2(move_from_p3_pct),
                    "confirmed3": bool(conf2),
                    "age": int(age),
                    "spanBars": int(i2 - i1),
                    "pivots": [
                        {"date": bars[i1][0], "price": rp(p1), "rsi": r2(r1), "vol": int(round(v1)), "macdDif": round3(d1), "confirmed": True},
                        {"date": bars[i2][0], "price": rp(p2), "rsi": r2(r2_val), "vol": int(round(v2)), "macdDif": round3(d2), "confirmed": bool(conf2)},
                    ],
                    "valleys": valleys,
                    "priceDeltaPct": r2((p2 - p1) / p1 * 100.0) if p1 > 0 else 0.0,
                    "rsiSpread": r2(r2_val - r1),
                    "absRsiSpread": r2(spread),
                    "neckline": rp(neckline),
                    "distNecklinePct": r2((close_now - neckline) / neckline * 100.0) if neckline > 0 else 0.0,
                    "necklineBroken": bool(broken),
                    "rsiTurned": bool(turned),
                    "invalidation": rp(inv),
                    "target": rp(tgt),
                    "riskReward": rr,
                    "macdCoDiv": macd_codiv,
                    "volExhaustion": vol_ex,
                    "mtfResonance": False,
                    "divScore": score,
                    "grade": _compute_grade(score),
                    "scoreBreakdown": {
                        "rsiSpread": round(pts_rsi, 1),
                        "origin": pts_orig,
                        "freshEntry": pts_fresh_entry,
                        "structure": pts_struct,
                        "confirm": pts_conf,
                        "liq": pts_liq,
                    },
                }
    return best


def _pack_ohlcv(bars: list[list[Any]]) -> list[list[Any]]:
    return [[b[0], rp(b[1]), rp(b[2]), rp(b[3]), rp(b[4]), int(b[5])] for b in bars]


def analyze_one_stock(
    info: dict[str, Any],
    qt_meta: dict[str, Any],
    model_link: str | None,
) -> tuple[list[Any], list[dict[str, Any]], str]:
    code = info["code"]
    bars = fetch_hk_kline(code, count=360)
    price = qt_meta.get("price")
    chg1d = qt_meta.get("chg1d")
    mcap_yi = qt_meta.get("mcapYi")

    if len(bars) < 40:
        row = [
            code, info["name"], rp(price), chg1d, 0.0, mcap_yi,
            None, None, None, None, 1 if info["shortSell"] else 0, "", model_link or ""
        ]
        return row, [], ""

    closes = [b[4] for b in bars]
    last_close = closes[-1]
    prev_close = closes[-2]
    if price is None:
        price = last_close
    if chg1d is None and prev_close > 0:
        chg1d = r2((last_close - prev_close) / prev_close * 100.0)

    last20 = bars[-20:]
    avg_to_20m = sum(b[4] * b[5] for b in last20) / len(last20) / 1e6
    active_days_20 = sum(1 for b in last20 if b[5] > 0)

    rsi14_s = calc_rsi_series(closes, 14)
    rsi9_s = calc_rsi_series(closes, 9)
    rsi6_s = calc_rsi_series(closes, 6)
    dif_d, _, hist_d = calc_macd_series(closes)
    sma200_s = calc_sma_series(closes, 200)
    atr_s = calc_atr_series(bars, 14)

    rsi14_now = rsi14_s[-1]
    rsi6_now = rsi6_s[-1]
    sma200_now = sma200_s[-1]
    dist_ma200 = r2((last_close - sma200_now) / sma200_now * 100.0) if sma200_now else None
    atr_pct_raw = (atr_s[-1] / last_close * 100.0) if atr_s[-1] and last_close > 0 else 2.5
    atr_pct = r2(atr_s[-1] / last_close * 100.0) if atr_s[-1] and last_close > 0 else None

    w_bars = resample_weekly(bars)
    w_closes = [b[4] for b in w_bars]
    w_rsi14_s = calc_rsi_series(w_closes, 14) if len(w_bars) >= 20 else []
    w_rsi9_s = calc_rsi_series(w_closes, 9) if len(w_bars) >= 20 else []
    w_dif, _, w_hist = calc_macd_series(w_closes) if len(w_bars) >= 35 else ([], [], [])
    w_rsi14_now = w_rsi14_s[-1] if w_rsi14_s else None

    signals: list[dict[str, Any]] = []
    tags: list[str] = []

    if active_days_20 >= 3 and len(bars) >= 80:
        d_top = _merge_dual(
            detect_triple(bars, rsi14_s, dif_d, hist_d, "top", "day", avg_to_20m, rsi_period=14, atr_pct=atr_pct_raw),
            detect_triple(bars, rsi9_s, dif_d, hist_d, "top", "day", avg_to_20m, rsi_period=9, atr_pct=atr_pct_raw),
        )
        d_bot = _merge_dual(
            detect_triple(bars, rsi14_s, dif_d, hist_d, "bottom", "day", avg_to_20m, rsi_period=14, atr_pct=atr_pct_raw),
            detect_triple(bars, rsi9_s, dif_d, hist_d, "bottom", "day", avg_to_20m, rsi_period=9, atr_pct=atr_pct_raw),
        )
        w_top = _merge_dual(
            detect_triple(w_bars, w_rsi14_s, w_dif, w_hist, "top", "week", avg_to_20m, rsi_period=14, atr_pct=atr_pct_raw),
            detect_triple(w_bars, w_rsi9_s, w_dif, w_hist, "top", "week", avg_to_20m, rsi_period=9, atr_pct=atr_pct_raw),
        ) if len(w_bars) >= 35 else None
        w_bot = _merge_dual(
            detect_triple(w_bars, w_rsi14_s, w_dif, w_hist, "bottom", "week", avg_to_20m, rsi_period=14, atr_pct=atr_pct_raw),
            detect_triple(w_bars, w_rsi9_s, w_dif, w_hist, "bottom", "week", avg_to_20m, rsi_period=9, atr_pct=atr_pct_raw),
        ) if len(w_bars) >= 35 else None

        # Cross-timeframe resonance bonus (+8 pts)
        if d_top and w_top:
            for sig in (d_top, w_top):
                sig["mtfResonance"] = True
                sig["scoreBreakdown"]["confirm"] = sig["scoreBreakdown"]["confirm"] + 8
                sig["divScore"] = int(min(100, sig["divScore"] + 8))
                sig["grade"] = _compute_grade(sig["divScore"])
        if d_bot and w_bot:
            for sig in (d_bot, w_bot):
                sig["mtfResonance"] = True
                sig["scoreBreakdown"]["confirm"] = sig["scoreBreakdown"]["confirm"] + 8
                sig["divScore"] = int(min(100, sig["divScore"] + 8))
                sig["grade"] = _compute_grade(sig["divScore"])

        common = {
            "code": code,
            "name": info["name"],
            "category": info["category"],
            "lot": info["lot"],
            "shortSell": info["shortSell"],
            "modelLink": model_link,
            "asOfDate": bars[-1][0],
            "price": rp(price),
            "chg1d": chg1d,
            "avgTo20M": r2(avg_to_20m),
            "turnoverTodayM": qt_meta.get("turnoverM"),
            "mcapYi": mcap_yi,
            "pe": qt_meta.get("pe"),
            "pb": qt_meta.get("pb"),
            "divYield": qt_meta.get("divYield"),
            "rsi14": r2(rsi14_now),
            "rsi6": r2(rsi6_now),
            "wRsi14": r2(w_rsi14_now),
            "distMa200Pct": dist_ma200,
            "atrPct": atr_pct,
        }

        for sig, tag, is_week in ((d_top, "DT", False), (d_bot, "DB", False), (w_top, "WT", True), (w_bot, "WB", True)):
            if sig:
                rec = dict(common)
                rec.update(sig)
                # Ensure all 3 pivot dates are inside embedded OHLCV window
                if is_week:
                    p1_date = sig["pivots"][0]["date"]
                    w_idx = next((idx for idx, b in enumerate(w_bars) if b[0] >= p1_date), 0)
                    rec["ohlcv"] = _pack_ohlcv(w_bars[max(0, w_idx - 25) :])
                else:
                    p1_date = sig["pivots"][0]["date"]
                    d_idx = next((idx for idx, b in enumerate(bars) if b[0] >= p1_date), 0)
                    start_bar = min(max(0, len(bars) - 140), max(0, d_idx - 18))
                    rec["ohlcv"] = _pack_ohlcv(bars[start_bar:])
                signals.append(rec)
                tags.append(tag)

        # Secondary double-divergence watchlist only when no triple in same direction
        if not d_top and avg_to_20m >= 1.0:
            dbl_t = detect_double(bars, rsi14_s, dif_d, hist_d, "top", avg_to_20m, atr_pct=atr_pct_raw)
            if dbl_t:
                rec = dict(common)
                rec.update(dbl_t)
                signals.append(rec)
                tags.append("2T")
        if not d_bot and avg_to_20m >= 1.0:
            dbl_b = detect_double(bars, rsi14_s, dif_d, hist_d, "bottom", avg_to_20m, atr_pct=atr_pct_raw)
            if dbl_b:
                rec = dict(common)
                rec.update(dbl_b)
                signals.append(rec)
                tags.append("2B")

    row = [
        code,
        info["name"],
        rp(price),
        chg1d,
        r2(avg_to_20m),
        mcap_yi,
        r2(rsi14_now),
        r2(rsi6_now),
        r2(w_rsi14_now),
        dist_ma200,
        1 if info["shortSell"] else 0,
        ",".join(tags),
        model_link or "",
    ]
    return row, signals, bars[-1][0]


def load_previous_history() -> list[dict[str, Any]]:
    if not OUT_DIV.exists():
        return []
    try:
        prev = json.loads(OUT_DIV.read_text(encoding="utf-8"))
        return [h for h in prev.get("dailyHistory", []) if isinstance(h, dict) and h.get("date")]
    except Exception:
        return []


def main() -> None:
    t0 = time.time()
    list_date, universe = load_hkex_mainboard()
    model_links = load_hk_model_links()
    print(f"[info] Loaded {len(universe)} HKEX Main Board stocks (listDate={list_date}, modelLinks={len(model_links)})")

    qt_map = fetch_qt_metadata(universe)
    print(f"[info] Fetched qt.gtimg.cn metadata for {len(qt_map)}/{len(universe)} stocks in {time.time() - t0:.1f}s")

    t1 = time.time()
    index_rows: list[list[Any]] = []
    triple_signals: list[dict[str, Any]] = []
    double_signals: list[dict[str, Any]] = []
    latest_dates: list[str] = []
    scanned_active = 0

    with ThreadPoolExecutor(max_workers=20) as pool:
        futs = {
            pool.submit(analyze_one_stock, u, qt_map.get(u["code"], {}), model_links.get(u["code"])): u
            for u in universe
        }
        done_cnt = 0
        for fut in as_completed(futs):
            done_cnt += 1
            if done_cnt % 500 == 0:
                print(f"[progress] {done_cnt}/{len(universe)} processed ({time.time() - t1:.1f}s)")
            u = futs[fut]
            try:
                row, sigs, as_of = fut.result()
                index_rows.append(row)
                if row[6] is not None:
                    scanned_active += 1
                if as_of:
                    latest_dates.append(as_of)
                for s in sigs:
                    if s["pattern"].startswith("triple_"):
                        triple_signals.append(s)
                    else:
                        double_signals.append(s)
            except Exception as exc:
                index_rows.append([
                    u["code"], u["name"], None, None, 0.0, None,
                    None, None, None, None, 1 if u["shortSell"] else 0, "", model_links.get(u["code"]) or ""
                ])
                if done_cnt <= 5:
                    print(f"[warn] {u['code']} failed: {exc}")

    as_of_date = max(latest_dates) if latest_dates else ""
    if as_of_date:
        cutoff_dt = (datetime.strptime(as_of_date, "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")
        stale_codes = {s["code"] for s in (triple_signals + double_signals) if (s.get("asOfDate") or "") < cutoff_dt}
        if stale_codes:
            print(f"[info] Filtered {len(stale_codes)} suspended/stale-bar stocks (last bar < {cutoff_dt}): {sorted(stale_codes)}")
            triple_signals = [s for s in triple_signals if (s.get("asOfDate") or "") >= cutoff_dt]
            double_signals = [s for s in double_signals if (s.get("asOfDate") or "") >= cutoff_dt]
            for r in index_rows:
                if r[0] in stale_codes:
                    r[11] = ""

    # Sort index rows by code ascending
    index_rows.sort(key=lambda r: r[0])

    # Sort triple signals by score desc, freshest & lowest chase tiebreak
    triple_signals.sort(key=lambda s: (-s["divScore"], s["age"], s["moveFromP3Pct"], s["code"]))

    # Cap double signals to top 120 liquid (60 top + 60 bottom) to keep JSON snappy
    dbl_top = sorted([s for s in double_signals if s["direction"] == "bearish"], key=lambda s: (-s["divScore"], s["age"], -(s["avgTo20M"] or 0)))[:60]
    dbl_bot = sorted([s for s in double_signals if s["direction"] == "bullish"], key=lambda s: (-s["divScore"], s["age"], -(s["avgTo20M"] or 0)))[:60]
    all_signals = triple_signals + dbl_top + dbl_bot

    d_top_all = [s for s in triple_signals if s["tf"] == "day" and s["pattern"] == "triple_top"]
    d_bot_all = [s for s in triple_signals if s["tf"] == "day" and s["pattern"] == "triple_bottom"]
    w_top_all = [s for s in triple_signals if s["tf"] == "week" and s["pattern"] == "triple_top"]
    w_bot_all = [s for s in triple_signals if s["tf"] == "week" and s["pattern"] == "triple_bottom"]
    mtf_codes = {s["code"] for s in triple_signals if s["mtfResonance"]}

    rsi_vals = [r[6] for r in index_rows if r[6] is not None]
    ma200_vals = [r[9] for r in index_rows if r[9] is not None]
    stats = {
        "totalMainBoard": len(universe),
        "scannedActive": scanned_active,
        "dailyTripleTop": len(d_top_all),
        "dailyTripleTopLiq1M": sum(1 for s in d_top_all if (s["avgTo20M"] or 0) >= 1.0),
        "dailyTripleBottom": len(d_bot_all),
        "dailyTripleBottomLiq1M": sum(1 for s in d_bot_all if (s["avgTo20M"] or 0) >= 1.0),
        "weeklyTripleTop": len(w_top_all),
        "weeklyTripleBottom": len(w_bot_all),
        "mtfResonanceCount": len(mtf_codes),
        "sweetSpotCount": sum(1 for s in triple_signals if s.get("entryZone") == "sweet_spot"),
        "dualRsiCount": sum(1 for s in triple_signals if s.get("fastRsiConfirm")),
        "fastRsiOnlyCount": sum(1 for s in triple_signals if s.get("rsiPeriod") == 9 and not s.get("fastRsiConfirm")),
        "gradeSA": sum(1 for s in triple_signals if s["grade"] in ("S", "A")),
        "doubleTopWatch": len(dbl_top),
        "doubleBottomWatch": len(dbl_bot),
        "rsiOversold": sum(1 for v in rsi_vals if v <= 30),
        "rsiOverbought": sum(1 for v in rsi_vals if v >= 70),
        "aboveMa200": sum(1 for v in ma200_vals if v > 0),
        "aboveMa200Pct": round(sum(1 for v in ma200_vals if v > 0) / len(ma200_vals) * 100.0, 1) if ma200_vals else 0.0,
    }

    history = load_previous_history()
    if as_of_date:
        history = [h for h in history if h.get("date") != as_of_date]
        history.append({
            "date": as_of_date,
            "dailyTripleTop": stats["dailyTripleTop"],
            "dailyTripleTopLiq1M": stats["dailyTripleTopLiq1M"],
            "dailyTripleBottom": stats["dailyTripleBottom"],
            "dailyTripleBottomLiq1M": stats["dailyTripleBottomLiq1M"],
            "weeklyTripleTop": stats["weeklyTripleTop"],
            "weeklyTripleBottom": stats["weeklyTripleBottom"],
            "sweetSpotCount": stats["sweetSpotCount"],
            "gradeSA": stats["gradeSA"],
        })
        history.sort(key=lambda h: h["date"])
        history = history[-30:]

    hkt = timezone(timedelta(hours=8))
    updated_at = datetime.now(hkt).strftime("%Y-%m-%d %H:%M:%S HKT")

    div_payload = {
        "updatedAtHkt": updated_at,
        "asOfDate": as_of_date,
        "listDate": list_date,
        "totalMainBoard": len(universe),
        "scannedActive": scanned_active,
        "stats": stats,
        "dailyHistory": history,
        "signals": all_signals,
    }
    idx_payload = {
        "updatedAtHkt": updated_at,
        "asOfDate": as_of_date,
        "listDate": list_date,
        "totalMainBoard": len(universe),
        "columns": INDEX_COLUMNS,
        "rows": index_rows,
    }

    OUT_DIV.parent.mkdir(parents=True, exist_ok=True)
    OUT_DIV.write_text(json.dumps(div_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    OUT_IDX.write_text(json.dumps(idx_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    div_kb = OUT_DIV.stat().st_size / 1024.0
    idx_kb = OUT_IDX.stat().st_size / 1024.0
    print(f"[ok] Wrote {OUT_DIV} ({div_kb:.1f} KB, {len(triple_signals)} triple + {len(dbl_top)+len(dbl_bot)} double)")
    print(f"[ok] Wrote {OUT_IDX} ({idx_kb:.1f} KB, {len(index_rows)} Main Board rows)")
    print(f"[ok] Stats: {json.dumps(stats, ensure_ascii=False)} | elapsed={time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
