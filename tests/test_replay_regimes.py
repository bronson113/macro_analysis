from datetime import date, datetime
import unittest

from scripts.replay_regimes import replay, session_closes


def report(timestamp):
    return dict(day=timestamp[:10], policy="NEUTRAL", published=datetime.fromisoformat(timestamp))


class TestRegimeReplay(unittest.TestCase):
    def setUp(self):
        self.days = [close.date() for close in session_closes()]
        self.prices = dict.fromkeys(self.days, 100.0)
        self.spreads = dict.fromkeys(self.days, 3.0)

    def run_replay(self, *timestamps, delay=0):
        return replay([report(t) for t in timestamps], self.prices, self.spreads, delay)["NEUTRAL"]

    def test_first_strictly_later_close_and_exact_trading_days(self):
        self.prices[date(2026, 9, 15)] = 104
        self.spreads[date(2026, 9, 15)] = 2.92
        # At Friday's close. Monday is Labor Day.
        stats = self.run_replay("2026-09-04T20:00:00+00:00")[5]
        self.assertEqual(stats["windows"][0]["start"], date(2026, 9, 8))
        self.assertEqual(stats["windows"][0]["end"], date(2026, 9, 15))
        self.assertEqual(stats["sp500_pct"]["mean"], 4)
        self.assertEqual(stats["hy_oas_bp"]["mean"], -8)

    def test_preclose_commit_delay_and_early_close(self):
        timestamp = "2026-11-27T17:59:00+00:00"
        same_day = self.run_replay(timestamp)[5]["windows"][0]
        delayed = self.run_replay(timestamp, delay=5)[5]["windows"][0]
        self.assertEqual(same_day["start"], date(2026, 11, 27))
        self.assertEqual(delayed["start"], date(2026, 11, 30))

    def test_missing_endpoints_do_not_move_the_measurement_or_match_other_series(self):
        del self.prices[self.days[5]]
        del self.spreads[self.days[20]]
        stats = self.run_replay("2026-08-03T08:00:00+00:00")
        self.assertEqual(stats[5]["sp500_pct"]["missing"], 1)
        self.assertIsNone(stats[5]["sp500_pct"]["mean"])
        self.assertEqual(stats[5]["hy_oas_bp"]["n"], 1)
        self.assertEqual(stats[20]["sp500_pct"]["n"], 1)
        self.assertEqual(stats[20]["hy_oas_bp"]["missing"], 1)

    def test_duplicate_starts_overlap_and_immature_windows_are_counted_separately(self):
        stats = self.run_replay("2026-08-15T12:00:00+00:00", "2026-08-16T12:00:00+00:00",
                                "2026-08-18T12:00:00+00:00", "2026-12-23T12:00:00+00:00",
                                "2026-12-24T12:00:00+00:00")
        self.assertEqual(stats["reports"], 5)
        self.assertEqual(stats["duplicate_starts"], 1)
        self.assertEqual(stats["no_close"], 1)
        self.assertEqual(stats[5]["unmatured"], 1)
        self.assertEqual(stats[5]["sp500_pct"]["n"], 2)
        self.assertEqual(stats[5]["nonoverlapping_windows"], 1)
