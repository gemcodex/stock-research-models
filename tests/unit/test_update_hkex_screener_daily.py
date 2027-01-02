"""Unit and integration tests for scripts/update_hkex_screener_daily.py."""

from __future__ import annotations

import ast
import datetime
import json
import math
from pathlib import Path
import sys
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from hkex_backtest.data_loader import TENCENT_KLINE_URL
from hkex_backtest.microstructure import get_tick_size_2026, snap_to_tick_2026
from hkex_backtest.strategies import STRATEGY_REGISTRY
import update_hkex_screener_daily as daily

REQUIRED_META_KEYS = {
    "schemaVersion",
    "asOfDate",
    "generatedAtHkt",
    "listDate",
    "dataSource",
    "totalMainBoard",
    "totalMainboardActive",
    "staleCount",
    "sub1HkdCount",
    "liquid10mCount",
    "southboundEligibleCount",
    "delistedArchiveCount",
    "backtestVerifiedTriggerCount",
    "exploratoryIlliquidTriggerCount",
    "minAvgTurnover20dHkd",
    "minPriceHkd",
    "priceFloorRemoved",
}

REQUIRED_STOCK_KEYS = {
    "code",
    "name",
    "category",
    "asOfDate",
    "rawClose",
    "chg1dPct",
    "chg20dPct",
    "priceTier",
    "avgTurnover20dHkd",
    "avgTo20M",
    "laggedAvgTo20M",
    "backtestVerifiedLiquidity",
    "liquidityTier",
    "lot",
    "lotEntryCostHkd",
    "tickSize",
    "tickSizePct",
    "estRoundTripBps",
    "shortSell",
    "sbEligible",
    "sbHoldingPct",
    "sbNetInflow1dM",
    "sbNetInflow5dM",
    "sbTopActiveNetM",
    "mcapYi",
    "mcapTier",
    "pe",
    "pb",
    "divYield",
    "isStale",
    "staleDays",
    "rsi6",
    "rsi14",
    "weeklyRsi14",
    "ema10",
    "ema20",
    "sma50",
    "sma200",
    "atr14",
    "bbWidthPctile",
    "rs60dVsHsi",
    "volRatio20",
    "trendAligned",
    "bbSqueeze",
    "donchian55High",
    "pocketPivot",
    "obv60dHigh",
    "weeklyBull",
    "triggeredStrategies",
    "triggeredFamilies",
    "rsiDivSignal",
    "topDivWarning",
    "bottomDivSignal",
    "rsiDivGrade",
    "modelLink",
    "suggestedEntry",
    "atrStop",
    "targets1to3R",
    "antiChaseFlag",
    "distFromTriggerAtr",
    "sparkline60d",
}

VALID_STRATEGY_IDS = {spec.id for spec in STRATEGY_REGISTRY}
VALID_FAMILIES = {f"F{i}" for i in range(1, 8)}


def _trading_dates(count: int, end: datetime.date = datetime.date(2026, 12, 31)) -> list[str]:
    dates: list[str] = []
    cur = end
    while len(dates) < count:
        if cur.weekday() < 5:
            dates.append(cur.isoformat())
        cur -= datetime.timedelta(days=1)
    dates.reverse()
    return dates


def _write_kline(cache_dir: Path, symbol: str, rows: list[list]) -> None:
    kdir = cache_dir / "klines"
    kdir.mkdir(parents=True, exist_ok=True)
    payload = {"code": 0, "msg": "", "data": {symbol: {"day": rows}}}
    (kdir / f"{symbol}_2000.json").write_text(json.dumps(payload), encoding="utf-8")


def _make_series(
    dates: list[str],
    closes: list[float],
    *,
    volume: float = 1_000_000.0,
    amount_10k: float = 1500.0,
    spread_pct: float = 0.01,
) -> list[list]:
    rows: list[list] = []
    for dt, c in zip(dates, closes):
        o = c * (1.0 - spread_pct * 0.2)
        h = c * (1.0 + spread_pct)
        l = max(0.001, c * (1.0 - spread_pct))
        rows.append([dt, f"{o:.6f}", f"{c:.6f}", f"{h:.6f}", f"{l:.6f}", f"{volume:.0f}", {}, "1.0", f"{amount_10k:.2f}"])
    return rows


