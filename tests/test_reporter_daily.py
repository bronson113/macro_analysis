"""Reader-facing guarantees for the daily Defiant Gatekeeper report."""

import re
from copy import deepcopy
from pathlib import Path

from reporter import MacroReporter


def render(tmp_path, **fields):
    reporter = MacroReporter(storage=object(), analyzer=object(), output_dir=tmp_path, verbose=False)
    analysis = {"summary": {"date": "2026-12-24"}, **fields}
    original = deepcopy(analysis)
    report = Path(reporter.generate_markdown_report(analysis)).read_text(encoding="utf-8")
    assert analysis == original
    assert (tmp_path / "latest_report.md").read_text(encoding="utf-8") == report
    return report


def test_daily_report_separates_levels_and_overlays(tmp_path):
    report = render(tmp_path, macro_regime={
        "policy": {
            "state": "NEUTRAL", "policy_gap": -0.367, "real_policy_rate": 0.727,
            "historical_percentile": 68.5, "history_vintage_status": "UNVERIFIED",
            "momentum_30d_date": "2026-11-24", "momentum_30d_value": 0.26,
            "momentum_30d_prior_value": -0.627,
            "momentum_90d_date": "2026-09-25", "momentum_90d_value": 0.0,
            "momentum_90d_prior_value": -0.367,
        },
        "liquidity": {
            "state": "SCARCE", "normalized_liquidity_pct_gdp": 17.586, "historical_median": 20.714,
            "history_count": 520, "current_percentile": 14.2, "future_rows_excluded": {"iorb": 2},
            "momentum_30d_date": "2026-11-18", "momentum_30d_value": -0.101,
            "momentum_30d_prior_value": 17.687, "momentum_90d_date": "2026-09-23",
            "momentum_90d_value": 0.047, "momentum_90d_prior_value": 17.539,
            "corroboration_dates": ["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"],
            "effr_iorb_spread_bp": -1, "sofr_iorb_spread_bp": 2.4,
        },
        "quadrant": {"situation_id": 0, "name": "NO ACTIONABLE MACRO QUADRANT"},
        "momentum": {
            "policy": {"30d": "TIGHTENING", "90d": "STABLE"},
            "liquidity": {"30d": "DETERIORATING", "90d": "STABLE"},
        },
        "data_quality": {
            "reasons": ["EFFR-IORB spread flags reserve pressure"],
            "liquidity_reasons": ["EFFR-IORB spread flags reserve pressure"],
            "conflicts": ["EFFR_IORB"],
        },
    })
    assert re.findall(r"^## (.*)$", report, re.M)[:5] == [
        "Current State", "Momentum", "Market Consensus", "Interpretation", "Data Quality"
    ]
    assert "The policy gap is within the neutral band." in report
    assert "Favored Sectors" not in report
    assert "None listed" not in report
    assert "68.5" in report and "20.714%" in report and "520 readings" in report
    assert "+0.727%" in report and "-0.367 pp" in report
    assert "30d | TIGHTENING | +0.260 pp | 2026-11-24 | -0.627 pp" in report
    assert "90d | STABLE | +0.000 pp | 2026-09-25 | -0.367 pp" in report
    assert "30d | DETERIORATING | -0.101 pp of GDP | 2026-11-18 | 17.687% of GDP" in report
    assert "90d | STABLE | +0.047 pp of GDP | 2026-09-23 | 17.539% of GDP" in report
    assert "prior" in report.lower()
    assert report.count("EFFR-IORB spread flags reserve pressure") == 1
    assert "EFFR_IORB" not in report
    assert "EFFR − IORB -1.0 bp" in report and "SOFR − IORB +2.4 bp" in report
    assert "vintages are unverified" in report and "iorb (2)" in report


def test_daily_report_separates_survey_targets_and_stale_readings(tmp_path):
    survey = {
        "quality": "PARTIAL",
        "policy_quality": "OK", "policy_basis": "TARGET_MIDPOINT", "expected_policy_rate": 4.38,
        "policy_direction": "TIGHTENING", "expected_dff": None,
        "balance_sheet_direction": "EXPANDING", "expected_fed_assets": 6802,
        "metrics": [
            {"metric": "FED_FUNDS_RATE", "target_date": "2027-04-28", "horizon_months": 6},
            {"metric": "FED_BALANCE_SHEET_ASSETS", "target_date": "2026-11-15", "horizon_months": 1},
        ],
    }
    report = render(tmp_path, consensus=survey)
    assert "TIGHTENING · 4.380% · 2027-04-28" in report
    assert "target rate or range midpoint" in report
    assert "Fed balance-sheet consensus** UNAVAILABLE" in report
    assert "EXPANDING" not in report
    survey.update(policy_quality="STALE", quality="STALE")
    stale = render(tmp_path, consensus=survey)
    assert "Policy consensus** STALE" in stale
    assert "TIGHTENING" not in stale


def test_failed_valuation_feed_cannot_create_current_notable(tmp_path):
    health = [
        {"fetch_key": "shiller_pe", "source": "Multpl", "observation_time": "2026-11-23",
         "fetch_time": "2026-12-24T10:10:30", "status": "ERROR", "is_stale": True,
         "error_category": "network", "message": "Untrusted provider response"},
        {"fetch_key": "shiller_pe", "fetch_time": "2026-12-25T10:10:30", "status": "CURRENT"},
    ]
    market = {"shiller_pe": 38.21, "shiller_pe_rating": "Very Expensive", "shiller_pe_signal": "Stale interpretation"}
    report = render(tmp_path, market_details=market, source_health=health)
    assert "38.21" not in report
    assert "Very Expensive" not in report
    assert "Untrusted provider response" not in report
    assert "Stale interpretation" not in report
    assert "STALE · Multpl · last observation 2026-11-23 · network" in report
    assert "Shiller PE Ratio | N/A" in report
