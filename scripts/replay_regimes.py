"""Descriptive August–December 2026 replay. Run from a full Git checkout.

Use the first committed public report for each date. The commit timestamp is
a publication proxy, since Pages completion times are unavailable offline.
Market data measure subsequent outcomes only. Overlapping windows and a single
transition between cohorts preclude independent or predictive interpretation.
"""

import argparse
from bisect import bisect_right
from collections import Counter
from contextlib import closing
import csv
from datetime import date, datetime, time, timedelta, timezone
import io
import json
import lzma
import math
from pathlib import Path
import re
import sqlite3
from statistics import mean, median
import subprocess
import tempfile
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
REV = "969990ab87b4837ddd19b12937a0734681b709d6"  # 2026-12-24 17:30 UTC
NY = ZoneInfo("America/New_York")
START, END = date(2026, 8, 1), date(2026, 12, 24)
REPORT = "web/public/latest_report.md"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def original_reports():
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("Full Git history is required for first publication times")
    archive = json.loads(git("show", f"{REV}:web/public/reports/index.json"))
    dates = {r["date"] for r in archive if START.isoformat() <= r["date"] <= END.isoformat()}
    log = git("log", "--reverse", "--first-parent", "--format=%H %ct", REV, "--", REPORT)
    reports = {}
    for line in log.decode().splitlines():
        sha, timestamp = line.split()
        text = git("show", f"{sha}:{REPORT}").decode()
        day = text.splitlines()[0].split("(")[-1].rstrip(")")
        if day not in dates or day in reports or "## Current State" not in text:
            continue
        fields = dict(re.findall(r"\*\*([\w -]+):\*\* `([^`]+)`", text))
        policy = fields["Policy level"]
        if fields["Reserve-liquidity level"] != "SCARCE" or fields["Quadrant"] != {
            "ACCOMMODATIVE": "Situation 2", "NEUTRAL": "Situation 0",
        }[policy]:
            raise ValueError(f"Unexpected cohort in {sha}")
        reports[day] = dict(day=day, policy=policy, quality=fields["Overall quality"],
                            published=datetime.fromtimestamp(int(timestamp), timezone.utc), sha=sha)
    skipped = sorted(dates - reports.keys())
    for day in skipped:
        if "## Current State" in git("show", f"{REV}:web/public/reports/macro_report_{day}.md").decode():
            raise ValueError(f"No dated publication found for {day}")
    return list(reports.values()), skipped


def session_closes():
    # Fixed US equity calendar for this frozen interval. The last captured
    # S&P quote on Dec 24 precedes the shortened close and must be excluded.
    for i in range((END - START).days):
        day = START + timedelta(days=i)
        if day.weekday() < 5 and day not in {date(2026, 9, 7), date(2026, 11, 26)}:
            yield datetime.combine(day, time(13 if day == date(2026, 11, 27) else 16), NY)


def observations(db, key):
    raw, = db.execute("SELECT payload FROM observations WHERE indicator_key=?", (key,)).fetchone()
    values = {}
    for row in csv.DictReader(io.StringIO(lzma.decompress(raw).decode())):
        day = date.fromisoformat(row["date"])
        if not START <= day < END:
            continue
        if key == "sp500" and date.fromisoformat(row["updated_at"][:10]) <= day:
            continue  # require a subsequent-day refresh of each Yahoo Close
        if key == "high_yield_oas" and not (
            day <= date.fromisoformat(row["vintage_date"]) <= END
            and "BAMLH0A0HYM2" in row["source_url"]
        ):
            continue
        value = float(row["value"])
        if not math.isfinite(value) or (key == "sp500" and value <= 0):
            continue
        if values.setdefault(day, value) != value:
            raise ValueError(f"Conflicting {key} outcomes for {day}")
    return values


def replay(reports, prices, spreads, delay=0):
    """Deduplicate starts. Measure price return and spread change on exact session endpoints."""
    closes = list(session_closes())
    groups = {}
    for report in sorted(reports, key=lambda row: row["published"]):
        index = bisect_right(closes, report["published"] + timedelta(minutes=delay))
        group = groups.setdefault(report["policy"], {
            "reports": 0, "no_close": 0, "starts": {}, "first_report": report["day"]
        })
        group["reports"] += 1
        group["last_report"] = report["day"]
        if index == len(closes):
            group["no_close"] += 1
        else:
            group["starts"][index] = report  # count the same closing window once

    result = {}
    for policy, group in groups.items():
        starts = group.pop("starts")
        group["unique_starts"] = len(starts)
        group["duplicate_starts"] = group["reports"] - group["no_close"] - len(starts)
        for horizon in (5, 20):
            rows = []
            for index, report in starts.items():
                if index + horizon >= len(closes):
                    continue
                a, b = closes[index].date(), closes[index + horizon].date()
                rows.append(dict(report=report["day"], start=a, end=b,
                                 sp500_pct=100 * (prices[b] / prices[a] - 1)
                                 if a in prices and b in prices else None,
                                 hy_oas_bp=100 * (spreads[b] - spreads[a])
                                 if a in spreads and b in spreads else None))
            # Adjacent intervals may share the closing level but no return.
            nonoverlapping = []
            for row in rows:
                if not nonoverlapping or row["start"] >= nonoverlapping[-1]["end"]:
                    nonoverlapping.append(row)
            stats = {"unmatured": len(starts) - len(rows),
                     "nonoverlapping_windows": len(nonoverlapping)}
            for metric in ("sp500_pct", "hy_oas_bp"):
                vals = [row[metric] for row in rows if row[metric] is not None]
                stats[metric] = dict(n=len(vals), missing=len(rows) - len(vals),
                                     mean=round(mean(vals), 3) if vals else None,
                                     median=round(median(vals), 3) if vals else None,
                                     positive=sum(x > 0 for x in vals))
            group[horizon] = {**stats, "windows": rows}
        result[policy] = group
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="Include source commits and dated windows")
    parser.add_argument("--delay-minutes", type=int, default=0, help="Assumed lag after public commit")
    args = parser.parse_args()
    if args.delay_minutes < 0:
        parser.error("Delay cannot be negative")
    reports, skipped = original_reports()
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "observations.sqlite"
        db_path.write_bytes(git("show", f"{REV}:data/macro_observations.sqlite"))
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
            prices, spreads = observations(db, "sp500"), observations(db, "high_yield_oas")
    result = replay(reports, prices, spreads, args.delay_minutes)
    if not args.details:
        for group in result.values():
            for horizon in (5, 20):
                del group[horizon]["windows"]
    print(json.dumps(dict(method=__doc__, revision=REV, delay_minutes=args.delay_minutes,
                          last_complete_close=max(prices), excluded_legacy=skipped,
                          quality=Counter(r["quality"] for r in reports), scarce_liquidity=result,
                          **({"reports": reports} if args.details else {})), indent=2, default=str))


if __name__ == "__main__":
    main()
