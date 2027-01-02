"""Cross-language JS-vs-Python parity tests for HKEX quant modules.

Verifies:
  1. `node --check` syntax validity for all 3 ES2022 JS modules.
  2. Absence of banned legacy host strings and literal '$' in HKEX displayed text.
  3. Exact numerical parity (< 1e-4, verified to tighter precision) between
     `screener/trade-card.js` and `scripts/hkex_backtest/microstructure.py` across
     all 11 Phase 1 & Phase 2 tick tiers, snap modes, statutory fees (stamp duty
     ceiling + 0.0042% flat CCASS), Futu/IBKR schedules, and board-lot sizing.
  4. Exact parity (< 1e-4) between `screener/mini-backtest.js` and
     `scripts/hkex_backtest/corporate_actions.py` / `data_loader.py` / `indicators.py`
     using real cached 2,000-bar klines for 01211, 00883, 00700, 00941, 03800,
     00604, and 00020 (strict positivity, cumFactor=1.0, BYD 2025-06-10 split
     repair, CNOOC no negative adjusted prices, sub-1 HKD precision), plus F1-F7
     client backtest cost-stress sanity (40/50/75/100 bps).
  5. `screener/rule-builder.js` 24-field schema, nested AND/OR evaluation,
     localStorage presets, JSON import/export, and strict 2A empty default ruleset
     retaining < 1 HKD stocks.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS_DIR = str(_REPO_ROOT / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from hkex_backtest.corporate_actions import build_multiplicative_adjusted_bars
from hkex_backtest.data_loader import parse_kline_payload
from hkex_backtest.microstructure import (
    AFRC_LEVY_RATE,
    CCASS_SSF_RATE,
    SFC_LEVY_RATE,
    STAMP_DUTY_RATE,
    STATUTORY_ONE_WAY_RATE,
    STATUTORY_ROUND_TRIP_RATE,
    TRADING_FEE_RATE,
    calc_board_lot_sizing,
    calc_hkex_trade_fees,
    get_tick_size_2026,
    snap_to_tick_2026,
)
from hkex_backtest.strategies import build_stock_indicators

_SCREENER_DIR = _REPO_ROOT / "screener"
_TRADE_CARD_JS = _SCREENER_DIR / "trade-card.js"
_MINI_BT_JS = _SCREENER_DIR / "mini-backtest.js"
_RULE_BUILDER_JS = _SCREENER_DIR / "rule-builder.js"
_PORTFOLIO_SIM_JS = _SCREENER_DIR / "portfolio-sim.js"
_HKEX_QUANT_JS = _SCREENER_DIR / "hkex-quant.js"
_KLINE_CACHE_DIR = Path("/home/antigravity/.cache/hkex_backtest_2000d/klines")
_PARITY_CODES = ("01211", "00883", "00700", "00941", "03800", "00604", "00020")
_REQUIRED_RULE_FIELDS = (
    "priceTier",
    "rawClose",
    "avgTo20M",
    "rsi6",
    "rsi14",
    "weeklyRsi14",
    "trendAligned",
    "bbSqueeze",
    "bbWidthPctile",
    "donchian55High",
    "pocketPivot",
    "obv60dHigh",
    "weeklyBull",
    "rs60dVsHsi",
    "volRatio20",
    "topDivWarning",
    "bottomDivSignal",
    "shortSell",
    "mcapYi",
    "pe",
    "pb",
    "divYield",
    "isStale",
    "triggeredFamilies",
)


def _run_node_json(script: str, payload: dict | None = None) -> dict:
    # package.json uses "type": "module", so load browser IIFEs through Node vm
    # with both window.* and module.exports wired to verify dual-environment exports.
    prelude = """
    const _fs = require("fs");
    const _vm = require("vm");
    const _path = require("path");
    function loadBrowserModule(relPath, globalName, extraGlobals = {}) {
      const code = _fs.readFileSync(_path.resolve(relPath), "utf8");
      const mod = { exports: {} };
      const ctx = {
        module: mod,
        exports: mod.exports,
        console,
        Math,
        Number,
        String,
        Boolean,
        Array,
        Object,
        Map,
        Set,
        RegExp,
        Date,
        JSON,
        BigInt,
        Error,
        RangeError,
        TypeError,
        Promise,
        setTimeout,
        clearTimeout,
        encodeURIComponent,
        parseInt,
        parseFloat,
        isFinite,
        isNaN,
        ...extraGlobals,
      };
      ctx.window = ctx;
      ctx.globalThis = ctx;
      _vm.runInNewContext(code, ctx, { filename: relPath });
      if (!ctx[globalName]) throw new Error(`Missing window.${globalName} in ${relPath}`);
      if (ctx[globalName] !== mod.exports) throw new Error(`module.exports !== window.${globalName} in ${relPath}`);
      return mod.exports;
    }
    """
    proc = subprocess.run(
        ["node", "--input-type=commonjs", "-e", prelude + "\n" + script],
        input=json.dumps(payload or {}),
        text=True,
        capture_output=True,
        cwd=str(_REPO_ROOT),
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node script failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# 1. Syntax & Static Policy Hygiene
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("js_path", [_TRADE_CARD_JS, _MINI_BT_JS, _RULE_BUILDER_JS, _PORTFOLIO_SIM_JS, _HKEX_QUANT_JS])
def test_node_check_syntax(js_path: Path) -> None:
    assert js_path.exists(), f"Missing {js_path}"
    proc = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node --check failed on {js_path.name}: {proc.stderr}"


@pytest.mark.parametrize("js_path", [_TRADE_CARD_JS, _MINI_BT_JS, _RULE_BUILDER_JS, _PORTFOLIO_SIM_JS, _HKEX_QUANT_JS])
def test_no_banned_host_or_literal_hk_dollar_sign(js_path: Path) -> None:
    import re

    content = js_path.read_text(encoding="utf-8")
    banned_host = ".".join(("web", "ifzq", "gtimg", "cn"))
    assert banned_host not in content, f"Banned legacy host found in {js_path.name}"
    # Remove regex end-of-line anchors (e.g. /\.HK$/, /0$/, /\d{4}-\d{2}-\d{2}$/)
    # and JS template literal interpolations (`${`) before checking for currency '$'.
    stripped = re.sub(r"\$(?=/[gimsuy]*[,);\s.])", "", content)
    stripped = stripped.replace("${", "")
    assert "HK$" not in stripped, f"Literal HK$ found in {js_path.name}"
    assert "US$" not in stripped, f"Literal US$ found in {js_path.name}"
    assert "$" not in stripped, f"Unexpected literal dollar sign found in {js_path.name}"


# ---------------------------------------------------------------------------
# 2. Trade Card vs microstructure.py Parity
# ---------------------------------------------------------------------------
def test_trade_card_microstructure_parity() -> None:
    tick_prices = [
        0.01, 0.085, 0.25, 0.251, 0.385, 0.445, 0.50, 0.505, 0.935,
        1.00, 5.00, 9.995, 10.00, 10.01, 15.00, 20.00, 20.02, 25.00,
        50.00, 50.05, 100.00, 100.10, 200.00, 200.20, 500.00, 500.50,
        1000.00, 1001.0, 2000.00, 2002.0, 5000.00, 5005.0, 9995.0,
    ]
    snap_cases = [
        (0.004, "nearest"),
        (0.009, "down"),
        (0.1234, "nearest"),
        (0.1234, "down"),
        (0.1234, "up"),
        (0.3825, "nearest"),
        (0.3825, "down"),
        (0.3825, "up"),
        (10.005, "nearest"),
        (10.005, "down"),
        (10.005, "up"),
        (12.345, "nearest"),
        (25.01, "nearest"),
        (25.01, "up"),
        (59.925, "nearest"),
        (350.70, "nearest"),
        (500.25, "nearest"),
        (1000.5, "nearest"),
        (2001.0, "nearest"),
        (5002.5, "nearest"),
    ]
    fee_cases = [
        (1e-10, "futu", False),
        (0.01, "futu", False),
        (1000, "futu", False),
        (1000.0001, "futu", False),
        (0.07 * 100_000, "futu", False),
        (0.14 * 50_000, "futu", False),
        (0.14 * 100_000, "futu", False),
        (0.28 * 100_000, "futu", False),
        (0.55 * 100_000, "futu", False),
        (1.10 * 50_000, "futu", False),
        (2.20 * 50_000, "futu", False),
        (2.20 * 50_000_000, "ibkr", False),
        (2001.0, "ibkr", False),
        (22_500.0, "ibkr", False),
        (22_500.0, "futu", False),
        (100_000.0, "ibkr", False),
        (100_000_001.0, "ibkr", False),
        (50_000.0, "futu", True),
        (50_000.0, "ibkr", True),
    ]
    sizing_cases = [
        (59.90, 54.10, 500, 100_000, 0.01, "futu"),
        (59.90, 54.10, 500, 100_000, 0.02, "ibkr"),
        (22.24, 20.10, 1000, 100_000, 0.015, "futu"),
        (350.60, 328.40, 100, 150_000, 0.02, "ibkr"),
        (0.385, 0.340, 1000, 50_000, 0.01, "futu"),
        (0.445, 0.395, 2000, 20_000, 0.01, "ibkr"),
        (0.085, 0.072, 10000, 10_000, 0.02, "futu"),
        (10.00, 9.50, 1000, 10_015, 0.50, "futu"),  # tight fee-inclusive capital cap
        (500.00, 480.00, 100, 10_000, 0.01, "futu"),  # zero_both
    ]

    js_script = """
    const tc = loadBrowserModule("./screener/trade-card.js", "HKEXTradeCard");
    const fs = require("fs");
    const input = JSON.parse(fs.readFileSync(0, "utf8"));
    const out = {
      constants: {
        STAMP_DUTY_RATE: tc.STAMP_DUTY_RATE,
        TRADING_FEE_RATE: tc.TRADING_FEE_RATE,
        SFC_LEVY_RATE: tc.SFC_LEVY_RATE,
        AFRC_LEVY_RATE: tc.AFRC_LEVY_RATE,
        CCASS_SSF_RATE: tc.CCASS_SSF_RATE,
        STATUTORY_ONE_WAY_RATE: tc.STATUTORY_ONE_WAY_RATE,
        STATUTORY_ROUND_TRIP_RATE: tc.STATUTORY_ROUND_TRIP_RATE,
      },
      ticksP2: input.tickPrices.map((p) => tc.getTickSize2026(p, 2)),
      ticksP1: [0.25, 0.50, 0.505, 5.0, 10.0, 15.0, 25.0, 55.0].map((p) => tc.getTickSize2026(p, 1)),
      snapsP2: input.snapCases.map(([p, m]) => tc.snapToTick2026(p, m, 2)),
      fees: input.feeCases.map(([g, b, ex]) => tc.calcHkexTradeFees(g, b, { stampDutyExempt: ex })),
      sizing: input.sizingCases.map(([e, s, l, cap, r, b]) => tc.calcBoardLotSizing(e, s, l, cap, r, b)),
      formatted: {
        sub1: tc.formatHkdPrice(0.385),
        sub1_265: tc.formatHkdPrice(0.265),
        sub1tiny: tc.formatHkdPrice(0.0851),
        halfCent: tc.formatHkdPrice(2.065),
        halfCentHigh: tc.formatHkdPrice(9.015),
        tenExact: tc.formatHkdPrice(10.0),
        above10: tc.formatHkdPrice(10.01),
        above1: tc.formatHkdPrice(59.9),
        zero: tc.formatHkdPrice(0.0),
      },
      links: tc.buildDeepLinks({ code: "00700", modelLink: "../models/00700/index.html" }),
      linksSub1: tc.buildDeepLinks({ code: "03800" }),
    };
    process.stdout.write(JSON.stringify(out));
    """
    res = _run_node_json(
        js_script,
        {
            "tickPrices": tick_prices,
            "snapCases": snap_cases,
            "feeCases": fee_cases,
            "sizingCases": sizing_cases,
        },
    )

    # Constants
    assert math.isclose(res["constants"]["STAMP_DUTY_RATE"], STAMP_DUTY_RATE, abs_tol=1e-12)
    assert math.isclose(res["constants"]["TRADING_FEE_RATE"], TRADING_FEE_RATE, abs_tol=1e-12)
    assert math.isclose(res["constants"]["SFC_LEVY_RATE"], SFC_LEVY_RATE, abs_tol=1e-12)
    assert math.isclose(res["constants"]["AFRC_LEVY_RATE"], AFRC_LEVY_RATE, abs_tol=1e-12)
    assert math.isclose(res["constants"]["CCASS_SSF_RATE"], CCASS_SSF_RATE, abs_tol=1e-12)
    assert math.isclose(res["constants"]["STATUTORY_ONE_WAY_RATE"], STATUTORY_ONE_WAY_RATE, abs_tol=1e-12)
    assert math.isclose(res["constants"]["STATUTORY_ROUND_TRIP_RATE"], STATUTORY_ROUND_TRIP_RATE, abs_tol=1e-12)

    # Phase 2 ticks (all 11 tiers & boundaries)
    for p, js_tick in zip(tick_prices, res["ticksP2"]):
        py_tick = get_tick_size_2026(p)
        assert math.isclose(js_tick, py_tick, abs_tol=1e-12), f"Tick mismatch at {p}: js={js_tick} py={py_tick}"

    # Phase 1 ticks (Aug 2025 – Aug 2026)
    expected_p1 = [0.001, 0.005, 0.01, 0.01, 0.01, 0.01, 0.02, 0.05]
    assert res["ticksP1"] == expected_p1

    # Snap modes
    for (p, mode), js_snap in zip(snap_cases, res["snapsP2"]):
        py_snap = snap_to_tick_2026(p, mode)
        assert math.isclose(js_snap, py_snap, abs_tol=1e-9), f"Snap mismatch at ({p}, {mode}): js={js_snap} py={py_snap}"

    # Itemized fees
    for (gross, broker, exempt), js_f in zip(fee_cases, res["fees"]):
        py_f = calc_hkex_trade_fees(gross, broker, stamp_duty_exempt=exempt)
        for js_k, py_k in (
            ("stampDuty", "stamp_duty"),
            ("tradingFee", "trading_fee"),
            ("sfcLevy", "sfc_levy"),
            ("afrcLevy", "afrc_levy"),
            ("ccassSsf", "ccass_ssf"),
            ("statutoryTotal", "statutory_total"),
            ("brokerCommission", "broker_commission"),
            ("platformFee", "platform_fee"),
            ("brokerTotal", "broker_total"),
            ("totalOneWayHkd", "total_one_way_hkd"),
            ("estimatedRoundTripHkd", "estimated_round_trip_hkd"),
            ("effectiveOneWayRate", "effective_one_way_rate"),
            ("effectiveRoundTripRate", "effective_round_trip_rate"),
        ):
            assert math.isclose(js_f[js_k], py_f[py_k], rel_tol=1e-9, abs_tol=1e-9), (
                f"Fee mismatch for ({gross}, {broker}, {exempt}) field {js_k}: js={js_f[js_k]} py={py_f[py_k]}"
            )

    # Board-lot sizing
    for (entry, stop, lot, cap, risk, broker), js_s in zip(sizing_cases, res["sizing"]):
        py_s = calc_board_lot_sizing(cap, risk, entry, stop, lot, broker)
        assert js_s["lots"] == py_s["lots"]
        assert js_s["shares"] == py_s["shares"]
        assert js_s["lotsByRisk"] == py_s["lots_by_risk"]
        assert js_s["lotsByCapital"] == py_s["lots_by_capital"]
        assert js_s["limitingConstraint"] == py_s["limiting_constraint"]
        for js_k, py_k in (
            ("entryPrice", "entry_price"),
            ("stopPrice", "stop_price"),
            ("riskPerShareHkd", "risk_per_share_hkd"),
            ("oneLotCostHkd", "one_lot_cost_hkd"),
            ("oneLotRiskHkd", "one_lot_risk_hkd"),
            ("riskBudgetHkd", "risk_budget_hkd"),
            ("entryNotionalHkd", "entry_notional_hkd"),
            ("entryFeesHkd", "entry_fees_hkd"),
            ("totalEntryCashHkd", "total_entry_cash_hkd"),
            ("totalRiskHkd", "total_risk_hkd"),
            ("estimatedRoundTripFeesHkd", "estimated_round_trip_fees_hkd"),
            ("totalRiskInclFeesHkd", "total_risk_incl_fees_hkd"),
            ("target1rPrice", "target_1r_price"),
            ("target2rPrice", "target_2r_price"),
            ("target3rPrice", "target_3r_price"),
        ):
            assert math.isclose(js_s[js_k], py_s[py_k], rel_tol=1e-9, abs_tol=1e-4), (
                f"Sizing mismatch for ({entry}, {stop}, {lot}, {cap}, {risk}, {broker}) {js_k}: js={js_s[js_k]} py={py_s[py_k]}"
            )

    # Price formatting (4dp if < 1, 3dp if [1, 10], 2dp if > 10, zero $)
    assert res["formatted"]["sub1"] == "0.3850 港元"
    assert res["formatted"]["sub1_265"] == "0.2650 港元"
    assert res["formatted"]["sub1tiny"] == "0.0851 港元"
    assert res["formatted"]["halfCent"] == "2.065 港元"
    assert res["formatted"]["halfCentHigh"] == "9.015 港元"
    assert res["formatted"]["tenExact"] == "10.000 港元"
    assert res["formatted"]["above10"] == "10.01 港元"
    assert res["formatted"]["above1"] == "59.90 港元"
    assert res["formatted"]["zero"] == "0.0000 港元"
    for v in res["formatted"].values():
        assert chr(36) not in v

    # Deep links
    assert res["links"]["futu"] == "https://www.futunn.com/stock/00700-HK"
    assert res["links"]["moomoo"] == "https://www.moomoo.com/stock/00700-HK"
    assert res["links"]["aastocks"] == "https://www.aastocks.com/tc/stocks/quote/quick-quote.aspx?symbol=00700"
    assert "HKEX%3A700" in res["links"]["tradingview"]
    assert res["links"]["rsiDivergence"] == "../rsi-divergence/index.html?code=00700"
    assert res["links"]["modelLink"] == "../models/00700/index.html"
    assert res["linksSub1"]["rsiDivergence"] == "../rsi-divergence/index.html?code=03800"
    assert res["linksSub1"]["modelLink"] is None


# ---------------------------------------------------------------------------
# 3. Mini-Backtest vs corporate_actions.py / indicators.py Parity (Real Klines)
# ---------------------------------------------------------------------------
def test_mini_backtest_corporate_actions_and_indicators_parity() -> None:
    missing = [c for c in _PARITY_CODES if not (_KLINE_CACHE_DIR / f"hk{c}_2000.json").exists()]
    if missing:
        pytest.skip(f"Cached klines missing for {missing}")

    js_script = """
    const fs = require("fs");
    const mb = loadBrowserModule("./screener/mini-backtest.js", "HKEXMiniBacktest");
    const input = JSON.parse(fs.readFileSync(0, "utf8"));
    const results = {};
    for (const code of input.codes) {
      const payload = JSON.parse(fs.readFileSync(`${input.cacheDir}/hk${code}_2000.json`, "utf8"));
      const parsed = mb.parseTencentPayload(payload, code);
      const { adjustedBars, anomalies } = mb.adjustBarsMultiplicative(parsed.bars);
      const item = {
        count: adjustedBars.length,
        latestDate: adjustedBars[adjustedBars.length - 1].date,
        latestCumFactor: adjustedBars[adjustedBars.length - 1].cumFactor,
        minOhlc: Math.min(...adjustedBars.map((b) => Math.min(b.open, b.high, b.low, b.close))),
        dates: adjustedBars.map((b) => b.date),
        closes: adjustedBars.map((b) => b.close),
        opens: adjustedBars.map((b) => b.open),
        adjVols: adjustedBars.map((b) => b.adjVolume),
        cumFactors: adjustedBars.map((b) => b.cumFactor),
        amounts: adjustedBars.map((b) => b.amountHkd),
        anomalyCount: anomalies.length,
      };
      if (code === "00700") {
        const ind = mb.buildStockIndicators(adjustedBars);
        const last = adjustedBars.length - 1;
        item.lastInd = {
          sma50: ind.sma50[last],
          ema20: ind.ema20[last],
          rsi14: ind.rsi14[last],
          atr14: ind.atr14[last],
          macdDif: ind.macdDif[last],
          macdHist: ind.macdHist[last],
          wkRsi14: ind.wkRsi14[last],
        };
      }
      if (code === "01211") {
        item.btStress = [40, 50, 75, 100].map((bps) => {
          const r = mb.runClientBacktest(adjustedBars, "F1a_EMA_PULLBACK", bps);
          return {
            bps,
            nTrades: r.metrics.nTrades,
            totalReturn: r.metrics.totalReturn,
            eqLen: r.equityCurve.length,
            bhLen: r.buyHoldCurve.length,
            ddLen: r.drawdownCurve.length,
          };
        });
        item.familyChecks = ["F1", "F2", "F3", "F4", "F5", "F6", "F7"].map((fam) => {
          const r = mb.runClientBacktest(adjustedBars, fam, 50);
          return { fam, strategyId: r.strategyId, nTrades: r.metrics.nTrades, finite: Number.isFinite(r.metrics.totalReturn) };
        });
      }
      results[code] = item;
    }
    process.stdout.write(JSON.stringify(results));
    """
    js_all = _run_node_json(js_script, {"codes": list(_PARITY_CODES), "cacheDir": str(_KLINE_CACHE_DIR)})

    for code in _PARITY_CODES:
        raw_payload = json.loads((_KLINE_CACHE_DIR / f"hk{code}_2000.json").read_text(encoding="utf-8"))
        py_raw = parse_kline_payload(raw_payload, f"hk{code}")
        py_adj, _ = build_multiplicative_adjusted_bars(py_raw)
        js_res = js_all[code]

        assert js_res["count"] == len(py_adj), f"{code} bar count mismatch"
        assert js_res["latestDate"] == py_adj[-1].date
        assert js_res["latestCumFactor"] == 1.0
        assert js_res["minOhlc"] > 0.0, f"{code} has non-positive adjusted OHLC: {js_res['minOhlc']}"

        max_close_diff = 0.0
        max_fac_diff = 0.0
        max_vol_rel_diff = 0.0
        for i, py_b in enumerate(py_adj):
            assert js_res["dates"][i] == py_b.date
            c_diff = abs(js_res["closes"][i] - py_b.close)
            f_diff = abs(js_res["cumFactors"][i] - py_b.cum_factor)
            if c_diff > max_close_diff:
                max_close_diff = c_diff
            if f_diff > max_fac_diff:
                max_fac_diff = f_diff
            if py_b.adj_volume > 0:
                v_rel = abs(js_res["adjVols"][i] - py_b.adj_volume) / py_b.adj_volume
                if v_rel > max_vol_rel_diff:
                    max_vol_rel_diff = v_rel
            assert abs(js_res["amounts"][i] - py_b.amount_hkd) < 1e-3

        assert max_close_diff < 1e-4, f"{code} max close diff={max_close_diff}"
        assert max_fac_diff < 1e-6, f"{code} max cumFactor diff={max_fac_diff}"
        assert max_vol_rel_diff < 1e-6, f"{code} max adjVolume rel diff={max_vol_rel_diff}"

        # BYD 01211 split cliff repair verification (2025-06-10 10-for-20 + pre-split dividend)
        if code == "01211":
            idx_ex = js_res["dates"].index("2025-06-10")
            adj_ret = js_res["closes"][idx_ex] / js_res["closes"][idx_ex - 1] - 1.0
            assert abs(adj_ret) < 0.15, f"BYD 2025-06-10 cliff NOT repaired: adj_ret={adj_ret}"
            assert math.isclose(adj_ret, 0.037056, abs_tol=1e-3)

            # Cost stress monotonic decay: 40 >= 50 >= 75 >= 100 bps
            rets = [x["totalReturn"] for x in js_res["btStress"]]
            for x in js_res["btStress"]:
                assert x["eqLen"] == js_res["count"]
                assert x["bhLen"] == js_res["count"]
                assert x["ddLen"] == js_res["count"]
            if js_res["btStress"][0]["nTrades"] > 0:
                assert rets[0] >= rets[1] >= rets[2] >= rets[3]
            assert all(fc["finite"] for fc in js_res["familyChecks"])

        # Sub-1 HKD precision check
        if code in ("03800", "00604", "00020"):
            assert js_res["closes"][-1] < 1.0
            assert js_res["closes"][-1] > 0.01

        # Indicator parity on Tencent 00700
        if code == "00700":
            py_ind = build_stock_indicators(py_adj)
            last = len(py_adj) - 1
            js_ind = js_res["lastInd"]
            for js_k, py_k in (
                ("sma50", "sma50"),
                ("ema20", "ema20"),
                ("rsi14", "rsi14"),
                ("atr14", "atr14"),
                ("macdDif", "macd_dif"),
                ("macdHist", "macd_hist"),
                ("wkRsi14", "wk_rsi14"),
            ):
                assert math.isclose(js_ind[js_k], py_ind[py_k][last], rel_tol=1e-6, abs_tol=1e-4), (
                    f"00700 indicator mismatch {js_k}: js={js_ind[js_k]} py={py_ind[py_k][last]}"
                )


# ---------------------------------------------------------------------------
# 4. Rule Builder Schema, 2A Empty Default & Nested AND/OR Evaluation
# ---------------------------------------------------------------------------
def test_rule_builder_nested_and_or_and_2a_default() -> None:
    js_script = """
    const store = new Map();
    const localStorageMock = {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
      removeItem: (k) => store.delete(k),
    };
    const rb = loadBrowserModule("./screener/rule-builder.js", "HKEXRuleBuilder", { localStorage: localStorageMock });

    const sub1Stock = {
      code: "03800",
      priceTier: "lt_1_hkd",
      rawClose: 0.385,
      avgTo20M: 18.5,
      rsi6: 22.0,
      rsi14: 48.0,
      weeklyRsi14: 55.0,
      trendAligned: true,
      bbSqueeze: false,
      bbWidthPctile: 35,
      donchian55High: false,
      pocketPivot: true,
      obv60dHigh: true,
      weeklyBull: true,
      rs60dVsHsi: 0.12,
      volRatio20: 1.8,
      topDivWarning: false,
      bottomDivSignal: true,
      shortSell: false,
      mcapYi: 120,
      pe: null,
      pb: 0.85,
      divYield: 0,
      isStale: false,
      triggeredFamilies: ["F1", "F5"],
    };
    const largeCapWarn = {
      code: "00700",
      priceTier: "gte_20_hkd",
      rawClose: 350.6,
      avgTo20M: 5200,
      rsi6: 75.0,
      rsi14: 68.0,
      weeklyRsi14: 62.0,
      trendAligned: false,
      bbSqueeze: true,
      bbWidthPctile: 12,
      donchian55High: true,
      pocketPivot: false,
      obv60dHigh: false,
      weeklyBull: true,
      rs60dVsHsi: 0.03,
      volRatio20: 1.1,
      topDivWarning: true,
      bottomDivSignal: false,
      shortSell: true,
      mcapYi: 32000,
      pe: 18.5,
      pb: 3.1,
      divYield: 1.2,
      isStale: false,
      triggeredFamilies: ["F2"],
    };

    const def = rb.createDefaultRuleSet();
    const nested = {
      name: "測試巢狀",
      logic: "AND",
      rules: [
        { field: "avgTo20M", op: "gte", value: 10 },
        { field: "isStale", op: "is_false", value: false },
        {
          logic: "OR",
          rules: [
            { field: "priceTier", op: "eq", value: "lt_1_hkd" },
            { field: "triggeredFamilies", op: "contains_all", value: ["F2", "F7"] },
          ],
        },
        { field: "pe", op: "is_null", value: null },
      ],
    };

    const saveRes = rb.saveRuleSet("preset_a", nested);
    const loaded = rb.loadSavedRuleSets();
    const exported = rb.exportRuleSetJson(nested);
    const imported = rb.importRuleSetJson(exported);
    const deleted = rb.deleteRuleSet("preset_a");
    const afterDelete = rb.loadSavedRuleSets();

    const out = {
      storageKey: rb.STORAGE_KEY,
      fieldKeys: rb.FIELDS.map((f) => f.key),
      defaultRulesLen: def.rules.length,
      defaultMatchesSub1: rb.evaluateStock(sub1Stock, def),
      defaultMatchesLarge: rb.evaluateStock(largeCapWarn, def),
      nestedSub1: rb.evaluateStock(sub1Stock, nested),
      nestedLarge: rb.evaluateStock(largeCapWarn, nested),
      betweenTrue: rb.evaluateStock(sub1Stock, { logic: "AND", rules: [{ field: "rsi14", op: "between", value: [40, 50] }] }),
      betweenFalse: rb.evaluateStock(largeCapWarn, { logic: "AND", rules: [{ field: "rsi14", op: "between", value: [40, 50] }] }),
      saveOk: saveRes.ok,
      loadedHasPreset: Boolean(loaded.preset_a),
      importOk: imported.ok,
      importMatches: imported.ok && rb.evaluateStock(sub1Stock, imported.ruleSet) === true,
      deleted,
      afterDeleteKeys: Object.keys(afterDelete),
    };
    process.stdout.write(JSON.stringify(out));
    """
    res = _run_node_json(js_script)

    assert res["storageKey"] == "gemcodex_hkex_quant_rules_v1"
    for f in _REQUIRED_RULE_FIELDS:
        assert f in res["fieldKeys"], f"Missing required field {f} in rule-builder.js"
    assert res["defaultRulesLen"] == 0
    assert res["defaultMatchesSub1"] is True
    assert res["defaultMatchesLarge"] is True
    assert res["nestedSub1"] is True
    assert res["nestedLarge"] is False
    assert res["betweenTrue"] is True
    assert res["betweenFalse"] is False
    assert res["saveOk"] is True
    assert res["loadedHasPreset"] is True
    assert res["importOk"] is True
    assert res["importMatches"] is True
    assert res["deleted"] is True
    assert res["afterDeleteKeys"] == []


def test_rule_builder_southbound_fields() -> None:
    js_script = """
    const store = new Map();
    const localStorageMock = {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
      removeItem: (k) => store.delete(k),
    };
    const rb = loadBrowserModule("./screener/rule-builder.js", "HKEXRuleBuilder", { localStorage: localStorageMock });
    const stockYes = { sbEligible: true, sbHoldingPct: 12.5, sbNetInflow1dM: 120.4, sbNetInflow5dM: 350.0 };
    const stockNo = { sbEligible: false, sbHoldingPct: null, sbNetInflow1dM: null, sbNetInflow5dM: null };
    const rs = {
      logic: "AND",
      rules: [
        { field: "sbEligible", op: "is_true", value: true },
        { field: "sbHoldingPct", op: "gte", value: 10 },
        { field: "sbNetInflow1dM", op: "gt", value: 0 },
        { field: "sbNetInflow5dM", op: "gte", value: 100 },
      ],
    };
    process.stdout.write(JSON.stringify({
      keys: rb.FIELDS.map((f) => f.key),
      matchYes: rb.evaluateStock(stockYes, rs),
      matchNo: rb.evaluateStock(stockNo, rs),
    }));
    """
    res = _run_node_json(js_script)
    for k in ("sbEligible", "sbHoldingPct", "sbNetInflow1dM", "sbNetInflow5dM"):
        assert k in res["keys"], f"Missing Southbound field {k} in rule-builder.js"
    assert res["matchYes"] is True
    assert res["matchNo"] is False


def test_portfolio_sim_js_python_parity() -> None:
    from hkex_backtest.portfolio import SIZING_MODES, _calc_target_alloc, calc_liq_score_int, simulate_portfolio_curve

    synth_tape = {
        "dates": ["2024-04-02", "2024-04-03", "2024-04-04", "2024-04-05", "2024-04-08"],
        "codes": ["00001", "00002", "00003", "00004"],
        "hsiRegime": [2, 0, 0, 1, 2],
        "strategies": {
            "S1": {
                "e": [0, 1, 1, 2, 3],
                "x": [0, 3, 2, 4, 4],  # includes same-day xi == ei at day 0
                "r": [650, -320, 480, 190, 210],
                "p": [1, 0, 2, 0, 3],
                "g": [2, 0, 0, 0, 1],
                "c": [0, 1, 2, 3, 0],
                "rs": [500, 300, 950, 400, 600],
                "l": [20, 800, 100, 50, 300],
                "a": [200, 800, 400, 600, 300],
                "m": [55, 180, 35, 120, 42],
            },
            "S2": {
                "e": [1, 2, 3],
                "x": [3, 4, 4],
                "r": [300, -150, 500],
                "p": [0, 1, 2],
                "g": [0, 0, 1],
                "c": [1, 0, 2],
                "rs": [650, 700, 200],
                "l": [90, 400, 1200],
                "a": [500, 300, 750],
                "m": [220, 40, 30],
            },
        },
    }

    impact_combos = [
        ("fixed", None),
        ("sqrt_hkex", None),
        ("sqrt_stress", None),
        ("sqrt_hkex", 2.0),
        ("micro_tick", None),
    ]
    combos = [
        (overlay, pfilter, bps, rmode, imode, pcap, szmode)
        for overlay in ("native", "cash_100", "half_slots")
        for pfilter in ("all", "gte_1_hkd", "lt_1_hkd")
        for bps in (50, 75, 100)
        for rmode in ("rs_liq_blend", "rs_desc", "liq_desc", "fifo_code")
        for imode, pcap in impact_combos
        for szmode in SIZING_MODES
        if (
            (bps == 50 and imode == "fixed" and pcap is None and szmode == "equal_slot")
            or (overlay == "native" and pfilter == "all" and bps == 50 and szmode == "equal_slot")
            or (overlay == "native" and pfilter == "all" and bps == 50 and imode == "fixed" and pcap is None)
        )
    ]

    # Verify calc_liq_score_int exact parity across log10 boundary values
    liq_vals = [1, 5, 10, 15, 50, 100, 316, 417, 1000, 5000, 10000, 25000]
    liq_js = _run_node_json(
        """
        const ps = loadBrowserModule("./screener/portfolio-sim.js", "HKEXPortfolioSim");
        const fs = require("fs");
        const input = JSON.parse(fs.readFileSync(0, "utf8"));
        process.stdout.write(JSON.stringify(input.vals.map((v) => ps.calcLiqScoreInt(v))));
        """,
        {"vals": liq_vals},
    )
    assert liq_js == [calc_liq_score_int(v) for v in liq_vals], (
        f"calcLiqScoreInt mismatch: js={liq_js} py={[calc_liq_score_int(v) for v in liq_vals]}"
    )

    # Verify exact ATR14% target allocation math at 800 bps + inv_atr_400_balanced bounds [0.35, 1.15]
    expected_800 = {
        "equal_slot": 50_000.0,
        "inv_atr_300_def": 18_750.0,      # 0.375x
        "inv_atr_400": 25_000.0,          # 0.500x
        "inv_atr_400_balanced": 25_000.0, # 0.500x
        "risk_1pct_2atr": 31_250.0,       # 0.625x
    }
    alloc_js = _run_node_json(
        """
        const ps = loadBrowserModule("./screener/portfolio-sim.js", "HKEXPortfolioSim");
        const fs = require("fs");
        const input = JSON.parse(fs.readFileSync(0, "utf8"));
        const out = { at800: {} };
        for (const m of input.modes) out.at800[m] = ps.calcTargetAlloc(m, 500000, 10, 800);
        out.balLowAtr = ps.calcTargetAlloc("inv_atr_400_balanced", 500000, 10, 150);
        out.balHighAtr = ps.calcTargetAlloc("inv_atr_400_balanced", 500000, 10, 2000);
        process.stdout.write(JSON.stringify(out));
        """,
        {"modes": list(SIZING_MODES)},
    )
    for m, exp in expected_800.items():
        assert math.isclose(_calc_target_alloc(m, 500_000.0, 10, 800), exp, abs_tol=1e-9)
        assert math.isclose(alloc_js["at800"][m], exp, abs_tol=1e-9)
    assert math.isclose(_calc_target_alloc("inv_atr_400_balanced", 500_000.0, 10, 150), 57_500.0, abs_tol=1e-9)
    assert math.isclose(alloc_js["balLowAtr"], 57_500.0, abs_tol=1e-9)
    assert math.isclose(_calc_target_alloc("inv_atr_400_balanced", 500_000.0, 10, 2000), 17_500.0, abs_tol=1e-9)
    assert math.isclose(alloc_js["balHighAtr"], 17_500.0, abs_tol=1e-9)

    def _compare(tape: dict, sids: list[str], init_cap: float, max_pos: int, label: str, combo_list: list) -> None:
        js_script = """
        const ps = loadBrowserModule("./screener/portfolio-sim.js", "HKEXPortfolioSim");
        const fs = require("fs");
        const input = JSON.parse(fs.readFileSync(0, "utf8"));
        const out = input.combos.map(([overlay, pfilter, bps, rmode, imode, pcap, szmode]) =>
          ps.simulatePortfolioCurve(input.tape, {
            strategyIds: input.sids,
            initialCapitalHkd: input.initCap,
            maxPositions: input.maxPos,
            costBps: bps,
            bearOverlay: overlay,
            priceFilter: pfilter,
            rankMode: rmode,
            impactMode: imode,
            maxParticipationPct: pcap,
            sizingMode: szmode,
          })
        );
        process.stdout.write(JSON.stringify(out));
        """
        js_results = _run_node_json(
            js_script,
            {"tape": tape, "sids": sids, "initCap": init_cap, "maxPos": max_pos, "combos": combo_list},
        )
        for (overlay, pfilter, bps, rmode, imode, pcap, szmode), js_res in zip(combo_list, js_results):
            py_res = simulate_portfolio_curve(
                tape,
                strategy_ids=sids,
                initial_capital_hkd=init_cap,
                max_positions=max_pos,
                cost_bps=bps,
                bear_overlay=overlay,
                price_filter=pfilter,
                rank_mode=rmode,
                impact_mode=imode,
                max_participation_pct=pcap,
                sizing_mode=szmode,
            )
            assert js_res["rankMode"] == py_res["rankMode"] == rmode
            assert js_res["impactMode"] == py_res["impactMode"] == imode
            assert js_res["sizingMode"] == py_res["sizingMode"] == szmode
            assert js_res["maxParticipationPct"] == py_res["maxParticipationPct"] == pcap
            jm = js_res["metrics"]
            pm = py_res["metrics"]
            ctx = f"{label} cap={init_cap} rank={rmode} imp={imode} pcap={pcap} sz={szmode} overlay={overlay} price={pfilter} bps={bps}"
            for cnt_k in (
                "executedTrades",
                "closedTrades",
                "openAtEnd",
                "skippedFullSlot",
                "skippedDupCode",
                "skippedBear",
                "maxDrawdownDays",
                "liquidityCappedTrades",
            ):
                assert jm[cnt_k] == pm[cnt_k], f"Count mismatch ({ctx}) {cnt_k}: js={jm[cnt_k]} py={pm[cnt_k]}"
            for ratio_k in ("totalReturn", "cagr", "maxDrawdown", "winRate"):
                assert math.isclose(jm[ratio_k], pm[ratio_k], abs_tol=1e-6), (
                    f"Ratio mismatch ({ctx}) {ratio_k}: js={jm[ratio_k]} py={pm[ratio_k]}"
                )
            for stat_k in ("sharpe", "sortino", "calmar", "weeklySharpe", "monthlySharpe"):
                assert math.isclose(jm[stat_k], pm[stat_k], abs_tol=1e-4), (
                    f"Stat mismatch ({ctx}) {stat_k}: js={jm[stat_k]} py={pm[stat_k]}"
                )
            for diag_k in ("medianExecutedAdtM", "medianExecutedAtrPct", "avgImpactBps", "avgTotalCostBps", "zeroReturnDayPct"):
                assert math.isclose(jm[diag_k], pm[diag_k], abs_tol=1e-4), (
                    f"Diag mismatch ({ctx}) {diag_k}: js={jm[diag_k]} py={pm[diag_k]}"
                )
            for sh_k in ("top5ProfitSharePct", "top1ProfitSharePct"):
                if pm[sh_k] is None:
                    assert jm[sh_k] is None, f"Share mismatch ({ctx}) {sh_k}: js={jm[sh_k]} py=None"
                else:
                    assert math.isclose(jm[sh_k], pm[sh_k], abs_tol=1e-6), (
                        f"Share mismatch ({ctx}) {sh_k}: js={jm[sh_k]} py={pm[sh_k]}"
                    )
            assert len(js_res["topContributors"]) == len(py_res["topContributors"]), (
                f"Contributor count mismatch ({ctx})"
            )
            for jc, pc in zip(js_res["topContributors"], py_res["topContributors"]):
                assert jc["code"] == pc["code"] and jc["trades"] == pc["trades"], (
                    f"Contributor code/trades mismatch ({ctx}): js={jc} py={pc}"
                )
                assert math.isclose(jc["netPnlHkd"], pc["netPnlHkd"], abs_tol=0.02), (
                    f"Contributor PnL mismatch ({ctx}): js={jc} py={pc}"
                )
                # Python round(x, 1) uses round-half-to-even while JS Math.round uses round-half-up (e.g. 2717/4 = 679.25 -> 679.2 vs 679.3)
                assert math.isclose(jc["avgAdt20M"], pc["avgAdt20M"], abs_tol=0.100001), (
                    f"Contributor avgAdt20M mismatch ({ctx}): js={jc} py={pc}"
                )
            assert math.isclose(jm["finalEquityHkd"], pm["finalEquityHkd"], abs_tol=0.02), (
                f"Final equity mismatch ({ctx}): js={jm['finalEquityHkd']} py={pm['finalEquityHkd']}"
            )
            assert len(js_res["yearlyReturns"]) == len(py_res["yearlyReturns"])
            for jy, py in zip(js_res["yearlyReturns"], py_res["yearlyReturns"]):
                assert jy["year"] == py["year"] and jy["tradesClosed"] == py["tradesClosed"]
                assert math.isclose(jy["returnPct"], py["returnPct"], abs_tol=0.01)

    _compare(synth_tape, ["S1", "S2"], 100_000.0, 2, "synth", combos)

    # Explicit slot-starvation guard check for inv_atr_400_balanced:
    # Day 0 buys code 0 (low ATR 100 -> 1.15x = 38.33k of 100k, 3 slots -> cash left 61.67k, 2 remaining slots).
    # Day 1 buys code 1 (low ATR 100) capped at (cash / 2) * 1.15 = 35.46k instead of 38.33k.
    starve_tape = {
        "dates": ["2024-04-02", "2024-04-03", "2024-04-04", "2024-04-05", "2024-04-08", "2024-04-09"],
        "codes": ["00001", "00002", "00003"],
        "hsiRegime": [2, 2, 2, 2, 2, 2],
        "strategies": {
            "S1": {
                "e": [0, 1, 2],
                "x": [5, 5, 5],
                "r": [0, 1000, 0],
                "p": [1, 1, 1],
                "g": [2, 2, 2],
                "c": [0, 1, 2],
                "rs": [500, 500, 500],
                "l": [500, 500, 500],
                "a": [100, 100, 100],
                "m": [50, 50, 50],
            }
        },
    }
    _compare(starve_tape, ["S1"], 100_000.0, 3, "starve", [("native", "all", 50, "fifo_code", "fixed", None, "inv_atr_400_balanced")])
    r_bal = simulate_portfolio_curve(starve_tape, strategy_ids=["S1"], initial_capital_hkd=100_000, max_positions=3, cost_bps=0, sizing_mode="inv_atr_400_balanced")
    r_unbal = simulate_portfolio_curve(starve_tape, strategy_ids=["S1"], initial_capital_hkd=100_000, max_positions=3, cost_bps=0, sizing_mode="inv_atr_400")
    # Unbalanced 1.5x gives code 0=50k, code 1=50k -> code 2 starved (2 trades only), whereas balanced executes all 3!
    assert r_unbal["metrics"]["executedTrades"] == 2
    assert r_bal["metrics"]["executedTrades"] == 3

    # Explicit 1-slot contention check:
    contention_tape = {
        "dates": ["2024-04-02", "2024-04-03"],
        "codes": ["00001", "00002", "00003", "00004"],
        "hsiRegime": [2, 2],
        "strategies": {
            "S1": {
                "e": [0, 0, 0, 0],
                "x": [1, 1, 1, 1],
                "r": [-500, 200, 1000, 700],
                "p": [1, 1, 1, 1],
                "g": [2, 2, 2, 2],
                "c": [0, 1, 2, 3],
                "rs": [100, 500, 990, 800],
                "l": [50, 1000, 10, 800],
                "a": [350, 350, 350, 350],
                "m": [50, 50, 50, 50],
            }
        },
    }
    r_fifo = simulate_portfolio_curve(contention_tape, strategy_ids=["S1"], initial_capital_hkd=100_000, max_positions=1, cost_bps=0, rank_mode="fifo_code")
    r_rs = simulate_portfolio_curve(contention_tape, strategy_ids=["S1"], initial_capital_hkd=100_000, max_positions=1, cost_bps=0, rank_mode="rs_desc")
    r_liq = simulate_portfolio_curve(contention_tape, strategy_ids=["S1"], initial_capital_hkd=100_000, max_positions=1, cost_bps=0, rank_mode="liq_desc")
    r_blend = simulate_portfolio_curve(contention_tape, strategy_ids=["S1"], initial_capital_hkd=100_000, max_positions=1, cost_bps=0, rank_mode="rs_liq_blend")
    assert math.isclose(r_fifo["metrics"]["totalReturn"], -0.05, abs_tol=1e-6)
    assert math.isclose(r_rs["metrics"]["totalReturn"], 0.10, abs_tol=1e-6)
    assert math.isclose(r_liq["metrics"]["totalReturn"], 0.02, abs_tol=1e-6)
    assert math.isclose(r_blend["metrics"]["totalReturn"], 0.07, abs_tol=1e-6)

    real_tape_path = _REPO_ROOT / "data" / "hkex-portfolio-oos-trades.json"
    if real_tape_path.exists():
        real_tape = json.loads(real_tape_path.read_text(encoding="utf-8"))
        top4 = ["F7b_RS_NEW_HIGH", "F1b_MINERVINI_S2_RG", "F7a_XS_RS_MOM", "F6b_MTF_WK_RSI50_SQZ"]
        real_combos = [
            ("native", "all", 50, rmode, imode, pcap, "equal_slot")
            for rmode in ("rs_liq_blend", "rs_desc", "liq_desc", "fifo_code")
            for imode, pcap in impact_combos
        ] + [
            ("native", "all", 50, rmode, "fixed", None, szmode)
            for rmode in ("rs_liq_blend", "rs_desc", "liq_desc")
            for szmode in SIZING_MODES
        ] + [
            ("cash_100", "all", 50, "rs_liq_blend", "fixed", None, "inv_atr_300_def"),
            ("cash_100", "all", 50, "rs_liq_blend", "fixed", None, "inv_atr_400_balanced"),
            ("cash_100", "all", 50, "rs_liq_blend", "fixed", None, "equal_slot"),
            ("native", "gte_1_hkd", 50, "rs_liq_blend", "fixed", None, "equal_slot"),
            ("native", "gte_1_hkd", 50, "rs_desc", "fixed", None, "equal_slot"),
        ]
        _compare(real_tape, top4, 500_000.0, 10, "real_500k", real_combos)
        _compare(real_tape, top4, 10_000_000.0, 10, "real_10m", [
            ("native", "all", 50, rmode, imode, pcap, "equal_slot")
            for rmode in ("rs_liq_blend", "rs_desc", "liq_desc", "fifo_code")
            for imode, pcap in impact_combos
        ] + [
            ("native", "all", 50, rmode, "sqrt_hkex", 2.0, szmode)
            for rmode in ("rs_liq_blend", "rs_desc")
            for szmode in SIZING_MODES
        ])


def test_mini_backtest_v6_adjvol_holddays_and_stateless_f7a() -> None:
    js_script = """
    const mb = loadBrowserModule("./screener/mini-backtest.js", "HKEXMiniBacktest");
    const dates = [];
    const cur = new Date("2022-01-03T00:00:00Z");
    while (dates.length < 1000) {
      const wd = cur.getUTCDay();
      if (wd !== 0 && wd !== 6) dates.push(cur.toISOString().slice(0, 10));
      cur.setUTCDate(cur.getUTCDate() + 1);
    }
    const bars1000 = dates.map((d, i) => {
      const px = Math.pow(1.003, i);
      return {
        date: d,
        open: px,
        high: px * 1.01,
        low: px * 0.99,
        close: px,
        rawOpen: px,
        rawClose: px,
        volume: i === 500 ? 0 : (i < 980 ? 100 : 200),
        adjVolume: 200,
        amountHkd: 20000000,
      };
    });
    const bars420 = bars1000.slice(1000 - 420);
    const indCheck = mb.buildStockIndicators(bars1000);
    const r1000 = mb.runClientBacktest(bars1000, "F7a_XS_RS_MOM_RAW", 50);
    const r420 = mb.runClientBacktest(bars420, "F7a_XS_RS_MOM_RAW", 50);
    const idxByDate = {};
    dates.forEach((d, i) => { idxByDate[d] = i; });
    const holdOk = r1000.trades.every((t) => t.holdDays === Math.max(1, idxByDate[t.exitDate] - idxByDate[t.entryDate]));
    const overlapStart = dates[1000 - 420 + 130];
    const sigs1000 = r1000.trades.filter((t) => t.entryDate >= overlapStart).map((t) => t.entryDate);
    const sigs420 = r420.trades.filter((t) => t.entryDate >= overlapStart).map((t) => t.entryDate);
    process.stdout.write(JSON.stringify({
      volSusp: indCheck.vols[500],
      volAdjPre: indCheck.vols[970],
      volAdjPost: indCheck.vols[990],
      holdOk,
      nTrades1000: r1000.trades.length,
      sigs1000,
      sigs420,
    }));
    """
    res = _run_node_json(js_script)
    assert res["volSusp"] == 0
    assert res["volAdjPre"] == 200 and res["volAdjPost"] == 200
    assert res["holdOk"] is True
    assert res["nTrades1000"] > 0
    assert len(res["sigs420"]) > 0
    assert res["sigs1000"] == res["sigs420"]


def test_rule_builder_v6_fields_and_rs_unit() -> None:
    js_script = """
    const store = new Map();
    const localStorageMock = {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
      removeItem: (k) => store.delete(k),
    };
    const rb = loadBrowserModule("./screener/rule-builder.js", "HKEXRuleBuilder", { localStorage: localStorageMock });
    const rsField = rb.FIELDS.find((f) => f.key === "rs60dVsHsi");
    const btField = rb.FIELDS.find((f) => f.key === "backtestVerifiedLiquidity");
    const rtField = rb.FIELDS.find((f) => f.key === "estRoundTripBps");
    const passStock = { rs60dVsHsi: 8.5, backtestVerifiedLiquidity: true, estRoundTripBps: 45.0 };
    const failStock = { rs60dVsHsi: 2.0, backtestVerifiedLiquidity: false, estRoundTripBps: 217.2 };
    const rule = {
      logic: "AND",
      rules: [
        { field: "rs60dVsHsi", op: "gte", value: 5 },
        { field: "backtestVerifiedLiquidity", op: "is_true", value: true },
        { field: "estRoundTripBps", op: "lte", value: 75 },
      ],
    };
    process.stdout.write(JSON.stringify({
      rsField,
      btPresent: Boolean(btField),
      rtPresent: Boolean(rtField),
      matchPass: rb.evaluateStock(passStock, rule),
      matchFail: rb.evaluateStock(failStock, rule),
    }));
    """
    res = _run_node_json(js_script)
    assert res["rsField"]["unit"] == "%"
    assert res["rsField"]["defaultValue"] == 5
    assert res["btPresent"] is True
    assert res["rtPresent"] is True
    assert res["matchPass"] is True
    assert res["matchFail"] is False


def test_trade_card_safe_model_href() -> None:
    js_script = """
    const tc = loadBrowserModule("./screener/trade-card.js", "HKEXTradeCard");
    process.stdout.write(JSON.stringify({
      relOk: tc.safeModelHref("../models/00700/index.html"),
      httpsOk: tc.safeModelHref("https://example.com/research/00700"),
      jsBad: tc.safeModelHref("javascript:alert(1)"),
      dataBad: tc.safeModelHref("data:text/html,<script>alert(1)</script>"),
      protoRelBad: tc.safeModelHref("//evil.example/x"),
      traversalBad: tc.safeModelHref("../models/../secret"),
    }));
    """
    res = _run_node_json(js_script)
    assert res["relOk"] == "../models/00700/index.html"
    assert res["httpsOk"] == "https://example.com/research/00700"
    assert res["jsBad"] is None
    assert res["dataBad"] is None
    assert res["protoRelBad"] is None
    assert res["traversalBad"] is None