def test_stdlib_only_imports() -> None:
    source = (SCRIPTS_DIR / "update_hkex_screener_daily.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    banned = {"numpy", "pandas", "scipy", "requests", "openpyxl", "httpx", "aiohttp"}
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not (imported & banned), f"Forbidden third-party imports found: {imported & banned}"


def test_authorized_endpoint_only_in_script_and_workflow() -> None:
    script_text = (SCRIPTS_DIR / "update_hkex_screener_daily.py").read_text(encoding="utf-8")
    wf_text = (REPO_ROOT / ".github" / "workflows" / "update-hkex-screener.yml").read_text(encoding="utf-8")
    assert TENCENT_KLINE_URL in script_text
    assert TENCENT_KLINE_URL in wf_text
    assert "ifzq.gtimg.cn" not in script_text
    assert "ifzq.gtimg.cn" not in wf_text


def test_offline_requires_universe_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        daily.build_daily_screener(
            cache_dir=str(tmp_path / "empty_cache"),
            out_path=tmp_path / "out.json",
            offline=True,
            summary_json=None,
            rsi_div_json=None,
            mainboard_index_json=None,
            tech_screener_json=None,
        )


def test_offline_synthetic_pipeline_2a_merge_tiers_and_regime_gating(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Block any network access in offline mode.
    def _deny_urlopen(*args, **kwargs):
        raise AssertionError("Network access attempted during --offline run")

    monkeypatch.setattr(urllib.request, "urlopen", _deny_urlopen)

    dates = _trading_dates(260)
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    # Bear-regime HSI series (falling steadily below SMA50 and SMA200)
    hsi_closes = [26000.0 - i * 18.0 for i in range(260)]
    hstech_closes = [4800.0 - i * 4.0 for i in range(260)]
    _write_kline(cache_dir, "hkHSI", _make_series(dates, hsi_closes, volume=1e9, amount_10k=1e7))
    _write_kline(cache_dir, "hkHSTECH", _make_series(dates, hstech_closes, volume=1e8, amount_10k=1e6))

    # 1) Sub-1 HKD active liquid stock with Donchian 55 breakout on final bar
    sub1_closes = [0.20 + i * 0.0005 for i in range(259)] + [0.4234]
    _write_kline(cache_dir, "hk00380", _make_series(dates, sub1_closes, volume=5e7, amount_10k=1200.0))

    # 2) Sub-0.25 HKD active mid-liquidity stock (4dp precision test)
    sub025_closes = [0.1234 + (0.0002 if i % 2 == 0 else -0.0001) for i in range(259)] + [0.1237]
    _write_kline(cache_dir, "hk00088", _make_series(dates, sub025_closes, volume=3e7, amount_10k=350.0))

    # 3) Large-cap >= 20 HKD active core-liquidity stock (2dp rounding)
    lc_closes = [90.0 + i * 0.1 for i in range(259)] + [125.678]
    _write_kline(cache_dir, "hk00700", _make_series(dates, lc_closes, volume=1e7, amount_10k=50000.0))

    # 4) Stale stock (stopped 20 bars ago)
    stale_rows = _make_series(dates[:-20], [2.5] * 240, volume=1e6, amount_10k=50.0)
    _write_kline(cache_dir, "hk00999", stale_rows)

    # 5) Zero-volume tail suspended stock (still emits dates up to latest, volume=0 for last 25 bars)
    zvol_rows = _make_series(dates[:-25], [6.5] * 235, volume=1e6, amount_10k=80.0) + _make_series(
        dates[-25:], [6.5] * 25, volume=0.0, amount_10k=0.0
    )
    _write_kline(cache_dir, "hk01111", zvol_rows)

    # 6) Minimum HKEX price edge case (0.01 HKD)
    penny_rows = _make_series(dates, [0.01] * 260, volume=1e6, amount_10k=1.0, spread_pct=0.0)
    _write_kline(cache_dir, "hk02222", penny_rows)

    # 7) Extended breakout stock for antiChaseFlag (> 1.5 ATR above Donchian/EMA20 trigger)
    chase_closes = [10.0] * 258 + [10.0, 15.0]
    _write_kline(cache_dir, "hk03333", _make_series(dates, chase_closes, volume=5e6, amount_10k=2500.0, spread_pct=0.005))

    universe = {
        "listDate": "31/12/2026",
        "count": 7,
        "items": [
            {"code": "00380", "name": "SubOneBreak", "category": "EQ", "lot": 2000, "shortSell": True, "mcapYi": 150.0, "pe": 8.5, "pb": 0.9, "divYield": 3.2},
            {"code": "00088", "name": "MicroPenny", "category": "EQ", "lot": 10000, "shortSell": False, "mcapYi": 5.0, "pe": None, "pb": 0.4, "divYield": 0.0},
            {"code": "00700", "name": "TencentMock", "category": "EQ", "lot": 100, "shortSell": True, "mcapYi": 35000.0, "pe": 20.1, "pb": 3.8, "divYield": 1.1},
            {"code": "00999", "name": "StaleDate", "category": "EQ", "lot": 1000, "shortSell": False, "mcapYi": None, "pe": None, "pb": None, "divYield": None},
            {"code": "01111", "name": "ZeroVolTail", "category": "REIT", "lot": 500, "shortSell": False, "mcapYi": 20.0, "pe": 12.0, "pb": 0.7, "divYield": 7.5},
            {"code": "02222", "name": "OneCent", "category": "EQ", "lot": 20000, "shortSell": False, "mcapYi": 1.2, "pe": None, "pb": 0.1, "divYield": None},
            {"code": "03333", "name": "AntiChase", "category": "EQ", "lot": 500, "shortSell": True, "mcapYi": 80.0, "pe": 15.0, "pb": 2.0, "divYield": 2.0},
        ],
    }
    (cache_dir / "hkex_universe.json").write_text(json.dumps(universe), encoding="utf-8")

    summary_path = tmp_path / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "strategies": [
                    {"id": "F1b_MINERVINI_S2_RG", "promotionStatus": "watch", "regimeGated": True},
                    {"id": "F1b_MINERVINI_S2", "promotionStatus": "watch", "regimeGated": False},
                    {"id": "F2b_DONCHIAN_55", "promotionStatus": "watch", "regimeGated": False},
                    {"id": "F4a_RSI_DIV_V2", "promotionStatus": "ineffective", "regimeGated": False},
                ]
            }
        ),
        encoding="utf-8",
    )

    rsi_div_path = tmp_path / "rsi_div.json"
    rsi_div_path.write_text(
        json.dumps(
            {
                "listDate": "31/12/2026",
                "signals": [
                    {"code": "00380", "pattern": "double_top", "direction": "bearish", "tf": "day", "status": "forming", "grade": "B", "divScore": 65, "confirmed3": False, "entryZone": "early"},
                    {"code": "00380", "pattern": "triple_bottom", "direction": "bullish", "tf": "week", "status": "confirmed", "grade": "S", "divScore": 92, "confirmed3": True, "entryZone": "sweet_spot"},
                    {"code": "00700", "pattern": "triple_top", "direction": "bearish", "tf": "day", "status": "confirmed", "grade": "A", "divScore": 80, "confirmed3": True, "entryZone": "breakdown"},
                ],
            }
        ),
        encoding="utf-8",
    )

    idx_path = tmp_path / "mainboard_idx.json"
    idx_path.write_text(
        json.dumps(
            {
                "columns": ["code", "name", "modelLink"],
                "rows": [["00700", "TencentMock", "../models/tencent.html"]],
            }
        ),
        encoding="utf-8",
    )

    ts_path = tmp_path / "tech_screener.json"
    ts_path.write_text(
        json.dumps(
            {
                "stocks": [
                    {"id": "00380.HK", "qt": "hk00380", "market": "HK", "modelLink": "../value/sub1.html"},
                    {"id": "00700.HK", "qt": "hk00700", "market": "HK", "modelLink": "../should-not-override.html"},
                    {"id": "AAPL", "qt": "usAAPL", "market": "US", "modelLink": "../us/aapl.html"},
                ]
            }
        ),
        encoding="utf-8",
    )

    out_path = tmp_path / "hkex-screener-daily.json"
    payload = daily.build_daily_screener(
        cache_dir=str(cache_dir),
        out_path=out_path,
        offline=True,
        summary_json=summary_path,
        rsi_div_json=rsi_div_path,
        mainboard_index_json=idx_path,
        tech_screener_json=ts_path,
    )

    assert out_path.exists()
    raw_out = out_path.read_text(encoding="utf-8")
    parsed = json.loads(raw_out, parse_constant=lambda c: (_ for _ in ()).throw(AssertionError(f"Bad const {c}")))

    # Meta invariants
    meta = parsed["meta"]
    assert REQUIRED_META_KEYS.issubset(meta.keys())
    assert meta["dataSource"] == TENCENT_KLINE_URL
    assert meta["minAvgTurnover20dHkd"] == 10_000_000
    assert meta["minPriceHkd"] is None
    assert meta["priceFloorRemoved"] is True
    assert meta["totalMainBoard"] == 7
    assert meta["totalMainboardActive"] == 5
    assert meta["staleCount"] == 2
    assert meta["sub1HkdCount"] == 3  # 00380, 00088, 02222
    assert meta["liquid10mCount"] == 3  # 00380 (12M), 00700 (500M), 03333 (25M)

    # Regime section aligned with bear market
    regime = parsed["regime"]
    assert regime["regime"] == "bear"
    assert regime["recommendedActiveStrategies"] == ["F1b_MINERVINI_S2", "F2b_DONCHIAN_55"]
    assert set(regime["hsi"].keys()) >= {"latestDate", "close", "sma50", "sma200", "ret60d"}
    assert set(regime["hstech"].keys()) >= {"latestDate", "close", "sma50", "sma200", "ret60d"}

    by_code = {row["code"]: row for row in parsed["stocks"]}
    assert set(by_code.keys()) == {"00380", "00088", "00700", "00999", "01111", "02222", "03333"}
    for row in parsed["stocks"]:
        assert REQUIRED_STOCK_KEYS.issubset(row.keys())

    # Sub-1 HKD precision & Donchian 55 breakout with bear-regime RG suppression
    s380 = by_code["00380"]
    assert s380["rawClose"] == 0.4234
    assert s380["priceTier"] == "lt_1_hkd"
    assert s380["liquidityTier"] == "core_10m"
    assert s380["mcapTier"] == "mid_cap"
    assert s380["tickSize"] == get_tick_size_2026(0.4234)
    assert s380["donchian55High"] is True
    assert "F2b_DONCHIAN_55" in s380["triggeredStrategies"]
    assert "F2b_DONCHIAN_55_RG" not in s380["triggeredStrategies"]
    assert "F2" in s380["triggeredFamilies"]
    assert s380["rsiDivGrade"] == "S"
    assert s380["topDivWarning"] is True
    assert s380["bottomDivSignal"] is True
    assert s380["rsiDivSignal"]["count"] == 2
    assert s380["modelLink"] == "../value/sub1.html"
    assert len(s380["sparkline60d"]) == 60
    assert s380["sparkline60d"][-1] == 0.4234
    assert s380["suggestedEntry"] == snap_to_tick_2026(0.4234)
    assert s380["atrStop"] < s380["suggestedEntry"]
    assert len(s380["targets1to3R"]) == 3
    assert s380["targets1to3R"][0] > s380["suggestedEntry"]

    # Sub-0.25 HKD mid-liquidity stock
    s088 = by_code["00088"]
    assert s088["rawClose"] == 0.1237
    assert s088["priceTier"] == "lt_1_hkd"
    assert s088["liquidityTier"] == "mid_2m"
    assert s088["tickSize"] == 0.001
    assert s088["mcapTier"] == "small_cap"

    # Large-cap 2dp rounding & mainboard-index modelLink precedence
    s700 = by_code["00700"]
    assert s700["rawClose"] == 125.68
    assert s700["priceTier"] == "gte_20_hkd"
    assert s700["mcapTier"] == "large_cap"
    assert s700["modelLink"] == "../models/tencent.html"
    assert s700["topDivWarning"] is True
    assert s700["bottomDivSignal"] is False
    assert s700["rsiDivGrade"] == "A"

    # Stale & zero-vol-tail stocks sorted last with empty triggers
    assert by_code["00999"]["isStale"] is True
    assert by_code["00999"]["staleDays"] >= 20
    assert by_code["00999"]["triggeredStrategies"] == []
    assert by_code["01111"]["isStale"] is True
    assert by_code["01111"]["staleDays"] >= 25
    assert by_code["01111"]["triggeredStrategies"] == []
    assert parsed["stocks"][-1]["isStale"] is True
    assert parsed["stocks"][-2]["isStale"] is True

    # Minimum price 0.01 HKD edge case: never emit stop >= entry
    s2222 = by_code["02222"]
    assert s2222["rawClose"] == 0.01
    assert s2222["suggestedEntry"] == 0.01
    assert s2222["atrStop"] is None
    assert s2222["targets1to3R"] == []

    # Anti-chase trigger (> 1.5 ATR extension)
    s3333 = by_code["03333"]
    assert s3333["distFromTriggerAtr"] is not None and s3333["distFromTriggerAtr"] > 1.5
    assert s3333["antiChaseFlag"] is True


