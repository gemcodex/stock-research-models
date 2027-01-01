"""Official HKEX Southbound Stock Connect Flow & CCASS Shareholding Loader (Pure Stdlib).

Authorized Tier-1 official exchange endpoints ONLY:
  1. ``https://www.hkex.com.hk/eng/csm/DailyStat/data_tab_daily_{YYYYMMDD}e.js``
     (SSE + SZSE Southbound T+0 daily turnover, buy/sell net inflow, Top 10 Active stocks).
  2. ``https://www3.hkexnews.hk/sdw/search/mutualmarket.aspx?t=hk``
     (CCASS Southbound stock-level shareholding & T+2 net shareholding delta).

Includes holiday/half-day carry-over protection so ``prev1dDate`` and ``prev5dDate``
always resolve to strictly distinct settlement snapshots.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import re
import threading
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .data_loader import DEFAULT_CACHE_DIR

HKEX_CSM_DAILY_URL = "https://www.hkex.com.hk/eng/csm/DailyStat/data_tab_daily_{ymd}e.js"
HKEXNEWS_MUTUAL_MARKET_URL = "https://www3.hkexnews.hk/sdw/search/mutualmarket.aspx?t=hk"
_HEADERS = {"User-Agent": "Mozilla/5.0"}
_SAMPLE_CODES = ("00001", "00002", "00003", "00700", "00883", "00939", "01398")


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    try:
        tmp.write_text(encoded, encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def _parse_number(raw: Any) -> float | None:
    if raw is None:
        return None
    txt = str(raw).replace(",", "").strip().rstrip("%")
    if not txt or txt in {"-", "--", "N/A", "n.a."}:
        return None
    try:
        val = float(txt)
        return val
    except ValueError:
        return None


def _parse_int(raw: Any) -> int | None:
    num = _parse_number(raw)
    if num is None:
        return None
    return int(round(num))


def parse_csm_daily_stat_js(js_text: str) -> dict[str, Any] | None:
    """Parse HKEX ``data_tab_daily_{YYYYMMDD}e.js`` text into SSE/SZSE Southbound summary."""
    if not js_text or "[" not in js_text:
        return None
    raw_json = js_text[js_text.index("[") :].strip()
    if raw_json.endswith(";"):
        raw_json = raw_json[:-1].strip()
    try:
        tabs = json.loads(raw_json)
    except ValueError:
        return None
    if not isinstance(tabs, list):
        return None

    date_str = ""
    channels: dict[str, dict[str, float]] = {}
    top_active: dict[str, dict[str, Any]] = {}

    for tab in tabs:
        if not isinstance(tab, dict):
            continue
        mkt = str(tab.get("market") or "")
        if "Southbound" not in mkt:
            continue
        if int(tab.get("tradingDay") or 0) != 1:
            continue
        dt = str(tab.get("date") or "")
        if dt and not date_str:
            date_str = dt
        content = tab.get("content")
        if not isinstance(content, list) or not content:
            continue

        # Table 0: aggregate turnover / buy / sell (already in HKD millions)
        t0 = content[0].get("table") if isinstance(content[0], dict) else None
        if isinstance(t0, dict):
            tr_list = t0.get("tr") or []
            total_to = _parse_number(tr_list[0]["td"][0][0]) if len(tr_list) > 0 else None
            buy_to = _parse_number(tr_list[1]["td"][0][0]) if len(tr_list) > 1 else None
            sell_to = _parse_number(tr_list[2]["td"][0][0]) if len(tr_list) > 2 else None
            if total_to is not None and buy_to is not None and sell_to is not None:
                ch_key = "sse" if "SSE" in mkt else "szse"
                channels[ch_key] = {
                    "totalTurnoverM": round(total_to, 2),
                    "buyTurnoverM": round(buy_to, 2),
                    "sellTurnoverM": round(sell_to, 2),
                    "netInflowM": round(buy_to - sell_to, 2),
                }

        # Table 1: Top 10 most active stocks (raw HKD amounts -> convert to HKD millions)
        if len(content) >= 2 and isinstance(content[1], dict):
            t1 = content[1].get("table") or {}
            for row in t1.get("tr") or []:
                td_outer = row.get("td") if isinstance(row, dict) else None
                if not td_outer or not isinstance(td_outer[0], list) or len(td_outer[0]) < 6:
                    continue
                cols = td_outer[0]
                code_raw = str(cols[1]).strip()
                if not code_raw.isdigit():
                    continue
                code = code_raw.zfill(5)
                name = str(cols[2]).strip()
                buy_hkd = _parse_number(cols[3]) or 0.0
                sell_hkd = _parse_number(cols[4]) or 0.0
                tot_hkd = _parse_number(cols[5]) or (buy_hkd + sell_hkd)
                entry = top_active.setdefault(
                    code,
                    {"code": code, "name": name, "buyM": 0.0, "sellM": 0.0, "totalM": 0.0, "netM": 0.0},
                )
                entry["buyM"] = round(entry["buyM"] + buy_hkd / 1_000_000.0, 2)
                entry["sellM"] = round(entry["sellM"] + sell_hkd / 1_000_000.0, 2)
                entry["totalM"] = round(entry["totalM"] + tot_hkd / 1_000_000.0, 2)
                entry["netM"] = round(entry["buyM"] - entry["sellM"], 2)

    if not channels:
        return None

    sse = channels.get("sse") or {"totalTurnoverM": 0.0, "buyTurnoverM": 0.0, "sellTurnoverM": 0.0, "netInflowM": 0.0}
    szse = channels.get("szse") or {"totalTurnoverM": 0.0, "buyTurnoverM": 0.0, "sellTurnoverM": 0.0, "netInflowM": 0.0}
    total_to = round(sse["totalTurnoverM"] + szse["totalTurnoverM"], 2)
    buy_to = round(sse["buyTurnoverM"] + szse["buyTurnoverM"], 2)
    sell_to = round(sse["sellTurnoverM"] + szse["sellTurnoverM"], 2)
    net_in = round(buy_to - sell_to, 2)

    return {
        "date": date_str,
        "sseNetInflowM": sse["netInflowM"],
        "szseNetInflowM": szse["netInflowM"],
        "totalNetInflowM": net_in,
        "totalTurnoverM": total_to,
        "buyTurnoverM": buy_to,
        "sellTurnoverM": sell_to,
        "topActive": top_active,
    }


def fetch_hkex_southbound_daily_stats(
    as_of_date: str,
    *,
    lookback_days: int = 20,
    cache_dir: str = DEFAULT_CACHE_DIR,
    offline: bool = False,
    refresh: bool = False,
) -> dict[str, Any]:
    """Fetch up to ``lookback_days`` trading days of HKEX official Southbound daily stats."""
    sb_dir = Path(cache_dir) / "southbound"
    try:
        cur_dt = datetime.date.fromisoformat(as_of_date) if as_of_date else datetime.date.today()
    except ValueError:
        cur_dt = datetime.date.today()

    collected: list[dict[str, Any]] = []
    checked = 0
    max_checks = max(45, lookback_days * 3)

    while len(collected) < lookback_days and checked < max_checks:
        if cur_dt.weekday() < 5:
            ymd = cur_dt.strftime("%Y%m%d")
            iso_dt = cur_dt.isoformat()
            cache_path = sb_dir / f"daily_{ymd}.json"
            parsed: dict[str, Any] | None = None

            if not refresh and cache_path.exists():
                try:
                    cached = json.loads(cache_path.read_text(encoding="utf-8"))
                    if isinstance(cached, dict) and cached.get("date"):
                        parsed = cached
                except (OSError, ValueError):
                    parsed = None

            if parsed is None and not offline:
                url = HKEX_CSM_DAILY_URL.format(ymd=ymd)
                try:
                    req = urllib.request.Request(url, headers=_HEADERS)
                    with urllib.request.urlopen(req, timeout=12.0) as resp:
                        js_text = resp.read().decode("utf-8", errors="replace")
                    parsed = parse_csm_daily_stat_js(js_text)
                    if parsed is not None:
                        if not parsed.get("date"):
                            parsed["date"] = iso_dt
                        _atomic_write_json(cache_path, parsed)
                except Exception:
                    parsed = None

            if parsed is not None:
                collected.append(parsed)
        cur_dt -= datetime.timedelta(days=1)
        checked += 1

    if not collected:
        return {
            "status": "unavailable",
            "source": "https://www.hkex.com.hk/eng/csm/DailyStat/",
            "latestDate": "",
            "sseNetInflowM": None,
            "szseNetInflowM": None,
            "totalNetInflowM": None,
            "totalTurnoverM": None,
            "buyTurnoverM": None,
            "sellTurnoverM": None,
            "cum5dNetInflowM": None,
            "cum20dNetInflowM": None,
            "dailyHistory": [],
            "topActive": {},
            "topNetBuy": [],
            "topNetSell": [],
        }

    # Newest first in collected -> sort oldest..newest for dailyHistory
    collected.sort(key=lambda d: d["date"])
    latest = collected[-1]
    cum5 = round(sum(float(d["totalNetInflowM"]) for d in collected[-5:]), 2)
    cum20 = round(sum(float(d["totalNetInflowM"]) for d in collected[-20:]), 2)

    top_active = latest.get("topActive") or {}
    sorted_buy = sorted(
        [v for v in top_active.values() if isinstance(v, dict) and (v.get("netM") or 0) > 0],
        key=lambda x: -float(x["netM"]),
    )[:5]
    sorted_sell = sorted(
        [v for v in top_active.values() if isinstance(v, dict) and (v.get("netM") or 0) < 0],
        key=lambda x: float(x["netM"]),
    )[:5]

    return {
        "status": "ok",
        "source": "https://www.hkex.com.hk/eng/csm/DailyStat/",
        "latestDate": latest["date"],
        "sseNetInflowM": latest["sseNetInflowM"],
        "szseNetInflowM": latest["szseNetInflowM"],
        "totalNetInflowM": latest["totalNetInflowM"],
        "totalTurnoverM": latest["totalTurnoverM"],
        "buyTurnoverM": latest["buyTurnoverM"],
        "sellTurnoverM": latest["sellTurnoverM"],
        "cum5dNetInflowM": cum5,
        "cum20dNetInflowM": cum20,
        "dailyHistory": [
            {
                "date": d["date"],
                "sseNetM": d["sseNetInflowM"],
                "szseNetM": d["szseNetInflowM"],
                "totalNetM": d["totalNetInflowM"],
                "turnoverM": d["totalTurnoverM"],
            }
            for d in collected
        ],
        "topActive": top_active,
        "topNetBuy": sorted_buy,
        "topNetSell": sorted_sell,
    }


def _strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text)).strip()


def parse_mutualmarket_html(html: str) -> dict[str, Any]:
    """Parse HKEXnews ``mutualmarket.aspx?t=hk`` HTML into shareholding dict & form tokens."""
    def _input_val(name: str) -> str:
        m = re.search(rf'name="{re.escape(name)}"[^>]*value="([^"]*)"', html)
        return m.group(1) if m else ""

    m_title = re.search(r"Shareholding Date:\s*([0-9]{4}/[0-9]{2}/[0-9]{2})", html)
    raw_date = m_title.group(1) if m_title else _input_val("txtShareholdingDate")
    iso_date = raw_date.replace("/", "-") if raw_date else ""

    by_code: dict[str, dict[str, Any]] = {}
    for tr_html in re.findall(r"<tr[^>]*>.*?</tr>", html, re.S):
        cells = [_strip_tags(td) for td in re.findall(r"<td[^>]*>(.*?)</td>", tr_html, re.S)]
        if len(cells) < 4:
            continue
        m_code = re.search(r"(\d{1,5})$", cells[0])
        if not m_code:
            continue
        code = m_code.group(1).zfill(5)
        m_shares = re.search(r"([\d,]+)\s*$", cells[2])
        m_pct = re.search(r"([\d.]+)\s*%?\s*$", cells[3])
        shares = _parse_int(m_shares.group(1)) if m_shares else None
        pct = _parse_number(m_pct.group(1)) if m_pct else None
        if shares is not None:
            by_code[code] = {
                "sbShares": shares,
                "sbHoldingPct": round(pct, 2) if pct is not None else None,
            }

    return {
        "date": iso_date,
        "byCode": by_code,
        "form": {
            "__VIEWSTATE": _input_val("__VIEWSTATE"),
            "__VIEWSTATEGENERATOR": _input_val("__VIEWSTATEGENERATOR"),
            "__EVENTVALIDATION": _input_val("__EVENTVALIDATION"),
            "today": _input_val("today"),
        },
    }


def _snapshot_fingerprint(by_code: dict[str, dict[str, Any]]) -> tuple[Any, ...]:
    return tuple(
        (c, (by_code.get(c) or {}).get("sbShares"))
        for c in _SAMPLE_CODES
        if c in by_code
    )


def _post_mutualmarket_date(form: dict[str, str], target_dt: datetime.date) -> dict[str, Any] | None:
    if not form.get("__VIEWSTATE") or not form.get("__VIEWSTATEGENERATOR"):
        return None
    post_data = {
        "__VIEWSTATE": form["__VIEWSTATE"],
        "__VIEWSTATEGENERATOR": form["__VIEWSTATEGENERATOR"],
        "today": form.get("today") or datetime.date.today().strftime("%Y%m%d"),
        "sortBy": "stockcode",
        "sortDirection": "asc",
        "alertMsg": "",
        "txtShareholdingDate": target_dt.strftime("%Y/%m/%d"),
        "btnSearch": "Search",
    }
    if form.get("__EVENTVALIDATION"):
        post_data["__EVENTVALIDATION"] = form["__EVENTVALIDATION"]
    req = urllib.request.Request(
        HKEXNEWS_MUTUAL_MARKET_URL,
        data=urllib.parse.urlencode(post_data).encode("utf-8"),
        headers={**_HEADERS, "Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=20.0) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    parsed = parse_mutualmarket_html(html)
    if not parsed.get("byCode"):
        return None
    return parsed


def fetch_hkexnews_southbound_ccass(
    as_of_date: str,
    *,
    cache_dir: str = DEFAULT_CACHE_DIR,
    offline: bool = False,
    refresh: bool = False,
) -> dict[str, Any]:
    """Fetch CCASS Southbound stock-level shareholding and distinct 1D/5D deltas."""
    sb_dir = Path(cache_dir) / "southbound"
    snapshots: list[dict[str, Any]] = []
    seen_fingerprints: set[tuple[Any, ...]] = set()
    latest_form: dict[str, str] = {}

    if offline:
        # Load any cached ccass_*.json snapshots newest-first
        if sb_dir.exists():
            for p in sorted(sb_dir.glob("ccass_*.json"), reverse=True):
                try:
                    snap = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(snap, dict) and isinstance(snap.get("byCode"), dict) and snap["byCode"]:
                    fp = _snapshot_fingerprint(snap["byCode"])
                    if fp and fp not in seen_fingerprints:
                        seen_fingerprints.add(fp)
                        snapshots.append(snap)
                    if len(snapshots) >= 6:
                        break
    else:
        try:
            req = urllib.request.Request(HKEXNEWS_MUTUAL_MARKET_URL, headers=_HEADERS)
            with urllib.request.urlopen(req, timeout=20.0) as resp:
                seed_html = resp.read().decode("utf-8", errors="replace")
            latest_parsed = parse_mutualmarket_html(seed_html)
            latest_form = latest_parsed.get("form") or {}
            if latest_parsed.get("byCode") and latest_parsed.get("date"):
                dt_str = latest_parsed["date"]
                slim_latest = {"date": dt_str, "byCode": latest_parsed["byCode"]}
                _atomic_write_json(sb_dir / f"ccass_{dt_str.replace('-', '')}.json", slim_latest)
                fp = _snapshot_fingerprint(slim_latest["byCode"])
                seen_fingerprints.add(fp)
                snapshots.append(slim_latest)
        except Exception:
            pass

        if snapshots and latest_form:
            try:
                cur_dt = datetime.date.fromisoformat(snapshots[0]["date"]) - datetime.timedelta(days=1)
            except ValueError:
                cur_dt = datetime.date.today() - datetime.timedelta(days=1)

            checked = 0
            # Collect latest + 5 strictly distinct prior settlement dates (6 total)
            while len(snapshots) < 6 and checked < 20:
                if cur_dt.weekday() < 5:
                    ymd = cur_dt.strftime("%Y%m%d")
                    cache_path = sb_dir / f"ccass_{ymd}.json"
                    snap: dict[str, Any] | None = None
                    if not refresh and cache_path.exists():
                        try:
                            cached = json.loads(cache_path.read_text(encoding="utf-8"))
                            if isinstance(cached, dict) and cached.get("byCode"):
                                snap = cached
                        except (OSError, ValueError):
                            snap = None
                    if snap is None:
                        try:
                            posted = _post_mutualmarket_date(latest_form, cur_dt)
                            if posted and posted.get("byCode"):
                                snap = {"date": posted["date"] or cur_dt.isoformat(), "byCode": posted["byCode"]}
                                _atomic_write_json(cache_path, snap)
                        except Exception:
                            snap = None
                    if snap is not None:
                        fp = _snapshot_fingerprint(snap["byCode"])
                        # Skip holiday/half-day carry-over snapshots identical to a newer date!
                        if fp and fp not in seen_fingerprints:
                            seen_fingerprints.add(fp)
                            snapshots.append(snap)
                cur_dt -= datetime.timedelta(days=1)
                checked += 1

    if not snapshots:
        return {
            "status": "unavailable",
            "source": HKEXNEWS_MUTUAL_MARKET_URL,
            "latestDate": "",
            "prev1dDate": "",
            "prev5dDate": "",
            "eligibleCount": 0,
            "byCode": {},
        }

    # Ensure strictly descending order by date
    snapshots.sort(key=lambda s: str(s.get("date") or ""), reverse=True)
    latest_snap = snapshots[0]
    prev1_snap = snapshots[1] if len(snapshots) >= 2 else None
    prev5_snap = snapshots[5] if len(snapshots) >= 6 else (snapshots[-1] if len(snapshots) >= 2 else None)

    latest_map: dict[str, dict[str, Any]] = latest_snap["byCode"]
    prev1_map: dict[str, dict[str, Any]] = prev1_snap["byCode"] if prev1_snap else {}
    prev5_map: dict[str, dict[str, Any]] = prev5_snap["byCode"] if prev5_snap else {}

    out_by_code: dict[str, dict[str, Any]] = {}
    for code, cur in latest_map.items():
        cur_sh = int(cur["sbShares"])
        p1 = prev1_map.get(code)
        p5 = prev5_map.get(code)
        d1 = (cur_sh - int(p1["sbShares"])) if p1 is not None else None
        d5 = (cur_sh - int(p5["sbShares"])) if p5 is not None else None
        out_by_code[code] = {
            "sbShares": cur_sh,
            "sbHoldingPct": cur.get("sbHoldingPct"),
            "deltaShares1d": d1,
            "deltaShares5d": d5,
        }

    return {
        "status": "ok",
        "source": HKEXNEWS_MUTUAL_MARKET_URL,
        "latestDate": str(latest_snap.get("date") or ""),
        "prev1dDate": str(prev1_snap.get("date") or "") if prev1_snap else "",
        "prev5dDate": str(prev5_snap.get("date") or "") if prev5_snap else "",
        "eligibleCount": len(out_by_code),
        "byCode": out_by_code,
    }
