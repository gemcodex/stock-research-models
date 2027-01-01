"""Comprehensive unit tests (offline + optional live smoke) for HKEX data_loader."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import urllib.error
from urllib.parse import urlparse
import zipfile

import pytest

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from hkex_backtest import data_loader
from hkex_backtest.corporate_actions import AdjustedBar, RawBar
from hkex_backtest.data_loader import (
    DEFAULT_CACHE_DIR,
    HKEX_BENCHMARKS,
    TENCENT_KLINE_URL,
    assess_bar_staleness,
    fetch_kline_2000d,
    load_full_dataset,
    normalize_hk_symbol,
    parse_hkex_xlsx,
    parse_kline_payload,
    parse_qt_response,
)


def _make_synthetic_xlsx() -> bytes:
    """Create an in-memory OpenXML workbook mixing t='s', t='inlineStr', and plain <v>."""
    shared = ["截 至 31/12/2026", "股本", "股本證券(主板)", "房地產投資信託基金", "HKD"]
    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        + "".join(f"<si><t>{s}</t></si>" for s in shared)
        + "</sst>"
    )

    def cell_s(ref: str, idx: int) -> str:
        return f'<c r="{ref}" t="s"><v>{idx}</v></c>'

    def cell_inline(ref: str, val: str) -> str:
        return f'<c r="{ref}" t="inlineStr"><is><t>{val}</t></is></c>'

    def cell_num(ref: str, val: str) -> str:
        return f'<c r="{ref}"><v>{val}</v></c>'

    rows_xml = [
        f'<row r="1">{cell_inline("A1", "證券名單")}</row>',
        f'<row r="2">{cell_s("A2", 0)}</row>',
        f'<row r="3">{cell_inline("A3", "股份代號")}{cell_inline("B3", "股份名稱")}</row>',
        # 00700: Primary HKD blue chip WITH paired RMB counter in col R -> MUST BE KEPT!
        (
            '<row r="4">'
            f'{cell_inline("A4", "00700")}{cell_inline("B4", "騰訊控股")}'
            f'{cell_s("C4", 1)}{cell_s("D4", 2)}{cell_num("E4", "100")}'
            f'{cell_inline("H4", "Y")}{cell_inline("I4", "Y")}'
            f'{cell_inline("P4", "1 ")}{cell_s("Q4", 4)}{cell_inline("R4", "80700")}'
            "</row>"
        ),
        # 00020: Sub-1 HKD Main Board stock with comma-formatted lot & col R -> MUST BE KEPT!
        (
            '<row r="5">'
            f'{cell_inline("A5", "00020")}{cell_inline("B5", "商湯－Ｗ")}'
            f'{cell_s("C5", 1)}{cell_s("D5", 2)}{cell_inline("E5", "1,000")}'
            f'{cell_inline("H5", "Y")}{cell_inline("I5", "Y")}'
            f'{cell_inline("P5", "1 ")}{cell_s("Q5", 4)}{cell_inline("R5", "80020")}'
            "</row>"
        ),
        # 00823: HKD REIT (empty D, empty H) -> MUST BE KEPT!
        (
            '<row r="6">'
            f'{cell_inline("A6", "00823")}{cell_inline("B6", "領展房產基金")}'
            f'{cell_s("C6", 3)}{cell_inline("D6", "")}{cell_num("E6", "100")}'
            f'{cell_inline("H6", "")}{cell_inline("I6", "Y")}'
            f'{cell_inline("P6", "1 ")}{cell_s("Q6", 4)}{cell_inline("R6", "")}'
            "</row>"
        ),
        # 80700: RMB dual counter -> EXCLUDED
        (
            '<row r="7">'
            f'{cell_inline("A7", "80700")}{cell_inline("B7", "騰訊控股－Ｒ")}'
            f'{cell_s("C7", 1)}{cell_s("D7", 2)}{cell_num("E7", "100")}'
            f'{cell_inline("Q7", "RMB")}'
            "</row>"
        ),
        # 87001: RMB REIT -> EXCLUDED
        (
            '<row r="8">'
            f'{cell_inline("A8", "87001")}{cell_inline("B8", "匯賢產業信託")}'
            f'{cell_s("C8", 3)}{cell_inline("E8", "1,000")}{cell_inline("Q8", "RMB")}'
            "</row>"
        ),
        # 08001: GEM equity -> EXCLUDED
        (
            '<row r="9">'
            f'{cell_inline("A9", "08001")}{cell_inline("B9", "GEM股")}'
            f'{cell_s("C9", 1)}{cell_inline("D9", "股本證券(GEM)")}{cell_inline("Q9", "HKD")}'
            "</row>"
        ),
        # 02800: ETF -> EXCLUDED from stock universe (handled via benchmarks)
        (
            '<row r="10">'
            f'{cell_inline("A10", "02800")}{cell_inline("B10", "盈富基金")}'
            f'{cell_inline("C10", "交易所買賣產品")}{cell_inline("D10", "交易所買賣基金")}'
            f'{cell_inline("Q10", "HKD")}'
            "</row>"
        ),
        # 09999 USD counter -> EXCLUDED because currency != HKD
        (
            '<row r="11">'
            f'{cell_inline("A11", "09999")}{cell_inline("B11", "USD股票")}'
            f'{cell_s("C11", 1)}{cell_s("D11", 2)}{cell_inline("Q11", "USD")}'
            "</row>"
        ),
    ]
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        + "".join(rows_xml)
        + "</sheetData></worksheet>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _make_qt_line(code: str, name: str, overrides: dict[int, str]) -> str:
    parts = [""] * 78
    parts[0] = "100"
    parts[1] = name
    parts[2] = code
    for idx, val in overrides.items():
        parts[idx] = val
    return f'v_hk{code}="{"~".join(parts)}";'


def test_tencent_endpoint_allowlist() -> None:
    assert TENCENT_KLINE_URL == "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
    parsed = urlparse(TENCENT_KLINE_URL)
    assert parsed.scheme == "https"
    assert parsed.netloc == "proxy.finance.qq.com"
    assert HKEX_BENCHMARKS == ("hkHSI", "hkHSCEI", "hkHSTECH", "hk02800", "hk03033")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("700", "hk00700"),
        ("00700", "hk00700"),
        ("00700.HK", "hk00700"),
        ("hk00700", "hk00700"),
        ("HK00700", "hk00700"),
        ("hkHSI", "hkHSI"),
        ("HSI", "hkHSI"),
        ("hkHSCEI", "hkHSCEI"),
        ("HSCEI", "hkHSCEI"),
        ("hkHSTECH", "hkHSTECH"),
        ("HSTECH", "hkHSTECH"),
        ("hk02800", "hk02800"),
        ("02800", "hk02800"),
        ("hk03033", "hk03033"),
        ("03033", "hk03033"),
    ],
)
def test_normalize_hk_symbol(raw: str, expected: str) -> None:
    assert normalize_hk_symbol(raw) == expected


@pytest.mark.parametrize("bad", ["", "   ", "INVALID", "hk123456", 700])
def test_normalize_hk_symbol_invalid(bad: object) -> None:
    with pytest.raises(ValueError):
        normalize_hk_symbol(bad)  # type: ignore[arg-type]


def test_parse_hkex_xlsx_filters_and_rmb_col_r_gotcha() -> None:
    list_date, items = parse_hkex_xlsx(_make_synthetic_xlsx())
    assert list_date == "31/12/2026"
    by_code = {item["code"]: item for item in items}
    assert set(by_code.keys()) == {"00700", "00020", "00823"}

    # 00700: col R populated -> MUST be kept; col P trailing space stripped
    assert by_code["00700"]["spreadTable"] == "1"
    assert by_code["00700"]["rmbCounter"] == "80700"
    assert by_code["00700"]["stampDuty"] is True
    assert by_code["00700"]["shortSell"] is True
    assert by_code["00700"]["lot"] == 100

    # 00020: comma-formatted lot parsed accurately
    assert by_code["00020"]["lot"] == 1000
    assert by_code["00020"]["rmbCounter"] == "80020"

    # 00823: REIT kept, stampDuty False
    assert by_code["00823"]["category"] == "REIT"
    assert by_code["00823"]["stampDuty"] is False
    assert by_code["00823"]["rmbCounter"] is None


def test_parse_qt_response_fields_sub1_and_edge_cases() -> None:
    lines = [
        _make_qt_line(
            "00700",
            "腾讯控股",
            {
                3: "350.600",
                4: "352.800",
                32: "-0.62",
                36: "11393768.0",
                37: "3980608732.420",
                39: "12.80",
                44: "31871.4968",
                45: "31871.4968",
                47: "1.52",
                48: "633.700",
                49: "333.000",
                58: "2.26",
                60: "100",
            },
        ),
        _make_qt_line(
            "03800",
            "协鑫科技",
            {
                3: "0.385",
                4: "0.390",
                32: "-1.28",
                36: "320000000.0",
                37: "123200000.0",
                39: "-3.89",  # negative PE -> None
                44: "105.0",
                45: "110.5",
                47: "0.00",
                48: "1.800",
                49: "0.350",
                58: "--",
                60: "1000",
            },
        ),
        'v_hk00999="100~truncated~00999~1.0";',
        'v_pv_none_match="1";',
    ]
    raw_bytes = "\n".join(lines).encode("gb18030")
    parsed = parse_qt_response(raw_bytes)
    assert set(parsed.keys()) == {"00700", "03800"}

    assert parsed["00700"]["price"] == 350.6
    assert parsed["00700"]["pe"] == 12.8
    assert parsed["00700"]["pb"] == 2.26
    assert parsed["00700"]["lot"] == 100

    # Full sub-1 HKD decimal precision preserved; negative PE -> None; floatMcapYi != mcapYi
    assert parsed["03800"]["price"] == 0.385
    assert parsed["03800"]["pe"] is None
    assert parsed["03800"]["pb"] is None
    assert parsed["03800"]["floatMcapYi"] == 105.0
    assert parsed["03800"]["mcapYi"] == 110.5
    assert parsed["03800"]["lot"] == 1000


def test_parse_kline_payload_column_order_and_turnover_fallback() -> None:
    # Tencent column order: [date, open, close, high, low, volume, corp_action, turnover_pct, amount_10k_hkd, ...]
    payload = {
        "code": 0,
        "msg": "",
        "data": {
            "hk00700": {
                "day": [
                    # Deliberately out of order to test sorting
                    ["2025-01-03", "352.0", "355.0", "360.0", "350.0", "0.0", {}, "0.00", "0.00", "0", "0"],
                    [
                        "2025-01-01",
                        "340.0",
                        "345.0",  # close = 345 (index 2, NOT high!)
                        "350.0",  # high = 350 (index 3)
                        "335.0",  # low = 335 (index 4)
                        "10000000.0",
                        {"cqr": "2025-01-01", "FHcontent": "中期息1.0港元"},
                        "0.15",
                        "345678.90",  # 10k HKD -> 3,456,789,000.0 HKD
                        "0",
                        "0",
                    ],
                    # col[8] == 0 with volume > 0 -> fallback close * volume
                    ["2025-01-02", "346.0", "350.0", "354.0", "344.0", "2000000.0", {}, "0.03", "0.00", "0", "0"],
                ]
            }
        },
    }
    bars = parse_kline_payload(payload, "00700")
    assert [b.date for b in bars] == ["2025-01-01", "2025-01-02", "2025-01-03"]

    assert bars[0].open == 340.0
    assert bars[0].close == 345.0
    assert bars[0].high == 350.0
    assert bars[0].low == 335.0
    assert bars[0].amount_hkd == pytest.approx(3_456_789_000.0)
    assert bars[0].turnover_pct == pytest.approx(0.15)
    assert bars[0].corp_action["FHcontent"] == "中期息1.0港元"

    # Fallback close * volume
    assert bars[1].amount_hkd == pytest.approx(350.0 * 2_000_000.0)

    # Zero-volume bar preserved intact for M2 execution engine
    assert bars[2].volume == 0.0
    assert bars[2].amount_hkd == 0.0


def test_fetch_kline_2000d_count_clamp_retry_and_atomic_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    payload = {
        "code": 0,
        "msg": "",
        "data": {
            "hk00020": {
                "day": [
                    ["2026-12-30", "0.920", "0.935", "0.945", "0.910", "200000000", {}, "0.50", "18700.0", "0", "0"],
                ]
            }
        },
    }

    class _FakeResp:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def fake_urlopen(req: object, timeout: float = 15.0) -> _FakeResp:
        url = getattr(req, "full_url", str(req))
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.URLError("transient network blip")
        return _FakeResp(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(data_loader.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(data_loader.time, "sleep", lambda _s: None)

    # Invalid counts rejected
    for bad_count in (0, -10, True, False, 10.5):
        with pytest.raises(ValueError):
            fetch_kline_2000d("00020", cache_dir=str(tmp_path), count=bad_count)  # type: ignore[arg-type]

    # count=2500 clamps to 2000, retries once, writes atomic cache
    bars = fetch_kline_2000d("00020", cache_dir=str(tmp_path), count=2500)
    assert len(bars) == 1
    assert bars[0].close == 0.935
    assert len(calls) == 2
    assert "param=hk00020,day,,,2000,qfq" in calls[-1]
    assert urlparse(calls[-1]).netloc == "proxy.finance.qq.com"

    cache_file = tmp_path / "klines" / "hk00020_2000.json"
    assert cache_file.exists()
    assert list((tmp_path / "klines").glob("*.tmp")) == []

    # Cache hit makes ZERO additional network calls
    bars_cached = fetch_kline_2000d("00020", cache_dir=str(tmp_path), count=2000)
    assert len(bars_cached) == 1
    assert len(calls) == 2

    # Corrupt cache self-heals automatically
    cache_file.write_text("{corrupt json", encoding="utf-8")
    bars_healed = fetch_kline_2000d("00020", cache_dir=str(tmp_path), count=2000)
    assert len(bars_healed) == 1
    assert len(calls) == 3

    # refresh=True bypasses cache
    bars_refreshed = fetch_kline_2000d("00020", cache_dir=str(tmp_path), count=2000, refresh=True)
    assert len(bars_refreshed) == 1
    assert len(calls) == 4


def test_assess_bar_staleness_all_modes() -> None:
    def mk(dt: str, vol: float) -> RawBar:
        return RawBar(date=dt, open=1.0, close=1.0, high=1.0, low=1.0, volume=vol, amount_hkd=vol)

    # (a) Active stock with 3 historical typhoon zero-vol bars -> NOT stale
    active_typhoon = [mk(f"2026-12-{d:02d}", 0.0 if d in (3, 7, 11) else 1e6) for d in range(1, 32)]
    st_a = assess_bar_staleness(active_typhoon, "2026-12-31")
    assert st_a["is_stale"] is False
    assert st_a["zero_volume_days"] == 3
    assert st_a["stale_reason"] == ""

    # (b) Stale bar date (> 7 calendar days behind)
    stale_dt = [mk("2026-03-30", 1e6)]
    st_b = assess_bar_staleness(stale_dt, "2026-12-31")
    assert st_b["is_stale"] is True
    assert st_b["stale_reason"] == "stale_bar_date"

    # (c) Trailing 20 zero-volume bars
    zv_tail = [mk("2026-11-30", 1e6)] + [mk(f"2026-12-{d:02d}", 0.0) for d in range(12, 32)]
    st_c = assess_bar_staleness(zv_tail, "2026-12-31")
    assert st_c["is_stale"] is True
    assert st_c["stale_reason"] == "zero_volume_tail"
    assert st_c["trailing_zero_volume_days"] == 20

    # (d) Empty bars
    st_d = assess_bar_staleness([], "2026-12-31")
    assert st_d["is_stale"] is True
    assert st_d["stale_reason"] == "empty"

    # (e) 15-bar recent IPO -> NOT stale
    ipo = [mk(f"2026-12-{d:02d}", 5e5) for d in range(17, 32)]
    st_e = assess_bar_staleness(ipo, "2026-12-31")
    assert st_e["is_stale"] is False

    # (f) Thinly traded stock with active_days_20 == 6 and final bar vol == 0 -> NOT stale
    thin = [mk(f"2026-12-{d:02d}", 1e5 if d in (12, 15, 18, 22, 26, 29) else 0.0) for d in range(12, 32)]
    st_f = assess_bar_staleness(thin, "2026-12-31")
    assert st_f["is_stale"] is False
    assert st_f["active_days_20"] == 6
    assert st_f["trailing_zero_volume_days"] == 2


def test_load_full_dataset_includes_sub1_hkd_and_reconciled_schema(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_universe = [
        {"code": "00700", "name": "騰訊控股", "category": "EQ", "lot": 100, "stampDuty": True, "shortSell": True, "spreadTable": "1", "currency": "HKD", "rmbCounter": "80700", "price": 350.6},
        {"code": "00020", "name": "商湯－Ｗ", "category": "EQ", "lot": 1000, "stampDuty": True, "shortSell": True, "spreadTable": "1", "currency": "HKD", "rmbCounter": "80020", "price": 0.935},
        {"code": "03800", "name": "協鑫科技", "category": "EQ", "lot": 1000, "stampDuty": True, "shortSell": True, "spreadTable": "1", "currency": "HKD", "rmbCounter": None, "price": 0.385},
        {"code": "02007", "name": "碧桂園", "category": "EQ", "lot": 1000, "stampDuty": True, "shortSell": False, "spreadTable": "1", "currency": "HKD", "rmbCounter": None, "price": 0.080},
        {"code": "02649", "name": "停牌股", "category": "EQ", "lot": 1000, "stampDuty": True, "shortSell": False, "spreadTable": "1", "currency": "HKD", "rmbCounter": None, "price": 1.20},
    ]

    def fake_load_universe(cache_dir: str = DEFAULT_CACHE_DIR, refresh: bool = False) -> list[dict]:
        return fake_universe

    def fake_fetch_kline(
        symbol: str,
        cache_dir: str = DEFAULT_CACHE_DIR,
        count: int = 2000,
        refresh: bool = False,
    ) -> list[RawBar]:
        norm = normalize_hk_symbol(symbol)
        if norm == "hk02649":
            return [RawBar("2026-03-30", 1.2, 1.2, 1.2, 1.2, 100_000.0, 120_000.0)]
        if norm == "hk02800":
            return [
                RawBar("2026-12-30", 20.0, 20.0, 20.1, 19.9, 50e6, 1e9),
                RawBar("2026-12-31", 19.5, 19.6, 19.7, 19.4, 50e6, 9.8e8, 0.2, {"FHcontent": "末期息0.5港元;"}),
            ]
        price_map = {
            "hk00700": 350.6,
            "hk00020": 0.935,
            "hk03800": 0.385,
            "hk02007": 0.080,
            "hkHSI": 20000.0,
            "hkHSCEI": 7200.0,
            "hkHSTECH": 4500.0,
            "hk03033": 4.5,
        }
        p = price_map.get(norm, 10.0)
        return [
            RawBar("2026-12-30", p, p, p, p, 20_000_000.0, 20_000_000.0 * p),
            RawBar("2026-12-31", p, p, p, p, 25_000_000.0, 25_000_000.0 * p),
        ]

    monkeypatch.setattr(data_loader, "load_hkex_universe", fake_load_universe)
    monkeypatch.setattr(data_loader, "fetch_kline_2000d", fake_fetch_kline)

    ds = load_full_dataset(cache_dir=str(tmp_path), max_workers=4)

    # Exact reconciled top-level keys
    assert set(ds.keys()) == {"meta", "universe", "stocks", "raw_stocks", "benchmarks", "anomalies"}

    meta = ds["meta"]
    assert meta["data_source"] == TENCENT_KLINE_URL
    assert meta["adjustment_method"] == "multiplicative_total_return"
    assert meta["market_latest_date"] == "2026-12-31"
    assert meta["price_floor_hkd"] is None
    assert meta["price_floor_removed"] is True
    assert meta["universe_count"] == 5
    assert meta["stocks_loaded"] == 5
    assert meta["active_stocks_count"] == 4
    assert meta["stale_stocks_count"] == 1
    assert meta["sub1_hkd_count"] == 3
    assert meta["failed_codes"] == []

    # ALL 3 sub-1 HKD stocks retained and active
    for code in ("00020", "03800", "02007"):
        assert code in ds["stocks"]
        assert code in ds["raw_stocks"]
        assert ds["universe"][code]["is_stale"] is False
        assert isinstance(ds["stocks"][code][0], AdjustedBar)
        assert isinstance(ds["raw_stocks"][code][0], RawBar)

    # Stale stock accurately tagged
    assert ds["universe"]["02649"]["is_stale"] is True
    assert ds["universe"]["02649"]["stale_reason"] == "stale_bar_date"

    # Benchmark hk02800 multiplicatively adjusted for its dividend!
    assert set(ds["benchmarks"].keys()) == set(HKEX_BENCHMARKS)
    assert ds["benchmarks"]["hk02800"][0].cum_factor == pytest.approx(19.5 / 20.0)
    assert ds["benchmarks"]["hk02800"][1].cum_factor == 1.0


@pytest.mark.skipif(
    os.environ.get("HKEX_RUN_LIVE_TESTS") != "1",
    reason="Live HKEX/Tencent API smoke test (set HKEX_RUN_LIVE_TESTS=1 to run)",
)
def test_live_api_smoke_bluechips_benchmarks_and_sub1_hkd() -> None:
    target_codes = [
        "01211",  # BYD (2025-06-10 10-for-20 + div)
        "00883",  # CNOOC (high-yield 2,000-bar positive invariant)
        "00700",  # Tencent
        "00941",  # China Mobile (2023-09-01 Typhoon Saola zero-vol ex-div)
        "00020",  # SenseTime (active sub-1 HKD)
        "00604",  # Shenzhen Investment (active sub-1 HKD with HKD divs)
        "01359",  # China Cinda (active sub-1 HKD with RMB->HKD divs)
        "02473",  # Xixiangfeng (active sub-1 HKD with 2024-12-05 zero-vol split)
        "02477",  # Jingwei Tiandi (active sub-1 HKD with 2 splits)
    ]
    ds = load_full_dataset(
        cache_dir=DEFAULT_CACHE_DIR,
        max_workers=8,
        limit_codes=target_codes,
    )

    assert ds["meta"]["price_floor_hkd"] is None
    assert ds["meta"]["price_floor_removed"] is True
    assert ds["meta"]["failed_codes"] == []

    # Benchmarks loaded & hk02800 dividends adjusted
    assert len(ds["benchmarks"]["hkHSI"]) >= 1900
    assert len(ds["benchmarks"]["hkHSTECH"]) >= 1400
    assert len(ds["benchmarks"]["hk02800"]) >= 1900
    assert ds["benchmarks"]["hk02800"][0].cum_factor < 0.85
    assert sum(1 for b in ds["benchmarks"]["hk02800"] if b.has_corp_action) >= 14

    # BYD 01211: 2025-06-10 cliff eliminated
    byd_adj = ds["stocks"]["01211"]
    assert len(byd_adj) >= 1900
    assert all(b.low > 0 for b in byd_adj)
    byd_idx = next(i for i, b in enumerate(byd_adj) if b.date == "2025-06-10")
    byd_adj_ret = byd_adj[byd_idx].close / byd_adj[byd_idx - 1].close - 1.0
    assert 0.02 < byd_adj_ret < 0.06

    # CNOOC 00883: strictly positive across all ~2,000 bars
    cnooc_adj = ds["stocks"]["00883"]
    assert len(cnooc_adj) >= 1900
    assert min(b.low for b in cnooc_adj) > 0.0

    # China Mobile 00941: Typhoon Saola 2023-09-01/04 clean without double-subtraction
    cm_adj = ds["stocks"]["00941"]
    cm_idx = next(i for i, b in enumerate(cm_adj) if b.date == "2023-09-04")
    assert abs(cm_adj[cm_idx - 1].close / cm_adj[cm_idx - 2].close - 1.0) < 0.01
    assert abs(cm_adj[cm_idx].close / cm_adj[cm_idx - 1].close - 1.0) < 0.03

    # 02473: 2024-12-05/06 zero-vol split shifted cleanly
    x_adj = ds["stocks"]["02473"]
    x_idx = next(i for i, b in enumerate(x_adj) if b.date == "2024-12-06")
    assert abs(x_adj[x_idx].close / x_adj[x_idx - 1].close - 1.0) < 0.10
    assert any(a["type"] == "shifted_zero_vol_split" for a in ds["anomalies"]["02473"])

    # All 5 active sub-1 HKD stocks present, active, and strictly positive
    for code in ("00020", "00604", "01359", "02473", "02477"):
        assert ds["universe"][code]["is_stale"] is False
        assert len(ds["stocks"][code]) >= 500
        assert min(b.low for b in ds["stocks"][code]) > 0.0


def test_m1_regression_xlsx_unpadded_8xx_rph_and_unicode_guards() -> None:
    import io
    import zipfile
    from hkex_backtest.data_loader import (
        assess_bar_staleness,
        normalize_hk_symbol,
        parse_hkex_xlsx,
        parse_kline_payload,
        parse_qt_response,
    )

    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<si><t>騰訊控股</t><rPh><t>TENGXUN</t></rPh></si>'
        '<si><t>股本</t></si>'
        '<si><t>股本證券(主板)</t></si>'
        '<si><t>房地產投資信託基金</t></si>'
        '<si><t>HKD</t></si>'
        '</sst>'
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1">'
        '<c r="A1"><v>883</v></c><c r="B1" t="s"><v>0</v></c>'
        '<c r="C1" t="s"><v>1</v></c><c r="D1" t="s"><v>2</v></c>'
        '<c r="E1"><v>1000</v></c><c r="Q1" t="s"><v>4</v></c>'
        '</row>'
        '<row r="2">'
        '<c r="A2"><v>823</v></c><c r="C2" t="s"><v>3</v></c><c r="Q2" t="s"><v>4</v></c>'
        '<c r="E2" t="inlineStr"><is><t>²</t></is></c>'
        '</row>'
        '<row r="3">'
        '<c r="A3"><v>8</v></c><c r="C3" t="s"><v>1</v></c><c r="D3" t="s"><v>2</v></c>'
        '<c r="E3"><v>1000</v></c><c r="Q3" t="s"><v>4</v></c>'
        '</row>'
        '<row r="4">'
        '<c r="A4"><v>80700</v></c><c r="C4" t="s"><v>1</v></c><c r="D4" t="s"><v>2</v></c>'
        '<c r="Q4" t="s"><v>4</v></c>'
        '</row>'
        '<row r="5">'
        '<c r="A5" t="inlineStr"><is><t>００７００</t></is></c><c r="C5" t="s"><v>1</v></c><c r="D5" t="s"><v>2</v></c>'
        '</row>'
        '<row r="6">'
        '<c r="A6"><v>123456</v></c><c r="C6" t="s"><v>1</v></c><c r="D6" t="s"><v>2</v></c>'
        '</row>'
        '</sheetData></worksheet>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    _, uni = parse_hkex_xlsx(buf.getvalue())
    assert [u["code"] for u in uni] == ["00883", "00823", "00008"]
    assert uni[0]["name"] == "騰訊控股"
    assert uni[1]["lot"] is None

    for bad in ("²", "００７００", "hk²", "hk٠١٢٣٤", "00000", "123456"):
        with pytest.raises(ValueError):
            normalize_hk_symbol(bad)

    # Space before semicolon in qt response + non-ASCII key rejection
    qt_parts = [""] * 61
    qt_parts[3] = "0.55"
    qt_parts[45] = "12.5"
    qt_parts[60] = "2000"
    qt_body = "~".join(qt_parts)
    qt_raw = (
        f'v_hk00006="{qt_body}" ;\n'
        f'v_hk００７００="{qt_body}";\n'
        f'v_hk123456="{qt_body}";\n'
    ).encode("gb18030")
    qt = parse_qt_response(qt_raw)
    assert list(qt.keys()) == ["00006"]
    assert qt["00006"]["lot"] == 2000

    # Impossible calendar dates rejected, raw 'day' preferred over 'qfqday', OHLC clamped
    payload = {
        "code": 0,
        "data": {
            "hk00700": {
                "qfqday": [["2025-05-01", "1.0", "1.0", "1.0", "1.0", "100"]],
                "day": [
                    ["2025-02-30", "10.0", "10.0", "10.0", "10.0", "100"],
                    ["2025-13-45", "10.0", "10.0", "10.0", "10.0", "100"],
                    ["2025-05-01", "10.0", "15.0", "12.0", "11.0", "100", {}, "0.1", "150"],
                ],
            }
        },
    }
    bars = parse_kline_payload(payload, "00700")
    assert [b.date for b in bars] == ["2025-05-01"]
    assert bars[0].open == 10.0
    assert bars[0].high == 15.0
    assert bars[0].low == 10.0
    assert bars[0].close == 15.0
    st = assess_bar_staleness(bars, "2026-02-30")
    assert st["is_stale"] is False


def test_m1_regression_corrupt_utf8_cache_and_nonzero_code_and_load_universe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    import json
    import zipfile
    from hkex_backtest import data_loader as dl

    # Corrupt binary UTF-8 cache self-heals
    kpath = tmp_path / "klines" / "hk00700_2000.json"
    kpath.parent.mkdir(parents=True, exist_ok=True)
    kpath.write_bytes(b"\xff\xfe\x80\x81\x00")

    good_payload = {
        "code": 0,
        "data": {"hk00700": {"day": [["2025-05-02", "400", "410", "412", "399", "1000", {}, "0.1", "4100"]]}},
    }
    calls = {"n": 0}

    def fake_get(url: str, timeout: float = 15.0, attempts: int = 3) -> bytes:
        calls["n"] += 1
        return json.dumps(good_payload).encode("utf-8")

    monkeypatch.setattr(dl, "_http_get_bytes", fake_get)
    bars = dl.fetch_kline_2000d("00700", str(tmp_path), count=2000)
    assert len(bars) == 1
    assert calls["n"] == 1

    # Non-zero Tencent payload code must raise and NOT poison cache
    bad_cache_dir = tmp_path / "bad_code"
    monkeypatch.setattr(
        dl,
        "_http_get_bytes",
        lambda url, timeout=15.0, attempts=3: json.dumps({"code": -1, "msg": "err", "data": {}}).encode("utf-8"),
    )
    with pytest.raises(ValueError):
        dl.fetch_kline_2000d("00700", str(bad_cache_dir), count=2000)
    assert not (bad_cache_dir / "klines" / "hk00700_2000.json").exists()

    # Offline load_hkex_universe + corrupt UTF-8 self-heal + qt lot fallback + sub-1 HKD retention
    uni_dir = tmp_path / "uni"
    uni_dir.mkdir(parents=True, exist_ok=True)
    (uni_dir / "hkex_universe.json").write_bytes(b"\xff\xfe")

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1">'
        '<c r="A1"><v>3800</v></c>'
        '<c r="B1" t="inlineStr"><is><t>GCL Tech</t></is></c>'
        '<c r="C1" t="inlineStr"><is><t>股本</t></is></c>'
        '<c r="D1" t="inlineStr"><is><t>股本證券(主板)</t></is></c>'
        '<c r="Q1" t="inlineStr"><is><t>HKD</t></is></c>'
        '</row></sheetData></worksheet>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    xlsx_bytes = buf.getvalue()

    net_calls = {"xlsx": 0, "qt": 0}
    monkeypatch.setattr(dl, "_http_get_bytes", lambda url, timeout=25.0, attempts=3: (net_calls.__setitem__("xlsx", net_calls["xlsx"] + 1) or xlsx_bytes))
    monkeypatch.setattr(dl, "_fetch_qt_metadata", lambda codes: (net_calls.__setitem__("qt", net_calls["qt"] + 1) or {"03800": {"price": 0.55, "lot": 1000, "mcapYi": 150.0}}))

    items = dl.load_hkex_universe(str(uni_dir))
    assert len(items) == 1
    assert items[0]["code"] == "03800"
    assert items[0]["price"] == 0.55
    assert items[0]["lot"] == 1000
    assert net_calls == {"xlsx": 1, "qt": 1}

    # Cache hit performs zero network calls
    items2 = dl.load_hkex_universe(str(uni_dir))
    assert items2[0]["code"] == "03800"
    assert net_calls == {"xlsx": 1, "qt": 1}