def test_validate_daily_payload_rejects_bad_data() -> None:
    base = {
        "meta": {
            "dataSource": TENCENT_KLINE_URL,
            "minPriceHkd": None,
            "priceFloorRemoved": True,
            "minAvgTurnover20dHkd": 10_000_000,
            "totalMainBoard": 1,
            "totalMainboardActive": 1,
            "staleCount": 0,
            "sub1HkdCount": 1,
        },
        "regime": {"regime": "bear"},
        "stocks": [{"code": "00380"}],
    }
    daily.validate_daily_payload(base)

    # Reject NaN
    nan_bad = json.loads(json.dumps(base))
    nan_bad["stocks"][0]["rawClose"] = float("nan")
    with pytest.raises(ValueError):
        daily.validate_daily_payload(nan_bad)

    # Reject 2A regression
    floor_bad = json.loads(json.dumps(base))
    floor_bad["meta"]["minPriceHkd"] = 1.0
    with pytest.raises(ValueError, match="2A violation"):
        daily.validate_daily_payload(floor_bad)

    removed_bad = json.loads(json.dumps(base))
    removed_bad["meta"]["priceFloorRemoved"] = False
    with pytest.raises(ValueError, match="2A violation"):
        daily.validate_daily_payload(removed_bad)

    # Reject threshold gates
    with pytest.raises(ValueError, match="totalMainboardActive"):
        daily.validate_daily_payload(base, min_active=2000)
    with pytest.raises(ValueError, match="sub1HkdCount"):
        daily.validate_daily_payload(base, min_sub1=500)


