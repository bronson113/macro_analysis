import pandas as pd
import pytest

from consensus import NewYorkFedSMEProvider, interpret_consensus, parse_sme_frame
from storage import MacroStorage


def record(*, survey_date="2026-07-01", horizon_months=6, expected_dff=4.25, expected_fed_assets=7000.0):
    return {
        "survey_date": survey_date,
        "horizon_months": horizon_months,
        "expected_dff": expected_dff,
        "expected_fed_assets": expected_fed_assets,
    }


def test_consensus_selects_closest_horizon_to_six_months_and_is_non_blocking():
    records = [
        record(horizon_months=3, expected_dff=4.3, expected_fed_assets=7000),
        record(horizon_months=7, expected_dff=4.0, expected_fed_assets=7040),
    ]

    out = interpret_consensus(records, 4.25, 7000, pd.Timestamp("2026-08-15"))

    assert out["selected_horizon_months"] == 7
    assert out["policy_direction"] == "EASING"
    assert out["balance_sheet_direction"] == "EXPANDING"
    assert out["blocks_quadrant"] is False


def test_consensus_horizon_ties_choose_the_lower_horizon():
    out = interpret_consensus(
        [
            record(horizon_months=5, expected_dff=4.2),
            record(horizon_months=7, expected_dff=4.2),
        ],
        4.25,
        7000,
        pd.Timestamp("2026-08-15"),
    )

    assert out["selected_horizon_months"] == 5


def test_consensus_policy_thresholds_are_inclusive():
    below = interpret_consensus(
        [record(expected_dff=4.15)], 4.25, 7000, pd.Timestamp("2026-08-15")
    )
    above = interpret_consensus(
        [record(expected_dff=4.35)], 4.25, 7000, pd.Timestamp("2026-08-15")
    )
    stable = interpret_consensus(
        [record(expected_dff=4.2499)], 4.25, 7000, pd.Timestamp("2026-08-15")
    )

    assert below["policy_direction"] == "EASING"
    assert above["policy_direction"] == "TIGHTENING"
    assert stable["policy_direction"] == "STABLE"


def test_consensus_balance_sheet_thresholds_are_inclusive():
    expanding = interpret_consensus(
        [record(expected_fed_assets=7035)], 4.25, 7000, pd.Timestamp("2026-08-15")
    )
    contracting = interpret_consensus(
        [record(expected_fed_assets=6965)], 4.25, 7000, pd.Timestamp("2026-08-15")
    )
    stable = interpret_consensus(
        [record(expected_fed_assets=7034.9)], 4.25, 7000, pd.Timestamp("2026-08-15")
    )

    assert expanding["balance_sheet_direction"] == "EXPANDING"
    assert contracting["balance_sheet_direction"] == "CONTRACTING"
    assert stable["balance_sheet_direction"] == "STABLE"


def test_consensus_older_than_120_days_is_stale():
    out = interpret_consensus(
        [record(survey_date="2026-03-01")],
        4.25,
        7000,
        pd.Timestamp("2026-08-15"),
    )

    assert out["quality"] == "STALE"
    assert out["blocks_quadrant"] is False


def test_consensus_missing_or_unsupported_inputs_are_unavailable():
    missing_metric = interpret_consensus(
        [{"survey_date": "2026-07-01", "horizon_months": 6, "expected_dff": 4.0}],
        4.25,
        7000,
        pd.Timestamp("2026-08-15"),
    )
    unsupported_horizon = interpret_consensus(
        [record(horizon_months=2)], 4.25, 7000, pd.Timestamp("2026-08-15")
    )

    assert missing_metric["quality"] == "PARTIAL"
    assert missing_metric["policy_quality"] == "OK"
    assert missing_metric["policy_direction"] == "EASING"
    assert missing_metric["balance_sheet_quality"] == "UNAVAILABLE"
    assert missing_metric["balance_sheet_direction"] is None
    assert unsupported_horizon["quality"] == "UNAVAILABLE"
    assert missing_metric["blocks_quadrant"] is False
    assert unsupported_horizon["blocks_quadrant"] is False


def test_consensus_ignores_future_survey_vintages():
    out = interpret_consensus(
        [record(survey_date="2026-08-16")],
        4.25,
        7000,
        pd.Timestamp("2026-08-15"),
    )

    assert out["quality"] == "UNAVAILABLE"
    assert out["selected_horizon_months"] is None


