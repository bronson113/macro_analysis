from datetime import datetime
from pathlib import Path
import subprocess

import pytest

from scripts.replay_advice import (
    REV, SESSIONS, calls, explicit_targets, favored_targets, read_panel, regression, replay, schedule,
    simulate, staged_energy,
)


def test_advice_uses_current_table_and_hold_never_adds_or_exits():
    first = """- Previously **BUY / ACCUMULATE** Technology (XLK).
| **Energy (XLE)** | **BUY / ACCUMULATE** |
| Healthcare (XLV) | **HOLD / SELECTIVE BUY** |
| Financials (XLF) | **HOLD / CAUTION** |
| Industrial (XLI) | **SELL / TRIM** |"""
    assert "XLK" not in calls(first)
    updates = {
        0: ("a", first),
        1: ("b", first),
        2: ("c", "| Energy (XLE) | **HOLD** |"),
        3: ("d", "| Energy (XLE) | `NEUTRAL` |"),
        4: ("e", "| Energy (XLE) | **SELL / TRIM** |"),
    }
    targets, trimmed = explicit_targets(updates)
    assert targets == {0: ("a", ("XLE",)), 4: ("e", ("BIL",))}
    assert trimmed == [(0, "a", ("XLI",)), (4, "e", ("XLE",))]


def test_staging_requires_distinct_actionable_session_updates():
    buy = "| Energy (XLE) | **BUY / ACCUMULATE** |"
    targets = staged_energy({0: ("a", buy), 1: ("b", "No call"), 2: ("c", buy)})
    assert list(targets) == [0, 2]
    assert targets[0][1]["XLE"] == pytest.approx(1/3)
    assert targets[2][1]["BIL"] == pytest.approx(1/3)


def test_publication_delay_calendar_and_latest_known_update():
    updates = [
        (datetime.fromisoformat(f"2026-11-27T{hour}+00:00"), sha, ())
        for hour, sha in (("17:20", "a"), ("17:44", "b"), ("17:45", "c"))
    ]
    orders = schedule(updates, 15, False)
    assert [(str(SESSIONS[i]), row[0]) for i, row in orders.items()] == [
        ("2026-11-27", "b"), ("2026-11-30", "c"),
    ]
    assert str(SESSIONS[min(schedule(updates, 15, True))]) == "2026-11-30"
    assert schedule([(datetime.fromisoformat("2026-12-24T18:00:00+00:00"), "x", ())], 0, False) == {}


def test_missing_section_does_not_become_a_cash_signal():
    empty = "**Quadrant:** `Situation 0`\n#### Favored Sectors\n\n#### Preferred"
    with pytest.raises(ValueError):
        favored_targets({0: ("a", "no table")}, "BIL")
    assert favored_targets({0: ("a", empty)}, None) == {}
    assert favored_targets({0: ("a", empty)}, "SPY") == {0: ("a", ("SPY",))}


def test_equal_weight_drift_and_cost_on_each_side_of_switch():
    panel = [
        dict(XLE=x, XLF=100, BIL=100, SPY=s)
        for x, s in zip([100, 200, 100, 100, 100], [100, 102, 99, 105, 104])
    ]
    targets = {0: ("a", ("XLE", "XLF")), 1: ("b", ("XLE", "XLF")), 2: ("c", ("BIL",))}
    result = simulate(targets, panel, 10, True)
    assert result["traded_nav"] == 3
    assert len(result["trades"]) == 2
    assert result["daily"][1]["weights"]["XLE"] == pytest.approx(2/3)
    assert result["gross_pct"] == pytest.approx(0)
    assert result["net_pct"] == pytest.approx(100 * (0.999 * 0.998 - 1))
    assert result["spy_pct"] == pytest.approx(4)
    assert not result["horizons"]


def test_regression_subtracts_time_varying_bills_on_both_sides():
    market = [0.02, 0.01, -0.02, 0, 0.03, -0.01, 0.02, -0.03]
    bills = [0.0001, 0.0003] * 4
    portfolio = [f + 0.0005 + 0.7 * (m - f) for m, f in zip(market, bills)]
    metrics = regression(portfolio, market, bills)
    assert metrics["beta"] == pytest.approx(0.7)
    assert metrics["alpha_bp_day"] == pytest.approx(5)
    assert metrics["alpha_95_bp_day"] == pytest.approx([5, 5])
    with pytest.raises(ValueError):
        regression(portfolio, bills, bills)


def test_frozen_panel_covers_full_sessions_and_dividends():
    panel = read_panel()
    assert len(panel) == 124
    assert panel[-1]["SPY"] == pytest.approx(99.82937)
    assert panel[-1]["BIL"] == pytest.approx(101.83045)


def test_published_replay_table_matches_pinned_history():
    root = Path(__file__).resolve().parents[1]
    if not (root / ".git").exists() or subprocess.check_output(
        ["git", "rev-parse", "--is-shallow-repository"], cwd=root
    ).strip() != b"false":
        pytest.skip("Frozen replay needs a full clone")
    results = replay(details=True)
    assert results["revision"] == REV
    assert results["sector_postures"] == {"NEUTRAL": 968}
    assert results["sector_dates"] == 88
    rows = results["simulations"]
    assert len(rows) == 7
    assert [t["commit"][:7] for t in rows["editorial_staged"]["trades"]] == [
        "1cd762f", "dfa4ac2", "ef82205",
    ]
    assert len(rows["constituent_screen"]["trades"]) == 28
    note = (root / "web/src/research/advice-replay-2026-12.md").read_text(encoding="utf-8")
    for row in rows.values():
        assert row["alpha_95_bp_day"][0] < 0 < row["alpha_95_bp_day"][1]
        assert list(row["horizons"]) == [21, 63]
        summary = (f"| {row['net_pct']:+.2f}% | {row['spy_pct']:+.2f}% | "
                   f"{row['alpha_bp_day']:+.2f} | {row['beta']:.3f} | {row['drawdown_pct']:.2f}% |")
        assert summary.replace("-", "−") in note
