"""
Unit and Integration Test Suite for Defiant Gatekeeper Macro Analysis Pipeline.
Verifies 100% data trust, defensive error handling, matrix classification,
single-stock dispersion detection, and report rendering safety.
"""

import os
import ast
import json
import re
import unittest
import tempfile
import contextlib
import io
import threading
import time
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
import stock_data
import raw_data_engine
import reporter
import prefetch_fred
import config
import valuation
import scheduler
from storage import MacroStorage
from fetcher import MacroFetcher
from analyzer import MacroAnalyzer, _monthly_yoy
from valuation import SectorValuationEngine
from ai_ecosystem import AIRoboticsEcosystemTracker
from macro_matrix import MacroMatrixEngine
from mechanical_analyst import MechanicalMacroAnalyst
from peer_cohorts import ticker_to_cohort
from recommendations import SectorEvidenceEngine
from raw_data_engine import RawDataEngine
from stock_relative_valuation import relative_multiple_key
from reporter import MacroReporter, NotableItem, apply_notable_change_labels


class TestMacroPipeline(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.tmp_path = Path(cls._tmpdir.name)
        cls.storage = MacroStorage(indicators_csv=cls.tmp_path / "ind.csv", observations_csv=cls.tmp_path / "obs.csv", snapshots_csv=cls.tmp_path / "snap.csv", news_csv=cls.tmp_path / "news.csv", run_logs_csv=cls.tmp_path / "logs.csv")
        cls.analyzer = MacroAnalyzer(cls.storage)
        cls.matrix_engine = MacroMatrixEngine()
        cls.mechanical_analyst = MechanicalMacroAnalyst(cls.storage)
        cls.raw_engine = RawDataEngine(cls.storage, output_dir=cls.tmp_path / "raw_output", verbose=False)
        cls.reporter = MacroReporter(cls.storage, cls.analyzer, output_dir=cls.tmp_path / "report_output", verbose=False)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def test_01_storage_observations(self):
        """Test observation saving and retrieval from SQLite storage."""
        test_df = pd.DataFrame([
            {"date": "2026-07-01", "value": 100.5},
            {"date": "2026-07-02", "value": 101.2}
        ])
        count = self.storage.save_observations("test_metric", test_df)
        self.assertGreaterEqual(count, 2)
        
        latest = self.storage.get_latest_observation("test_metric")
        self.assertIsNotNone(latest)
        self.assertEqual(latest["value"], 101.2)

    def test_monthly_growth_compares_exact_year_ago_and_keeps_zeroes(self):
        frame = pd.DataFrame({"date": pd.date_range("2025-01-01", periods=14, freq="MS"), "value": [100.0]*14})
        self.assertIsNone(_monthly_yoy(frame.drop(index=1)))
        self.assertEqual(_monthly_yoy(frame.drop(index=3)), 0.0)
        frame.loc[13, "value"] = 104
        self.assertAlmostEqual(_monthly_yoy(frame), 4.0)

    def test_published_sahm_series_requires_matching_unemployment_period(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(
                indicators_csv=Path(tmp)/"ind.csv", observations_csv=Path(tmp)/"obs.csv",
                snapshots_csv=Path(tmp)/"snap.csv", news_csv=Path(tmp)/"news.csv", run_logs_csv=Path(tmp)/"logs.csv",
            )
            analyzer = MacroAnalyzer(storage)
            def save(key, day, value):
                storage.save_observations(key, pd.DataFrame([{"date": day, "value": value}]))
            self.assertEqual(config.FRED_SERIES["sahm_realtime"]["id"], "SAHMREALTIME")
            save("unemployment_rate", "2025-01-01", 4.2)
            self.assertIsNone(analyzer.analyze_labor_and_inflation()["sahm_rule_triggered"])
            save("sahm_realtime", "2025-01-01", 0.5)
            self.assertTrue(analyzer.analyze_labor_and_inflation()["sahm_rule_triggered"])
            save("unemployment_rate", "2025-02-01", 4.0)
            self.assertIsNone(analyzer.analyze_labor_and_inflation()["sahm_rule_triggered"])
            save("sahm_realtime", "2025-02-01", 0.0)
            self.assertIs(analyzer.analyze_labor_and_inflation()["sahm_rule_triggered"], False)

    def test_01a_uninterpreted_news_cannot_change_sector_evidence_score(self):
        """A future keyword-scoring rule must not affect a sector evidence assessment."""
        inputs = {
            "summary": {
                "date": "2026-08-01",
                "liquidity_regime": "Expanding (+30d)",
                "treasury_10y": 4.6,
                "breakeven_10y": 2.1,
                "housing_yoy": -12.0,
            },
            "credit": {"high_yield_oas": 5.2},
            "valuations": [
                {"sector": "Technology (XLK)", "history": {"percentile": 20.0}}
            ],
            "ai_ecosystem": [],
            "macro_situation": {
                "quality": "OK",
                "name": "Fixture regime",
                "favored_sectors": ["Technology (XLK)"],
                "disfavored_sectors": [],
            },
        }

        without_news = SectorEvidenceEngine().generate_assessments(
            **inputs, news_events=[]
        )
        with_news = SectorEvidenceEngine().generate_assessments(
            **inputs,
            news_events=[
                {
                    "title": "crisis rate hike layoffs",
                    "topic_tags": ["stress"],
                    "interpretation_status": "uninterpreted",
                }
            ],
        )

        without_news_technology = next(
            item for item in without_news if item["sector_group"] == "Technology (XLK)"
        )
        with_news_technology = next(
            item for item in with_news if item["sector_group"] == "Technology (XLK)"
        )
        self.assertEqual(with_news_technology["score"], without_news_technology["score"])
        self.assertEqual(
            with_news_technology["posture"], without_news_technology["posture"]
        )

    def test_recommendations_use_level_state_when_liquidity_momentum_is_falling(self):
        """Abundant liquidity remains the Situation 4 sector hypothesis while falling."""
        quadrant = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={}
        )
        regime = {
            "policy": {"state": "RESTRICTIVE"},
            "liquidity": {
                "state": "ABUNDANT",
                "momentum_30d": "DETERIORATING",
            },
            "quadrant": quadrant,
        }
        summary = {
            "date": "2026-08-15",
            # This legacy display value intentionally disagrees with the level
            # state. It must not be used to select the sector hypothesis.
            "liquidity_regime": "Contracting / Neutral",
        }

        recommendations = SectorEvidenceEngine().generate_recommendations(
            summary,
            {"high_yield_oas": 3.0},
            [],
            [],
            [],
            quadrant,
            regime,
        )

        energy = next(
            item for item in recommendations if item["sector_group"] == "Energy (XLE)"
        )
        self.assertTrue(any(
            factor["factor_id"] == "macro_quadrant"
            and factor["contribution"] > 0
            for factor in energy["positive_factors"]
        ))

    def test_structured_regime_overrides_conflicting_legacy_and_quadrant_inputs(self):
        """Structured states and quadrant metadata are authoritative for evidence."""
        canonical_quadrant = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={}
        )
        conflicting_quadrant = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "SCARCE", quality="OK", context={}
        )
        regime = {
            "policy": {"state": "RESTRICTIVE"},
            "liquidity": {"state": "ABUNDANT"},
            "quadrant": canonical_quadrant,
        }
        summary = {
            "date": "2026-08-15",
            "policy_state": "ACCOMMODATIVE",
            "liquidity_state": "SCARCE",
        }

        assessments = SectorEvidenceEngine().generate_recommendations(
            summary,
            {"high_yield_oas": 3.0},
            [],
            [],
            [],
            conflicting_quadrant,
            regime,
        )

        energy = next(
            item for item in assessments if item["sector_group"] == "Energy (XLE)"
        )
        positive = {item["factor_id"]: item for item in energy["positive_factors"]}
        self.assertEqual(positive["macro_quadrant"]["contribution"], 2)
        self.assertEqual(positive["liquidity"]["contribution"], 1)

    def test_partial_valid_quadrant_keeps_macro_factor_and_degrades_quality(self):
        """A valid PARTIAL quadrant retains sector evidence but widens uncertainty."""
        partial_quadrant = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="PARTIAL", context={}
        )
        regime = {
            "policy": {"state": "RESTRICTIVE"},
            "liquidity": {"state": "ABUNDANT"},
            "quadrant": partial_quadrant,
        }

        assessments = SectorEvidenceEngine().generate_recommendations(
            {"date": "2026-08-15"},
            {"high_yield_oas": 3.0},
            [],
            [],
            [],
            partial_quadrant,
            regime,
        )

        energy = next(
            item for item in assessments if item["sector_group"] == "Energy (XLE)"
        )
        positive = {item["factor_id"]: item for item in energy["positive_factors"]}
        missing = {item["factor_id"]: item for item in energy["missing_evidence"]}
        self.assertEqual(positive["macro_quadrant"]["contribution"], 2)
        self.assertEqual(positive["macro_quadrant"]["quality"], "current")
        self.assertEqual(missing["data_quality"]["quality"], "missing")
        self.assertIn("insufficient", missing["data_quality"]["missing_reason"].lower())

    def test_report_sections_are_in_decision_order(self):
        """Structured regime report groups remain in the decision order."""
        quadrant = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={}
        )
        analysis = {
            "summary": {"date": "2026-08-15"},
            "macro_regime": {
                "policy": {
                    "state": "RESTRICTIVE",
                    "real_policy_rate": 1.20,
                    "rstar_value": 0.10,
                    "policy_gap": 1.10,
                    "dff_date": "2026-08-14",
                    "history_start": "2016-08-15",
                    "history_end": "2026-07-31",
                    "history_count": 119,
                    "momentum_30d": "EASING",
                    "momentum_30d_value": -0.20,
                    "momentum_30d_date": "2026-07-16",
                    "momentum_90d": "EASING",
                    "momentum_90d_value": -0.30,
                    "momentum_90d_date": "2026-05-17",
                },
                "liquidity": {
                    "state": "ABUNDANT",
                    "normalized_liquidity_pct_gdp": 19.5,
                    "current_percentile": 75.0,
                    "historical_p40": 13.0,
                    "historical_p60": 17.0,
                    "fed_assets_date": "2026-08-14",
                    "history_start": "2016-08-12",
                    "history_end": "2026-08-07",
                    "history_count": 500,
                    "momentum_30d": "DETERIORATING",
                    "momentum_30d_value": -0.20,
                    "momentum_30d_date": "2026-07-16",
                    "momentum_90d": "STABLE",
                    "momentum_90d_value": 0.00,
                    "momentum_90d_date": "2026-05-16",
                },
                "quadrant": quadrant,
                "momentum": {
                    "policy": {"30d": "EASING", "90d": "EASING"},
                    "liquidity": {"30d": "DETERIORATING", "90d": "STABLE"},
                },
                "consensus": {
                    "quality": "OK",
                    "policy_direction": "EASING",
                    "balance_sheet_direction": "STABLE",
                    "selected_survey_date": "2026-07-01",
                    "survey_reference_date": "2026-07-01",
                    "publication_date": "2026-07-10",
                    "selected_target_date": "2027-01-01",
                    "selected_horizon_months": 6,
                    "metric": "FED_FUNDS_RATE_AND_FED_BALANCE_SHEET_ASSETS",
                    "unit": "percent_and_billions_usd",
                    "source_url": "https://www.newyorkfed.org/sme",
                    "parsing_status": "OK",
                    "provider": "NY Fed Survey of Market Expectations",
                },
                "data_quality": {
                    "quality": "OK",
                    "actionability": "ACTIONABLE",
                    "actionability_reasons": ["Money-market corroboration is optional context"],
                    "policy_reasons": [],
                    "liquidity_reasons": [],
                },
            },
            "macro_situation": quadrant,
            "liquidity_details": {},
            "policy_details": {},
            "yield_curve_details": {},
            "credit_details": {},
            "market_details": {},
            "macro_details": {},
            "news_events": [],
            "sector_valuations": [],
            "ai_ecosystem": [],
            "constituent_assessments": [],
            "evidence_assessments": [],
        }

        report_path = self.reporter.generate_markdown_report(analysis)
        report = Path(report_path).read_text(encoding="utf-8")
        headings = [
            report.index(name)
            for name in [
                "Current State",
                "Momentum",
                "Consensus",
                "Interpretation",
                "Data Quality",
            ]
        ]
        self.assertEqual(headings, sorted(headings))
        self.assertIn("19.50", report)
        self.assertIn("balance-sheet consensus", report.lower())
        self.assertIn("2026-07-10", report)
        self.assertIn("FED_FUNDS_RATE_AND_FED_BALANCE_SHEET_ASSETS", report)
        self.assertIn("https://www.newyorkfed.org/sme", report)
        self.assertIn("Money-market corroboration is optional context", report)
        self.assertIn("2016-08-12", report)
        self.assertIn("500", report)
        self.assertNotIn("Net Liquidity Direction", report)
        self.assertNotIn("Used for Rates Stance in Matrix", report)
        self.assertIn("Reserve Liquidity Level", report)

    def test_01b_fred_fetch_keeps_ten_year_history_window(self):
        """FRED backfill should retain observations inside the dashboard's 10-year window."""
        class FakeResponse:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return self.body.encode("utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            fetcher = MacroFetcher(storage)
            inside_window = (datetime.now() - timedelta(days=365 * 8)).strftime("%Y-%m-%d")
            outside_window = (datetime.now() - timedelta(days=365 * 11)).strftime("%Y-%m-%d")
            today = datetime.now().strftime("%Y-%m-%d")
            csv_body = "\n".join([
                "DATE,TEST",
                f"{outside_window},1.0",
                f"{inside_window},2.0",
                f"{today},3.0",
            ])

            with patch("fetcher.urllib.request.urlopen", return_value=FakeResponse(csv_body)):
                count, err = fetcher.fetch_fred_series("test_fred", {"id": "TEST"})

            series = storage.get_indicator_series("test_fred", limit=5000)

        self.assertIsNone(err)
        self.assertEqual(count, 2)
        self.assertIn(inside_window, set(series["date"].dt.strftime("%Y-%m-%d")))
        self.assertNotIn(outside_window, set(series["date"].dt.strftime("%Y-%m-%d")))

    def test_01c_cpi_fetch_keeps_extra_year_for_yoy_dashboard_history(self):
        """CPI needs one extra source year so CPI YoY covers the full 10-year dashboard."""
        class FakeResponse:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return self.body.encode("utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            fetcher = MacroFetcher(storage)
            extra_year_date = (datetime.now() - timedelta(days=365 * 10 + 180)).strftime("%Y-%m-%d")
            too_old_date = (datetime.now() - timedelta(days=365 * 12)).strftime("%Y-%m-%d")
            today = datetime.now().strftime("%Y-%m-%d")
            csv_body = "\n".join([
                "DATE,CPIAUCSL",
                f"{too_old_date},100.0",
                f"{extra_year_date},110.0",
                f"{today},120.0",
            ])

            with patch("fetcher.urllib.request.urlopen", return_value=FakeResponse(csv_body)):
                count, err = fetcher.fetch_fred_series("cpi", {"id": "CPIAUCSL"})

            series = storage.get_indicator_series("cpi", limit=5000)

        self.assertIsNone(err)
        self.assertEqual(count, 2)
        self.assertIn(extra_year_date, set(series["date"].dt.strftime("%Y-%m-%d")))
        self.assertNotIn(too_old_date, set(series["date"].dt.strftime("%Y-%m-%d")))

    def test_01d_fetch_all_runs_fred_series_concurrently(self):
        """A slow FRED source should not block every other FRED series one by one."""
        fetcher = MacroFetcher(self.storage)
        active = 0
        max_active = 0
        lock = threading.Lock()

        def fake_fred_fetch(key, series_info):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.01)
            with lock:
                active -= 1
            return 1, None

        fetcher.fetch_fred_series = fake_fred_fetch
        fetcher.fetch_yahoo_ticker = lambda key, ticker: (1, None)
        fetcher.fetch_cnn_fear_greed_index = lambda: (1, None)
        fetcher.fetch_shiller_pe_ratio = lambda: (1, None)
        fetcher.fetch_hlw_rstar = lambda: (1, None)
        fetcher.fetch_consensus = lambda: (1, None)
        fetcher.news_analyzer.fetch_and_store_news = lambda: 0

        result = fetcher.fetch_all()

        self.assertEqual(result["status"], "SUCCESS")
        self.assertGreaterEqual(max_active, 2)

    def test_01d2_fetch_all_uses_active_regime_series_by_default(self):
        """The daily report fetches every configured current-regime series."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            fetcher = MacroFetcher(storage)
            fetched_fred = []
            fetched_yahoo = []

            fetcher.fetch_fred_series = lambda key, series_info: (fetched_fred.append(key) or (1, None))
            fetcher.fetch_yahoo_ticker = lambda key, ticker: (fetched_yahoo.append(key) or (1, None))
            fetcher.fetch_cnn_fear_greed_index = lambda: (1, None)
            fetcher.fetch_shiller_pe_ratio = lambda: (1, None)
            fetcher.fetch_hlw_rstar = lambda: (1, None)
            fetcher.fetch_consensus = lambda: (1, None)
            fetcher.news_analyzer.fetch_and_store_news = lambda: 0

            fetcher.fetch_all()

        self.assertEqual(set(fetched_fred), config.ACTIVE_FRED_SERIES_KEYS)
        self.assertEqual(set(fetched_yahoo), config.ACTIVE_YAHOO_TICKER_KEYS)
        self.assertIn("core_pce", fetched_fred)
        self.assertNotIn("nasdaq", fetched_yahoo)

    def test_01d2b_regime_sources_use_authoritative_fred_series_and_units(self):
        """Level-regime inputs use nominal GDP and current money-market rates."""
        self.assertEqual(config.FRED_SERIES["nominal_gdp"]["id"], "GDP")
        self.assertEqual(config.FRED_SERIES["nominal_gdp"]["unit_scale"], "billions")
        self.assertEqual(config.FRED_SERIES["iorb"]["id"], "IORB")
        self.assertEqual(config.FRED_SERIES["sofr"]["id"], "SOFR")
        self.assertEqual(config.FRED_SERIES["real_gdp"]["id"], "GDPC1")
        self.assertTrue({"nominal_gdp", "iorb", "sofr"}.issubset(config.ACTIVE_FRED_SERIES_KEYS))

    def test_01d2a_scheduler_returns_machine_readable_source_status_counts(self):
        """Daily-job callers need source health totals without parsing fetcher output."""
        health_counts = {"FRED": {"CURRENT": 20, "ERROR": 1}, "YAHOO": {"CURRENT": 6}}
        with patch("scheduler.MacroFetcher") as fetcher_class, \
             patch("weekly_digest.run_weekly_digest"), \
             patch("scheduler.MacroAnalyzer"), \
             patch("scheduler.MacroReporter") as reporter_class:
            fetcher = fetcher_class.return_value
            fetcher.fetch_all.return_value = {
                "status": "PARTIAL",
                "total_records": 10,
                "source_status_counts": health_counts,
            }
            reporter_class.return_value.generate_markdown_report.return_value = "/tmp/report.md"

            result = scheduler.run_daily_job()

        self.assertEqual(result["source_status_counts"], health_counts)

    def test_scheduler_keeps_previous_report_when_capture_returns_no_observations(self):
        with patch("scheduler.MacroFetcher") as fetcher, patch("scheduler.MacroAnalyzer") as analyzer:
            for status in ("FAILED", "PARTIAL"):
                fetcher.return_value.fetch_all.return_value = {"status": status, "total_records": 0}
                self.assertEqual(scheduler.run_daily_job()["status"], "ERROR")
                analyzer.assert_not_called()

    def test_01d3_prefetch_fred_runs_active_series_concurrently(self):
        """GitHub Actions FRED prefetch should overlap active series downloads."""
        active = 0
        max_active = 0
        downloaded = []
        lock = threading.Lock()

        def fake_download(key, series_info, fred_cache, cookie_file):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.01)
            with lock:
                active -= 1
            downloaded.append(key)
            return True

        with tempfile.TemporaryDirectory() as tmp, patch("prefetch_fred._download_one", side_effect=fake_download):
            prefetch_fred.prefetch_all(cache_dir=Path(tmp), max_workers=4)

        ids = [config.FRED_SERIES[key]["id"] for key in downloaded]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), {config.FRED_SERIES[k]["id"] for k in config.ACTIVE_FRED_SERIES_KEYS})
        self.assertGreaterEqual(max_active, 2)

    def test_01e_fred_fetch_uses_requests_fallback_after_urlopen_failure(self):
        """A transient urlopen failure should fall through to the requests CSV fetch."""
        class FakeRequestsResponse:
            content = b"DATE,TEST\n2026-07-01,1.0\n"

            def raise_for_status(self):
                return None

        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            fetcher = MacroFetcher(storage)

            with patch("fetcher.urllib.request.urlopen", side_effect=TimeoutError("urlopen timed out")), \
                 patch("subprocess.run") as run_curl, \
                 patch("fetcher.requests.get", return_value=FakeRequestsResponse()):
                run_curl.return_value.returncode = 1
                run_curl.return_value.stdout = b""

                count, err = fetcher.fetch_fred_series("test_fred", {"id": "TEST"}, max_retries=1)

        self.assertIsNone(err)
        self.assertEqual(count, 1)

    def test_01f_ticker_info_is_cached_per_symbol(self):
        """Repeated valuation consumers should not refetch the same yfinance info."""
        stock_data.clear_ticker_info_cache()
        calls = []

        class FakeTicker:
            def __init__(self, ticker):
                self.ticker = ticker

            @property
            def info(self):
                calls.append(self.ticker)
                return {"shortName": self.ticker, "forwardPE": 10.0}

        try:
            with patch("stock_data.yf.Ticker", side_effect=FakeTicker):
                first = stock_data.get_ticker_info("AAA")
                second = stock_data.get_ticker_info("AAA")
        finally:
            stock_data.clear_ticker_info_cache()

        self.assertEqual(first, second)
        self.assertEqual(calls, ["AAA"])

    def test_01f2_many_ticker_info_fetches_symbols_concurrently(self):
        """Batch ticker info warmup should overlap independent yfinance calls."""
        stock_data.clear_ticker_info_cache()
        active = 0
        max_active = 0
        lock = threading.Lock()

        class FakeTicker:
            def __init__(self, ticker):
                self.ticker = ticker

            @property
            def info(self):
                nonlocal active, max_active
                with lock:
                    active += 1
                    max_active = max(max_active, active)
                time.sleep(0.01)
                with lock:
                    active -= 1
                return {"shortName": self.ticker}

        try:
            with patch("stock_data.yf.Ticker", side_effect=FakeTicker):
                result = stock_data.get_many_ticker_info(["AAA", "BBB", "CCC"], max_workers=3)
        finally:
            stock_data.clear_ticker_info_cache()

        self.assertEqual(set(result), {"AAA", "BBB", "CCC"})
        self.assertGreaterEqual(max_active, 2)

    def test_01g_raw_stock_metrics_uses_batched_history_download(self):
        """Raw stock metrics should compute 30-day returns from one batched download."""
        old_cohorts = raw_data_engine.PEER_COHORTS
        raw_data_engine.PEER_COHORTS = {"Fixture": ["AAA", "BBB"]}

        idx = pd.to_datetime(["2026-07-01", "2026-07-31"])
        hist = pd.DataFrame(
            [[10.0, 20.0], [15.0, 18.0]],
            index=idx,
            columns=pd.MultiIndex.from_product([["AAA", "BBB"], ["Close"]]),
        )

        def fake_info(ticker):
            return {
                "shortName": ticker,
                "currentPrice": 100.0,
                "forwardPE": 10.0,
                "enterpriseToEbitda": 8.0,
                "fiftyTwoWeekHigh": 125.0,
            }

        try:
            with tempfile.TemporaryDirectory() as tmp, \
                 patch("raw_data_engine.get_many_ticker_info", return_value={ticker: fake_info(ticker) for ticker in ("AAA", "BBB")}) as info_fetch, \
                 patch("raw_data_engine.yf.download", return_value=hist) as download:
                storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
                metrics = RawDataEngine(storage, output_dir=Path(tmp), verbose=False).fetch_individual_stock_metrics()
        finally:
            raw_data_engine.PEER_COHORTS = old_cohorts

        returns = {m["ticker"]: m["return_30d_pct"] for m in metrics}
        self.assertEqual(returns, {"AAA": 50.0, "BBB": -10.0})
        download.assert_called_once()
        info_fetch.assert_called_once_with(["AAA", "BBB"])

    def test_01h_sector_valuations_use_aggregate_fundamentals_and_historical_status(self):
        """Sector output must expose weighted fundamentals, coverage, and available history."""
        ticker_info = {
            "A": {
                "marketCap": 900.0,
                "enterpriseValue": 1000.0,
                "trailingPE": 30.0,
                "forwardPE": 18.0,
                "enterpriseToEbitda": 10.0,
            },
            "B": {
                "marketCap": 100.0,
                "enterpriseValue": 120.0,
                "trailingPE": 10.0,
                "forwardPE": 10.0,
                "enterpriseToEbitda": 6.0,
            },
        }

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(valuation, "SECTOR_CONSTITUENTS", {"Fixture": ["A", "B"]}), \
             patch("valuation.get_many_ticker_info", return_value=ticker_info):
            storage = MacroStorage(
                indicators_csv=f"{tmp}/ind.csv",
                observations_csv=f"{tmp}/obs.csv",
                snapshots_csv=f"{tmp}/snap.csv",
                news_csv=f"{tmp}/news.csv",
                run_logs_csv=f"{tmp}/logs.csv",
            )
            result = SectorValuationEngine(storage).calculate_sector_valuations()[0]

        self.assertEqual(result["trailing_pe"], 25.0)
        self.assertEqual(result["forward_pe"], 16.67)
        self.assertEqual(result["ev_ebitda"], 9.33)
        self.assertEqual(result["coverage"]["forward_pe_pct"], 100.0)
        self.assertEqual(result["history"], {
            "status": "Insufficient History",
            "percentile": None,
            "sample_size": 0,
            "span_days": 0,
        })
        self.assertEqual(result["valuation_status"], "Insufficient History")
        self.assertNotIn("fair_pe_norm", result)

    def test_02_macro_matrix_classification(self):
        """Current policy/liquidity levels, not momentum, select the quadrant."""
        q1 = self.matrix_engine.classify_situation(
            "ACCOMMODATIVE", "ABUNDANT", quality="OK", context={}
        )
        self.assertEqual(q1["situation_id"], 1)
        self.assertEqual(q1["policy_state"], "ACCOMMODATIVE")
        self.assertEqual(q1["liquidity_state"], "ABUNDANT")

        q2 = self.matrix_engine.classify_situation(
            "ACCOMMODATIVE", "SCARCE", quality="OK", context={}
        )
        self.assertEqual(q2["situation_id"], 2)

        q3 = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "SCARCE", quality="OK", context={}
        )
        self.assertEqual(q3["situation_id"], 3)

        q4 = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={}
        )
        self.assertEqual(q4["situation_id"], 4)

    def test_02a_macro_matrix_withholds_neutral_or_conflicted_inputs(self):
        neutral = self.matrix_engine.classify_situation(
            "NEUTRAL", "ABUNDANT", quality="OK", context={}
        )
        conflicted = self.matrix_engine.classify_situation(
            "RESTRICTIVE", None, quality="INDETERMINATE_CONFLICT", context={}
        )

        self.assertEqual(neutral["situation_id"], 0)
        self.assertEqual(conflicted["situation_id"], 0)

    def test_02b_macro_matrix_ignores_momentum_and_interpretation_context(self):
        baseline = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={}
        )
        changed_context = self.matrix_engine.classify_situation(
            "RESTRICTIVE",
            "ABUNDANT",
            quality="OK",
            context={
                "momentum": {"liquidity_30d": "DETERIORATING"},
                "cpi_yoy": 12.0,
                "sahm_rule_triggered": True,
                "spread_10y_2y": -2.0,
            },
        )

        self.assertEqual(changed_context["situation_id"], baseline["situation_id"])

    def test_03_net_liquidity_calculation(self):
        """Test Fed Net Liquidity formula (Assets - TGA - RRP)."""
        liq = self.analyzer.calculate_net_liquidity()
        self.assertIn("net_liquidity", liq)
        if liq["net_liquidity"] is not None:
            self.assertIsInstance(liq["net_liquidity"], float)
            self.assertGreater(liq["net_liquidity"], 0)

    def test_03b_net_liquidity_requires_all_components(self):
        """Net liquidity should not be reported when TGA or RRP are missing."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("fed_total_assets", pd.DataFrame([
                {"date": "2026-07-15", "value": 6743028.0}
            ]))

            liq = MacroAnalyzer(storage).calculate_net_liquidity()

        self.assertIsNone(liq["net_liquidity"])
        self.assertIn("tga_balance", liq["missing_components"])
        self.assertIn("reverse_repo", liq["missing_components"])
        self.assertEqual(liq["quality"], "INSUFFICIENT_DATA")

    def test_03c_net_liquidity_uses_roughly_30_day_delta(self):
        """30-day liquidity change should compare against the nearest 30-day history point."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("fed_total_assets", pd.DataFrame([
                {"date": "2026-01-01", "value": 6000000.0},
                {"date": "2026-06-15", "value": 6500000.0},
                {"date": "2026-07-15", "value": 6743028.0},
            ]))
            storage.save_observations("tga_balance", pd.DataFrame([
                {"date": "2026-01-01", "value": 900000.0},
                {"date": "2026-06-15", "value": 956502.0},
                {"date": "2026-07-15", "value": 795976.0},
            ]))
            storage.save_observations("reverse_repo", pd.DataFrame([
                {"date": "2026-01-01", "value": 10.0},
                {"date": "2026-06-15", "value": 6.828},
                {"date": "2026-07-15", "value": 0.151},
            ]))

            liq = MacroAnalyzer(storage).calculate_net_liquidity()

        expected_current = 6743028.0 / 1000.0 - 795976.0 / 1000.0 - 0.151
        expected_prior = 6500000.0 / 1000.0 - 956502.0 / 1000.0 - 6.828
        self.assertAlmostEqual(liq["net_liquidity"], round(expected_current, 2))
        self.assertAlmostEqual(liq["change_30d_billion"], round(expected_current - expected_prior, 2))

    def test_03d_policy_stance_uses_policy_rate_trend_not_yield_curve(self):
        """A positive yield curve alone must not be treated as Fed easing."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("dff", pd.DataFrame([
                {"date": "2026-06-15", "value": 3.63},
                {"date": "2026-07-15", "value": 3.63},
            ]))

            stance = MacroAnalyzer(storage).analyze_policy_stance()

        self.assertEqual(stance["policy_stance"], "HOLDING")
        self.assertEqual(stance["rate_trend"], "NEUTRAL")

    def test_03f_flat_policy_rate_can_be_restrictive_when_real_yields_are_high(self):
        """Holding policy should be classified as restrictive only with real-yield evidence."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("dff", pd.DataFrame([
                {"date": "2026-06-15", "value": 4.75},
                {"date": "2026-07-15", "value": 4.75},
            ]))
            storage.save_observations("treasury_10y", pd.DataFrame([
                {"date": "2026-07-15", "value": 4.60},
            ]))
            storage.save_observations("breakeven_10y", pd.DataFrame([
                {"date": "2026-07-15", "value": 2.10},
            ]))

            stance = MacroAnalyzer(storage).analyze_policy_stance()

        self.assertEqual(stance["policy_stance"], "HOLDING_RESTRICTIVE")
        self.assertEqual(stance["rate_trend"], "RESTRICTIVE")
        self.assertAlmostEqual(stance["real_yield_10y"], 2.5)

    def test_03e_macro_matrix_returns_insufficient_data_regime(self):
        """The matrix should not force a quadrant when rate or liquidity trend is missing."""
        res = self.matrix_engine.classify_situation(
            None, None, quality="INSUFFICIENT_DATA", context={}
        )

        self.assertEqual(res["situation_id"], 0)
        self.assertEqual(res["quality"], "INSUFFICIENT_DATA")
        self.assertEqual(res["favored_sectors"], [])

    def test_03g_holding_neutral_with_expanding_liquidity_is_no_actionable_quadrant(self):
        """A non-restrictive policy hold should not be forced into the hawkish quadrants."""
        res = self.matrix_engine.classify_situation(
            "NEUTRAL", "ABUNDANT", quality="OK", context={}
        )

        self.assertEqual(res["situation_id"], 0)
        self.assertEqual(res["quality"], "INSUFFICIENT_DATA")

    def test_neutral_axis_propagates_actionability_quality_and_reasons(self):
        """Public regime quality must expose the matrix gate, not report OK."""
        data_quality = {"quality": "OK", "reasons": []}
        res = self.matrix_engine.classify_situation(
            "NEUTRAL",
            "ABUNDANT",
            quality="OK",
            context={"data_quality": data_quality},
        )

        assert res["situation_id"] == 0
        assert res["data_quality"]["quality"] == "INSUFFICIENT_DATA"
        assert res["data_quality"]["actionability"] == "WITHHELD"
        assert any("neutral" in reason.lower() for reason in res["data_quality"]["reasons"])

    def test_03h_analyzer_keeps_high_falling_liquidity_in_situation_four(self):
        """A falling 30-day overlay must not turn abundant liquidity into scarce."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(
                indicators_csv=f"{tmp}/ind.csv",
                observations_csv=f"{tmp}/obs.csv",
                snapshots_csv=f"{tmp}/snap.csv",
                news_csv=f"{tmp}/news.csv",
                run_logs_csv=f"{tmp}/logs.csv",
            )
            as_of = pd.Timestamp("2026-08-15")
            storage.save_observations(
                "dff",
                pd.DataFrame(
                    [
                        {"date": "2026-07-14", "value": 4.50},
                        {"date": "2026-08-14", "value": 4.25},
                    ]
                ),
            )
            storage.save_observations(
                "core_pce",
                pd.DataFrame(
                    [
                        {"date": "2025-06-30", "value": 116.0},
                        {"date": "2026-06-30", "value": 120.0},
                    ]
                ),
            )
            storage.save_observations(
                "rstar", pd.DataFrame([{"date": "2026-06-30", "value": 0.10}])
            )

            values = [10.0 + index * (10.0 / 268.0) for index in range(269)] + [19.5]
            dates = pd.date_range(end="2026-08-14", periods=270, freq="7D")
            gdp = 30_000.0
            reserves = [value * gdp / 100.0 for value in values]
            storage.save_observations(
                "fed_total_assets",
                pd.DataFrame(
                    {"date": dates, "value": [(value + 1_000.0) * 1_000.0 for value in reserves]}
                ),
            )
            storage.save_observations(
                "tga_balance", pd.DataFrame({"date": dates, "value": [800_000.0] * len(dates)})
            )
            storage.save_observations(
                "reverse_repo", pd.DataFrame({"date": dates, "value": [200.0] * len(dates)})
            )
            storage.save_observations(
                "nominal_gdp",
                pd.DataFrame(
                    {"date": pd.date_range(end="2026-08-01", periods=25, freq="QS"), "value": [gdp] * 25}
                ),
            )
            daily_dates = pd.date_range(end="2026-08-14", periods=5, freq="D")
            for key, value in (("effr", 4.33), ("iorb", 4.40), ("sofr", 4.36)):
                storage.save_observations(
                    key, pd.DataFrame({"date": daily_dates, "value": [value] * 5})
                )

            regime = MacroAnalyzer(storage).analyze_macro_regime(as_of=as_of)

        self.assertEqual(regime["liquidity"]["state"], "ABUNDANT")
        self.assertEqual(regime["liquidity"]["momentum_30d"], "DETERIORATING")
        self.assertEqual(regime["quadrant"]["situation_id"], 4)

    def test_03i_analyzer_consensus_is_optional_and_structured(self):
        analyzer = MacroAnalyzer(self.storage, consensus_provider=lambda: [])
        regime = analyzer.analyze_macro_regime(as_of=pd.Timestamp("2026-08-15"))

        self.assertEqual(regime["consensus"]["quality"], "UNAVAILABLE")
        self.assertIn("current_state", regime)
        self.assertIn("momentum", regime)
        self.assertIn("data_quality", regime)

    def test_04b_raw_payload_includes_structured_macro_regime(self):
        self.raw_engine.fetch_individual_stock_metrics = lambda: []
        regime = {
            "current_state": {"policy": "RESTRICTIVE", "liquidity": "ABUNDANT"},
            "momentum": {"liquidity_30d": "DETERIORATING"},
            "consensus": {"quality": "UNAVAILABLE"},
            "data_quality": {"quality": "OK"},
        }
        payload = self.raw_engine.build_raw_payload(macro_regime=regime)

        self.assertEqual(payload["macro_regime"], regime)

    def test_04c_legacy_snapshot_rows_read_with_absent_regime_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshots = Path(tmp) / "legacy.csv"
            snapshots.write_text(
                "date,net_liquidity,policy_rate\n2026-08-01,6000.0,4.25\n",
                encoding="utf-8",
            )
            storage = MacroStorage(
                indicators_csv=Path(tmp) / "ind.csv",
                observations_csv=Path(tmp) / "obs.csv",
                snapshots_csv=snapshots,
                news_csv=Path(tmp) / "news.csv",
                run_logs_csv=Path(tmp) / "logs.csv",
            )
            rows = storage.get_recent_snapshots()

        self.assertEqual(rows.iloc[0]["policy_rate"], 4.25)
        self.assertTrue(pd.isna(rows.iloc[0]["policy_state"]))
        self.assertTrue(pd.isna(rows.iloc[0]["liquidity_percentile"]))
        self.assertTrue(pd.isna(rows.iloc[0]["policy_history_start"]))
        self.assertTrue(pd.isna(rows.iloc[0]["policy_history_count"]))
        self.assertTrue(pd.isna(rows.iloc[0]["liquidity_history_end"]))
        self.assertTrue(pd.isna(rows.iloc[0]["liquidity_sample_count"]))

    def test_04d_storage_and_analyzer_load_unbounded_daily_history(self):
        """Regime analysis must retain more than 2,500 daily observations."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(
                indicators_csv=Path(tmp) / "ind.csv",
                observations_csv=Path(tmp) / "obs.csv",
                snapshots_csv=Path(tmp) / "snap.csv",
                news_csv=Path(tmp) / "news.csv",
                run_logs_csv=Path(tmp) / "logs.csv",
            )
            as_of = pd.Timestamp("2026-08-15")
            dff_dates = pd.date_range(end="2026-08-14", periods=4018, freq="D")
            storage.save_observations(
                "dff", pd.DataFrame({"date": dff_dates, "value": [4.25] * len(dff_dates)})
            )
            pce_dates = pd.date_range(start="2015-06-30", end="2026-06-30", freq="ME")
            storage.save_observations(
                "core_pce", pd.DataFrame({"date": pce_dates, "value": [120.0] * len(pce_dates)})
            )
            storage.save_observations(
                "rstar", pd.DataFrame([{"date": "2026-06-30", "value": 0.10}])
            )

            all_dff = storage.get_indicator_series("dff", limit=None)
            regime = MacroAnalyzer(storage).analyze_macro_regime(as_of=as_of)

        self.assertEqual(len(all_dff), 4018)
        self.assertGreater(regime["policy"]["history_count"], 100)
        self.assertLessEqual(regime["policy"]["history_start"], pd.Timestamp("2017-01-31"))

    def test_04e_snapshot_persists_policy_and_liquidity_history_metadata(self):
        """New snapshots persist auditable policy/liquidity sample windows."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage = MacroStorage(
                indicators_csv=root / "ind.csv",
                observations_csv=root / "obs.csv",
                snapshots_csv=root / "snap.csv",
                news_csv=root / "news.csv",
                run_logs_csv=root / "logs.csv",
            )
            analyzer = MacroAnalyzer(storage)
            policy_history_start = pd.Timestamp("2016-08-15")
            policy_history_end = pd.Timestamp("2026-07-31")
            liquidity_history_start = pd.Timestamp("2016-08-12")
            liquidity_history_end = pd.Timestamp("2026-08-07")
            macro_regime = {
                "policy": {
                    "state": "RESTRICTIVE",
                    "real_policy_rate": 1.0,
                    "rstar_value": 0.1,
                    "neutral_real_rate": 0.1,
                    "policy_gap": 0.9,
                    "historical_percentile": 80.0,
                    "history_start": policy_history_start,
                    "history_end": policy_history_end,
                    "history_count": 119,
                    "momentum_30d": "STABLE",
                    "momentum_30d_value": 0.0,
                    "momentum_90d": "TIGHTENING",
                    "momentum_90d_value": 0.2,
                },
                "liquidity": {
                    "state": "ABUNDANT",
                    "normalized_liquidity_pct_gdp": 20.0,
                    "current_percentile": 80.0,
                    "historical_median": 15.0,
                    "historical_p40": 13.0,
                    "historical_p60": 17.0,
                    "history_start": liquidity_history_start,
                    "history_end": liquidity_history_end,
                    "history_sample_start": liquidity_history_start,
                    "history_sample_end": liquidity_history_end,
                    "history_count": 500,
                    "momentum_30d": "DETERIORATING",
                    "momentum_30d_value": -0.2,
                    "momentum_90d": "STABLE",
                    "momentum_90d_value": 0.0,
                },
                "consensus": {"quality": "UNAVAILABLE"},
                "data_quality": {"quality": "OK", "input_ages": {}},
                "quadrant": {
                    "situation_id": 4,
                    "name": "SITUATION 4",
                    "rates_label": "Restrictive",
                    "bs_label": "Abundant",
                    "quality": "OK",
                    "favored_sectors": [],
                    "favored_company_types": [],
                    "disfavored_sectors": [],
                },
            }
            analyzer.analyze_macro_regime = lambda **_kwargs: macro_regime
            analyzer.calculate_net_liquidity = lambda: {
                "net_liquidity": 6000.0,
                "fed_assets_billion": 7000.0,
                "tga_billion": 800.0,
                "rrp_billion": 200.0,
                "m2_yoy": 2.0,
                "quality": "OK",
            }
            analyzer.analyze_yield_curve = lambda: {
                "treasury_10y": 4.0,
                "treasury_2y": 3.0,
                "spread_10y_2y": 1.0,
                "regime": "Normal",
            }
            analyzer.analyze_policy_stance = lambda: {
                "policy_rate": 4.25,
                "policy_rate_change_30d": 0.0,
                "real_yield_10y": 1.5,
            }
            analyzer.analyze_credit_markets = lambda: {
                "high_yield_oas": 3.0,
                "regime": "Normal",
            }
            analyzer.analyze_market_sentiment = lambda: {
                "vix": 15.0,
                "dxy": 100.0,
                "sp500": 5000.0,
                "cnn_fear_greed_index": None,
                "shiller_pe": None,
            }
            analyzer.analyze_labor_and_inflation = lambda: {
                "unemployment_rate": 4.0,
                "cpi_yoy": 2.0,
                "housing_yoy": 1.0,
                "breakeven_10y": 2.0,
                "sahm_rule_triggered": False,
            }
            analyzer.news_analyzer.get_major_event_summary = lambda limit: []
            analyzer.valuation_engine.calculate_sector_valuations = lambda: []
            analyzer.valuation_engine.save_valuations_to_storage = lambda values: None
            analyzer.ai_tracker.analyze_ecosystem_valuations = lambda: []
            analyzer.evidence_engine.generate_assessments = lambda *args: []
            analyzer.storage.save_signal_assessments = lambda *args, **kwargs: 0
            analyzer.raw_engine.build_raw_payload = lambda **kwargs: {}
            analyzer.mechanical_analyst.analyze_raw_payload = lambda payload: {}
            analyzer.raw_engine.publish_constituent_assessments = lambda *args, **kwargs: {}

            analyzer.generate_full_snapshot()
            snapshot = pd.read_csv(root / "snap.csv").iloc[0]

        self.assertEqual(snapshot["policy_history_start"], "2016-08-15")
        self.assertEqual(snapshot["policy_history_end"], "2026-07-31")
        self.assertEqual(snapshot["policy_history_count"], 119)
        self.assertEqual(snapshot["liquidity_history_start"], "2016-08-12")
        self.assertEqual(snapshot["liquidity_history_end"], "2026-08-07")
        self.assertEqual(snapshot["liquidity_history_count"], 500)
        self.assertEqual(snapshot["liquidity_sample_start"], "2016-08-12")
        self.assertEqual(snapshot["liquidity_sample_end"], "2026-08-07")
        self.assertEqual(snapshot["liquidity_sample_count"], 500)

    def test_04_raw_payload_generation(self):
        """Test un-hardcoded raw data JSON payload generation."""
        self.raw_engine.fetch_individual_stock_metrics = lambda: [
            {"ticker": f"T{i}", "name": f"Test {i}", "group": "Fixture", "price": 100.0, "forward_pe": 10.0 + i, "ev_ebitda": 8.0 + i}
            for i in range(11)
        ]
        evidence_assessments = [{"sector_group": "Fixture", "posture": "NEUTRAL"}]
        payload = self.raw_engine.build_raw_payload(
            evidence_assessments=evidence_assessments
        )
        self.assertIn("metadata", payload)
        self.assertIn("macro_quantitative", payload)
        self.assertEqual(payload["evidence_assessments"], evidence_assessments)
        self.assertIn("individual_stock_constituents", payload)
        self.assertGreater(len(payload["individual_stock_constituents"]), 10)
        self.assertTrue((self.tmp_path / "raw_output" / "latest_raw_payload.json").exists())

    def test_04a_payload_enrichment_publishes_relative_status_to_stock_rows(self):
        """Dashboard stock rows receive their matching mechanical research status."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(
                indicators_csv=f"{tmp}/ind.csv",
                observations_csv=f"{tmp}/obs.csv",
                snapshots_csv=f"{tmp}/snap.csv",
                news_csv=f"{tmp}/news.csv",
                run_logs_csv=f"{tmp}/logs.csv",
            )
            raw_engine = RawDataEngine(storage, output_dir=Path(tmp) / "output", verbose=False)
            raw_engine.fetch_individual_stock_metrics = lambda: [
                {"ticker": "NVDA", "peer_cohort": "Fabless Accelerators", "price": 100.0},
            ]
            payload = raw_engine.build_raw_payload()
            raw_engine.publish_constituent_assessments(payload, [{
                "ticker": "NVDA",
                "relative_valuation_status": "Fair vs Historical Cohort Relationship",
                "posture": "NEUTRAL",
            }])

            exported = json.loads((Path(tmp) / "output" / "latest_raw_payload.json").read_text())

        self.assertEqual(
            exported["individual_stock_constituents"][0]["relative_valuation_status"],
            "Fair vs Historical Cohort Relationship",
        )
        self.assertEqual(exported["individual_stock_constituents"][0]["relative_posture"], "NEUTRAL")
        self.assertEqual(exported["constituent_assessments"][0]["ticker"], "NVDA")

    def test_04b_raw_payload_saves_current_stock_cohort_relative_multiples(self):
        """Raw stock collection should use cohort medians for future relative history."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            raw_engine = RawDataEngine(storage, output_dir=self.tmp_path / "raw_relative_output", verbose=False)
            raw_engine.fetch_individual_stock_metrics = lambda: [
                {"ticker": "AMD", "name": "AMD", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 125.0, "forward_pe": 30.0, "ev_ebitda": 20.0},
                {"ticker": "AVGO", "name": "Broadcom", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 160.0, "forward_pe": 40.0, "ev_ebitda": 30.0},
                {"ticker": "QCOM", "name": "Qualcomm", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 175.0, "forward_pe": 50.0, "ev_ebitda": 40.0},
                {"ticker": "NVDA", "name": "Nvidia", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 95.0, "forward_pe": 12.0, "ev_ebitda": 10.0},
            ]

            payload = raw_engine.build_raw_payload()
            latest_fpe = storage.get_latest_observation(relative_multiple_key("Fabless Accelerators", "NVDA", "fpe"))
            latest_eve = storage.get_latest_observation(relative_multiple_key("Fabless Accelerators", "NVDA", "eve"))

        self.assertEqual(payload["metadata"]["engine_version"], "3.0-EvidenceRawPayload")
        self.assertIsNotNone(latest_fpe)
        self.assertAlmostEqual(latest_fpe["value"], 12.0 / 40.0)
        self.assertIsNotNone(latest_eve)
        self.assertAlmostEqual(latest_eve["value"], 10.0 / 30.0)

    def test_04c_raw_payload_persists_multi_day_historical_relative_multiples(self):
        """When price histories are available, relative multiples must be saved across all historical dates."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            raw_engine = RawDataEngine(storage, output_dir=self.tmp_path / "raw_relative_output_hist", verbose=False)
            
            dates = pd.date_range("2025-08-01", periods=65, freq="4D")
            price_histories = {
                "AMD": pd.DataFrame({"Close": [100.0 + i for i in range(65)]}, index=dates),
                "AVGO": pd.DataFrame({"Close": [150.0 + i for i in range(65)]}, index=dates),
                "QCOM": pd.DataFrame({"Close": [120.0 + i for i in range(65)]}, index=dates),
                "NVDA": pd.DataFrame({"Close": [80.0 + i for i in range(65)]}, index=dates),
            }
            stock_metrics = [
                {"ticker": "AMD", "name": "AMD", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 164.0, "forward_pe": 30.0, "ev_ebitda": 20.0},
                {"ticker": "AVGO", "name": "Broadcom", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 214.0, "forward_pe": 40.0, "ev_ebitda": 30.0},
                {"ticker": "QCOM", "name": "Qualcomm", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 184.0, "forward_pe": 50.0, "ev_ebitda": 40.0},
                {"ticker": "NVDA", "name": "Nvidia", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 144.0, "forward_pe": 12.0, "ev_ebitda": 10.0},
            ]

            saved = raw_engine.save_relative_multiple_observations(stock_metrics, "2026-08-21", price_histories=price_histories)
            self.assertGreaterEqual(saved, 65)

            nvda_fpe_series = storage.get_indicator_series(relative_multiple_key("Fabless Accelerators", "NVDA", "fpe"))
            self.assertGreaterEqual(len(nvda_fpe_series), 65)
            span_days = int((pd.to_datetime(nvda_fpe_series["date"]).max() - pd.to_datetime(nvda_fpe_series["date"]).min()).days)
            self.assertGreaterEqual(span_days, 180)

    def test_04d_relative_stock_histories_and_today_are_written_in_one_batch(self):
        class BatchStorage:
            def __init__(self):
                self.batches = []

            def save_observation_batches(self, batches):
                self.batches.append(batches)
                return sum(len(frame) for frame in batches.values())

            def save_observations(self, *args, **kwargs):
                raise AssertionError("relative valuations must use one batch write")

        storage = BatchStorage()
        engine = RawDataEngine(storage, output_dir=self.tmp_path / "raw_batch_output", verbose=False)
        dates = pd.date_range("2026-08-18", periods=2, freq="D")
        tickers = ["AMD", "AVGO", "QCOM", "NVDA"]
        metrics = [
            {
                "ticker": ticker,
                "peer_cohort": "Fabless Accelerators",
                "price": 100.0 + index,
                "forward_pe": 20.0 + index,
                "ev_ebitda": 10.0 + index,
            }
            for index, ticker in enumerate(tickers)
        ]
        histories = {
            ticker: pd.DataFrame({"Close": [100.0, 101.0]}, index=dates)
            for ticker in tickers
        }

        saved = engine.save_relative_multiple_observations(
            metrics, "2026-08-21", price_histories=histories
        )

        self.assertEqual(len(storage.batches), 1)
        fpe_key = relative_multiple_key("Fabless Accelerators", "NVDA", "fpe")
        self.assertEqual(
            storage.batches[0][fpe_key]["date"].tolist(),
            ["2026-08-18", "2026-08-19", "2026-08-21"],
        )
        self.assertEqual(saved, sum(len(frame) for frame in storage.batches[0].values()))

    def test_05_technology_business_models_are_not_one_peer_group(self):
        """Comparable cohorts distinguish technology companies with different economics."""
        mapping = ticker_to_cohort()

        self.assertEqual(mapping["MU"], "Memory")
        self.assertEqual(mapping["NVDA"], "Fabless Accelerators")
        self.assertEqual(mapping["TSM"], "Foundries")
        self.assertEqual(mapping["MSFT"], "Software & Cloud")
        self.assertEqual(len({mapping[ticker] for ticker in ["MU", "NVDA", "TSM", "AAPL", "MSFT"]}), 5)

    def test_05a_analyst_refuses_relative_call_with_fewer_than_three_valid_peers(self):
        """A two-company cohort cannot support a comparable valuation call."""
        mock_payload = {
            "macro_quantitative": {"fed_total_assets": {"value": 7000000.0}},
            "recent_news_events": [],
            "individual_stock_constituents": [
                {"ticker": "MU", "name": "Micron", "group": "Memory", "peer_cohort": "Memory", "price": 95.0, "forward_pe": 12.0, "ev_ebitda": 10.0},
                {"ticker": "WDC", "name": "Western Digital", "group": "Memory", "peer_cohort": "Memory", "price": 125.0, "forward_pe": 30.0, "ev_ebitda": 20.0},
            ]
        }
        result = self.mechanical_analyst.analyze_raw_payload(mock_payload)
        item = next(item for item in result["constituent_assessments"] if item["ticker"] == "MU")

        self.assertEqual(item["relative_valuation_status"], "Insufficient Comparable Peers")
        self.assertEqual(item["posture"], "NEUTRAL")
        self.assertTrue(any(
            "Fewer than 3 valid comparable peers" in reason
            for reason in item["missing_evidence"]
        ))
        self.assertNotIn("action", item)
        self.assertNotIn("conviction", item)

    def test_05b_peer_discount_must_be_cheap_vs_historical_relative_norm(self):
        """A structurally low-multiple stock should not be flagged just for trading below peers."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            dates = pd.date_range("2026-01-01", periods=60, freq="4D")
            storage.save_observations(relative_multiple_key("Fabless Accelerators", "NVDA", "fpe"), pd.DataFrame([
                {"date": date.strftime("%Y-%m-%d"), "value": 0.40}
                for date in dates
            ]))
            analyst = MechanicalMacroAnalyst(storage)
            mock_payload = {
                "macro_quantitative": {"fed_total_assets": {"value": 7000000.0}},
                "recent_news_events": [],
                "individual_stock_constituents": [
                    {"ticker": "AMD", "name": "AMD", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 125.0, "forward_pe": 30.0},
                    {"ticker": "AVGO", "name": "Broadcom", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 160.0, "forward_pe": 30.0},
                    {"ticker": "QCOM", "name": "Qualcomm", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 175.0, "forward_pe": 30.0},
                    {"ticker": "NVDA", "name": "Nvidia", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 95.0, "forward_pe": 12.0},
                ]
            }

            res = analyst.analyze_raw_payload(mock_payload)

        nvda_summary = next(item for item in res["constituent_assessments"] if item["ticker"] == "NVDA")
        self.assertEqual(nvda_summary["relative_valuation_status"], "Fair vs Historical Cohort Relationship")
        self.assertEqual(nvda_summary["posture"], "NEUTRAL")
        self.assertTrue(any(
            "does not meet" in detail and "20.0% WATCH threshold" in detail
            for detail in nvda_summary["evidence"]
        ))

    def test_05c_relative_discount_watches_only_with_sufficient_cohort_history(self):
        """A 20%+ relative discount needs 60 observations spanning 180 calendar days."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            dates = pd.date_range("2026-01-01", periods=60, freq="4D")
            storage.save_observations(relative_multiple_key("Fabless Accelerators", "NVDA", "fpe"), pd.DataFrame([
                {"date": date.strftime("%Y-%m-%d"), "value": 0.70}
                for date in dates
            ]))
            analyst = MechanicalMacroAnalyst(storage)
            mock_payload = {
                "macro_quantitative": {"fed_total_assets": {"value": 7000000.0}},
                "recent_news_events": [],
                "individual_stock_constituents": [
                    {"ticker": "AMD", "name": "AMD", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 125.0, "forward_pe": 30.0},
                    {"ticker": "AVGO", "name": "Broadcom", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 160.0, "forward_pe": 30.0},
                    {"ticker": "QCOM", "name": "Qualcomm", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 175.0, "forward_pe": 30.0},
                    {"ticker": "NVDA", "name": "Nvidia", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "price": 95.0, "forward_pe": 12.0},
                ]
            }

            res = analyst.analyze_raw_payload(mock_payload)

        nvda_summary = next(item for item in res["constituent_assessments"] if item["ticker"] == "NVDA")
        self.assertEqual(nvda_summary["relative_valuation_status"], "Discounted vs Historical Cohort Relationship")
        self.assertEqual(nvda_summary["posture"], "WATCH")
        self.assertGreater(nvda_summary["relative_fpe_discount_pct"], 20.0)

    def test_05d_relative_discount_requires_180_day_history_span(self):
        """Dense recent observations cannot substitute for a long historical comparison."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            dates = pd.date_range("2026-06-01", periods=60, freq="D")
            storage.save_observations(relative_multiple_key("Fabless Accelerators", "NVDA", "fpe"), pd.DataFrame([
                {"date": date.strftime("%Y-%m-%d"), "value": 0.70}
                for date in dates
            ]))
            payload = {
                "individual_stock_constituents": [
                    {"ticker": "AMD", "name": "AMD", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "forward_pe": 30.0},
                    {"ticker": "AVGO", "name": "Broadcom", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "forward_pe": 30.0},
                    {"ticker": "QCOM", "name": "Qualcomm", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "forward_pe": 30.0},
                    {"ticker": "NVDA", "name": "Nvidia", "group": "Fabless Accelerators", "peer_cohort": "Fabless Accelerators", "forward_pe": 12.0},
                ]
            }
            result = MechanicalMacroAnalyst(storage).analyze_raw_payload(payload)

        item = next(item for item in result["constituent_assessments"] if item["ticker"] == "NVDA")
        self.assertEqual(item["relative_valuation_status"], "Insufficient Relative History")
        self.assertEqual(item["posture"], "NEUTRAL")
        self.assertTrue(any(
            "spans only 59 days" in reason
            for reason in item["missing_evidence"]
        ))

    def test_05b_credit_stress_is_visible_negative_evidence_for_financials(self):
        """Credit stress must remain visible even when the macro quadrant favors financials."""
        macro_situation = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={"cpi_yoy": 3.5, "spread_10y_2y": 0.30}
        )
        summary = {
            "liquidity_regime": "Expanding (+30d)",
            "overall_regime": macro_situation["name"],
            "treasury_10y": 4.5,
            "dxy": 100.0,
        }
        credit = {"high_yield_oas": 6.0, "chicago_fed_nfci": 0.25}
        valuations = [{"sector": "Financials (XLF)", "history": {"percentile": 50.0}}]

        assessments = SectorEvidenceEngine().generate_assessments(
            summary,
            credit,
            valuations,
            [],
            [],
            macro_situation,
        )

        financials = next(item for item in assessments if item["sector_group"] == "Financials (XLF)")
        self.assertTrue(any(
            factor["factor_id"] == "credit" and factor["contribution"] == -3
            for factor in financials["negative_factors"]
        ))
        self.assertTrue(any(
            factor["factor_id"] == "macro_quadrant" and factor["contribution"] == 2
            for factor in financials["positive_factors"]
        ))

    def test_05c_restrictive_real_yields_are_visible_negative_technology_evidence(self):
        """Restrictive real yields are an explicit counterweight to discounted technology."""
        macro_situation = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={"cpi_yoy": 3.5, "spread_10y_2y": 0.30}
        )
        summary = {
            "liquidity_regime": "Expanding (+30d)",
            "overall_regime": macro_situation["name"],
            "treasury_10y": 4.6,
            "breakeven_10y": 2.1,
            "dxy": 100.0,
        }
        credit = {"high_yield_oas": 2.7, "chicago_fed_nfci": -0.5}
        valuations = [{"sector": "Technology (XLK)", "history": {"percentile": 20.0}}]

        assessments = SectorEvidenceEngine().generate_assessments(
            summary,
            credit,
            valuations,
            [],
            [],
            macro_situation,
        )

        tech = next(item for item in assessments if item["sector_group"] == "Technology (XLK)")
        self.assertTrue(any(
            factor["factor_id"] == "real_yield" and factor["contribution"] == -1
            for factor in tech["negative_factors"]
        ))
        self.assertTrue(any(
            factor["factor_id"] == "valuation_percentile" and factor["contribution"] == 2
            for factor in tech["positive_factors"]
        ))

    def test_05d_valuation_stretch_is_visible_negative_ai_evidence(self):
        """A rich historical valuation must appear as evidence, not a trade command."""
        macro_situation = self.matrix_engine.classify_situation(
            "RESTRICTIVE", "ABUNDANT", quality="OK", context={"cpi_yoy": 3.5, "spread_10y_2y": 0.30}
        )
        summary = {
            "liquidity_regime": "Expanding (+30d)",
            "overall_regime": macro_situation["name"],
            "treasury_10y": 4.6,
            "breakeven_10y": 2.1,
            "dxy": 100.0,
        }
        credit = {"high_yield_oas": 2.7, "chicago_fed_nfci": -0.5}
        valuations = [{"sector": "AI Compute & Accelerators", "history": {"percentile": 80.0}}]

        assessments = SectorEvidenceEngine().generate_assessments(
            summary,
            credit,
            valuations,
            [],
            [],
            macro_situation,
        )

        ai = next(item for item in assessments if item["sector_group"] == "AI Compute & Accelerators")
        self.assertTrue(any(
            factor["factor_id"] == "valuation_percentile" and factor["contribution"] == -2
            for factor in ai["negative_factors"]
        ))
        self.assertNotIn("action", ai)
        self.assertNotIn("conviction", ai)

    def test_snapshot_and_report_expose_evidence_without_trade_directives(self):
        """The public snapshot and report expose research evidence, not trade directives."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            analyzer = MacroAnalyzer(storage)
            raw_payload_arguments = {}
            analyzer.calculate_net_liquidity = lambda: {
                "net_liquidity": 100.0,
                "fed_assets_billion": 200.0,
                "tga_billion": 50.0,
                "rrp_billion": 50.0,
                "change_30d_billion": 10.0,
                "m2_yoy": None,
                "quality": "OK",
                "missing_components": [],
            }
            analyzer.analyze_policy_stance = lambda: {
                "policy_rate": 4.5,
                "policy_rate_change_30d": 0.0,
                "real_yield_10y": 2.3,
                "policy_stance": "HOLDING_RESTRICTIVE",
                "rate_trend": "RESTRICTIVE",
                "source": "dff",
                "quality": "OK",
            }
            analyzer.analyze_yield_curve = lambda: {
                "treasury_10y": 4.5,
                "treasury_2y": 4.0,
                "treasury_3m": 3.8,
                "spread_10y_2y": 0.5,
                "spread_10y_3m": 0.7,
                "regime": "Normal (Steep)",
            }
            analyzer.analyze_credit_markets = lambda: {"high_yield_oas": 2.7, "invest_grade_oas": 0.5, "chicago_fed_nfci": -0.5, "regime": "Complacent / Tight Spreads"}
            analyzer.analyze_market_sentiment = lambda: {"vix": 15.0, "dxy": 100.0, "sp500": 5000.0, "crude_oil": 80.0, "gold": 2000.0, "copper": 4.0, "vix_state": "Low Volatility"}
            analyzer.analyze_labor_and_inflation = lambda: {"unemployment_rate": 4.0, "cpi_yoy": 3.5, "housing_yoy": None, "breakeven_10y": 2.2, "sahm_rule_triggered": False}
            analyzer.news_analyzer.get_major_event_summary = lambda limit=12: []
            analyzer.valuation_engine.calculate_sector_valuations = lambda: []
            analyzer.valuation_engine.save_valuations_to_storage = lambda vals: None
            analyzer.ai_tracker.analyze_ecosystem_valuations = lambda: []
            def build_raw_payload(**kwargs):
                raw_payload_arguments.update(kwargs)
                return {}

            analyzer.raw_engine.build_raw_payload = build_raw_payload
            published_assessments = []
            analyzer.raw_engine.publish_constituent_assessments = (
                lambda payload, assessments: published_assessments.append((payload, assessments))
            )
            analyzer.mechanical_analyst.analyze_raw_payload = lambda payload: {
                "constituent_assessments": [
                    {
                        "group": "Downstream Power & Grid",
                        "ticker": "CEG",
                        "relative_valuation_status": "Discounted vs Historical Cohort Relationship",
                        "posture": "WATCH",
                        "evidence": ["Current Fwd P/E ratio is 30% below the cohort-history median."],
                        "missing_evidence": [],
                    }
                ]
            }

            analysis = analyzer.generate_full_snapshot()
            reporter = MacroReporter(storage, analyzer, output_dir=Path(tmp), verbose=False)
            report_path = reporter.generate_markdown_report(analysis)
            report = Path(report_path).read_text(encoding="utf-8")

        self.assertTrue(analysis["evidence_assessments"])
        self.assertEqual(
            raw_payload_arguments["evidence_assessments"],
            analysis["evidence_assessments"],
        )
        self.assertIn("constituent_assessments", analysis)
        self.assertEqual(published_assessments[0][1], analysis["constituent_assessments"])
        self.assertNotIn("recommendations", analysis)
        self.assertNotIn("lagging_stock_opportunities", analysis)
        serialized = json.dumps(analysis["evidence_assessments"])
        self.assertNotIn("conviction", serialized.lower())
        self.assertIsNone(re.search(r"\b(BUY|SELL|ACCUMULATE|TRIM)\b", serialized))
        self.assertIn("No meaningful sector differentiation from current evidence.", report)
        self.assertIn("Score spread: `1.0` points", report)
        self.assertIn("Missing Evidence", report)

    def test_reporter_parses_with_python_310_grammar(self):
        """Reporter templates must remain importable by the project's Python 3.10 runtime."""
        source = Path(reporter.__file__).read_text(encoding="utf-8")
        try:
            ast.parse(source, feature_version=(3, 10))
        except TypeError:
            ast.parse(source, feature_version=10)

    def test_shiller_numeric_drift_inside_same_rating_is_unchanged(self):
        """Same-classification Shiller movement must keep the current body unchanged."""
        previous = [{
            "key": "valuation:shiller_pe",
            "fingerprint": "valuation:shiller_pe|Very Expensive",
            "body": "**Valuation:** Shiller PE Ratio is `39.93` (`Very Expensive`).",
        }]
        current = NotableItem(
            key="valuation:shiller_pe",
            fingerprint="valuation:shiller_pe|Very Expensive",
            body="**Valuation:** Shiller PE Ratio is `40.62` (`Very Expensive`).",
        )

        self.assertEqual(apply_notable_change_labels([current], previous), [
            "**Unchanged:** **Valuation:** Shiller PE Ratio is `40.62` (`Very Expensive`)."
        ])

    def test_06_defensive_reporter_formatting(self):
        """Test reporter with empty/missing dict fields to guarantee no formatting crashes."""
        empty_analysis = {
            "summary": {
                "date": "2026-07-22",
                "overall_regime": "TEST REGIME",
                "liquidity_regime": "Neutral",
                "yield_curve_regime": "Normal",
                "credit_regime": "Normal"
            },
            "liquidity_details": {"net_liquidity": None, "fed_assets_billion": None, "tga_billion": None, "rrp_billion": None, "change_30d_billion": None},
            "yield_curve_details": {"treasury_10y": None, "treasury_2y": None, "spread_10y_2y": None, "spread_10y_3m": None, "regime": "Normal"},
            "credit_details": {"high_yield_oas": None, "invest_grade_oas": None, "chicago_fed_nfci": None, "regime": "Normal"},
            "market_details": {"vix": None, "dxy": None, "sp500": None, "crude_oil": None, "gold": None, "copper": None, "vix_state": "Normal"},
            "macro_details": {"unemployment_rate": None, "nonfarm_payrolls_k": None, "initial_claims": None, "breakeven_5y": None, "breakeven_10y": None},
            "news_events": [],
            "sector_valuations": [],
            "ai_ecosystem": [],
            "macro_situation": self.matrix_engine.classify_situation(
                "ACCOMMODATIVE", "ABUNDANT", quality="OK", context={}
            ),
            "constituent_assessments": [],
            "evidence_assessments": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reporter = MacroReporter(self.storage, self.analyzer, output_dir=Path(tmp_dir), verbose=False)

            # Should run without raising any exceptions or touching production output files.
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    reporter.print_terminal_dashboard(empty_analysis)
                report_path = reporter.generate_markdown_report(empty_analysis)
                self.assertTrue(os.path.exists(report_path))
                self.assertEqual(Path(report_path).parent, Path(tmp_dir))
                self.assertTrue((Path(tmp_dir) / "latest_report.md").exists())
            except Exception as e:
                self.fail(f"Reporter raised unexpected exception on None inputs: {e}")

    def test_06a_report_describes_constituent_evidence_and_missing_history(self):
        """Constituent tables present relative evidence without trade directives."""
        analysis = {
            "summary": {
                "date": "2026-07-22",
                "overall_regime": "TEST REGIME",
                "liquidity_regime": "Neutral",
                "yield_curve_regime": "Normal",
                "credit_regime": "Normal",
            },
            "liquidity_details": {"net_liquidity": None, "fed_assets_billion": None, "tga_billion": None, "rrp_billion": None, "change_30d_billion": None},
            "policy_details": {"policy_rate": None, "policy_rate_change_30d": None, "real_yield_10y": None, "source": None, "policy_stance": "UNKNOWN"},
            "yield_curve_details": {"treasury_10y": None, "treasury_2y": None, "spread_10y_2y": None, "spread_10y_3m": None, "regime": "Normal"},
            "credit_details": {"high_yield_oas": None, "invest_grade_oas": None, "chicago_fed_nfci": None, "regime": "Normal"},
            "market_details": {"vix": None, "dxy": None, "sp500": None, "crude_oil": None, "gold": None, "copper": None, "vix_state": "Normal"},
            "macro_details": {},
            "news_events": [],
            "sector_valuations": [],
            "ai_ecosystem": [],
            "macro_situation": {},
            "constituent_assessments": [
                {
                    "ticker": "MU",
                    "group": "Tech",
                    "relative_valuation_status": "Discounted vs Historical Cohort Relationship",
                    "posture": "WATCH",
                    "evidence": ["Current FPE cohort-relative ratio is below its historical median."],
                    "missing_evidence": ["No valid current EVE multiple is available."],
                }
            ],
            "evidence_assessments": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reporter = MacroReporter(self.storage, self.analyzer, output_dir=Path(tmp_dir), verbose=False)
            report_path = reporter.generate_markdown_report(analysis)
            content = Path(report_path).read_text(encoding="utf-8")

        self.assertIn("Constituent Evidence Assessments", content)
        self.assertIn("Relative Valuation Status", content)
        self.assertIn("Research Posture", content)
        self.assertIn("Current FPE cohort-relative ratio", content)
        self.assertNotIn("Recommended Action", content)

    def test_06b_fetch_cnn_fear_greed_index_saves_daily_score(self):
        """CNN Fear & Greed should be fetched as a numeric market sentiment observation."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            fetcher = MacroFetcher(storage)

            class FakeResponse:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def read(self):
                    return json.dumps({
                        "fear_and_greed": {
                            "score": 78.4,
                            "rating": "extreme greed",
                        }
                    }).encode("utf-8")

            original_urlopen = fetcher._urlopen
            fetcher._urlopen = lambda request, timeout=15: FakeResponse()
            try:
                count, err = fetcher.fetch_cnn_fear_greed_index()
            finally:
                fetcher._urlopen = original_urlopen

            latest = storage.get_latest_observation("cnn_fear_greed_index")

        self.assertIsNone(err)
        self.assertEqual(count, 1)
        self.assertIsNotNone(latest)
        self.assertEqual(latest["date"], datetime.now().strftime("%Y-%m-%d"))
        self.assertAlmostEqual(latest["value"], 78.4)

    def test_06b2_fetch_shiller_pe_saves_current_multpl_value(self):
        """Shiller PE should be fetched as a numeric secondary valuation observation."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            fetcher = MacroFetcher(storage)

            class FakeResponse:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def read(self):
                    return b"""
                    <html>
                      <head>
                        <meta name="description" content="Shiller PE Ratio chart, historic, and current data. Current Shiller PE Ratio is 40.46, a change of +0.04 from previous market close." />
                      </head>
                      <body>
                        <h1>Shiller PE Ratio</h1>
                        <div>4:00 PM EDT, Fri Jul 24</div>
                      </body>
                    </html>
                    """

            original_urlopen = fetcher._urlopen
            fetcher._urlopen = lambda request, timeout=15: FakeResponse()
            try:
                count, err = fetcher.fetch_shiller_pe_ratio()
            finally:
                fetcher._urlopen = original_urlopen

            latest = storage.get_latest_observation("shiller_pe")

        self.assertIsNone(err)
        self.assertEqual(count, 1)
        self.assertIsNotNone(latest)
        self.assertEqual(latest["date"], datetime.now().strftime("%Y-%m-%d"))
        self.assertAlmostEqual(latest["value"], 40.46)

    def test_06c_analyzer_interprets_cnn_fear_greed_as_market_overlay(self):
        """Fear & Greed should enrich market sentiment without becoming a core quadrant input."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("cnn_fear_greed_index", pd.DataFrame([
                {"date": datetime.now().strftime("%Y-%m-%d"), "value": 81.0},
            ]))

            market = MacroAnalyzer(storage).analyze_market_sentiment()

        self.assertEqual(market["cnn_fear_greed_index"], 81.0)
        self.assertEqual(market["cnn_fear_greed_rating"], "Extreme Greed")
        self.assertIn("overlay", market["cnn_fear_greed_signal"].lower())

    def test_06c1_analyzer_interprets_shiller_pe_as_secondary_overlay(self):
        """Shiller PE should inform valuation context without becoming a core quadrant input."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("shiller_pe", pd.DataFrame([
                {"date": datetime.now().strftime("%Y-%m-%d"), "value": 40.46},
            ]))

            market = MacroAnalyzer(storage).analyze_market_sentiment()
            quadrant = MacroMatrixEngine().classify_situation(
                "ACCOMMODATIVE", "ABUNDANT", quality="OK", context={}
            )

        self.assertEqual(market["shiller_pe"], 40.46)
        self.assertEqual(market["shiller_pe_rating"], "Very Expensive")
        self.assertIn("secondary valuation overlay", market["shiller_pe_signal"].lower())
        self.assertEqual(quadrant["situation_id"], 1)

    def test_06c2_analyzer_suppresses_stale_cnn_fear_greed_readings(self):
        """Old Fear & Greed observations should not be surfaced as current market sentiment."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("cnn_fear_greed_index", pd.DataFrame([
                {"date": "2020-01-01", "value": 90.0},
            ]))

            market = MacroAnalyzer(storage).analyze_market_sentiment()

        self.assertIsNone(market["cnn_fear_greed_index"])
        self.assertEqual(market["cnn_fear_greed_rating"], "Stale")
        self.assertIn("stale", market["cnn_fear_greed_signal"].lower())

    def test_06c3_analyzer_suppresses_stale_shiller_pe_readings(self):
        """Old Shiller PE observations should not be surfaced as current valuation context."""
        with tempfile.TemporaryDirectory() as tmp:
            storage = MacroStorage(indicators_csv=f"{tmp}/ind.csv", observations_csv=f"{tmp}/obs.csv", snapshots_csv=f"{tmp}/snap.csv", news_csv=f"{tmp}/news.csv", run_logs_csv=f"{tmp}/logs.csv")
            storage.save_observations("shiller_pe", pd.DataFrame([
                {"date": "2020-01-01", "value": 40.0},
            ]))

            market = MacroAnalyzer(storage).analyze_market_sentiment()

        self.assertIsNone(market["shiller_pe"])
        self.assertEqual(market["shiller_pe_rating"], "Stale")
        self.assertIn("stale", market["shiller_pe_signal"].lower())

    def test_06d_report_includes_fresh_extreme_fear_greed_overlay(self):
        """Report should show CNN Fear & Greed and mention only extreme readings up top."""
        analysis = {
            "summary": {
                "date": "2026-07-22",
                "overall_regime": "TEST REGIME",
                "liquidity_regime": "Neutral",
                "yield_curve_regime": "Normal",
                "credit_regime": "Normal",
            },
            "liquidity_details": {"net_liquidity": None, "fed_assets_billion": None, "tga_billion": None, "rrp_billion": None, "change_30d_billion": None},
            "policy_details": {"policy_rate": None, "policy_rate_change_30d": None, "real_yield_10y": None, "source": None, "policy_stance": "UNKNOWN"},
            "yield_curve_details": {"treasury_10y": None, "treasury_2y": None, "spread_10y_2y": None, "spread_10y_3m": None, "regime": "Normal"},
            "credit_details": {"high_yield_oas": None, "invest_grade_oas": None, "chicago_fed_nfci": None, "regime": "Normal"},
            "market_details": {
                "vix": 15.0,
                "dxy": 101.0,
                "sp500": 6500.0,
                "crude_oil": 70.0,
                "gold": 2500.0,
                "copper": 4.5,
                "vix_state": "Normal",
                "cnn_fear_greed_index": 82.0,
                "cnn_fear_greed_rating": "Extreme Greed",
                "cnn_fear_greed_signal": "Extreme greed risk-appetite overlay: avoid chasing crowded risk without valuation support.",
            },
            "macro_details": {},
            "news_events": [],
            "sector_valuations": [],
            "ai_ecosystem": [],
            "macro_situation": {},
            "constituent_assessments": [],
            "evidence_assessments": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reporter = MacroReporter(self.storage, self.analyzer, output_dir=Path(tmp_dir), verbose=False)
            report_path = reporter.generate_markdown_report(analysis)
            content = Path(report_path).read_text(encoding="utf-8")

        self.assertIn("CNN Fear & Greed Index", content)
        self.assertIn("82.00", content)
        self.assertIn("Extreme Greed", content)
        self.assertIn("avoid chasing crowded risk", content)
        self.assertIn("**Sentiment:** CNN Fear & Greed Index is `82.00` (`Extreme Greed`)", content.split("## 1. Active Macro Situation")[0])

    def test_06e_report_includes_shiller_pe_as_secondary_overlay(self):
        """Report should show Shiller PE beside Fear & Greed as valuation context."""
        analysis = {
            "summary": {
                "date": "2026-07-22",
                "overall_regime": "TEST REGIME",
                "liquidity_regime": "Neutral",
                "yield_curve_regime": "Normal",
                "credit_regime": "Normal",
            },
            "liquidity_details": {"net_liquidity": None, "fed_assets_billion": None, "tga_billion": None, "rrp_billion": None, "change_30d_billion": None},
            "policy_details": {"policy_rate": None, "policy_rate_change_30d": None, "real_yield_10y": None, "source": None, "policy_stance": "UNKNOWN"},
            "yield_curve_details": {"treasury_10y": None, "treasury_2y": None, "spread_10y_2y": None, "spread_10y_3m": None, "regime": "Normal"},
            "credit_details": {"high_yield_oas": None, "invest_grade_oas": None, "chicago_fed_nfci": None, "regime": "Normal"},
            "market_details": {
                "vix": 15.0,
                "dxy": 101.0,
                "sp500": 6500.0,
                "crude_oil": 70.0,
                "gold": 2500.0,
                "copper": 4.5,
                "vix_state": "Normal",
                "cnn_fear_greed_index": 42.0,
                "cnn_fear_greed_rating": "Fear",
                "cnn_fear_greed_signal": "Fear risk-appetite overlay.",
                "shiller_pe": 40.46,
                "shiller_pe_rating": "Very Expensive",
                "shiller_pe_signal": "Very expensive secondary valuation overlay: broad equity valuations are stretched, so require stronger macro, credit, and earnings confirmation before adding index beta.",
            },
            "macro_details": {},
            "news_events": [],
            "sector_valuations": [],
            "ai_ecosystem": [],
            "macro_situation": {},
            "constituent_assessments": [],
            "evidence_assessments": [],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reporter = MacroReporter(self.storage, self.analyzer, output_dir=Path(tmp_dir), verbose=False)
            report_path = reporter.generate_markdown_report(analysis)
            content = Path(report_path).read_text(encoding="utf-8")

        self.assertIn("Shiller PE Ratio", content)
        self.assertIn("40.46", content)
        self.assertIn("Very Expensive", content)
        self.assertIn("secondary valuation overlay", content)

    def test_07_markdown_report_starts_with_semantic_notable_summary(self):
        """Daily reports summarize macro and evidence, not legacy news sentiment."""
        analysis = {
            "summary": {
                "date": "2026-07-22",
                "overall_regime": "RESERVE LIQUIDITY EXPANSION (Rates Cutting | Balance Sheet Expanding)",
                "liquidity_regime": "Expanding (+30d)",
                "yield_curve_regime": "Inverted",
                "credit_regime": "Normal",
            },
            "liquidity_details": {"net_liquidity": 6000.0, "fed_assets_billion": 7000.0, "tga_billion": 900.0, "rrp_billion": 100.0, "change_30d_billion": 75.0},
            "policy_details": {"policy_rate": 4.25, "policy_rate_change_30d": -0.25, "real_yield_10y": 1.8, "source": "Fed Funds", "policy_stance": "CUTTING"},
            "yield_curve_details": {"treasury_10y": 4.1, "treasury_2y": 4.3, "spread_10y_2y": -0.2, "spread_10y_3m": -0.5, "regime": "Inverted"},
            "credit_details": {"high_yield_oas": 3.5, "invest_grade_oas": 1.0, "chicago_fed_nfci": -0.2, "regime": "Normal"},
            "market_details": {"vix": 15.0, "dxy": 101.0, "sp500": 6500.0, "crude_oil": 70.0, "gold": 2500.0, "copper": 4.5, "vix_state": "Normal"},
            "macro_details": {},
            "news_events": [
                {"title": "Fed signals a major policy shift", "category": "Federal Reserve & Liquidity", "impact_score": 9, "sentiment": "Positive", "source": "Example News"},
                {"title": "Routine market color", "category": "Market Commentary", "impact_score": 3, "sentiment": "Neutral", "source": "Example News"},
            ],
            "sector_valuations": [],
            "ai_ecosystem": [],
            "macro_situation": {
                "name": "RESERVE LIQUIDITY EXPANSION",
                "rates_label": "Rates Cutting",
                "bs_label": "Balance Sheet Expanding",
                "description": "Liquidity tailwind with easier policy.",
                "favored_sectors": [],
                "favored_company_types": [],
                "disfavored_sectors": [],
            },
            "constituent_assessments": [],
            "evidence_assessments": [
                {
                    "sector_group": "Semiconductors",
                    "posture": "WATCH",
                    "score": 4.0,
                    "score_range": [2.0, 6.0],
                    "coverage_pct": 85.0,
                    "positive_factors": [{"explanation": "Liquidity is expanding."}],
                    "negative_factors": [],
                    "missing_evidence": [],
                },
                {
                    "sector_group": "Utilities",
                    "posture": "NEUTRAL",
                    "score": 0.0,
                    "score_range": [-2.0, 2.0],
                    "coverage_pct": 70.0,
                    "positive_factors": [],
                    "negative_factors": [],
                    "missing_evidence": [{"missing_reason": "Housing evidence is unavailable."}],
                },
            ],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            reporter = MacroReporter(self.storage, self.analyzer, output_dir=Path(tmp_dir), verbose=False)
            report_path = reporter.generate_markdown_report(analysis)
            content = Path(report_path).read_text(encoding="utf-8")

        self.assertIn("## Notable Summary", content)
        self.assertLess(content.index("## Notable Summary"), content.index("## 1. Active Macro Situation"))
        self.assertIn("Semiconductors has `WATCH` research posture", content)
        self.assertIn("Semiconductors", content)
        self.assertIn("Utilities", content)
        self.assertIn("Deterministic outputs are research heuristics", content)
        notable_summary = content.split("## 1. Active Macro Situation")[0]
        self.assertNotIn("Fed signals a major policy shift", notable_summary)
        self.assertNotIn("Routine market color", notable_summary)
        self.assertNotIn("Recommended Action", content)

    def test_07a_notable_summary_compares_structured_sidecars(self):
        """Sidecars compare semantic fingerprints while retaining current rendered values."""
        previous_state = [
            {
                "key": "macro:regime",
                "fingerprint": "macro:regime|RESERVE LIQUIDITY EXPANSION|Rates Cutting|Balance Sheet Expanding|N/A",
                "body": "**Macro:** Active quadrant is `RESERVE LIQUIDITY EXPANSION` (Rates Cutting; Balance Sheet Expanding). Liquidity tailwind with easier policy.",
            },
            {
                "key": "news:fed-signals-a-major-policy-shift",
                "fingerprint": "news:fed-signals-a-major-policy-shift|Federal Reserve & Liquidity|9|Positive",
                "body": "**News:** Fed signals a major policy shift (Federal Reserve & Liquidity; impact 9; Positive).",
            },
            {
                "key": "evidence:semiconductors",
                "fingerprint": "evidence:semiconductors|WATCH|positive",
                "body": "**Evidence:** Semiconductors has `WATCH` research posture (score `4.00`, range `2.00` to `6.00`, coverage `85.0%`).",
            },
            {
                "key": "evidence:utilities",
                "fingerprint": "evidence:utilities|WATCH|positive",
                "body": "**Evidence:** Utilities has `WATCH` research posture (score `3.00`, range `2.00` to `4.00`, coverage `80.0%`).",
            },
        ]
        analysis = {
            "summary": {"date": "2026-07-23"},
            "liquidity_details": {},
            "policy_details": {},
            "yield_curve_details": {},
            "credit_details": {},
            "market_details": {},
            "macro_details": {},
            "news_events": [
                {"title": "Fed signals a major policy shift", "category": "Federal Reserve & Liquidity", "impact_score": 9, "sentiment": "Positive"},
                {"title": "Credit spreads widen abruptly", "category": "Credit", "impact_score": 8, "sentiment": "Negative"},
            ],
            "sector_valuations": [],
            "ai_ecosystem": [],
            "macro_situation": {
                "name": "RESERVE LIQUIDITY EXPANSION",
                "rates_label": "Rates Cutting",
                "bs_label": "Balance Sheet Expanding",
                "description": "Liquidity tailwind is fading.",
                "favored_sectors": [],
                "favored_company_types": [],
                "disfavored_sectors": [],
            },
            "constituent_assessments": [],
            "evidence_assessments": [
                {
                    "sector_group": "Semiconductors",
                    "posture": "AVOID",
                    "score": -3.0,
                    "score_range": [-5.0, -2.0],
                    "coverage_pct": 90.0,
                    "positive_factors": [],
                    "negative_factors": [{"explanation": "Credit evidence deteriorated."}],
                    "missing_evidence": [],
                },
            ],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            (tmp_path / "notable_state_2026-07-22.json").write_text(
                json.dumps(previous_state), encoding="utf-8"
            )
            reporter = MacroReporter(self.storage, self.analyzer, output_dir=tmp_path, verbose=False)
            report_path = reporter.generate_markdown_report(analysis)
            summary = Path(report_path).read_text(encoding="utf-8").split("## 1. Active Macro Situation")[0]
            dated_state = json.loads((tmp_path / "notable_state_2026-07-23.json").read_text(encoding="utf-8"))
            latest_state = json.loads((tmp_path / "latest_notable_state.json").read_text(encoding="utf-8"))

        self.assertIn("**Unchanged:** **Macro:** Active quadrant", summary)
        self.assertIn("Liquidity tailwind is fading.", summary)
        self.assertNotIn("Previously: **Macro:", summary)
        self.assertNotIn("Fed signals a major policy shift", summary)
        self.assertIn("**Changed:** **Evidence:** Semiconductors", summary)
        self.assertIn("Previously: **Evidence:** Semiconductors has `WATCH`", summary)
        self.assertNotIn("Credit spreads widen abruptly", summary)
        self.assertIn("**Removed:** **Evidence:** Utilities", summary)
        self.assertEqual(dated_state, latest_state)
        self.assertTrue(all(set(item) == {"key", "fingerprint", "body"} for item in dated_state))


if __name__ == "__main__":
    unittest.main()