def test_consensus_carries_publication_metric_unit_source_and_parse_status():
    out = interpret_consensus(
        [
            {
                "survey_date": "2026-07-01",
                "publication_date": "2026-07-10",
                "target_date": "2027-01-01",
                "horizon_months": 6,
                "expected_dff": 4.0,
                "expected_fed_assets": 7040.0,
                "metric": "FED_FUNDS_RATE_AND_FED_BALANCE_SHEET_ASSETS",
                "unit": "percent_and_billions_usd",
                "source_url": "https://www.newyorkfed.org/sme",
                "parsing_status": "OK",
            }
        ],
        4.25,
        7000,
        pd.Timestamp("2026-08-15"),
    )

    assert out["publication_date"] == pd.Timestamp("2026-07-10")
    assert out["target_date"] == pd.Timestamp("2027-01-01")
    assert out["metric"].startswith("FED_FUNDS_RATE")
    assert out["unit"] == "percent_and_billions_usd"
    assert out["source_url"].endswith("/sme")
    assert out["parsing_status"] == "OK"


def test_consensus_selects_latest_publication_for_same_survey_horizon():
    out = interpret_consensus(
        [
            {
                **record(),
                "publication_date": "2026-07-10",
                "expected_dff": 4.10,
            },
            {
                **record(),
                "publication_date": "2026-08-01",
                "expected_dff": 4.00,
            },
        ],
        4.25,
        7000,
        pd.Timestamp("2026-08-15"),
    )

    assert out["publication_date"] == pd.Timestamp("2026-08-01")
    assert out["expected_dff"] == 4.00


def test_malformed_non_selected_consensus_record_does_not_poison_selected_result():
    out = interpret_consensus(
        [
            record(expected_dff=4.0),
            {"survey_date": "not-a-date", "horizon_months": 6, "expected_dff": "bad"},
        ],
        4.25,
        7000,
        pd.Timestamp("2026-08-15"),
    )

    assert out["quality"] == "OK"
    assert out["policy_direction"] == "EASING"


def test_ny_fed_sme_fixture_parser_and_provider_are_offline_testable():
    frame = pd.DataFrame(
        [
            {
                "survey_date": "2026-07-01",
                "publication_date": "2026-07-10",
                "target_date": "2027-01-01",
                "horizon_months": 6,
                "metric": "FED_FUNDS_RATE",
                "median_value": 4.0,
                "unit": "percent",
            },
            {
                "survey_date": "2026-07-01",
                "publication_date": "2026-07-10",
                "target_date": "2027-01-01",
                "horizon_months": 6,
                "metric": "FED_BALANCE_SHEET_ASSETS",
                "median_value": 7040.0,
                "unit": "billions_usd",
            },
        ]
    )
    records = parse_sme_frame(frame, source_url="https://example.test/sme")
    assert len(records) == 1
    assert records[0]["expected_dff"] == 4.0
    assert records[0]["expected_fed_assets"] == 7040.0
    assert records[0]["publication_date"] == pd.Timestamp("2026-07-10")
    assert len(records[0]["metrics"]) == 2


def test_ny_fed_sme_parser_accepts_official_release_layout():
    frame = pd.DataFrame(
        [
            {
                "survey_release_date": "2026-06-03",
                "subject": "fed_funds_target_range",
                "horizon": "Dec. 8-9 2026",
                "horizon_date": "2026-12-09",
                "aggregation": "pctl50",
                "aggregation_value": 0.0363,
                "left_header_value": "Target rate / midpoint of target range",
            },
            {
                "survey_release_date": "2026-06-03",
                "subject": "fed_assets_total_assets",
                "horizon": "December 2026",
                "horizon_date": "2026-12-15",
                "aggregation": "pctl50",
                "aggregation_value": 6794.0,
                "left_header_value": "Total Assets",
            },
        ]
    )

    records = parse_sme_frame(
        frame, source_url="https://example.test/jun-2026-data.xlsx", available_from="2026-07-10"
    )

    assert len(records) == 1
    assert records[0]["horizon_months"] == 6
    assert records[0]["expected_target_midpoint"] == 3.63
    assert records[0]["expected_dff"] is None
    assert records[0]["expected_fed_assets"] == 6794.0


def test_ny_fed_sme_parser_prefers_combined_panel_when_present():
    frame = pd.DataFrame(
        [
            {
                "survey_release_date": "2026-06-03",
                "panel_type": "Combined",
                "subject": "fed_funds_target_range",
                "horizon": "Dec. 8-9 2026",
                "horizon_date": "2026-12-09",
                "aggregation": "pctl50",
                "aggregation_value": 0.0363,
            },
            {
                "survey_release_date": "2026-06-03",
                "panel_type": "Primary Dealers",
                "subject": "fed_funds_target_range",
                "horizon": "Dec. 8-9 2026",
                "horizon_date": "2026-12-09",
                "aggregation": "pctl50",
                "aggregation_value": 0.08,
            },
        ]
    )

    records = parse_sme_frame(
        frame, source_url="https://example.test/sme.xlsx", available_from="2026-07-10"
    )

    assert records[0]["expected_target_midpoint"] == 3.63
    assert records[0]["expected_dff"] is None
    assert records[0]["parsing_status"] == "OK"

    provider = NewYorkFedSMEProvider(
        fetch_bytes=lambda _url: b"fixture",
        read_excel=lambda *_args, **_kwargs: frame,
        data_url="https://example.test/jul-data.xlsx",
    )
    provided = provider.get_records()
    assert provided[0]["source_url"] == "https://example.test/jul-data.xlsx"

