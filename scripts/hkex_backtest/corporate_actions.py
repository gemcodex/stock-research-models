"""Self-Built Multiplicative Total-Return Corporate-Action Adjuster for HKEX Daily Bars.

Parses all three price-affecting corporate-action fields from Tencent ``newfqkline/get``
``col[6]`` records (``FHcontent``, ``hgcgContent``, ``ggContent``) while cleanly ignoring
share buybacks (``HGcontent``), and constructs backward-normalized multiplicative total-return
adjusted OHLCV bars that:
  - Keep every historical adjusted OHLC strictly positive (``> 0``), eliminating additive
    QFQ negative-price failures on high-yield HKEX equities (e.g. CNOOC ``00883.HK``).
  - Eliminate split/bonus/capitalization cliffs (e.g. BYD ``01211.HK`` 2025-06-10 10-for-20
    bonus+capitalization + pre-split RMB->HKD dividend) using the verified pre-split formula:
        ``f_step = r_factor * (prev_raw_close - D_eff) / (prev_raw_close * S)``.
  - Handle rights issues via TERP when in-the-money (``K < prev_raw_close``) and ``1.0`` when
    underwater (``K >= prev_raw_close``).
  - Defend against real HKEX ``FHcontent`` parsing traps: ADS dual-listing clauses, reverse
    ``相当于`` currency conversions (HKD->RMB/USD/GBP), multi-dividend ex-dates, arbitrary
    bonus/cap denominators (2/5/10/20/100), 10 foreign currencies + HK cents, preferential
    offerings, and in-specie distributions (with optional cash-alternative clauses).
  - Handle both empirically observed zero-volume ex-date shifting anomalies (zero-volume
    split carry-forward like ``02473`` and zero-volume severe-weather already-ex-div bars
    like ``00941`` Typhoon Saola).
  - Scale ``adj_volume`` strictly by split/consolidation/bonus/rights share-dilution factors
    (NOT pure cash dividends) while keeping ``amount_hkd`` strictly invariant.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

# Default FX fallback rates to HKD (used only when no explicit ``相当于X港元`` appears)
DEFAULT_FX_RATES: dict[str, float] = {
    "HKD": 1.0,
    "港元": 1.0,
    "港币": 1.0,
    "港幣": 1.0,
    "元": 1.0,
    "港仙": 0.01,
    "RMB": 1.08,
    "CNY": 1.08,
    "人民币": 1.08,
    "人民幣": 1.08,
    "USD": 7.80,
    "美元": 7.80,
    "GBP": 9.90,
    "英镑": 9.90,
    "英鎊": 9.90,
    "EUR": 8.45,
    "欧元": 8.45,
    "歐元": 8.45,
    "JPY": 0.052,
    "日元": 0.052,
    "日圆": 0.052,
    "日圓": 0.052,
    "SGD": 5.80,
    "新加坡元": 5.80,
    "坡元": 5.80,
    "AUD": 5.15,
    "澳元": 5.15,
    "CAD": 5.70,
    "加元": 5.70,
    "TWD": 0.245,
    "新台币": 0.245,
    "新台幣": 0.245,
    "台币": 0.245,
    "台幣": 0.245,
}

_CURRENCY_TO_ISO: dict[str, str] = {
    "HKD": "HKD",
    "港元": "HKD",
    "港币": "HKD",
    "港幣": "HKD",
    "元": "HKD",
    "港仙": "HKC",
    "RMB": "RMB",
    "CNY": "RMB",
    "人民币": "RMB",
    "人民幣": "RMB",
    "USD": "USD",
    "美元": "USD",
    "GBP": "GBP",
    "英镑": "GBP",
    "英鎊": "GBP",
    "EUR": "EUR",
    "欧元": "EUR",
    "歐元": "EUR",
    "JPY": "JPY",
    "日元": "JPY",
    "日圆": "JPY",
    "日圓": "JPY",
    "SGD": "SGD",
    "新加坡元": "SGD",
    "坡元": "SGD",
    "AUD": "AUD",
    "澳元": "AUD",
    "CAD": "CAD",
    "加元": "CAD",
    "TWD": "TWD",
    "新台币": "TWD",
    "新台幣": "TWD",
    "台币": "TWD",
    "台幣": "TWD",
}

_HKD_UNITS = frozenset({"HKD", "港元", "港币", "港幣", "元", "港仙"})

# Regex patterns (covering Simplified + Traditional Chinese & real Tencent payloads)
_RE_HGCG_SPLIT = re.compile(r"每\s*([\d.]+)\s*股\s*拆分(?:成|为|為)\s*([\d.]+)\s*股")
_RE_HGCG_CONSOL = re.compile(r"每\s*([\d.]+)\s*股\s*(?:合并|合併)(?:为|為|成)\s*([\d.]+)\s*股")
_RE_SHORT_SPLIT = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)\s*拆\s*(\d+(?:\.\d+)?)")
_RE_SHORT_CONSOL = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)\s*合\s*(\d+(?:\.\d+)?)")

_CCY_PAT = (
    r"港元|港币|港幣|港仙|人民币|人民幣|美元|英镑|英鎊|欧元|歐元|"
    r"日元|日圆|日圓|新加坡元|坡元|澳元|加元|新台币|新台幣|台币|台幣|"
    r"HKD|RMB|CNY|USD|GBP|EUR|JPY|SGD|AUD|CAD|TWD"
)

_RE_GG_RIGHTS = re.compile(
    rf"供股\s*[:：]?\s*每?\s*([\d.]+)\s*股\s*供\s*([\d.]+)\s*股[,，]?\s*(?:每股(?:供股[价價])?|供股[价價])\s*([\d.]+)\s*({_CCY_PAT}|元)?"
)

_RE_BONUS = re.compile(r"每\s*([\d.]+)\s*股\s*(?:送|派送)\s*([\d.]+)\s*股")
_RE_CAP = re.compile(r"每\s*([\d.]+)\s*股\s*(?:转增|轉增)\s*([\d.]+)\s*股")

_RE_CASH_AMT = re.compile(rf"([\d.]+)\s*({_CCY_PAT})")
_RE_CASH_ALT = re.compile(
    rf"可(?:选择|選擇)每股\s*([\d.]+)\s*({_CCY_PAT})\s*(?:现金|現金)替代"
)
_RE_ADS_CLAUSE = re.compile(
    r"(?:美国存托股|美國存託股|存托股|存託股|预托证券|預託證券|预托股份|預託股份|(?<![A-Za-z])(?:ADR|ADS)(?![A-Za-z]))",
    re.IGNORECASE,
)
_RE_ADS_INLINE_SPLIT = re.compile(
    r"或\s*每(?:股|份)?(?:本公司)?(?:美国|美國)?(?:存托股|存託股|预托证券|預託證券|预托股份|預託股份|ADR|ADS)",
    re.IGNORECASE,
)
_RE_EQUIV_PREFIX = re.compile(r"^(?:相当于|相當於|相等于|相等於)")
_RE_PREF_OFFERING = re.compile(r"^(?:优先发售|優先發售)")
_RE_IN_SPECIE = re.compile(r"^(?:实物分派|實物分派)")
_RE_DESCRIPTIVE_DIV = re.compile(r"(?:股息|派息|息|现金|現金|分派|红利|紅利)")

_EXTREME_DIV_RATIO = 0.50
_EXTREME_DIV_CLAMP_RATIO = 0.95
_JUMP_ANOMALY_THRESHOLD = 0.35


@dataclass
class RawBar:
    """Raw daily OHLCV bar in Tencent ``newfqkline/get`` column order."""

    date: str
    open: float
    close: float
    high: float
    low: float
    volume: float
    amount_hkd: float
    turnover_pct: float = 0.0
    corp_action: dict[str, Any] = field(default_factory=dict)


@dataclass
class AdjustedBar:
    """Multiplicative total-return adjusted daily bar.

    Prices (``open``, ``high``, ``low``, ``close``) are backward-normalized so the latest
    bar has ``cum_factor == 1.0`` and all historical adjusted prices remain strictly ``> 0``.
    ``adj_volume`` scales backward strictly by share-count/dilution events (splits,
    consolidations, bonus/capitalization shares, and in-the-money rights TERP dilution),
    NOT pure cash dividends, so OBV and volume ratios remain distortion-free while
    ``amount_hkd`` remains exact and invariant for liquidity filtering.
    """

    date: str
    open: float
    high: float
    low: float
    close: float
    raw_open: float
    raw_high: float
    raw_low: float
    raw_close: float
    volume: float
    adj_volume: float
    amount_hkd: float
    cum_factor: float
    has_corp_action: bool = False
    action_note: str = ""
    turnover_pct: float = 0.0
    share_step: float = 1.0


@dataclass
class CorpActionEvent:
    """Parsed price-affecting corporate action for a single ex-date bar."""

    ex_date: str = ""
    div_hkd: float = 0.0
    split_mult: float = 1.0
    rights: tuple[float, float, float] | None = None  # (old_m, new_n, sub_price_hkd)
    event_types: list[str] = field(default_factory=list)
    used_fx_fallback: bool = False
    unparsed_clauses: list[str] = field(default_factory=list)
    raw_note: str = ""
    rights_factor: float = 1.0
    step_factor: float = 1.0
    share_step: float = 1.0
    extreme_dividend: bool = False


def _add_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)


def _lookup_fx_rate(ccy: str, fx_rates: dict[str, float] | None) -> float:
    """Resolve conversion rate from ``ccy`` to HKD, honoring custom ISO or CJK overrides."""
    ccy_clean = ccy.strip()
    if ccy_clean == "港仙":
        return 0.01
    iso = _CURRENCY_TO_ISO.get(ccy_clean, ccy_clean.upper())
    if iso == "HKD":
        return 1.0
    if fx_rates:
        if ccy_clean in fx_rates:
            return float(fx_rates[ccy_clean])
        if iso in fx_rates:
            return float(fx_rates[iso])
        if iso == "RMB" and "CNY" in fx_rates:
            return float(fx_rates["CNY"])
        if iso == "CNY" and "RMB" in fx_rates:
            return float(fx_rates["RMB"])
    if ccy_clean in DEFAULT_FX_RATES:
        return DEFAULT_FX_RATES[ccy_clean]
    if iso in DEFAULT_FX_RATES:
        return DEFAULT_FX_RATES[iso]
    return 1.0


def _convert_to_hkd(
    amount: float,
    ccy: str,
    fx_rates: dict[str, float] | None,
) -> tuple[float, bool]:
    """Return ``(amount_hkd, used_fx_fallback)``."""
    ccy_clean = (ccy or "港元").strip()
    if ccy_clean == "港仙":
        return amount / 100.0, False
    if ccy_clean in _HKD_UNITS or _CURRENCY_TO_ISO.get(ccy_clean) == "HKD":
        return amount, False
    rate = _lookup_fx_rate(ccy_clean, fx_rates)
    return amount * rate, True


def _compute_step_metrics(
    *,
    div_hkd: float,
    split_mult: float,
    rights: tuple[float, float, float] | None,
    ref_prev_close: float,
) -> tuple[float, float, float, bool]:
    """Compute ``(rights_factor, step_factor, share_step, is_extreme_div)``."""
    if ref_prev_close <= 0 or not math.isfinite(ref_prev_close):
        return 1.0, (1.0 / split_mult if split_mult > 0 else 1.0), (split_mult if split_mult > 0 else 1.0), False

    r_factor = 1.0
    if rights is not None:
        old_m, new_n, sub_hkd = rights
        if old_m > 0 and new_n > 0 and sub_hkd < ref_prev_close:
            terp = (old_m * ref_prev_close + new_n * sub_hkd) / (old_m + new_n)
            if terp > 0:
                r_factor = terp / ref_prev_close

    is_extreme = div_hkd >= _EXTREME_DIV_RATIO * ref_prev_close
    d_eff = min(div_hkd, _EXTREME_DIV_CLAMP_RATIO * ref_prev_close) if div_hkd > 0 else 0.0

    eff_split = split_mult if split_mult > 0 else 1.0
    step_factor = r_factor * (ref_prev_close - d_eff) / (ref_prev_close * eff_split)
    share_step = eff_split / r_factor
    return r_factor, step_factor, share_step, is_extreme


def _parse_split_consol_text(
    text: str,
    event_types: list[str],
) -> tuple[float, bool]:
    """Parse split or consolidation text; returns ``(mult, matched)``."""
    mult = 1.0
    matched = False

    for m in _RE_HGCG_SPLIT.finditer(text):
        old_m, new_n = float(m.group(1)), float(m.group(2))
        if old_m > 0 and new_n > 0:
            mult *= new_n / old_m
            _add_unique(event_types, "split")
            matched = True

    for m in _RE_HGCG_CONSOL.finditer(text):
        old_m, new_n = float(m.group(1)), float(m.group(2))
        if old_m > 0 and new_n > 0:
            mult *= new_n / old_m
            _add_unique(event_types, "consolidation")
            matched = True

    if not matched:
        for m in _RE_SHORT_SPLIT.finditer(text):
            old_m, new_n = float(m.group(1)), float(m.group(2))
            if old_m > 0 and new_n > 0:
                mult *= new_n / old_m
                _add_unique(event_types, "split")
                matched = True
        for m in _RE_SHORT_CONSOL.finditer(text):
            old_m, new_n = float(m.group(1)), float(m.group(2))
            if old_m > 0 and new_n > 0:
                mult *= new_n / old_m
                _add_unique(event_types, "consolidation")
                matched = True

    return mult, matched


def _parse_rights_text(
    text: str,
    fx_rates: dict[str, float] | None,
    event_types: list[str],
) -> tuple[tuple[float, float, float] | None, bool, bool]:
    """Parse rights issue text; returns ``(rights_tuple, used_fx_fallback, matched)``."""
    m = _RE_GG_RIGHTS.search(text)
    if not m:
        return None, False, False
    old_m = float(m.group(1))
    new_n = float(m.group(2))
    sub_val = float(m.group(3))
    ccy = m.group(4) or "元"
    if old_m <= 0 or new_n <= 0 or sub_val < 0:
        return None, False, False
    sub_hkd, used_fx = _convert_to_hkd(sub_val, ccy, fx_rates)
    _add_unique(event_types, "rights")
    return (old_m, new_n, sub_hkd), used_fx, True


def parse_corp_action(
    corp_action: dict[str, Any],
    prev_raw_close: float,
    fx_rates: dict[str, float] | None = None,
) -> CorpActionEvent | None:
    """Parse a Tencent ``col[6]`` corporate-action dict into a ``CorpActionEvent``.

    Parses ``FHcontent`` (cash dividends, bonus shares, capitalization, in-specie,
    preferential offerings), ``hgcgContent`` (splits & consolidations), and
    ``ggContent`` (rights issues). Pure buyback records (``HGcontent`` only) and
    empty dicts return ``None``.
    """
    if not isinstance(corp_action, dict) or not corp_action:
        return None

    fh = str(corp_action.get("FHcontent") or "").strip()
    hgcg = str(corp_action.get("hgcgContent") or "").strip()
    gg = str(corp_action.get("ggContent") or "").strip()
    if not fh and not hgcg and not gg:
        return None

    ex_date = str(corp_action.get("cqr") or "").strip()
    split_mult = 1.0
    rights: tuple[float, float, float] | None = None
    event_types: list[str] = []
    unparsed: list[str] = []
    used_fx_fallback = False

    # 1. hgcgContent (splits & consolidations)
    if hgcg:
        mult, matched = _parse_split_consol_text(hgcg, event_types)
        if matched:
            split_mult *= mult
        else:
            unparsed.append(hgcg)

    # 2. ggContent (rights issues)
    if gg:
        r_parsed, r_fx, matched = _parse_rights_text(gg, fx_rates, event_types)
        if matched and r_parsed is not None:
            rights = r_parsed
            used_fx_fallback = used_fx_fallback or r_fx
        else:
            unparsed.append(gg)

    # 3. FHcontent (dividends, bonus shares, capitalization, in-specie, preferential offering)
    div_groups: list[list[tuple[float, str]]] = []
    cur_group: list[tuple[float, str]] | None = None
    bonus_add = 0.0

    if fh:
        clauses = [c.strip() for c in re.split(r"[;；]+", fh) if c.strip()]
        for clause in clauses:
            if _RE_PREF_OFFERING.search(clause):
                _add_unique(event_types, "preferential_offering")
                cur_group = None
                continue

            if _RE_IN_SPECIE.search(clause):
                _add_unique(event_types, "in_specie")
                m_alt = _RE_CASH_ALT.search(clause)
                if m_alt:
                    alt_val = float(m_alt.group(1))
                    alt_ccy = m_alt.group(2)
                    if alt_val > 0:
                        div_groups.append([(alt_val, alt_ccy)])
                        _add_unique(event_types, "in_specie_cash_alt")
                cur_group = None
                continue

            # Bonus shares & capitalization (allow both in the same clause; arbitrary M)
            matched_bonus_cap = False
            for m_b in _RE_BONUS.finditer(clause):
                old_m, add_n = float(m_b.group(1)), float(m_b.group(2))
                if old_m > 0 and add_n > 0:
                    bonus_add += add_n / old_m
                    _add_unique(event_types, "bonus")
                    matched_bonus_cap = True
            for m_c in _RE_CAP.finditer(clause):
                old_m, add_n = float(m_c.group(1)), float(m_c.group(2))
                if old_m > 0 and add_n > 0:
                    bonus_add += add_n / old_m
                    _add_unique(event_types, "capitalization")
                    matched_bonus_cap = True
            if matched_bonus_cap:
                # Defensively check if a cash dividend was also stuffed in the same clause
                m_cash_inline = _RE_CASH_AMT.search(clause)
                if m_cash_inline and not _RE_ADS_CLAUSE.search(clause):
                    val = float(m_cash_inline.group(1))
                    ccy = m_cash_inline.group(2)
                    if val > 0:
                        cur_group = [(val, ccy)]
                        div_groups.append(cur_group)
                else:
                    cur_group = None
                continue

            # Defensive fallback: splits/consolidations or rights placed inside FHcontent
            mult_fh, matched_sc_fh = _parse_split_consol_text(clause, event_types)
            if matched_sc_fh:
                split_mult *= mult_fh
                cur_group = None
                continue

            r_fh, r_fx_fh, matched_r_fh = _parse_rights_text(clause, fx_rates, event_types)
            if matched_r_fh and r_fh is not None:
                rights = r_fh
                used_fx_fallback = used_fx_fallback or r_fx_fh
                cur_group = None
                continue

            # ADS / ADR dual-listing clause filter (e.g. 09618, 09999, 09901)
            if _RE_ADS_CLAUSE.search(clause):
                parts = _RE_ADS_INLINE_SPLIT.split(clause, maxsplit=1)
                if len(parts) > 1 and parts[0].strip() and not _RE_ADS_CLAUSE.search(parts[0]):
                    prefix = parts[0].strip()
                    m_cash = _RE_CASH_AMT.search(prefix)
                    if m_cash:
                        val = float(m_cash.group(1))
                        ccy = m_cash.group(2)
                        if val > 0:
                            cur_group = [(val, ccy)]
                            div_groups.append(cur_group)
                        else:
                            cur_group = None
                    else:
                        cur_group = None
                else:
                    cur_group = None
                # Always discard the ADS portion itself
                continue

            # Equivalent currency clause (attach to preceding dividend group)
            if _RE_EQUIV_PREFIX.search(clause):
                m_cash = _RE_CASH_AMT.search(clause)
                if m_cash and cur_group is not None:
                    val = float(m_cash.group(1))
                    ccy = m_cash.group(2)
                    if val > 0:
                        cur_group.append((val, ccy))
                continue

            # Standard cash dividend clause
            m_cash = _RE_CASH_AMT.search(clause)
            if m_cash:
                val = float(m_cash.group(1))
                ccy = m_cash.group(2)
                if val > 0:
                    cur_group = [(val, ccy)]
                    div_groups.append(cur_group)
                continue

            # Descriptive dividend-only label (e.g. "有条件特别股息")
            if _RE_DESCRIPTIVE_DIV.search(clause):
                continue

            unparsed.append(clause)

    # Resolve dividend groups into total HKD cash dividend per pre-ex share
    div_hkd = 0.0
    for grp in div_groups:
        hkd_entry: tuple[float, str] | None = None
        for val, ccy in grp:
            if ccy in _HKD_UNITS or _CURRENCY_TO_ISO.get(ccy) == "HKD":
                hkd_entry = (val, ccy)
                break
        if hkd_entry is not None:
            amt_hkd, _ = _convert_to_hkd(hkd_entry[0], hkd_entry[1], fx_rates)
            div_hkd += amt_hkd
        else:
            amt_hkd, used_fx = _convert_to_hkd(grp[0][0], grp[0][1], fx_rates)
            div_hkd += amt_hkd
            used_fx_fallback = used_fx_fallback or used_fx

    if div_hkd > 0:
        _add_unique(event_types, "dividend")

    if bonus_add > 0:
        split_mult *= 1.0 + bonus_add

    note_parts = [p for p in (fh, hgcg, gg) if p]
    raw_note = " | ".join(note_parts)

    r_factor, step_factor, share_step, is_extreme = _compute_step_metrics(
        div_hkd=div_hkd,
        split_mult=split_mult,
        rights=rights,
        ref_prev_close=prev_raw_close,
    )

    return CorpActionEvent(
        ex_date=ex_date,
        div_hkd=div_hkd,
        split_mult=split_mult,
        rights=rights,
        event_types=event_types,
        used_fx_fallback=used_fx_fallback,
        unparsed_clauses=unparsed,
        raw_note=raw_note,
        rights_factor=r_factor,
        step_factor=step_factor,
        share_step=share_step,
        extreme_dividend=is_extreme,
    )


def build_multiplicative_adjusted_bars(
    raw_bars: list[RawBar],
    fx_rates: dict[str, float] | None = None,
) -> tuple[list[AdjustedBar], list[dict[str, Any]]]:
    """Build backward-normalized multiplicative total-return adjusted bars.

    Args:
        raw_bars: Chronologically ordered list of ``RawBar`` instances.
        fx_rates: Optional custom FX-to-HKD fallback map (ISO codes or Chinese labels).

    Returns:
        ``(adjusted_bars, anomalies)`` where:
          - ``adjusted_bars`` has the exact same length and date order as ``raw_bars``,
            with ``adjusted_bars[-1].cum_factor == 1.0`` and every adjusted OHLC ``> 0``.
          - ``anomalies`` lists structured audit records (shifted zero-volume actions,
            extreme dividends, unparsed clauses, and post-adjustment single-day jumps
            exceeding 35%) without ever dropping or altering raw bars.
    """
    n = len(raw_bars)
    if n == 0:
        return [], []

    anomalies: list[dict[str, Any]] = []
    step_factors = [1.0] * n
    share_steps = [1.0] * n
    has_ca = [False] * n
    notes: list[list[str]] = [[] for _ in range(n)]

    # Inspect bar 0 for metadata / note only (no prior bar exists to adjust backward)
    ev0 = parse_corp_action(raw_bars[0].corp_action, raw_bars[0].open, fx_rates=fx_rates)
    if ev0 is not None:
        has_ca[0] = True
        if ev0.raw_note:
            notes[0].append(ev0.raw_note)
        if ev0.unparsed_clauses:
            anomalies.append({
                "type": "unparsed_corp_action",
                "date": raw_bars[0].date,
                "clauses": list(ev0.unparsed_clauses),
                "raw_note": ev0.raw_note,
            })

    for i in range(1, n):
        bar = raw_bars[i]
        prev_c = raw_bars[i - 1].close
        ev = parse_corp_action(bar.corp_action, prev_c, fx_rates=fx_rates)
        if ev is None:
            continue

        has_ca[i] = True
        if ev.raw_note:
            notes[i].append(ev.raw_note)

        if ev.unparsed_clauses:
            anomalies.append({
                "type": "unparsed_corp_action",
                "date": bar.date,
                "clauses": list(ev.unparsed_clauses),
                "raw_note": ev.raw_note,
            })

        if prev_c <= 0 or not math.isfinite(prev_c):
            continue

        apply_idx = i
        ref_prev_c = prev_c

        # Guard 1: Zero-volume split/consolidation carry-forward bar (e.g. 02473 2024-12-05)
        if (
            abs(ev.split_mult - 1.0) > 0.01
            and bar.volume <= 0
            and abs(bar.close / prev_c - 1.0) < 0.05
        ):
            for k in range(i + 1, min(n, i + 6)):
                if bar.close > 0 and abs((raw_bars[k].close / bar.close) * ev.split_mult - 1.0) < 0.35:
                    apply_idx = k
                    ref_prev_c = raw_bars[k - 1].close
                    has_ca[k] = True
                    if ev.raw_note and ev.raw_note not in notes[k]:
                        notes[k].append(ev.raw_note)
                    anomalies.append({
                        "type": "shifted_zero_vol_split",
                        "orig_date": bar.date,
                        "applied_date": raw_bars[k].date,
                        "split_mult": ev.split_mult,
                        "raw_note": ev.raw_note,
                    })
                    break
        # Guard 2: Zero-volume full-market closure already ex-div (e.g. 00941 2023-09-01 Typhoon Saola)
        elif (
            ev.div_hkd > 0
            and abs(ev.split_mult - 1.0) < 1e-9
            and ev.rights is None
            and i >= 2
            and raw_bars[i - 1].volume <= 0
            and raw_bars[i - 1].open == raw_bars[i - 1].high == raw_bars[i - 1].low == raw_bars[i - 1].close
        ):
            prev2_c = raw_bars[i - 2].close
            if (
                prev2_c > ev.div_hkd
                and raw_bars[i - 1].close < prev2_c
                and abs(raw_bars[i - 1].close - (prev2_c - ev.div_hkd))
                <= min(0.005 * prev2_c, 0.25 * ev.div_hkd)
            ):
                apply_idx = i - 1
                ref_prev_c = prev2_c
                has_ca[i - 1] = True
                if ev.raw_note and ev.raw_note not in notes[i - 1]:
                    notes[i - 1].append(ev.raw_note)
                anomalies.append({
                    "type": "shifted_zero_vol_exdiv",
                    "orig_date": bar.date,
                    "applied_date": raw_bars[i - 1].date,
                    "div_hkd": ev.div_hkd,
                    "raw_note": ev.raw_note,
                })

        _, f_step, s_step, is_extreme = _compute_step_metrics(
            div_hkd=ev.div_hkd,
            split_mult=ev.split_mult,
            rights=ev.rights,
            ref_prev_close=ref_prev_c,
        )

        if is_extreme:
            anomalies.append({
                "type": "extreme_dividend",
                "date": raw_bars[apply_idx].date,
                "div_hkd": ev.div_hkd,
                "prev_close": ref_prev_c,
                "clamped_div_hkd": min(ev.div_hkd, _EXTREME_DIV_CLAMP_RATIO * ref_prev_c),
                "raw_note": ev.raw_note,
            })

        if f_step > 0 and math.isfinite(f_step):
            step_factors[apply_idx] *= f_step
        if s_step > 0 and math.isfinite(s_step):
            share_steps[apply_idx] *= s_step

    # Backward cumulative normalization (latest bar n-1 always has cum_factor == 1.0)
    cum_factor = [1.0] * n
    cum_share = [1.0] * n
    cf = 1.0
    cs = 1.0
    for i in range(n - 1, 0, -1):
        cum_factor[i] = cf
        cum_share[i] = cs
        cf *= step_factors[i]
        cs *= share_steps[i]
    cum_factor[0] = cf
    cum_share[0] = cs

    adjusted_bars: list[AdjustedBar] = []
    for i, bar in enumerate(raw_bars):
        fac = cum_factor[i]
        sh_fac = cum_share[i]
        adjusted_bars.append(
            AdjustedBar(
                date=bar.date,
                open=bar.open * fac,
                high=bar.high * fac,
                low=bar.low * fac,
                close=bar.close * fac,
                raw_open=bar.open,
                raw_high=bar.high,
                raw_low=bar.low,
                raw_close=bar.close,
                volume=bar.volume,
                adj_volume=bar.volume * sh_fac,
                amount_hkd=bar.amount_hkd,
                cum_factor=fac,
                has_corp_action=has_ca[i],
                action_note=" | ".join(notes[i]),
                turnover_pct=float(getattr(bar, "turnover_pct", 0.0) or 0.0),
                share_step=float(share_steps[i]),
            )
        )

    # Post-adjustment single-day jump audit (> 35% close-to-close move)
    for i in range(1, n):
        prev_adj = adjusted_bars[i - 1].close
        cur_adj = adjusted_bars[i].close
        if prev_adj <= 0:
            continue
        ret = cur_adj / prev_adj - 1.0
        if abs(ret) > _JUMP_ANOMALY_THRESHOLD:
            anomalies.append({
                "type": "residual_jump_gt_35pct" if adjusted_bars[i].has_corp_action else "unexplained_jump_gt_35pct",
                "date": adjusted_bars[i].date,
                "ret_pct": round(ret * 100.0, 4),
                "raw_prev_close": raw_bars[i - 1].close,
                "raw_close": raw_bars[i].close,
                "adj_prev_close": prev_adj,
                "adj_close": cur_adj,
                "action_note": adjusted_bars[i].action_note,
            })

    return adjusted_bars, anomalies
