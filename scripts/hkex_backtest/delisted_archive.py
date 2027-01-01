"""Delisted & Long-Suspended Securities Archive for Survivorship-Bias Mitigation.

Pure Python 3.12 standard library module combining:
  1. Official HKEXnews inactive/delisted registry:
     ``https://www1.hkexnews.hk/ncms/script/eds/inactivestock_sehk_c.json`` (& ``_e.json``).
  2. Reused stock-code collision guard (excludes inactive codes whose 5-digit symbol
     is currently assigned to an active HKEX Main Board issuer, e.g. 00020).
  3. One-time incremental Tencent kline probe (``proxy.finance.qq.com``, ``count=5``)
     capturing real ``lastTradingDate`` and ``lastClose`` (already-probed codes are
     cached in the archive JSON and never re-probed in daily CI).
  4. Append-only daily universe disappearance diff + long-suspended (>=30 days) watch.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import os
from pathlib import Path
import threading
from typing import Any, Sequence
import urllib.request

from .data_loader import DEFAULT_CACHE_DIR, TENCENT_KLINE_URL, parse_kline_payload

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARCHIVE_JSON = REPO_ROOT / "data" / "hkex-delisted-archive.json"

HKEXNEWS_INACTIVE_C_URL = "https://www1.hkexnews.hk/ncms/script/eds/inactivestock_sehk_c.json"
HKEXNEWS_INACTIVE_E_URL = "https://www1.hkexnews.hk/ncms/script/eds/inactivestock_sehk_e.json"
BACKTEST_WINDOW_START = "2018-01-01"
_HEADERS = {"User-Agent": "Mozilla/5.0"}
HKT = datetime.timezone(datetime.timedelta(hours=8))


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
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


def _load_json_optional(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _load_inactive_registry(cache_dir: str, *, offline: bool, refresh: bool = False) -> tuple[list[dict[str, Any]], dict[str, str]]:
    root = Path(cache_dir)
    c_path = root / "hkexnews_inactivestock_c.json"
    e_path = root / "hkexnews_inactivestock_e.json"

    c_data = _load_json_optional(c_path) if not refresh else None
    e_data = _load_json_optional(e_path) if not refresh else None

    if not offline:
        if c_data is None:
            try:
                req = urllib.request.Request(HKEXNEWS_INACTIVE_C_URL, headers=_HEADERS)
                with urllib.request.urlopen(req, timeout=15.0) as resp:
                    raw = resp.read()
                c_data = json.loads(raw.decode("utf-8", errors="replace"))
                c_path.parent.mkdir(parents=True, exist_ok=True)
                c_path.write_bytes(raw)
            except Exception:
                c_data = _load_json_optional(c_path)
        if e_data is None:
            try:
                req = urllib.request.Request(HKEXNEWS_INACTIVE_E_URL, headers=_HEADERS)
                with urllib.request.urlopen(req, timeout=15.0) as resp:
                    raw = resp.read()
                e_data = json.loads(raw.decode("utf-8", errors="replace"))
                e_path.parent.mkdir(parents=True, exist_ok=True)
                e_path.write_bytes(raw)
            except Exception:
                e_data = _load_json_optional(e_path)

    en_best: dict[str, tuple[int, str]] = {}
    if isinstance(e_data, list):
        for item in e_data:
            if isinstance(item, dict) and item.get("c") and item.get("n"):
                code = str(item["c"]).strip().zfill(5)
                iid = int(item.get("i") or 0) if str(item.get("i") or "").isdigit() else 0
                prev = en_best.get(code)
                if prev is None or iid >= prev[0]:
                    en_best[code] = (iid, str(item["n"]).strip())
    en_names: dict[str, str] = {c: name for c, (_, name) in en_best.items()}

    items: list[dict[str, Any]] = c_data if isinstance(c_data, list) else []
    return items, en_names


def _probe_delisted_kline(code: str) -> dict[str, Any]:
    sym = f"hk{code}"
    url = f"{TENCENT_KLINE_URL}?param={sym},day,,,5,qfq"
    now_iso = datetime.datetime.now(HKT).strftime("%Y-%m-%d")
    try:
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        bars = parse_kline_payload(payload, sym)
        if not bars:
            return {
                "hasTencentHistory": False,
                "lastTradingDate": None,
                "lastClose": None,
                "inBacktestWindow": False,
                "probedAt": now_iso,
            }
        last_bar = bars[-1]
        last_dt = last_bar.date
        return {
            "hasTencentHistory": True,
            "lastTradingDate": last_dt,
            "lastClose": round(float(last_bar.close), 4 if last_bar.close < 1.0 else (3 if last_bar.close <= 10.0 else 2)),
            "inBacktestWindow": bool(last_dt >= BACKTEST_WINDOW_START),
            "probedAt": now_iso,
        }
    except Exception:
        return {
            "hasTencentHistory": False,
            "lastTradingDate": None,
            "lastClose": None,
            "inBacktestWindow": False,
            "probedAt": now_iso,
        }


def sync_delisted_archive(
    *,
    active_universe_items: Sequence[dict[str, Any]],
    prev_daily_payload: dict[str, Any] | None = None,
    current_daily_rows: Sequence[dict[str, Any]] | None = None,
    archive_path: str | Path = DEFAULT_ARCHIVE_JSON,
    cache_dir: str = DEFAULT_CACHE_DIR,
    offline: bool = False,
    refresh_registry: bool = False,
    probe_max: int = 1200,
    workers: int = 16,
    as_of_date: str = "",
) -> dict[str, Any]:
    """Incrementally merge HKEXnews delisted registry, daily diffs, and long-suspended watch."""
    out_path = Path(archive_path)
    existing = _load_json_optional(out_path)
    if not isinstance(existing, dict):
        existing = {}

    active_codes = {
        str(item["code"]).strip().zfill(5)
        for item in active_universe_items
        if isinstance(item, dict) and item.get("code")
    }

    # Preserve existing append-only maps
    delisted_map: dict[str, dict[str, Any]] = {}
    for rec in existing.get("delisted") or []:
        if isinstance(rec, dict) and rec.get("code"):
            c = str(rec["code"]).zfill(5)
            delisted_map[c] = dict(rec)

    daily_removed_map: dict[str, dict[str, Any]] = {}
    for rec in existing.get("dailyRemoved") or []:
        if isinstance(rec, dict) and rec.get("code"):
            c = str(rec["code"]).zfill(5)
            daily_removed_map[c] = dict(rec)

    reused_codes_set: set[str] = {str(c).zfill(5) for c in (existing.get("reusedCodes") or [])}

    # 1. Merge official HKEXnews inactive stock registry (latest issuer id wins on duplicate code)
    registry_items, en_names = _load_inactive_registry(cache_dir, offline=offline, refresh=refresh_registry)
    latest_by_code: dict[str, tuple[int, dict[str, Any]]] = {}
    for item in registry_items:
        if not isinstance(item, dict):
            continue
        code_raw = str(item.get("c") or "").strip()
        if not code_raw.isdigit() or len(code_raw) != 5:
            continue
        code_num = int(code_raw)
        if code_num < 1 or code_num >= 10_000 or (8000 <= code_num < 9000):
            continue
        code = code_raw.zfill(5)
        iid = int(item.get("i") or 0) if str(item.get("i") or "").isdigit() else 0
        prev = latest_by_code.get(code)
        if prev is None or iid >= prev[0]:
            latest_by_code[code] = (iid, item)

    # Drop any legacy GEM 08xxx records so archive aligns strictly with Main Board universe
    for code in list(delisted_map.keys()):
        if code.isdigit() and 8000 <= int(code) < 9000:
            del delisted_map[code]

    for code, (_, item) in sorted(latest_by_code.items()):
        name_zh = str(item.get("n") or code).strip()
        name_en = en_names.get(code)

        if code in active_codes:
            reused_codes_set.add(code)
            # Never store an active code collision as a probeable delisted entry
            if code in delisted_map:
                delisted_map[code]["reusedByActive"] = True
                delisted_map[code]["inBacktestWindow"] = False
            continue

        rec = delisted_map.get(code)
        if rec is None:
            delisted_map[code] = {
                "code": code,
                "nameZh": name_zh,
                "nameEn": name_en,
                "source": "hkexnews_inactivestock",
                "reusedByActive": False,
                "hasTencentHistory": None,
                "lastTradingDate": None,
                "lastClose": None,
                "inBacktestWindow": False,
                "probedAt": None,
            }
        else:
            if name_zh:
                rec["nameZh"] = name_zh
            if name_en:
                rec["nameEn"] = name_en
            rec["reusedByActive"] = False

    # Reconcile any previously recorded code that has since become active
    for code in list(delisted_map.keys()):
        if code in active_codes:
            reused_codes_set.add(code)
            delisted_map[code]["reusedByActive"] = True
            delisted_map[code]["inBacktestWindow"] = False

    # 2. One-time Tencent kline probe for unprobed non-reused codes (skip in offline mode)
    if not offline and probe_max > 0:
        to_probe = [
            code
            for code, rec in sorted(delisted_map.items())
            if not rec.get("reusedByActive") and not rec.get("probedAt")
        ][:probe_max]
        if to_probe:
            max_w = max(1, min(int(workers), 20))
            with ThreadPoolExecutor(max_workers=max_w) as pool:
                futs = {pool.submit(_probe_delisted_kline, code): code for code in to_probe}
                for fut in as_completed(futs):
                    code = futs[fut]
                    probe_res = fut.result()
                    delisted_map[code].update(probe_res)

    # 3. Daily universe disappearance diff (append-only)
    diff_date = as_of_date or datetime.datetime.now(HKT).strftime("%Y-%m-%d")
    if isinstance(prev_daily_payload, dict) and isinstance(prev_daily_payload.get("stocks"), list):
        for s in prev_daily_payload["stocks"]:
            if not isinstance(s, dict) or not s.get("code"):
                continue
            code = str(s["code"]).zfill(5)
            if code in active_codes or code in daily_removed_map:
                continue
            daily_removed_map[code] = {
                "code": code,
                "firstMissingDate": diff_date,
                "lastKnownName": s.get("name") or code,
                "lastKnownClose": s.get("rawClose"),
                "lastAsOfDate": s.get("asOfDate"),
                "lastAvgTo20M": s.get("avgTo20M"),
                "lastSparkline60d": (s.get("sparkline60d") or [])[-60:],
            }

    # 4. Long-suspended active-list watch (>= 30 stale days)
    long_suspended: list[dict[str, Any]] = []
    if current_daily_rows:
        for s in current_daily_rows:
            if not isinstance(s, dict):
                continue
            if s.get("isStale") and isinstance(s.get("staleDays"), (int, float)) and s["staleDays"] >= 30:
                long_suspended.append(
                    {
                        "code": str(s.get("code") or "").zfill(5),
                        "name": s.get("name") or "",
                        "lastTradingDate": s.get("asOfDate") or "",
                        "staleDays": int(s["staleDays"]),
                        "lastClose": s.get("rawClose"),
                        "avgTo20M": s.get("avgTo20M"),
                    }
                )
        long_suspended.sort(key=lambda x: (-x["staleDays"], x["code"]))

    # Keep only non-reused records in primary delisted array (reused codes listed separately)
    delisted_list = [
        rec for _, rec in sorted(delisted_map.items()) if not rec.get("reusedByActive")
    ]
    reused_list = sorted(reused_codes_set)
    daily_removed_list = [rec for _, rec in sorted(daily_removed_map.items())]

    with_history_cnt = sum(1 for r in delisted_list if r.get("hasTencentHistory") is True)
    in_window_cnt = sum(1 for r in delisted_list if r.get("inBacktestWindow") is True)

    payload: dict[str, Any] = {
        "meta": {
            "schemaVersion": "1.0.0",
            "updatedAtHkt": datetime.datetime.now(HKT).strftime("%Y-%m-%d %H:%M HKT"),
            "registrySource": HKEXNEWS_INACTIVE_C_URL,
            "klineSource": TENCENT_KLINE_URL,
            "backtestWindowStart": BACKTEST_WINDOW_START,
            "totalRegistryDelisted": len(delisted_list),
            "reusedCodeCount": len(reused_list),
            "withTencentHistoryCount": with_history_cnt,
            "inBacktestWindowCount": in_window_cnt,
            "dailyRemovedCount": len(daily_removed_list),
            "longSuspendedCount": len(long_suspended),
        },
        "reusedCodes": reused_list,
        "delisted": delisted_list,
        "dailyRemoved": daily_removed_list,
        "longSuspendedWatch": long_suspended,
    }
    _atomic_write_json(out_path, payload)
    return payload
