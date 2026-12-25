from datetime import datetime, timezone
import json
import unittest
from unittest.mock import patch

from scripts.watch_history import OUTAGE, _members, watch_history


def snapshot(*watch, outage=False):
    tickers = ["Z", "A"] + [f"T{i}" for i in range(70)]
    rows = [
        {"ticker": ticker, "posture": "WATCH" if ticker in watch else "NEUTRAL",
         "relative_valuation_status": "Insufficient Relative History" if outage else "Fair"}
        for ticker in tickers
    ]
    payload = {
        "metadata": {"date": "2026-12-08"},
        "constituent_assessments": rows,
        "evidence_assessments": [{"posture": "NEUTRAL"}] * 11,
    }
    report = "# Daily Macro Evidence Report (2026-12-08)\n"
    report += "Constituent Evidence Coverage" if outage else "\n".join(
        f"| `{r['ticker']}` | Group | Value | `{r['posture']}` | WATCH threshold |"
        for r in rows
    )
    return payload, report


class TestWatchHistory(unittest.TestCase):
    @patch("scripts.watch_history._git")
    def test_same_dated_updates_use_distinct_utc_commit_times(self, git):
        a, b = "a" * 40, "b" * 40
        before, after = snapshot("Z", "A"), snapshot("A")
        git.side_effect = [
            "false\n", f"{a} 1796688243\n{b} 1796767675\n",
            json.dumps(before[0]), before[1], json.dumps(after[0]), after[1],
        ]
        self.assertEqual(watch_history(), [
            (datetime(2026, 12, 8, 0, 4, 3, tzinfo=timezone.utc), a, ("A", "Z")),
            (datetime(2026, 12, 8, 22, 7, 55, tzinfo=timezone.utc), b, ("A",)),
        ])

    def test_failed_coverage_is_distinct_from_legitimate_empty_membership(self):
        self.assertIsNone(_members(OUTAGE, *snapshot(outage=True)))
        self.assertEqual(_members("sha", *snapshot()), ())
        with self.assertRaises(ValueError):
            _members(OUTAGE, *snapshot("A"))

    def test_disagreement_and_duplicate_names_are_rejected(self):
        payload, report = snapshot("A")
        with self.assertRaisesRegex(ValueError, "disagree"):
            _members("sha", payload, snapshot("Z")[1])
        payload["constituent_assessments"][-1]["ticker"] = "A"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            _members("sha", payload, report)

    @patch("scripts.watch_history._git", return_value="true\n")
    def test_shallow_clone_cannot_silently_shift_the_first_publication(self, _):
        with self.assertRaisesRegex(ValueError, "full Git history"):
            watch_history()