def test_generated_daily_json_contract() -> None:
    out_path = REPO_ROOT / "data" / "hkex-screener-daily.json"
    if not out_path.exists():
        pytest.skip("data/hkex-screener-daily.json not generated yet")

    def _reject_const(tok: str):
        raise AssertionError(f"Non-RFC-8259 constant in output JSON: {tok}")

    raw_text = out_path.read_text(encoding="utf-8")
    data = json.loads(raw_text, parse_constant=_reject_const)

    meta = data["meta"]
    assert REQUIRED_META_KEYS.issubset(meta.keys())
    assert meta["schemaVersion"] == "1.1.0"
    assert meta["dataSource"] == TENCENT_KLINE_URL
    assert meta["minAvgTurnover20dHkd"] == 10_000_000
    assert meta["minPriceHkd"] is None
    assert meta["priceFloorRemoved"] is True
    assert meta["totalMainboardActive"] > 2000
    assert meta["sub1HkdCount"] > 500
    assert meta["totalMainboardActive"] + meta["staleCount"] == meta["totalMainBoard"]
    assert len(data["stocks"]) == meta["totalMainBoard"]

    # Alignment with backtest summary currentRegime
    summary_path = REPO_ROOT / "data" / "hkex-backtest-summary.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        cur = summary["currentRegime"]
        assert data["regime"]["regime"] == cur["regime"]
        assert data["regime"]["hsi"]["latestDate"] == cur["hsi"]["latestDate"]
        assert data["regime"]["hstech"]["latestDate"] == cur["hstech"]["latestDate"]
        assert data["regime"]["recommendedActiveStrategies"] == cur["recommendedActiveStrategies"]

    # Spot-check key HKEX equities + sub-1 HKD names
    by_code = {row["code"]: row for row in data["stocks"]}
    for code in ("00700", "00883", "01211", "00941", "03800", "00604", "00020"):
        assert code in by_code, f"Missing expected stock {code}"
        row = by_code[code]
        assert REQUIRED_STOCK_KEYS.issubset(row.keys())
        assert row["rawClose"] is not None and row["rawClose"] > 0
        assert len(row["sparkline60d"]) > 0
        if row["rawClose"] < 1.0:
            assert row["priceTier"] == "lt_1_hkd"

    # Full-array schema, strategy ID, finiteness & sort order checks
    prev_sort_key = None
    for row in data["stocks"]:
        assert set(row.keys()) == REQUIRED_STOCK_KEYS
        assert row["priceTier"] in {"lt_1_hkd", "1_to_5_hkd", "5_to_20_hkd", "gte_20_hkd"}
        assert row["liquidityTier"] in {"core_10m", "mid_2m", "low_liq"}
        assert row["mcapTier"] in {"large_cap", "mid_cap", "small_cap", "unknown"}
        for sid in row["triggeredStrategies"]:
            assert sid in VALID_STRATEGY_IDS
        for fam in row["triggeredFamilies"]:
            assert fam in VALID_FAMILIES
        if row["isStale"]:
            assert row["triggeredStrategies"] == []
        if row["atrStop"] is not None and row["suggestedEntry"] is not None:
            assert row["atrStop"] < row["suggestedEntry"]
            assert len(row["targets1to3R"]) == 3
            assert row["targets1to3R"][0] > row["suggestedEntry"]
        for k, v in row.items():
            if isinstance(v, float):
                assert math.isfinite(v), f"Non-finite value in {row['code']}.{k}"
        cur_key = (
            1 if row["isStale"] else 0,
            -len(row["triggeredStrategies"]),
            -(row["avgTurnover20dHkd"] or 0.0),
            row["code"],
        )
        if prev_sort_key is not None:
            assert prev_sort_key <= cur_key, f"Sort order violated at {row['code']}: {prev_sort_key} > {cur_key}"
        prev_sort_key = cur_key


def test_workflow_file_requirements() -> None:
    wf_path = REPO_ROOT / ".github" / "workflows" / "update-hkex-screener.yml"
    assert wf_path.exists()
    txt = wf_path.read_text(encoding="utf-8")
    assert "15 10 * * 1-5" in txt
    assert "workflow_dispatch" in txt
    assert "python-version: '3.12'" in txt
    assert "timeout-minutes: 30" in txt
    assert "--count 420" in txt
    assert "git pull --rebase --autostash origin main" in txt
    assert "pip install" not in txt
    assert "totalMainboardActive" in txt
    assert "sub1HkdCount" in txt
    assert "minPriceHkd" in txt
    assert "priceFloorRemoved" in txt
    assert "data/hkex-screener-daily.json" in txt

    v2_wf_path = REPO_ROOT / "docs" / "workflow-v2-node24.yml"
    assert v2_wf_path.exists()
    v2_txt = v2_wf_path.read_text(encoding="utf-8")
    assert "actions/checkout@v7" in v2_txt
    assert "actions/setup-python@v7" in v2_txt
    assert "python-version: '3.12'" in v2_txt
    assert "timeout-minutes: 30" in v2_txt
    assert "--count 420" in v2_txt
    assert "--archive-out data/hkex-delisted-archive.json" in v2_txt
    assert "data/hkex-delisted-archive.json" in v2_txt
    assert "git pull --rebase --autostash origin main" in v2_txt
    assert "pip install" not in v2_txt
    assert TENCENT_KLINE_URL in v2_txt
    assert "ifzq.gtimg.cn" not in v2_txt


