"""Replay the public constituent research screen without rebuilding past valuations.

Use a full Git clone. Timestamps are committer times, a proxy for availability
on the site. Multiple revisions of a dated payload can straddle the US close.
These are research observations and do not prescribe portfolio weights.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
REV = "3e5a0e18df9a87dc8f8297e676fbb860e3337024"
# Aug 21 still had only six relative observations. The Aug 22 update of
# that same report was the first to publish qualified WATCH constituents.
BEFORE_COVERAGE = "fa9c370451da55e44bba1a0b35b43da3a797d455"
OUTAGE = "1967ad302cbfff6e8eff68ba7a0dd5962bb8fffd"
PAYLOAD = "web/public/data.json"
REPORT = "web/public/latest_report.md"
TABLE_ROW = re.compile(
    r"^\| `([^`]+)` \| [^|\n]+ \| [^|\n]+ \| `(WATCH|NEUTRAL|AVOID)` \|", re.M
)


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode()


def _members(sha, payload, report):
    if payload["metadata"]["date"] not in report.splitlines()[0]:
        raise ValueError(f"Report date mismatch at {sha}")
    sectors = payload["evidence_assessments"]
    if len(sectors) != 11 or any(row["posture"] != "NEUTRAL" for row in sectors):
        raise ValueError(f"Unexpected sector evidence at {sha}")
    rows = payload["constituent_assessments"]
    states = {row["ticker"]: row["posture"] for row in rows}
    if len(rows) != 72 or len(states) != 72:
        raise ValueError(f"Incomplete or duplicate constituent rows at {sha}")
    if sha == OUTAGE:
        # On Oct 5 all 72 names lacked history. No update leaves prior
        # membership in force instead of trading a missing observation.
        if "Constituent Evidence Coverage" not in report or not all(
            row["relative_valuation_status"] == "Insufficient Relative History"
            and row["posture"] == "NEUTRAL" for row in rows
        ):
            raise ValueError(f"Unexpected coverage at {sha}")
        return None
    published = TABLE_ROW.findall(report)
    if len(published) != len(rows) or dict(published) != states:
        raise ValueError(f"Markdown and payload disagree at {sha}")
    return tuple(sorted(ticker for ticker, state in states.items() if state == "WATCH"))


def watch_history() -> list[tuple[datetime, str, tuple[str, ...]]]:
    """Return every usable update, including unchanged snapshots, in commit order."""
    if _git("rev-parse", "--is-shallow-repository").strip() != "false":
        raise ValueError("Constituent replay requires full Git history")
    log = _git("log", "--reverse", "--first-parent", "--format=%H %ct",
               f"{BEFORE_COVERAGE}..{REV}", "--", PAYLOAD, REPORT)
    updates = []
    for line in log.splitlines():
        sha, epoch = line.split()
        payload = json.loads(_git("show", f"{sha}:{PAYLOAD}"))
        members = _members(sha, payload, _git("show", f"{sha}:{REPORT}"))
        if members is not None:
            updates.append((datetime.fromtimestamp(int(epoch), timezone.utc), sha, members))
    return updates
