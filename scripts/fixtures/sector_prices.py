"""Reproduce the July 1–December 24, 2026 US ETF and stock outcome panel.

Run this file to verify the snapshot against Yahoo Finance, or pass --write
to replace it after reviewing revisions. The backtest reads the CSV offline.
Each column starts at 100 at the July 1 close. Use ratios for returns only.
The adjustment follows https://help.yahoo.com/kb/SLN28256.html .
Trading dates follow https://www.nyse.com/trade/hours-calendars .
"""

import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import io
import math
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


CSV_PATH = Path(__file__).with_name("sector_adjusted_close_2026.csv")
SYMBOLS = (
    "SPY BIL XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY "
    "ADBE AVGO AXP BKNG CAT CEG CI CVS HON NKE NVDA ORCL VST"
).split()
NY = ZoneInfo("America/New_York")
START, STOP = date(2026, 7, 1), date(2026, 12, 25)
HOLIDAYS = {date(2026, 7, 3), date(2026, 9, 7), date(2026, 11, 26)}
DATES = [START + timedelta(days=i) for i in range((STOP - START).days)]
SESSIONS = [d for d in DATES if d.weekday() < 5 and d not in HOLIDAYS]


def session(timestamp):
    return datetime.fromtimestamp(timestamp, NY).date()


def index_levels(symbol, data):
    if data["meta"]["symbol"] != symbol or data["meta"]["currency"] != "USD":
        raise ValueError(f"Unexpected market for {symbol}")
    if [session(t) for t in data["timestamp"]] != SESSIONS:
        raise ValueError(f"Missing, duplicate or unexpected session for {symbol}")
    close = data["indicators"]["quote"][0]["close"]
    adjusted = data["indicators"]["adjclose"][0]["adjclose"]
    for prices in (close, adjusted):
        if len(prices) != len(SESSIONS) or not all(p and p > 0 and math.isfinite(p) for p in prices):
            raise ValueError(f"Incomplete closes for {symbol}")
    events = data.get("events", {})
    dividends = {session(e["date"]): e["amount"] for e in events.get("dividends", {}).values()}
    expected = {"ADBE": 0, "BIL": 7}.get(symbol, 2)
    if (set(events) - {"dividends"} or len(dividends) != expected
            or not dividends.keys() <= set(SESSIONS)
            or not all(v > 0 and math.isfinite(v) for v in dividends.values())):
        raise ValueError(f"Review corporate actions for {symbol}")

    # Reconstruct Yahoo's ex-dividend adjustment from mill closes to avoid
    # last-bit changes when later distributions rescale historical prices.
    # BIL's July 1 distribution belongs to holders before the initial close.
    levels = [100.0]
    for i, day in enumerate(SESSIONS[1:], start=1):
        factor = round(close[i], 3) / (round(close[i - 1], 3) - dividends.get(day, 0))
        if abs(factor - adjusted[i] / adjusted[i - 1]) > 1e-6:  # 0.01 bp
            raise ValueError(f"Adjustment mismatch for {symbol} on {day}")
        levels.append(levels[-1] * factor)
    return [f"{level:.8f}" for level in levels]


def fetch(client, symbol):
    response = client.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={
            "period1": int(datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp()),
            "period2": int(datetime(2026, 12, 25, tzinfo=timezone.utc).timestamp()),
            "events": "div,splits,capitalGains",
            "interval": "1d",
            "includeAdjustedClose": "true",
        },
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=20,
    )
    response.raise_for_status()
    return index_levels(symbol, response.json()["chart"]["result"][0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the frozen CSV")
    args = parser.parse_args()
    with requests.Session() as client:
        columns = [fetch(client, symbol) for symbol in SYMBOLS]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["date", *SYMBOLS])
    writer.writerows(zip(SESSIONS, *columns, strict=True))
    content = buffer.getvalue()
    if args.write:
        CSV_PATH.write_text(content, encoding="utf-8")
    elif CSV_PATH.read_text(encoding="utf-8") != content:
        raise SystemExit("The source has changed. Review revisions before replacing the snapshot.")
    print(f"Verified {len(SYMBOLS)} symbols across {len(SESSIONS)} complete US sessions.")


if __name__ == "__main__":
    main()