def test_count_420_cache_loading_and_invariants(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache_420"
    kdir = cache_dir / "klines"
    kdir.mkdir(parents=True, exist_ok=True)
    dates = _trading_dates(420)
    closes_idx = [20000.0 + i * 5.0 for i in range(420)]
    closes_sub1 = [0.35 + (i % 7) * 0.004 for i in range(420)]
    closes_ge1 = [25.0 + i * 0.05 for i in range(420)]

    def _write_kline_count(symbol: str, rows: list[list], cnt: int = 420) -> None:
        payload = {"code": 0, "msg": "", "data": {symbol: {"day": rows}}}
        (kdir / f"{symbol}_{cnt}.json").write_text(json.dumps(payload), encoding="utf-8")

    for bm in ("hkHSI", "hkHSTECH", "hkHSCEI", "hk02800", "hk03033"):
        _write_kline_count(bm, _make_series(dates, closes_idx, volume=10_000_000.0, amount_10k=100_000.0))
    _write_kline_count("hk03800", _make_series(dates, closes_sub1, volume=5_000_000.0, amount_10k=1800.0))
    _write_kline_count("hk00700", _make_series(dates, closes_ge1, volume=2_000_000.0, amount_10k=5000.0))
    # Also verify fallback to *_2000.json when *_420.json is absent
    _write_kline_count("hk00005", _make_series(dates, closes_ge1, volume=1_500_000.0, amount_10k=4000.0), cnt=2000)

    universe = {
        "listDate": "31/12/2026",
        "items": [
            {"code": "03800", "name": "協鑫科技", "category": "EQ", "lot": 1000, "shortSell": True},
            {"code": "00700", "name": "騰訊控股", "category": "EQ", "lot": 100, "shortSell": True},
            {"code": "00005", "name": "匯豐控股", "category": "EQ", "lot": 400, "shortSell": True},
        ],
    }
    (cache_dir / "hkex_universe.json").write_text(json.dumps(universe, ensure_ascii=False), encoding="utf-8")

    out_path = tmp_path / "daily_420.json"
    rc = daily.main([
        "--cache-dir", str(cache_dir),
        "--out", str(out_path),
        "--count", "420",
        "--offline",
        "--summary-json", str(tmp_path / "missing_summary.json"),
        "--rsi-div-json", str(tmp_path / "missing_rsi.json"),
        "--mainboard-index-json", str(tmp_path / "missing_idx.json"),
        "--tech-screener-json", str(tmp_path / "missing_tech.json"),
    ])
    assert rc == 0
    data = json.loads(out_path.read_text(encoding="utf-8"), parse_constant=lambda t: (_ for _ in ()).throw(ValueError(t)))
    assert set(data["meta"].keys()) == REQUIRED_META_KEYS
    assert data["meta"]["totalMainBoard"] == 3
    assert data["meta"]["totalMainboardActive"] == 3
    assert data["meta"]["sub1HkdCount"] == 1
    assert data["meta"]["minPriceHkd"] is None
    assert data["meta"]["priceFloorRemoved"] is True
    by_code = {r["code"]: r for r in data["stocks"]}
    assert set(by_code.keys()) == {"03800", "00700", "00005"}
    for r in data["stocks"]:
        assert set(r.keys()) == REQUIRED_STOCK_KEYS
        assert r["rawClose"] is not None and r["rawClose"] > 0


def test_round_price_half_cent_precision() -> None:
    assert daily._round_price(0.1234) == 0.1234
    assert daily._round_price(0.385) == 0.385
    assert daily._round_price(1.005) == 1.005
    assert daily._round_price(2.065) == 2.065
    assert daily._round_price(7.405) == 7.405
    assert daily._round_price(9.015) == 9.015
    assert daily._round_price(10.0) == 10.0
    assert daily._round_price(10.014) == 10.01
    assert daily._round_price(125.678) == 125.68


def test_southbound_parsers_and_carryover_guard(tmp_path: Path) -> None:
    from hkex_backtest import southbound as sb

    js_sample = "tabData = " + json.dumps([
        {
            "market": "SSE Southbound",
            "tradingDay": 1,
            "date": "2026-12-31",
            "content": [
                {"table": {"tr": [{"td": [["12,345.67"]]}, {"td": [["7,000.00"]]}, {"td": [["5,345.67"]]}]}},
                {"table": {"tr": [{"td": [["1", "700", "TENCENT", "1,200,000,000", "800,000,000", "2,000,000,000"]]}]}},
            ],
        },
        {
            "market": "SZSE Southbound",
            "tradingDay": 1,
            "date": "2026-12-31",
            "content": [
                {"table": {"tr": [{"td": [["8,000.00"]]}, {"td": [["4,500.00"]]}, {"td": [["3,500.00"]]}]}},
                {"table": {"tr": [{"td": [["1", "700", "TENCENT", "300,000,000", "500,000,000", "800,000,000"]]}]}},
            ],
        },
    ]) + ";"
    parsed_js = sb.parse_csm_daily_stat_js(js_sample)
    assert parsed_js is not None
    assert parsed_js["date"] == "2026-12-31"
    assert parsed_js["sseNetInflowM"] == 1654.33
    assert parsed_js["szseNetInflowM"] == 1000.0
    assert parsed_js["totalNetInflowM"] == 2654.33
    assert parsed_js["topActive"]["00700"]["netM"] == 200.0

    html_sample = """
    <input name="__VIEWSTATE" value="VS1" />
    <input name="__VIEWSTATEGENERATOR" value="GEN1" />
    <input name="today" value="20261231" />
    <div>Shareholding Date: 2026/12/31</div>
    <table>
      <tr><td><div>00700</div></td><td><div>TENCENT</div></td><td><div>1,118,518,212</div></td><td><div>12.34%</div></td></tr>
      <tr><td><div>00883</div></td><td><div>CNOOC</div></td><td><div>10,000,000,000</div></td><td><div>22.45%</div></td></tr>
    </table>
    """
    parsed_html = sb.parse_mutualmarket_html(html_sample)
    assert parsed_html["date"] == "2026-12-31"
    assert parsed_html["byCode"]["00700"]["sbShares"] == 1118518212
    assert parsed_html["byCode"]["00700"]["sbHoldingPct"] == 12.34

    # Carry-over fingerprint guard in offline mode: 2026-12-30 identical to 2026-12-31 -> prev1dDate must skip to 2026-12-29
    sb_dir = tmp_path / "southbound"
    sb_dir.mkdir(parents=True, exist_ok=True)
    snap_31 = {"date": "2026-12-31", "byCode": {"00700": {"sbShares": 1118518212, "sbHoldingPct": 12.34}}}
    snap_30 = {"date": "2026-12-30", "byCode": {"00700": {"sbShares": 1118518212, "sbHoldingPct": 12.34}}}
    snap_29 = {"date": "2026-12-29", "byCode": {"00700": {"sbShares": 1117708239, "sbHoldingPct": 12.33}}}
    (sb_dir / "ccass_20261231.json").write_text(json.dumps(snap_31), encoding="utf-8")
    (sb_dir / "ccass_20261230.json").write_text(json.dumps(snap_30), encoding="utf-8")
    (sb_dir / "ccass_20261229.json").write_text(json.dumps(snap_29), encoding="utf-8")
    ccass = sb.fetch_hkexnews_southbound_ccass("2026-12-31", cache_dir=str(tmp_path), offline=True)
    assert ccass["latestDate"] == "2026-12-31"
    assert ccass["prev1dDate"] == "2026-12-29"
    assert ccass["byCode"]["00700"]["deltaShares1d"] == 1118518212 - 1117708239


def test_delisted_archive_reused_code_diff_and_long_suspended(tmp_path: Path) -> None:
    from hkex_backtest.delisted_archive import sync_delisted_archive

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "hkexnews_inactivestock_c.json").write_text(
        json.dumps([
            {"i": 100, "c": "00020", "n": "會德豐"},
            {"i": 18, "c": "00011", "n": "恒生銀行"},
            {"i": 9278, "c": "03333", "n": "森源國際"},
            {"i": 39454, "c": "03333", "n": "中國恒大"},
            {"i": 50000, "c": "08346", "n": "GEM股"},
        ]),
        encoding="utf-8",
    )
    (cache_dir / "hkexnews_inactivestock_e.json").write_text(
        json.dumps([
            {"i": 100, "c": "00020", "n": "WHEELOCK"},
            {"i": 18, "c": "00011", "n": "HANG SENG BANK"},
            {"i": 9278, "c": "03333", "n": "SENYUAN INT'L"},
            {"i": 39454, "c": "03333", "n": "EVERGRANDE"},
        ]),
        encoding="utf-8",
    )
    archive_path = tmp_path / "archive.json"
    res = sync_delisted_archive(
        active_universe_items=[{"code": "00020", "name": "商湯"}, {"code": "00700", "name": "騰訊"}],
        prev_daily_payload={
            "stocks": [
                {"code": "00700", "name": "騰訊", "rawClose": 400.0, "asOfDate": "2026-12-30", "avgTo20M": 5000.0},
                {"code": "08888", "name": "RemovedCo", "rawClose": 1.255, "asOfDate": "2026-12-30", "avgTo20M": 1.2},
            ]
        },
        current_daily_rows=[
            {"code": "00999", "name": "LongSusp", "isStale": True, "staleDays": 45, "asOfDate": "2026-11-15", "rawClose": 0.45, "avgTo20M": 0.0},
            {"code": "00998", "name": "ShortSusp", "isStale": True, "staleDays": 12, "asOfDate": "2026-12-19", "rawClose": 1.2, "avgTo20M": 0.0},
        ],
        archive_path=archive_path,
        cache_dir=str(cache_dir),
        offline=True,
        as_of_date="2026-12-31",
    )
    assert "00020" in res["reusedCodes"]
    by_code = {r["code"]: r for r in res["delisted"]}
    assert "00020" not in by_code
    assert "08346" not in by_code
    assert {"00011", "03333"} == set(by_code.keys())
    assert by_code["03333"]["nameZh"] == "中國恒大"
    assert by_code["03333"]["nameEn"] == "EVERGRANDE"
    assert any(r["code"] == "08888" for r in res["dailyRemoved"])
    assert [r["code"] for r in res["longSuspendedWatch"]] == ["00999"]


