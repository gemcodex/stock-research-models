"""Unit tests for pre-registered strategies F1-F7 and HSI regime classifier."""

from __future__ import annotations

from pathlib import Path
import sys

_SCRIPTS = str(Path(__file__).resolve().parents[2] / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from hkex_backtest.strategies import STRATEGY_REGISTRY, classify_hsi_regime


def test_classify_hsi_regime_bull_bear_sideways_and_warmup() -> None:
    assert classify_hsi_regime([]) == []
    up = [100.0 + i * 1.0 for i in range(220)]
    regs_up = classify_hsi_regime(up)
    assert all(r == "sideways" for r in regs_up[:199])
    assert regs_up[-1] == "bull"

    dn = [300.0 - i * 1.0 for i in range(220)]
    regs_dn = classify_hsi_regime(dn)
    assert regs_dn[-1] == "bear"

    flat = [100.0] * 220
    assert classify_hsi_regime(flat)[-1] == "sideways"


def test_strategy_registry_covers_all_7_families_and_dual_horizons() -> None:
    assert len(STRATEGY_REGISTRY) == 24
    ids = [s.id for s in STRATEGY_REGISTRY]
    assert len(ids) == len(set(ids))
    families = {s.family for s in STRATEGY_REGISTRY}
    assert families == {"F1", "F2", "F3", "F4", "F5", "F6", "F7"}
    horizons = {s.horizon for s in STRATEGY_REGISTRY}
    assert horizons == {"short_3_15d", "medium_15_60d"}
    for s in STRATEGY_REGISTRY:
        if s.horizon == "short_3_15d":
            assert 3 <= s.max_hold_days <= 15
        else:
            assert 15 <= s.max_hold_days <= 60
