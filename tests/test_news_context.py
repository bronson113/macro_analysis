import csv
import json
import tempfile
import unittest
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from threading import Event, current_thread
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from news_analyzer import MacroNewsAnalyzer, select_recent_news
from raw_data_engine import RawDataEngine
from storage import MacroStorage

NOW = datetime(2026, 8, 1, 13, tzinfo=timezone.utc)


def article(slug, **fields):
    return {
        "title": slug, "source": "Example", "link": f"https://example.test/{slug}",
        "category": "Rates", "published_at": "2026-08-01T12:00:00Z",
        "retrieved_at": "2026-08-01T12:01:00Z", **fields,
    }


class FakeStorage:
    pass


class FakeResponse(BytesIO):
    def __init__(self, body):
        super().__init__(body.encode("utf-8"))


class TestNewsContext(unittest.TestCase):
    @patch("news_analyzer._now")
    def test_temporary_ai_search_uses_inclusive_utc_dates_per_batch(self, clock):
        analyzer = MacroNewsAnalyzer(FakeStorage())
        clock.return_value = datetime.fromisoformat("2026-12-23T23:59:59+00:00")
        usual = list(analyzer._google_feeds())
        key = "google_news:ai_infrastructure_financing"
        self.assertNotIn(key, [feed[3] for feed in usual])
        for timestamp in ("2026-12-24T00:00:00+00:00", "2027-01-08T23:59:59+00:00"):
            clock.return_value = datetime.fromisoformat(timestamp)
            feeds = list(analyzer._google_feeds())
            self.assertEqual([feed for feed in feeds if feed[3] != key], usual)
            extra, = [feed for feed in feeds if feed[3] == key]
            self.assertEqual(extra[1], "AI infrastructure financing")
            query = parse_qs(urlsplit(extra[2]).query)["q"][0]
            for term in ("data center financing", "Raylan Finance", "TeraWulf", "when:4d"):
                self.assertIn(term, query)
        clock.return_value = datetime.fromisoformat("2027-01-09T00:00:00+00:00")
        self.assertEqual(list(analyzer._google_feeds()), usual)

    @patch("news_analyzer._now")
    def test_temporary_search_timeout_expires_with_the_query(self, clock):
        analyzer = MacroNewsAnalyzer(FakeStorage())
        clock.return_value = datetime.fromisoformat("2027-01-08T16:00:00+00:00")
        with patch("news_analyzer.NEWS_RSS_QUERIES", [("AI infrastructure financing", "https://example.test/rss")]), patch(
            "news_analyzer.urllib.request.urlopen", side_effect=TimeoutError("timed out")
        ) as request:
            with self.assertLogs(level="ERROR"):
                self.assertEqual(analyzer.fetch_google_news(), [])
            self.assertEqual(analyzer.last_fetch_outcomes[0]["message"], "timed out")
            clock.return_value = datetime.fromisoformat("2027-01-09T16:00:00+00:00")
            self.assertEqual(analyzer.fetch_google_news(), [])
            self.assertEqual(analyzer.last_fetch_outcomes, [])
            request.assert_called_once()

    def test_keyword_tags_are_context_not_directional_scores(self):
        """Removing a keyword must not turn an article into a directional score."""
        result = MacroNewsAnalyzer(FakeStorage())._build_context(
            "CEO says rate hike fears are not justified",
            "The company rejected reports of a crisis.",
        )

        self.assertEqual(result["topic_tags"], ["monetary_policy", "stress"])
        self.assertEqual(result["interpretation_status"], "uninterpreted")
        self.assertIsNone(result["impact_score"])
        self.assertIsNone(result["sentiment"])

    @patch("news_analyzer._now", return_value=NOW)
    def test_google_news_keeps_source_and_retrieval_provenance(self, _clock):
        """Published source time and fetch time stay attached to an uninterpreted item."""
        feed = """<?xml version="1.0" encoding="UTF-8"?>
        <rss><channel><item>
            <title>Company warns of layoffs</title>
            <link>https://example.test/story</link>
            <source>Example News</source>
            <description>Management cited a crisis.</description>
            <pubDate>2026-08-01T12:00:00Z</pubDate>
        </item></channel></rss>"""

        with patch("news_analyzer.NEWS_RSS_QUERIES", [("Test", "https://example.test/rss")]), patch(
            "news_analyzer.urllib.request.urlopen", return_value=FakeResponse(feed)
        ):
            events = MacroNewsAnalyzer(FakeStorage()).fetch_google_news()

        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["topic_tags"], ["corporate_fundamentals", "stress"])
        self.assertEqual(event["published_at"], "2026-08-01T12:00:00Z")
        self.assertEqual(event["retrieved_at"], "2026-08-01T13:00:00Z")
        self.assertEqual(event["interpretation_status"], "uninterpreted")
        self.assertIsNone(event["impact_score"])
        self.assertIsNone(event["sentiment"])

    @patch("news_analyzer._now", return_value=NOW)
    def test_official_feeds_handle_rss_atom_and_failures_independently(self, _clock):
        rss = """<rss><channel><item><title>Personal Income and Outlays</title>
            <link>https://www.bea.gov/news/outlays</link>
            <description><![CDATA[<p>Spending and income.</p>]]></description>
            <pubDate>Fri, 31 Jul 2026 08:30:00 EDT</pubDate></item>
            <item><title>Future release</title><link>https://www.bea.gov/news/future</link>
            <pubDate>Sat, 1 Aug 2026 12:30:00 EDT</pubDate></item></channel></rss>"""
        atom = """<feed xmlns="http://www.w3.org/2005/Atom">
            <entry><title>Employment situation</title><link href="https://www.bls.gov/news/jobs"/>
            <content>July payrolls</content><published>2026-07-31T08:30:00-04:00</published>
            <updated>2026-07-31T16:00:00-04:00</updated></entry></feed>"""
        old = atom.replace("2026-07-31", "2026-06-30")
        storage = Mock()
        storage.save_news_events.side_effect = len
        analyzer = MacroNewsAnalyzer(storage)
        def respond(req, timeout):
            if req.full_url.endswith("press_monetary.xml"):
                raise TimeoutError("timed out")
            return FakeResponse({"rss.xml": rss, "empsit.rss": atom, "cpi.rss": old}[
                req.full_url.rsplit("/", 1)[1]
            ])

        with patch("news_analyzer.urllib.request.urlopen", side_effect=respond), patch(
            "news_analyzer.NEWS_RSS_QUERIES", []
        ), patch("news_analyzer.SECTOR_BELLWETHERS", {}), self.assertLogs(level="ERROR"):
            self.assertEqual(analyzer.fetch_and_store_news(), 2)
        releases = storage.save_news_events.call_args.args[0]
        self.assertEqual(releases[0]["summary"], "Spending and income.")
        self.assertEqual(releases[1]["source"], "Bureau of Labor Statistics")
        for release in releases:
            self.assertEqual(release["published_at"], "2026-07-31T12:30:00Z")
            self.assertEqual(release["retrieved_at"], "2026-08-01T13:00:00Z")
        outcomes = analyzer.last_fetch_outcomes
        self.assertEqual(outcomes[0]["message"], "timed out")
        self.assertEqual(outcomes[-1]["record_count"], 0)
        self.assertEqual(outcomes[-1]["message"], "")  # Valid monthly feed between releases.

    @patch("news_analyzer._now", return_value=NOW)
    def test_feeds_overlap_and_only_caller_persists_in_configured_order(self, _clock):
        storage = Mock()
        caller = current_thread()
        second_started = Event()
        analyzer = MacroNewsAnalyzer(storage)

        def respond(req, timeout):
            self.assertGreater(timeout, 0)
            name = req.full_url.rsplit("/", 1)[1]
            if name == "one":
                self.assertTrue(second_started.wait(2))
            else:
                second_started.set()
            return FakeResponse(f"""<rss><channel><item><title>{name}</title>
                <link>https://example.test/{name}</link><pubDate>2026-08-01T12:00:00Z</pubDate>
                </item></channel></rss>""")

        def save(items):
            self.assertIs(current_thread(), caller)
            self.assertEqual([item["title"] for item in items], ["one", "two"])
            return len(items)

        storage.save_news_events.side_effect = save
        queries = [("A", "https://example.test/one"), ("B", "https://example.test/two")]
        with patch("news_analyzer.urllib.request.urlopen", side_effect=respond), patch(
            "news_analyzer.NEWS_RSS_QUERIES", queries
        ), patch("news_analyzer.OFFICIAL_FEEDS", []), patch("news_analyzer.SECTOR_BELLWETHERS", {}):
            self.assertEqual(analyzer.fetch_and_store_news(), 2)
        storage.save_news_events.assert_called_once()
        self.assertEqual([r["fetch_key"] for r in analyzer.last_fetch_outcomes],
                         ["google_news:a", "google_news:b"])

    def test_slow_response_exceeds_total_deadline_even_if_socket_keeps_receiving(self):
        analyzer = MacroNewsAnalyzer(FakeStorage())
        with patch("news_analyzer.monotonic", side_effect=[0, 11]), patch(
            "news_analyzer.urllib.request.urlopen", return_value=FakeResponse("<rss/>")
        ), patch("news_analyzer.NEWS_RSS_QUERIES", [("Test", "https://example.test/rss")]), self.assertLogs(level="ERROR"):
            self.assertEqual(analyzer.fetch_google_news(), [])
        self.assertIn("timeout", analyzer.last_fetch_outcomes[0]["message"])

    @patch("news_analyzer._now", return_value=NOW)
    def test_filter_time_and_link_before_selection_even_for_legacy_ledger_rows(self, _clock):
        rejected = [
            {"published_at": "2026-08-01T12:02:00Z"},  # later than retrieval
            {"published_at": "2026-08-01T14:00:00Z"},
            {"published_at": "2026-07-28T12:59:59Z"},
            {"published_at": "invalid"}, {"published_at": None},
            {"retrieved_at": "2026-08-01T13:00:01Z"}, {"retrieved_at": None},
            {"link": "javascript:alert(1)"}, {"link": "https://user@bad.test"},
            {"link": "https://127.0.0.1"}, {"link": "https://bad.test\n/story"},
            {"link": "//example.test/path"}, {"link": "https://["},
        ]
        rows = [article(str(index), **fields) for index, fields in enumerate(rejected)]
        rows.append(article("allowed", impact_score=8, sentiment="Positive",
                            published_at="Tue, 28 Jul 2026 13:00:00 GMT",
                            retrieved_at="2026-08-01T12:00:00"))
        selected = select_recent_news(rows, 25, NOW)
        self.assertEqual([item["title"] for item in selected], ["allowed"])
        self.assertIsNone(selected[0]["impact_score"])
        self.assertIsNone(selected[0]["sentiment"])

    @patch("news_analyzer._now", return_value=NOW)
    def test_deduplicate_syndicated_titles_and_tracking_urls_with_topic_rotation(self, _clock):
        rows = [
            article("law", title="Bank reserves - Example"),
            article("update", title="A different story"),
            article("news", title="Bank reserves!", category="Fed"),
            article("update?utm_source=news", title="Updated headline"),
            article("oil", title="Crude oil", category="Oil", published_at="2026-08-01T11:50:00Z"),
            article("company", title="[XOM - ExxonMobil] Crude oil", category="Sector Bellwether: XOM"),
        ]
        self.assertEqual([item["title"] for item in select_recent_news(rows, 25, NOW)],
                         ["Bank reserves", "Crude oil", "A different story"])

    @patch("news_analyzer._now", return_value=NOW)
    def test_dashboard_reads_past_tickers_and_includes_company_context(self, _clock):
        rows = [
            article(f"company-{ticker}-{n}", category=f"Sector Bellwether: {ticker}")
            for ticker in range(8) for n in range(3)
        ]
        rows += [article(f"macro-{n}", category=f"Topic {n % 5}") for n in range(30)]
        rows.append(article("release", link="https://www.federalreserve.gov/news/release",
                            published_at="2026-07-31T12:00:00Z"))
        storage = Mock()
        storage.get_recent_news.side_effect = lambda limit: rows[:limit]
        storage.get_latest_observation.return_value = None
        with tempfile.TemporaryDirectory() as tmp:
            engine = RawDataEngine(storage, output_dir=Path(tmp), verbose=False)
            engine.fetch_individual_stock_metrics = lambda: []
            picked = engine.build_raw_payload()["recent_news_events"]
            # Even the July release was first retrieved in August.
            older = engine.build_raw_payload(macro_regime={"as_of": "2026-07-31T00:00:00"})
            self.assertEqual(older["recent_news_events"], [])
        self.assertEqual(len(picked), 25)
        self.assertEqual(picked[0]["title"], "release")
        companies = [item["category"] for item in picked if item["category"].startswith("Sector")]
        self.assertEqual(len(companies), 5)
        self.assertEqual(len(set(companies)), len(companies))
        self.assertEqual(MacroNewsAnalyzer(storage).get_major_event_summary()[0], picked[0])

    @patch("news_analyzer._now", return_value=NOW)
    def test_company_feed_skips_bad_entries_before_limiting(self, _clock):
        feed = """<rss><channel>
            <item><title>Untimed</title></item>
            <item><title>Company news</title><link>javascript:alert(1)</link>
                <pubDate>2026-08-01T12:00:00Z</pubDate></item>
            <item><title>Unrelated markets update</title><link>https://news.test/general</link>
                <pubDate>2026-08-01T12:00:00Z</pubDate></item>
            <item><title>Company earnings</title><link>https://news.test/earnings</link>
                <pubDate>2026-08-01T12:30:00Z</pubDate></item>
        </channel></rss>"""
        with patch("news_analyzer.urllib.request.urlopen", return_value=FakeResponse(feed)), patch(
            "news_analyzer.SECTOR_BELLWETHERS", {"TEST": {"name": "Company", "sector": "Technology"}}
        ):
            events = MacroNewsAnalyzer(FakeStorage()).fetch_bellwether_sector_news()
        self.assertEqual([event["title"] for event in events], ["[TEST - Company] Company earnings"])

    def test_storage_round_trips_context_and_legacy_rows(self):
        """Storage must preserve null interpretation fields while old rows remain readable."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            base = Path(tmp_dir)
            legacy_path = base / "legacy_news.csv"
            legacy_path.write_text(
                "id,date,title,summary,source,link,category,impact_score,sentiment,created_at\n"
                "1,2026-07-31,Old article,,,,General Macro,0.0,Neutral,2026-07-31T00:00:00\n",
                encoding="utf-8",
            )
            storage = MacroStorage(
                indicators_csv=base / "indicators.csv",
                observations_csv=base / "observations.csv",
                snapshots_csv=base / "snapshots.csv",
                news_csv=legacy_path,
                run_logs_csv=base / "runs.csv",
            )
            storage.save_news_events([
                {
                    "date": "2026-08-01",
                    "title": "Contextual article",
                    "topic_tags": ["stress", "monetary_policy"],
                    "interpretation_status": "uninterpreted",
                    "published_at": "2026-08-01T12:00:00Z",
                    "retrieved_at": "2026-08-01T12:05:00Z",
                    "impact_score": None,
                    "sentiment": None,
                }
            ])

            saved = storage.get_recent_news(limit=2)
            with legacy_path.open(encoding="utf-8", newline="") as news_file:
                persisted_rows = list(csv.DictReader(news_file))

        current = next(item for item in saved if item["title"] == "Contextual article")
        legacy = next(item for item in saved if item["title"] == "Old article")
        persisted_current = next(
            item for item in persisted_rows if item["title"] == "Contextual article"
        )
        self.assertEqual(
            persisted_current["topic_tags"], '["monetary_policy","stress"]'
        )
        self.assertEqual(current["topic_tags"], ["monetary_policy", "stress"])
        self.assertEqual(current["interpretation_status"], "uninterpreted")
        self.assertEqual(current["published_at"], "2026-08-01T12:00:00Z")
        self.assertEqual(current["retrieved_at"], "2026-08-01T12:05:00Z")
        self.assertIsNone(current["impact_score"])
        self.assertIsNone(current["sentiment"])
        self.assertEqual(legacy["topic_tags"], [])
        self.assertEqual(legacy["interpretation_status"], "legacy_uninterpreted")
        self.assertIsNone(legacy["impact_score"])
        self.assertIsNone(legacy["sentiment"])

    def test_first_capture_assigns_stable_ids_on_empty_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            storage = MacroStorage(
                indicators_csv=base / "indicators.csv", observations_csv=base / "observations.csv",
                snapshots_csv=base / "snapshots.csv", news_csv=base / "news.csv",
                run_logs_csv=base / "runs.csv",
            )
            batch = [article("one"), article("two")]
            self.assertEqual(storage.save_news_events(batch), 2)
            self.assertEqual(storage.save_news_events(batch), 0)
            self.assertEqual(storage.save_news_events([article("three")]), 1)
            self.assertEqual([item["id"] for item in storage.get_recent_news()], [3, 2, 1])


def test_expired_search_cannot_surface_as_a_live_source_failure_or_headline(tmp_path):
    import extract_dashboard_data
    from reporter import MacroReporter

    key = "google_news:ai_infrastructure_financing"
    history = tmp_path / "health.csv"
    history.write_text(
        "fetch_key,fetch_time,status\n"
        f"{key},2027-01-08T13:00:00,ERROR\n"
        "google_news:credit_rates,2027-01-08T13:00:00,CURRENT\n"
    )
    raw = tmp_path / "latest_raw_payload.json"
    reporter = MacroReporter(storage=FakeStorage(), analyzer=object(), output_dir=tmp_path, verbose=False)
    item = article("priced", category="AI infrastructure financing", published_at="2027-01-08T12:00:00Z",
                   retrieved_at="2027-01-08T12:01:01Z")
    for day, active in (("2027-01-08", True), ("2027-01-09", False)):
        raw.write_text(json.dumps({"metadata": {"date": day}}))
        with patch.object(extract_dashboard_data, "SOURCE_HEALTH_CSV", history), patch.object(
            extract_dashboard_data, "OUTPUT_DIR", tmp_path
        ):
            rows = extract_dashboard_data.export_dashboard_payload()["source_health"]
        assert (key in [r["fetch_key"] for r in rows]) == active
        assert rows[-1]["fetch_key"] == "google_news:credit_rates"
        health = reporter._source_health({"summary": {"date": day}, "source_health": [
            {"fetch_key": key, "fetch_time": "2027-01-08T13:00:00", "status": "ERROR"}
        ]})
        assert (key in health) == active
        with patch("news_analyzer._now", return_value=datetime.fromisoformat(day + "T20:00:00+00:00")):
            assert bool(select_recent_news([item], limit=5)) == active


if __name__ == "__main__":
    unittest.main()