def test_portfolio_simulator_slot_dedup_same_day_and_overlays() -> None:
    from hkex_backtest.portfolio import simulate_portfolio_curve

    tape = {
        "dates": ["2024-04-02", "2024-04-03", "2024-04-04", "2024-04-05"],
        "codes": ["00001", "00002", "00003"],
        "hsiRegime": [2, 0, 0, 2],  # bull, bear, bear, bull
        "strategies": {
            "S1": {
                # Same-day exit on day 0 (+10% gross, code 00001), dup code 00001 on day 1, sub-1 code 00002 on day 1, code 00003 on day 1
                "e": [0, 1, 1, 1],
                "x": [0, 2, 3, 3],
                "r": [1000, 500, 200, -300],
                "p": [1, 1, 0, 2],  # 1_to_5, 1_to_5, lt_1, 5_to_20
                "g": [2, 0, 0, 0],
                "c": [0, 0, 1, 2],
            },
            "S2": {
                # Duplicate code 00002 on day 1 (should be skippedDupCode)
                "e": [1],
                "x": [2],
                "r": [400],
                "p": [0],
                "g": [0],
                "c": [1],
            },
        },
    }
    res_native = simulate_portfolio_curve(
        tape, strategy_ids=["S1", "S2"], initial_capital_hkd=100_000, max_positions=2, cost_bps=50, bear_overlay="native", price_filter="all"
    )
    assert res_native["metrics"]["openAtEnd"] == 0
    assert res_native["metrics"]["executedTrades"] == 3  # day 0 (00001 realized immediately), day 1 (00001, 00002)
    assert res_native["metrics"]["skippedDupCode"] == 1  # S2 00002 on day 1
    assert res_native["metrics"]["skippedFullSlot"] == 1  # S1 00003 on day 1

    res_cash = simulate_portfolio_curve(
        tape, strategy_ids=["S1", "S2"], initial_capital_hkd=100_000, max_positions=2, cost_bps=50, bear_overlay="cash_100", price_filter="all"
    )
    assert res_cash["metrics"]["executedTrades"] == 1  # only bull day 0 trade
    assert res_cash["metrics"]["skippedBear"] == 4

    res_half = simulate_portfolio_curve(
        tape, strategy_ids=["S1", "S2"], initial_capital_hkd=100_000, max_positions=2, cost_bps=50, bear_overlay="half_slots", price_filter="all"
    )
    assert res_half["metrics"]["executedTrades"] == 2  # day 0 + 1 slot on bear day 1

    res_gte1 = simulate_portfolio_curve(
        tape, strategy_ids=["S1", "S2"], initial_capital_hkd=100_000, max_positions=2, cost_bps=50, bear_overlay="native", price_filter="gte_1_hkd"
    )
    assert res_gte1["metrics"]["executedTrades"] == 3  # 00001 (d0), 00001 (d1), 00003 (d1); sub-1 00002 excluded

    res_lt1 = simulate_portfolio_curve(
        tape, strategy_ids=["S1", "S2"], initial_capital_hkd=100_000, max_positions=2, cost_bps=50, bear_overlay="native", price_filter="lt_1_hkd"
    )
    assert res_lt1["metrics"]["executedTrades"] == 1