def test_october_workbook_uses_results_availability_and_keeps_distinct_targets():
    url = "https://www.newyorkfed.org/medialibrary/media/markets/survey/2026/oct-2026-data.xlsx"
    common = {
        "survey_release_date": "2026-10-14", "survey_due_date": "2026-10-19",
        "aggregation": "pctl50", "panel_type": "Combined",
    }
    frame = pd.DataFrame([
        {**common, "subject": "fed_funds_target_range", "horizon": "Apr. 27-28 2027",
         "horizon_date": "2027-04-28", "aggregation_value": 0.0438},
        {**common, "subject": "fed_assets_total_assets", "horizon": "2026 Q4",
         "horizon_date": "2026-11-15", "aggregation_value": 6802},
    ])
    with pytest.raises(ValueError, match="no supported"):
        parse_sme_frame(frame, source_url=url)
    records = parse_sme_frame(frame, source_url=url, available_from="2026-11-19")
    legacy = {**records[0], "publication_date": pd.Timestamp("2026-10-14")}
    result = interpret_consensus([legacy, *records], 4, 6600, "2026-11-17")
    assert result["quality"] == "UNAVAILABLE"
    assert result["blocks_quadrant"] is False
    result = interpret_consensus(records, 4, 6600, "2026-11-19")
    assert result["publication_date"] == pd.Timestamp("2026-11-19")
    assert result["expected_policy_rate"] == result["expected_target_midpoint"] == 4.38
    assert result["policy_basis"] == "TARGET_MIDPOINT"
    assert result["policy_direction"] == "TIGHTENING"
    assert result["quality"] == "PARTIAL"
    assert result["expected_dff"] is None
    assert result["expected_fed_assets"] is None
    assert result["balance_sheet_quality"] == "UNAVAILABLE"
    assert result["balance_sheet_direction"] is None
    rate, = result["metrics"]
    assets, = result["excluded_metrics"]
    assert (rate["target_date"], rate["horizon_months"]) == (pd.Timestamp("2027-04-28"), 6)
    assert (assets["period"], assets["horizon_months"]) == ("2026 Q4", 1)
    assert assets["value"] == 6802
    assert "outside" in assets["reason"]


def test_stored_paired_horizons_do_not_import_ineligible_or_older_asset_projection():
    # The legacy CSV used a six-month top-level horizon for this entire row.
    stored = {
        **record(survey_date="2026-10-14", expected_dff=4.38, expected_fed_assets=6802),
        "publication_date": "2026-11-19",
        "source_url": "https://www.newyorkfed.org/markets/oct-2026-data.xlsx",
        "metrics": [
            {"metric": "FED_FUNDS_RATE", "value": 0.0438,
             "target_date": "2027-04-28", "horizon_months": 6},
            {"metric": "FED_BALANCE_SHEET_ASSETS", "value": 6802,
             "target_date": "2026-11-15", "horizon_months": 1},
        ],
    }
    old = record(survey_date="2026-09-02", expected_fed_assets=6849)
    result = interpret_consensus([old, stored], 4.14, 6749.679, "2026-12-24")
    assert result["expected_target_midpoint"] == 4.38
    assert result["policy_change_pp"] == 0.24
    assert result["expected_dff"] is None
    assert result["expected_fed_assets"] is None
    assert result["balance_sheet_change_pct"] is None
    assert result["balance_sheet_direction"] is None
    assert result["policy_quality"] == "OK"
    assert result["balance_sheet_quality"] == "UNAVAILABLE"
    assert result["blocks_quadrant"] is False


def test_metric_horizons_selected_independently_within_latest_released_vintage():
    rows = [
        record(survey_date="2026-05-01", horizon_months=6),
        record(horizon_months=7, expected_dff=4.55, expected_fed_assets=None),
        record(horizon_months=5, expected_dff=4.00, expected_fed_assets=None),
        record(horizon_months=9, expected_dff=None, expected_fed_assets=7300),
        record(horizon_months=3, expected_dff=None, expected_fed_assets=7000),
        {**record(survey_date="2026-08-01"), "publication_date": "2026-08-17"},
    ]
    result = interpret_consensus(rows, 4.25, 7000, "2026-08-15")
    assert result["quality"] == "OK"
    assert result["expected_dff"] == result["expected_policy_rate"] == 4.00
    assert result["policy_basis"] == "DFF"
    assert result["expected_fed_assets"] == 7000
    assert [item["horizon_months"] for item in result["metrics"]] == [5, 3]


