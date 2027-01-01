"""Comprehensive unit tests for HKEX corporate-action parser & multiplicative adjuster."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from hkex_backtest.corporate_actions import (
    AdjustedBar,
    RawBar,
    build_multiplicative_adjusted_bars,
    parse_corp_action,
)


def _bar(
    date: str,
    close: float,
    *,
    open_: float | None = None,
    high: float | None = None,
    low: float | None = None,
    volume: float = 1_000_000.0,
    amount_hkd: float | None = None,
    corp_action: dict | None = None,
) -> RawBar:
    o = close if open_ is None else open_
    h = max(o, close) if high is None else high
    l = min(o, close) if low is None else low
    amt = close * volume if amount_hkd is None else amount_hkd
    return RawBar(
        date=date,
        open=o,
        close=close,
        high=h,
        low=l,
        volume=volume,
        amount_hkd=amt,
        turnover_pct=0.5,
        corp_action=corp_action or {},
    )


def test_byd_01211_simultaneous_presplit_rmb_hkd_div_bonus_and_cap() -> None:
    """BYD 2025-06-10: 10送8 + 10转增12 (S=3.0) + pre-split 4.33596 HKD dividend."""
    bars = [
        _bar(
            "2025-06-09",
            396.60,
            open_=406.80,
            high=406.80,
            low=388.00,
            volume=20_175_445.0,
            amount_hkd=8_001_581_487.0,
        ),
        _bar(
            "2025-06-10",
            135.60,
            open_=132.40,
            high=136.20,
            low=130.10,
            volume=39_625_855.0,
            amount_hkd=5_373_265_938.0,
            corp_action={
                "cqr": "2025-06-10",
                "FHcontent": "末期息3.974人民币;相当于4.33596港元;红股：每10股送8股；转增：每10股转增12股；",
                "HGcontent": "",
                "paixiri": "2025-07-29",
                "hgcgContent": "",
                "ggContent": "",
            },
        ),
    ]
    ev = parse_corp_action(bars[1].corp_action, bars[0].close)
    assert ev is not None
    assert ev.split_mult == pytest.approx(3.0)
    assert ev.div_hkd == pytest.approx(4.33596)
    assert ev.used_fx_fallback is False
    assert ev.unparsed_clauses == []

    adj, anomalies = build_multiplicative_adjusted_bars(bars)
    assert len(adj) == 2
    assert isinstance(adj[0], AdjustedBar)
    assert adj[1].cum_factor == 1.0
    assert adj[0].close == pytest.approx(130.75468, abs=1e-4)
    adj_ret = adj[1].close / adj[0].close - 1.0
    assert adj_ret == pytest.approx(0.037056, abs=1e-4)
    assert adj[0].adj_volume == pytest.approx(bars[0].volume * 3.0)
    assert adj[1].adj_volume == pytest.approx(bars[1].volume)
    assert adj[0].amount_hkd == bars[0].amount_hkd
    assert adj[1].amount_hkd == bars[1].amount_hkd
    assert anomalies == []


def test_cnooc_00883_high_yield_cumulative_dividends_strictly_positive() -> None:
    """Cumulative dividends exceeding initial raw price must remain strictly > 0 with invariant adj_volume."""
    bars: list[RawBar] = [_bar("2019-01-02", 8.00, volume=50_000_000.0)]
    price = 8.00
    for idx in range(1, 17):
        price = max(price, 7.50)
        div = 0.70  # 16 * 0.70 = 11.20 > initial 8.00!
        ex_price = price - div
        bars.append(
            _bar(
                f"2020-{(idx % 12) + 1:02d}-{(idx % 20) + 1:02d}",
                ex_price,
                volume=40_000_000.0,
                corp_action={"cqr": "2020-06-01", "FHcontent": f"中期息{div}港元;"},
            )
        )
        price = ex_price + 0.90  # stock trends upward over 8 years

    adj, anomalies = build_multiplicative_adjusted_bars(bars)
    assert adj[-1].cum_factor == 1.0
    assert all(b.open > 0 and b.high > 0 and b.low > 0 and b.close > 0 for b in adj)
    assert adj[0].cum_factor < 0.35
    # Pure cash dividends must NOT inflate adj_volume
    for raw_b, adj_b in zip(bars, adj):
        assert adj_b.adj_volume == pytest.approx(raw_b.volume)
        assert adj_b.amount_hkd == raw_b.amount_hkd
    assert anomalies == []


def test_hkd_primary_with_foreign_equivalent_and_triple_currency() -> None:
    ev_941 = parse_corp_action(
        {"FHcontent": "末期息1.391港元;相当于1.219人民币;"},
        prev_raw_close=65.0,
    )
    assert ev_941 is not None
    assert ev_941.div_hkd == pytest.approx(1.391)
    assert ev_941.used_fx_fallback is False

    ev_669 = parse_corp_action(
        {"FHcontent": "末期息0.5港元;相当于0.0644美元;"},
        prev_raw_close=90.0,
    )
    assert ev_669 is not None
    assert ev_669.div_hkd == pytest.approx(0.5)

    ev_005 = parse_corp_action(
        {"FHcontent": "第二次股息0.1美元;相当于0.779073港元;相当于0.075817英镑;"},
        prev_raw_close=65.0,
    )
    assert ev_005 is not None
    assert ev_005.div_hkd == pytest.approx(0.779073)
    assert ev_005.used_fx_fallback is False


def test_multi_dividend_same_day_summation() -> None:
    ev_005 = parse_corp_action(
        {
            "FHcontent": "第一季度息0.1美元;相当于0.780688港元;第一季度特别息0.21美元;相当于1.639445港元;"
        },
        prev_raw_close=68.0,
    )
    assert ev_005 is not None
    assert ev_005.div_hkd == pytest.approx(2.420133)
    assert ev_005.used_fx_fallback is False

    ev_316 = parse_corp_action(
        {
            "FHcontent": "末期息2.61美元;相当于20.358港元;第二次特别息1.95美元;相当于15.21港元;"
        },
        prev_raw_close=150.0,
    )
    assert ev_316 is not None
    assert ev_316.div_hkd == pytest.approx(35.568)

    ev_017 = parse_corp_action(
        {"FHcontent": "末期息0.3港元;末期特别息1.59港元;有条件特别股息"},
        prev_raw_close=15.0,
    )
    assert ev_017 is not None
    assert ev_017.div_hkd == pytest.approx(1.89)
    assert ev_017.unparsed_clauses == []


def test_ads_dual_listing_restatement_traps() -> None:
    ev_9618 = parse_corp_action(
        {"FHcontent": "末期息0.38美元;每股美国存托股0.76美元"},
        prev_raw_close=110.0,
    )
    assert ev_9618 is not None
    assert ev_9618.div_hkd == pytest.approx(0.38 * 7.80)
    assert ev_9618.used_fx_fallback is True

    ev_9999 = parse_corp_action(
        {"FHcontent": "第一季度息0.0464美元;相等于每股本公司美国存托股"},
        prev_raw_close=130.0,
    )
    assert ev_9999 is not None
    assert ev_9999.div_hkd == pytest.approx(0.0464 * 7.80)

    ev_9901 = parse_corp_action(
        {"FHcontent": "特别现金股息普通股0.06美元或每股美国存托股0.6美元"},
        prev_raw_close=55.0,
    )
    assert ev_9901 is not None
    assert ev_9901.div_hkd == pytest.approx(0.06 * 7.80)


def test_foreign_currency_fx_fallback_and_hk_cents_and_custom_override() -> None:
    cases = [
        ("末期息0.21美元", 0.21 * 7.80, True),
        ("末期息0.06601人民币", 0.06601 * 1.08, True),
        ("第二次中期息0.3368英镑;", 0.3368 * 9.90, True),
        ("末期息0.06欧元", 0.06 * 8.45, True),
        ("末期息5日元", 5.0 * 0.052, True),
        ("中期息25港仙", 0.25, False),
    ]
    for text, expected, expect_fx in cases:
        ev = parse_corp_action({"FHcontent": text}, prev_raw_close=50.0)
        assert ev is not None
        assert ev.div_hkd == pytest.approx(expected)
        assert ev.used_fx_fallback is expect_fx

    # Custom ISO override must apply to CJK currency labels too
    ev_custom = parse_corp_action(
        {"FHcontent": "末期息0.20美元"},
        prev_raw_close=50.0,
        fx_rates={"USD": 7.75},
    )
    assert ev_custom is not None
    assert ev_custom.div_hkd == pytest.approx(1.55)


def test_arbitrary_bonus_denominators() -> None:
    for text, expected_s in [
        ("红股:每2股送1股", 1.5),
        ("末期息0.23港元;红股：每20股送1股；", 1.05),
        ("末期息0.2港元;相当于0.182人民币;红股：每5股送1股；", 1.2),
        ("末期息0.057人民币;相当于0.07港元;红股：每100股送4股；", 1.04),
    ]:
        ev = parse_corp_action({"FHcontent": text}, prev_raw_close=10.0)
        assert ev is not None
        assert ev.split_mult == pytest.approx(expected_s)


def test_hgcg_splits_and_consolidations() -> None:
    # 02269: 1-for-3 split
    bars_split = [
        _bar("2020-11-13", 244.60, volume=10_000_000.0),
        _bar("2020-11-16", 84.00, volume=30_000_000.0, corp_action={"hgcgContent": "每1股拆分成3股"}),
    ]
    adj_s, anoms_s = build_multiplicative_adjusted_bars(bars_split)
    assert adj_s[0].close == pytest.approx(244.60 / 3.0)
    assert adj_s[1].close / adj_s[0].close - 1.0 == pytest.approx(0.030253, abs=1e-4)
    assert adj_s[0].adj_volume == pytest.approx(30_000_000.0)
    assert anoms_s == []

    # 00017: 4-to-1 consolidation
    bars_cons4 = [
        _bar("2020-06-22", 9.57, volume=20_000_000.0),
        _bar("2020-06-23", 38.90, volume=5_000_000.0, corp_action={"hgcgContent": "每4股合并为1股"}),
    ]
    adj_c4, anoms_c4 = build_multiplicative_adjusted_bars(bars_cons4)
    assert adj_c4[0].close == pytest.approx(38.28)
    assert adj_c4[0].adj_volume == pytest.approx(5_000_000.0)
    assert anoms_c4 == []

    # 00616: 40-to-1 consolidation (+3900% raw jump -> 0% adjusted)
    bars_cons40 = [
        _bar("2023-07-18", 0.014, volume=40_000_000.0),
        _bar("2023-07-19", 0.560, volume=1_000_000.0, corp_action={"hgcgContent": "每40股合并为1股"}),
    ]
    adj_c40, anoms_c40 = build_multiplicative_adjusted_bars(bars_cons40)
    assert adj_c40[0].close == pytest.approx(0.560)
    assert adj_c40[0].adj_volume == pytest.approx(1_000_000.0)
    assert anoms_c40 == []


def test_ggcontent_rights_in_the_money_vs_underwater() -> None:
    # Link REIT 00823: 5-for-1 at 44.20 when prev_close = 53.20 -> TERP = 51.70
    bars_itm = [
        _bar("2023-02-23", 53.20, volume=10_000_000.0),
        _bar("2023-02-24", 51.70, volume=12_000_000.0, corp_action={"ggContent": "供股 5股供1股,每股44.200元"}),
    ]
    adj_itm, anoms_itm = build_multiplicative_adjusted_bars(bars_itm)
    assert adj_itm[0].close == pytest.approx(51.70, abs=1e-4)
    assert adj_itm[0].cum_factor == pytest.approx(51.70 / 53.20)
    assert adj_itm[0].adj_volume == pytest.approx(10_000_000.0 / (51.70 / 53.20))
    assert anoms_itm == []

    # 00616 underwater rights: sub 0.092 >= prev_close 0.088 -> f_step = 1.0
    bars_uw = [
        _bar("2024-12-26", 0.088, volume=5_000_000.0),
        _bar("2024-12-27", 0.086, volume=4_000_000.0, corp_action={"ggContent": "供股 1股供2股,每股0.092元"}),
    ]
    adj_uw, anoms_uw = build_multiplicative_adjusted_bars(bars_uw)
    assert adj_uw[0].cum_factor == 1.0
    assert adj_uw[0].close == pytest.approx(0.088)
    assert adj_uw[0].adj_volume == pytest.approx(5_000_000.0)
    assert anoms_uw == []


def test_non_price_affecting_events_buyback_pref_and_in_specie() -> None:
    # Pure buyback HGcontent -> returns None
    assert parse_corp_action({"HGcontent": "回购45.00万股，均价454.393港元"}, 350.0) is None

    # Preferential offering -> f_step == 1.0
    ev_pref = parse_corp_action(
        {"FHcontent": "优先发售:合资格股东持有本公司每477股股份整数倍数可认购一"},
        prev_raw_close=47.90,
    )
    assert ev_pref is not None
    assert "preferential_offering" in ev_pref.event_types
    assert ev_pref.step_factor == 1.0

    # Tencent non-cash in-specie -> div_hkd == 0.0, has_corp_action == True
    ev_700 = parse_corp_action(
        {"FHcontent": "实物分派:每持有21股股份获发1股京东集团A类普通股"},
        prev_raw_close=455.8,
    )
    assert ev_700 is not None
    assert "in_specie" in ev_700.event_types
    assert ev_700.div_hkd == 0.0
    assert ev_700.step_factor == 1.0

    # 00308 cash-alternative in-specie -> div_hkd == 0.336
    ev_308 = parse_corp_action(
        {
            "FHcontent": "实物分派:每持有一股获发1股中旅康养度假控股有限公司股份,可选择每股0.336港元现金替代"
        },
        prev_raw_close=1.750,
    )
    assert ev_308 is not None
    assert ev_308.div_hkd == pytest.approx(0.336)


def test_zero_volume_exday_shifts_02473_split_and_00941_typhoon_exdiv() -> None:
    # Case 1: 02473 zero-volume split carry-forward
    bars_2473 = [
        _bar("2024-12-04", 14.26, volume=395_000.0),
        _bar("2024-12-05", 14.26, volume=0.0, corp_action={"hgcgContent": "每1股拆分成3股"}),
        _bar("2024-12-06", 4.90, volume=0.0),
    ]
    adj_2473, anoms_2473 = build_multiplicative_adjusted_bars(bars_2473)
    assert adj_2473[0].close == pytest.approx(14.26 / 3.0, abs=1e-4)
    assert adj_2473[1].close == pytest.approx(14.26 / 3.0, abs=1e-4)
    assert adj_2473[2].close == pytest.approx(4.90, abs=1e-4)
    assert any(a["type"] == "shifted_zero_vol_split" for a in anoms_2473)
    assert not any("jump" in a["type"] for a in anoms_2473)

    # Case 2: 00941 Typhoon Saola zero-vol closure already ex-div
    bars_941 = [
        _bar("2023-08-31", 67.10, volume=26_900_000.0),
        _bar("2023-09-01", 64.67, open_=64.67, high=64.67, low=64.67, volume=0.0),
        _bar(
            "2023-09-04",
            65.45,
            open_=65.05,
            high=65.80,
            low=64.90,
            volume=22_500_000.0,
            corp_action={"cqr": "2023-09-04", "FHcontent": "中期息2.43港元;相当于2.24人民币;"},
        ),
    ]
    adj_941, anoms_941 = build_multiplicative_adjusted_bars(bars_941)
    assert adj_941[0].close == pytest.approx(64.67, abs=1e-4)
    assert adj_941[1].close == pytest.approx(64.67, abs=1e-4)
    assert adj_941[2].close == pytest.approx(65.45, abs=1e-4)
    assert any(a["type"] == "shifted_zero_vol_exdiv" for a in anoms_941)
    assert not any("jump" in a["type"] for a in anoms_941)


def test_extreme_dividend_clamp_and_unexplained_jump_flagging() -> None:
    # Extreme dividend 60% of prev_close (logs extreme_dividend, stays > 0)
    bars_60 = [
        _bar("2024-01-02", 10.0),
        _bar("2024-01-03", 4.0, corp_action={"FHcontent": "特别息6.0港元"}),
    ]
    adj_60, anoms_60 = build_multiplicative_adjusted_bars(bars_60)
    assert adj_60[0].close == pytest.approx(4.0)
    assert all(b.low > 0 for b in adj_60)
    assert any(a["type"] == "extreme_dividend" for a in anoms_60)

    # Extreme dividend 120% of prev_close (clamped at 0.95 * prev_close, stays strictly > 0)
    bars_120 = [
        _bar("2024-01-02", 10.0),
        _bar("2024-01-03", 0.50, corp_action={"FHcontent": "特别息12.0港元"}),
    ]
    adj_120, anoms_120 = build_multiplicative_adjusted_bars(bars_120)
    assert adj_120[0].close == pytest.approx(0.50)
    assert all(b.open > 0 and b.high > 0 and b.low > 0 and b.close > 0 for b in adj_120)
    assert any(a["type"] == "extreme_dividend" for a in anoms_120)

    # Unexplained +45% jump with empty corp_action must be flagged without dropping bar
    bars_jump = [
        _bar("2024-01-02", 1.00),
        _bar("2024-01-03", 1.45),
    ]
    adj_j, anoms_j = build_multiplicative_adjusted_bars(bars_jump)
    assert len(adj_j) == 2
    assert any(a["type"] == "unexplained_jump_gt_35pct" for a in anoms_j)


def test_edge_cases_empty_single_bar_bar0_action_and_sub1_precision() -> None:
    assert build_multiplicative_adjusted_bars([]) == ([], [])

    single = [_bar("2026-12-31", 0.080, corp_action={"FHcontent": "中期息0.01港元"})]
    adj_1, anoms_1 = build_multiplicative_adjusted_bars(single)
    assert len(adj_1) == 1
    assert adj_1[0].cum_factor == 1.0
    assert adj_1[0].has_corp_action is True
    assert anoms_1 == []

    # Sub-1 HKD precision invariant: 0.080 stock with 1-for-4 split + 0.012 HKD div
    bars_sub1 = [
        _bar("2025-05-01", 0.320, volume=10_000_000.0, amount_hkd=3_200_000.0),
        _bar(
            "2025-05-02",
            0.080,
            volume=40_000_000.0,
            amount_hkd=3_200_000.0,
            corp_action={"hgcgContent": "每1股拆分成4股"},
        ),
        _bar(
            "2025-06-02",
            0.068,
            volume=35_000_000.0,
            amount_hkd=2_380_000.0,
            corp_action={"FHcontent": "末期息0.012港元"},
        ),
    ]
    adj_sub1, anoms_sub1 = build_multiplicative_adjusted_bars(bars_sub1)
    assert adj_sub1[-1].cum_factor == 1.0
    assert all(b.open > 0 and b.high > 0 and b.low > 0 and b.close > 0 for b in adj_sub1)
    assert adj_sub1[0].close == pytest.approx(0.068, abs=1e-4)
    assert adj_sub1[0].adj_volume == pytest.approx(40_000_000.0)
    assert adj_sub1[0].amount_hkd == 3_200_000.0
    assert anoms_sub1 == []


def test_b1_unchanged_zero_vol_bar_before_small_dividend_does_not_shift() -> None:
    bars = [
        _bar("2025-05-01", 100.0, volume=1_000_000.0),
        _bar("2025-05-02", 100.0, volume=0.0),
        _bar("2025-05-05", 99.70, volume=1_000_000.0, corp_action={"FHcontent": "中期息0.30港元;"}),
    ]
    adj, anoms = build_multiplicative_adjusted_bars(bars)
    assert not any(a["type"] == "shifted_zero_vol_exdiv" for a in anoms)
    assert adj[0].close == pytest.approx(99.70, abs=1e-4)
    assert adj[1].close == pytest.approx(99.70, abs=1e-4)
    assert adj[2].close == pytest.approx(99.70, abs=1e-4)


def test_b1_shifted_zero_vol_exdiv_propagates_action_note() -> None:
    bars = [
        _bar("2023-08-31", 67.10, volume=12_000_000.0),
        _bar("2023-09-01", 64.67, volume=0.0),
        _bar(
            "2023-09-04",
            65.45,
            volume=22_500_000.0,
            corp_action={"cqr": "2023-09-04", "FHcontent": "中期息2.43港元;相当于2.24人民币;"},
        ),
    ]
    adj, anoms = build_multiplicative_adjusted_bars(bars)
    assert any(a["type"] == "shifted_zero_vol_exdiv" for a in anoms)
    assert adj[1].has_corp_action is True
    assert "2.43" in adj[1].action_note


def test_b2_ads_unicode_boundary_and_cur_group_reset() -> None:
    ev1 = parse_corp_action({"FHcontent": "末期息0.38美元;每股ADS0.76美元"}, 100.0)
    assert ev1 is not None
    assert ev1.div_hkd == pytest.approx(0.38 * 7.80, abs=1e-4)

    ev2 = parse_corp_action({"FHcontent": "末期息0.38美元;每份ADS0.76美元"}, 100.0)
    assert ev2 is not None
    assert ev2.div_hkd == pytest.approx(0.38 * 7.80, abs=1e-4)

    ev3 = parse_corp_action(
        {"FHcontent": "末期息0.38美元;每股美国存托股0.76美元;相当于5.928港元"}, 100.0
    )
    assert ev3 is not None
    assert ev3.div_hkd == pytest.approx(0.38 * 7.80, abs=1e-4)

    ev4 = parse_corp_action({"FHcontent": "末期息0.38美元或每份ADS0.76美元"}, 100.0)
    assert ev4 is not None
    assert ev4.div_hkd == pytest.approx(0.38 * 7.80, abs=1e-4)


def test_b3_rights_colon_and_mei_variants_do_not_leak_as_dividend() -> None:
    ev = parse_corp_action({"FHcontent": "供股：5股供1股,每股44.20港元"}, 100.0)
    assert ev is not None
    assert ev.div_hkd == 0.0
    assert ev.rights == pytest.approx((5.0, 1.0, 44.20))
    assert "rights" in ev.event_types
    assert "dividend" not in ev.event_types