def test_engine_delisted_last_bar_and_rank_fields() -> None:
    from hkex_backtest.corporate_actions import AdjustedBar
    from hkex_backtest.engine import BacktestConfig, simulate_strategy
    from hkex_backtest.strategies import StrategySpec

    dates = _trading_dates(30)
    bars = [
        AdjustedBar(
            date=d,
            open=10.0,
            high=10.2,
            low=9.8,
            close=10.0,
            raw_open=10.0,
            raw_high=10.2,
            raw_low=9.8,
            raw_close=10.0,
            volume=2_500_000.0,
            adj_volume=2_500_000.0,
            amount_hkd=25_000_000.0,
            cum_factor=1.0,
        )
        for d in dates
    ]
    spec = StrategySpec(
        id="TEST_DELIST",
        family="T",
        name_zh="測試強平",
        horizon="short_3_15d",
        regime_gated=False,
        max_hold_days=50,
        stop_atr_mult=None,
        target_r_mult=None,
        trailing_atr_mult=None,
        generate_signals=lambda ctx, mctx: [{"bar_idx": 25}],
    )
    ds = {
        "stocks": {"03333": bars, "00700": bars},
        "universe": {
            "03333": {"code": "03333", "isDelisted": True},
            "00700": {"code": "00700", "isDelisted": False},
        },
        "benchmarks": {"hkHSI": []},
    }
    cfg = BacktestConfig(is_start=dates[0], is_end=dates[-1], oos_start="2099-01-01", oos_end="2099-12-31")
    res = simulate_strategy(spec, ds, cfg)
    by_code = {t.code: t for t in res.trades}
    assert by_code["03333"].exit_reason == "delisted_last_bar"
    assert by_code["00700"].exit_reason == "end_of_data"
    assert by_code["03333"].signal_adt20_m == pytest.approx(25.0, abs=0.01)
    assert 0 <= by_code["03333"].signal_rs_pct <= 1000
    assert by_code["03333"].signal_atr14_bps == 400


def test_workflow_v5_quarterly_template() -> None:
    wf_path = REPO_ROOT / "docs" / "workflow-v5-quarterly-backtest.yml"
    assert wf_path.is_file(), "Missing docs/workflow-v5-quarterly-backtest.yml"
    text = wf_path.read_text(encoding="utf-8")
    assert "actions/checkout@v7" in text
    assert "actions/setup-python@v7" in text
    assert "--include-delisted-archive data/hkex-delisted-archive.json" in text
    assert "survivorshipMitigated" in text
    assert 'schemaVersion") == "1.3.0"' in text
    assert chr(36) not in text or "RUNNER_TEMP" in text


def test_v6_lagged_liquidity_and_est_round_trip_bps(tmp_path: Path) -> None:
    # Today's massive 300M spike (amount_10k=30000) pushes raw_bars[-20:] avg >= 10M,
    # while strictly lagged raw_bars[-21:-1] stays at 2.0M -> backtestVerifiedLiquidity must stay False!
    dates = _trading_dates(260)
    cache_dir = tmp_path / "cache_lag"
    cache_dir.mkdir()
    _write_kline(cache_dir, "hkHSI", _make_series(dates, [20000.0] * 260, volume=1e9, amount_10k=1e7))
    _write_kline(cache_dir, "hkHSTECH", _make_series(dates, [4000.0] * 260, volume=1e8, amount_10k=1e6))
    spike_rows = _make_series(dates[:-1], [0.265] * 259, volume=5e7, amount_10k=200.0) + _make_series(
        dates[-1:], [0.265], volume=5e8, amount_10k=30000.0
    )
    _write_kline(cache_dir, "hk01728", spike_rows)
    (cache_dir / "hkex_universe.json").write_text(
        json.dumps(
            {
                "listDate": "31/12/2026",
                "items": [
                    {"code": "01728", "name": "LagTest", "category": "EQ", "lot": 4000, "shortSell": False, "mcapYi": 5.0}
                ],
            }
        ),
        encoding="utf-8",
    )
    out_path = tmp_path / "daily_lag.json"
    parsed = daily.build_daily_screener(
        cache_dir=str(cache_dir),
        out_path=out_path,
        offline=True,
        summary_json=None,
        rsi_div_json=None,
        mainboard_index_json=None,
        tech_screener_json=None,
    )
    row = parsed["stocks"][0]
    assert row["avgTo20M"] > 10.0
    assert row["laggedAvgTo20M"] == pytest.approx(2.0, abs=0.01)
    assert row["backtestVerifiedLiquidity"] is False
    expected_tick = get_tick_size_2026(0.265)
    expected_rt = round(22.54 + 6.0 + (expected_tick / 0.265) * 10_000.0, 1)
    assert row["estRoundTripBps"] == pytest.approx(expected_rt, abs=0.1)


def test_v6_has_share_split_event_ccass_guard(tmp_path: Path) -> None:
    from hkex_backtest.corporate_actions import AdjustedBar

    def _bar(dt: str, *, share_step: float = 1.0, has_ca: bool = False, note: str = "") -> AdjustedBar:
        return AdjustedBar(
            date=dt,
            open=1.0,
            high=1.0,
            low=1.0,
            close=1.0,
            raw_open=1.0,
            raw_high=1.0,
            raw_low=1.0,
            raw_close=1.0,
            volume=1000.0,
            adj_volume=1000.0,
            amount_hkd=1e6,
            cum_factor=1.0,
            has_corp_action=has_ca,
            action_note=note,
            share_step=share_step,
        )

    dates = _trading_dates(10)
    # Pure cash dividend must NOT suppress 1D or 5D Southbound flow
    div_bars = [_bar(d, share_step=1.0, has_ca=(i == 9), note="派末期息0.5港元" if i == 9 else "") for i, d in enumerate(dates)]
    assert daily._has_share_split_event(div_bars[-2:]) is False
    assert daily._has_share_split_event(div_bars[-6:]) is False

    # Split at -3 bar (index 7): suppresses 5D window (-6:), leaves 1D window (-2:) clean
    split_m3 = [_bar(d, share_step=(2.0 if i == 7 else 1.0), has_ca=(i == 7), note="每1股拆分成2股" if i == 7 else "") for i, d in enumerate(dates)]
    assert daily._has_share_split_event(split_m3[-2:]) is False
    assert daily._has_share_split_event(split_m3[-6:]) is True

    # Rights issue at -1 bar (index 9): suppresses both 1D and 5D windows
    rights_last = [_bar(d, share_step=1.0, has_ca=(i == 9), note="供股 100股供15股" if i == 9 else "") for i, d in enumerate(dates)]
    assert daily._has_share_split_event(rights_last[-2:]) is True
    assert daily._has_share_split_event(rights_last[-6:]) is True