def test_only_eligible_assets_survive_unsupported_policy_horizon_or_missing_dff():
    frame = pd.DataFrame([
        {"survey_date": "2026-07-01", "horizon_months": 10, "expected_dff": 4.38},
        {"survey_date": "2026-07-01", "horizon_months": 6, "expected_fed_assets": 7200},
    ])
    rows = parse_sme_frame(frame, source_url="https://example.test/sme")
    assert rows[0]["expected_dff"] is None
    result = interpret_consensus(rows, 4.14, 7000, "2026-08-15")
    assert result["quality"] == "PARTIAL"
    assert result["policy_direction"] is None
    assert result["balance_sheet_direction"] == "EXPANDING"
    result = interpret_consensus([record()], None, 7000, "2026-08-15")
    assert result["balance_sheet_direction"] == "STABLE"
    assert result["policy_quality"] == "UNAVAILABLE"


def test_new_availability_does_not_reset_survey_age_or_revive_stale_directions():
    row = {**record(), "publication_date": "2026-10-29"}
    current = interpret_consensus([row], 4.25, 7000, "2026-10-29")
    assert current["quality"] == "OK"
    assert current["survey_age_days"] == 120
    stale = interpret_consensus([row], 4.25, 7000, "2026-10-30")
    assert stale["publication_age_days"] == 1
    assert stale["quality"] == stale["policy_quality"] == stale["balance_sheet_quality"] == "STALE"
    assert stale["policy_direction"] is stale["balance_sheet_direction"] is None
    assert stale["expected_policy_rate"] is stale["expected_fed_assets"] is None
    assert len(stale["metrics"]) == 2


def test_elapsed_target_cannot_be_a_forward_overlay():
    result = interpret_consensus([record(horizon_months=3)], 4.25, 7000, "2026-10-05")
    assert result["quality"] == "UNAVAILABLE"
    assert result["blocks_quadrant"] is False
    assert len(result["excluded_metrics"]) == 2
    assert all("elapsed" in reason for reason in result["reasons"][:2])


def test_normalizing_legacy_units_preserves_availability_through_csv(tmp_path):
    storage = MacroStorage(
        indicators_csv=tmp_path / "indicators.csv", observations_csv=tmp_path / "observations.csv",
        snapshots_csv=tmp_path / "snapshots.csv", news_csv=tmp_path / "news.csv",
        run_logs_csv=tmp_path / "logs.csv",
    )
    source = "https://www.newyorkfed.org/markets/oct-2026-data.xlsx"
    legacy = {
        "survey_date": "2026-10-14", "publication_date": "2026-11-19",
        "target_date": "2027-04-28", "horizon_months": 6, "expected_dff": 4.38,
        "source_url": source, "parsing_status": "OK", "metric": "FED_FUNDS_RATE",
        "metrics": [{"metric": "FED_FUNDS_RATE", "value": 0.0438,
                     "target_date": "2027-04-28", "horizon_months": 6}],
    }
    storage.save_consensus_records([legacy])
    frame = pd.DataFrame([{
        "survey_release_date": "2026-10-14", "subject": "fed_funds_target_range",
        "horizon": "Apr. 27-28 2027", "horizon_date": "2027-04-28",
        "aggregation": "pctl50", "aggregation_value": 0.0438,
    }])
    for day in ("2026-12-20", "2026-12-21"):
        storage.save_consensus_records(parse_sme_frame(frame, source_url=source, available_from=day))
    stored = storage.get_consensus_records(as_of="2026-12-24")
    assert len(stored) == 2  # Original row and normalized representation.
    assert stored[-1]["policy_basis"] == "TARGET_MIDPOINT"
    assert stored[-1]["expected_policy_rate"] == 4.38
    result = interpret_consensus(stored, 4.14, 6749.679, "2026-12-24")
    assert result["publication_date"] == pd.Timestamp("2026-11-19")
    assert result["expected_target_midpoint"] == 4.38
    assert result["expected_dff"] is None


def test_bad_units_do_not_suppress_the_other_axis():
    frame = pd.DataFrame([
        {"survey_date": "2026-07-01", "horizon_months": 6, "metric": "FED_FUNDS_RATE",
         "median_value": 4.35, "unit": "percent"},
        {"survey_date": "2026-07-01", "horizon_months": 6, "metric": "FED_BALANCE_SHEET_ASSETS",
         "median_value": 7_000_000, "unit": "unknown"},
    ])
    rows = parse_sme_frame(frame, source_url="https://example.test/sme")
    result = interpret_consensus(rows, 4.25, 7000, "2026-08-15")
    assert result["policy_direction"] == "TIGHTENING"
    assert result["balance_sheet_quality"] == "UNAVAILABLE"