def test_v6_extract_adj_vol_and_zero_vol_suspension() -> None:
    from hkex_backtest.corporate_actions import RawBar, build_multiplicative_adjusted_bars
    from hkex_backtest.strategies import _extract_adj_vol, build_stock_indicators

    raw = [
        RawBar("2025-01-01", 10.0, 10.0, 10.5, 9.5, 100.0, 1e8, turnover_pct=1.0),
        RawBar("2025-01-02", 5.0, 5.0, 5.2, 4.8, 200.0, 1e8, turnover_pct=1.0, corp_action={"hgcgContent": "每1股拆分成2股"}),
        RawBar("2025-01-03", 5.0, 5.0, 5.0, 5.0, 0.0, 0.0, turnover_pct=0.0),
    ]
    adj, _ = build_multiplicative_adjusted_bars(raw)
    assert adj[1].share_step == 2.0
    assert _extract_adj_vol(adj[0]) == pytest.approx(200.0)
    assert _extract_adj_vol(adj[1]) == pytest.approx(200.0)
    assert _extract_adj_vol(adj[2]) == 0.0
    # Synthetic dict with raw volume=0 must stay suspended even if adj_volume is positive
    assert _extract_adj_vol({"volume": 0.0, "adj_volume": 9999.0}) == 0.0
    assert _extract_adj_vol({"volume": 10.0, "adjVolume": 40.0}) == 40.0
    ind = build_stock_indicators(adj)
    assert ind["vols"] == [200.0, 200.0, 0.0]


def test_v6_stateless_f7a_count_invariance() -> None:
    from hkex_backtest.strategies import _gen_f7a_xs_rs_mom

    dates = _trading_dates(1000)
    bars_1000 = [
        {
            "date": d,
            "open": 1.0 * (1.003 ** i),
            "high": 1.01 * (1.003 ** i),
            "low": 0.99 * (1.003 ** i),
            "close": 1.0 * (1.003 ** i),
            "volume": 1000.0,
            "adj_volume": 1000.0,
        }
        for i, d in enumerate(dates)
    ]
    bars_420 = bars_1000[1000 - 420 :]
    xs_top = {d: {"00700"} for i, d in enumerate(dates) if (i // 7) % 2 == 0}

    # Cross-sectional path: identical trigger dates on overlapping tail after warmup
    overlap_start = dates[1000 - 420 + 130]
    ev1000_xs = [e.date for e in _gen_f7a_xs_rs_mom({"code": "00700", "bars": bars_1000}, {"xs_top_decile_by_date": xs_top}) if e.date >= overlap_start]
    ev420_xs = [e.date for e in _gen_f7a_xs_rs_mom({"code": "00700", "bars": bars_420}, {"xs_top_decile_by_date": xs_top}) if e.date >= overlap_start]
    assert len(ev420_xs) > 0
    assert ev1000_xs == ev420_xs

    # Fallback path: identical trigger dates on overlapping tail after warmup
    ev1000_fb = [e.date for e in _gen_f7a_xs_rs_mom({"code": "00700", "bars": bars_1000}, {}) if e.date >= overlap_start]
    ev420_fb = [e.date for e in _gen_f7a_xs_rs_mom({"code": "00700", "bars": bars_420}, {}) if e.date >= overlap_start]
    assert len(ev420_fb) > 0
    assert ev1000_fb == ev420_fb


def test_v6_pit_mcap_micro_cost_delisting_haircut_and_horizon_nw() -> None:
    from hkex_backtest.engine import TradeRecord, _aggregate_metrics, _estimate_micro_cost_bps, _point_in_time_mcap_tier
    from run_hkex_backtest import _horizon_benchmark_return

    # PIT mcap: 1e8 / (1.0 * 1e6) = 100.0 yi -> mid_cap (overrides fallback large_cap=900.0)
    pit_bars = [{"amount_hkd": 1e8, "turnover_pct": 1.0} for _ in range(25)]
    assert _point_in_time_mcap_tier(pit_bars, 20, 900.0) == "mid_cap"
    assert _point_in_time_mcap_tier([], 0, 900.0) == "large_cap"

    # Micro cost bps: statutory (22.54) + buffer (6.0) + 1 tick spread
    assert _estimate_micro_cost_bps(0.0) == 50
    assert _estimate_micro_cost_bps(0.01) == 1029
    assert _estimate_micro_cost_bps(500.0) == 33

    # Delisting 50% haircut expectancy + netExpectancyMicroCost
    tr = [
        TradeRecord("00001", "S", "2024-04-01", "2024-04-02", "2024-04-10", 1.0, 1.05, 1.0, 5, "target_hit", "1_to_5_hkd", "mid_cap", "bull", "OOS", 0.05, {"50": 0.045, "75": 0.0425, "100": 0.04}, micro_cost_bps=80),
        TradeRecord("00002", "S", "2024-04-01", "2024-04-02", "2024-04-10", 1.0, 0.90, 1.0, 5, "delisted_last_bar", "lt_1_hkd", "small_cap", "bull", "OOS", -0.10, {"50": -0.105, "75": -0.1075, "100": -0.11}, micro_cost_bps=120),
    ]
    m = _aggregate_metrics(tr, (50.0, 75.0, 100.0))
    assert m["delistedExitCount"] == 1
    assert m["netExpectancyMicroCost"] == pytest.approx(((0.05 - 0.008) + (-0.10 - 0.012)) / 2.0, abs=1e-6)
    assert m["delistingHaircut50Expectancy"] == pytest.approx((0.045 + (-0.105 - 0.50)) / 2.0, abs=1e-6)

    # Horizon-matched benchmark return via bisect_right
    bd = ["2024-04-01", "2024-04-03", "2024-04-10"]
    bc = [100.0, 110.0, 121.0]
    assert _horizon_benchmark_return(bd, bc, "2024-04-02", "2024-04-10") == pytest.approx(0.21, abs=1e-9)
    assert _horizon_benchmark_return(bd, bc, "2024-04-03", "2024-04-09") == pytest.approx(0.0, abs=1e-9)
    assert _horizon_benchmark_return(bd, bc, "2024-03-01", "2024-04-10") == 0.0


