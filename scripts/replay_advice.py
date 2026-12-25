"""Replay the public workflow through Dec 24, 2026. Run python -m scripts.replay_advice.

Requires full Git history. The portfolio rules below are explicit counterfactuals.
No historical note prescribed a complete portfolio. This never writes to live data.
"""

import argparse
from bisect import bisect_right
from collections import Counter
import csv
from datetime import date, datetime, time, timedelta, timezone
import io
import json
from math import isfinite, prod, sqrt
import re
from statistics import mean

from .fixtures.sector_prices import CSV_PATH, NY, SESSIONS, SYMBOLS
from .replay_regimes import git
from .watch_history import REV, REPORT, watch_history


EDITORIAL = "web/public/llm_analysis.md"
# The dashboard was committed before Pages was set up. Start with its first scheduled report.
LAUNCH = date(2026, 7, 27)
CLOSES = [
    datetime.combine(d, time(13 if d in (date(2026, 11, 27), date(2026, 12, 24)) else 16), NY)
    for d in SESSIONS
]
CALL = re.compile(r"^\|[^|\n]*\((XL[A-Z]+)\)[^|\n]*\|([^|\n]*)\|", re.M)
BUY, SELL = "BUY / ACCUMULATE", "SELL / TRIM"


def read_panel(path=CSV_PATH):
    prices = []
    with path.open(encoding="utf-8") as file:
        for row, day in zip(csv.DictReader(file), SESSIONS, strict=True):
            if row.pop("date") != day.isoformat() or list(row) != SYMBOLS:
                raise ValueError(f"Wrong panel row for {day}")
            values = {ticker: float(level) for ticker, level in row.items()}
            if any(not isfinite(v) or v <= 0 for v in values.values()):
                raise ValueError(f"Bad price for {day}")
            prices.append(values)
    return prices


def history(path):
    # August 3-14 production commits sit on a merge's second parent. Restrict the
    # full ancestry to original publication subjects, excluding branch previews.
    subject = "Publish " if path == EDITORIAL else "Automated daily macro data update"
    log = git("log", "--reverse", "--diff-filter=AM", "--format=%H %ct %s", REV, "--", path)
    for line in log.decode().splitlines():
        sha, stamp, message = line.split(" ", 2)
        when = datetime.fromtimestamp(int(stamp), timezone.utc)
        if message.startswith(subject) and when.astimezone(NY).date() >= LAUNCH:
            yield when, sha, git("show", f"{sha}:{path}").decode()


def schedule(updates, delay, extra_session):
    """Last update available strictly before each close. No trading at the terminal mark."""
    by_session = {}
    for when, sha, data in sorted(updates, key=lambda row: row[0]):
        entry = bisect_right(CLOSES, when + timedelta(minutes=delay)) + int(extra_session)
        if entry < len(CLOSES) - 1:
            by_session[entry] = sha, data
    return by_session


def calls(markdown):
    # Match the current table only. Notable summaries often repeat superseded calls.
    return {t: label.strip("* `") for t, label in CALL.findall(markdown)}


def explicit_targets(updates):
    """Start uninvested. Enter on explicit positives. HOLD and silence preserve holdings."""
    holdings, changes, negatives, previous = set(), {}, [], set()
    for entry, (sha, md) in updates.items():
        actions = calls(md)
        buys = {t for t, action in actions.items() if action == BUY}
        sells = {t for t, action in actions.items() if action == SELL}
        if sells - previous:
            negatives.append((entry, sha, tuple(sorted(sells - previous))))
        previous = sells
        revised = (holdings | buys) - sells
        if revised != holdings:
            changes[entry] = sha, tuple(sorted(revised)) or ("BIL",)
        holdings = revised
    return changes, negatives


def staged_energy(updates):
    """The July editorials asked for staging but did not specify size or cadence."""
    targets = {}
    for i, (sha, md) in updates.items():
        label = calls(md).get("XLE")
        if label == BUY and len(targets) < 3:
            fraction = (len(targets) + 1) / 3
            targets[i] = sha, {"XLE": fraction, "BIL": 1 - fraction} if fraction < 1 else {"XLE": 1.0}
        elif label == SELL:
            raise ValueError(f"Revisit staged energy exit at {sha}")
    return targets


def favored_targets(updates, fallback):
    changes = {}
    for entry, (sha, md) in updates.items():
        section = re.search(r"^#### Favored Sectors\s*(.*?)^#### Preferred", md, re.M | re.S)
        if not section:
            raise ValueError(f"Missing favored section at {sha}")
        members = []
        for row in section[1].strip().splitlines():
            ticker = re.search(r"\((XL[A-Z]+)\)", row)
            if not ticker and row.strip() != "- Cash":
                raise ValueError(f"Unmapped hypothesis at {sha}")
            members.append(ticker[1] if ticker else "BIL")
        if not members:
            if "**Quadrant:** `Situation 0`" not in md:
                raise ValueError(f"Unexpected empty sector list at {sha}")
            if fallback is None:
                continue
            members = [fallback]
        changes[entry] = sha, tuple(sorted(members))
    return changes


def regression(portfolio, market, bills):
    """OLS using simple daily excess returns. Bartlett HAC intercept SE, five lags."""
    x = [m - f for m, f in zip(market, bills, strict=True)]
    y = [p - f for p, f in zip(portfolio, bills, strict=True)]
    n = len(x)
    xm, ym = mean(x), mean(y)
    ss = sum((v - xm) ** 2 for v in x)
    if not ss or n < 3:
        raise ValueError("Insufficient market variation or observations")
    beta = sum((a - xm) * (b - ym) for a, b in zip(x, y)) / ss
    alpha = ym - beta * xm
    # First row of (X'X)^-1 X' multiplied elementwise by OLS residuals.
    h = [(1 / n - xm * (a - xm) / ss) * (b - alpha - beta * a) for a, b in zip(x, y)]
    variance = sum(v*v for v in h)
    for lag in range(1, min(6, n)):
        variance += 2 * (1 - lag / 6) * sum(a*b for a, b in zip(h, h[lag:]))
    radius = 1.96 * sqrt(max(0, variance) * n / (n - 2))
    return dict(beta=beta, alpha_bp_day=alpha * 10000,
                alpha_95_bp_day=[(alpha - radius) * 10000, (alpha + radius) * 10000])


def drawdown(returns):
    peak = wealth = 1.0
    worst = 0.0
    for r in returns:
        wealth *= 1 + r
        peak = max(peak, wealth)
        worst = min(worst, wealth / peak - 1)
    return worst * 100


def simulate(targets, panel, cost_bp, details=False):
    """Set weights at each change in instruction, then let the allocation drift."""
    if not targets:
        raise ValueError("No eligible updates in the sample")
    start = min(targets)
    previous, weights = {}, {}
    trades, daily, net, market, bills, gross = [], [], [], [], [], []
    total_traded = 0
    for i in range(start, len(panel) - 1):
        traded = 0
        if i in targets:
            sha, members = targets[i]
            if not members or len(set(members)) != len(members):
                raise ValueError("Specify distinct holdings or an explicit fallback")
            target = members if isinstance(members, dict) else dict.fromkeys(members, 1 / len(members))
            if any(not isfinite(w) or w <= 0 for w in target.values()) or abs(sum(target.values()) - 1) > 1e-10:
                raise ValueError("Expected a fully invested long-only allocation")
            if target != previous:
                previous = target
                traded = sum(abs(target.get(t, 0) - weights.get(t, 0)) for t in sorted(target.keys() | weights.keys()))
                total_traded += traded
                weights = target
                trades.append(dict(close=SESSIONS[i], commit=sha, weights=weights, traded=traded))
        factors = {t: panel[i+1][t] / panel[i][t] for t in (*weights, "SPY", "BIL")}
        factor = sum(w * factors[t] for t, w in weights.items())
        # Charge each bought or sold dollar at the rebalance, including initial entry.
        gross.append(factor - 1)
        net.append((1 - traded * cost_bp / 10000) * factor - 1)
        market.append(factors["SPY"] - 1)
        bills.append(factors["BIL"] - 1)
        if details:
            daily.append(dict(close=SESSIONS[i], next_close=SESSIONS[i+1], weights=weights,
                              portfolio=net[-1], market=market[-1], bills=bills[-1]))
        weights = {t: w * factors[t] / factor for t, w in weights.items()}

    def cumulative(r):
        return (prod(1 + v for v in r) - 1) * 100

    result = dict(start=SESSIONS[start], end=SESSIONS[len(panel)-1], sessions=len(net),
                  rebalances_incl_entry=len(trades), traded_nav=total_traded,
                  gross_pct=cumulative(gross), net_pct=cumulative(net), spy_pct=cumulative(market),
                  bil_pct=cumulative(bills), excess_pp=cumulative(net) - cumulative(market),
                  drawdown_pct=drawdown(net), spy_drawdown_pct=drawdown(market),
                  **regression(net, market, bills))
    result["horizons"] = {h: dict(end=SESSIONS[start+h], net_pct=cumulative(net[:h]),
                                   spy_pct=cumulative(market[:h])) for h in (21, 63, 126, 252) if h <= len(net)}
    if details:
        result.update(trades=trades, daily=daily)
    return result


def replay(delay=15, extra_session=False, cost_bp=10, details=False):
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("Full history required")
    panel = read_panel()
    sectors = list(csv.DictReader(io.StringIO(git("show", f"{REV}:data/signal_assessments.csv").decode())))
    automated = schedule(history(REPORT), delay, extra_session)
    editorial = schedule(history(EDITORIAL), delay, extra_session)
    screened = schedule(watch_history(), delay, extra_session)
    strategies, reductions = {}, {}
    for source, updates in (("automated", automated), ("editorial", editorial)):
        strategies[source], negatives = explicit_targets(updates)
        # Opportunity cost only. This long basket tracks what the reader would have given up.
        reductions[source] = [
            dict(sha=sha, tickers=tickers, **simulate({i: (sha, tickers)}, panel, 0))
            for i, sha, tickers in negatives
        ]
    strategies["editorial_staged"] = staged_energy(editorial)
    for fallback in (None, "SPY", "BIL"):
        strategies["favored_then_" + (fallback or "hold")] = favored_targets(automated, fallback)
    strategies["constituent_screen"] = {i: (sha, members or ("BIL",)) for i, (sha, members) in screened.items()}
    return dict(revision=REV, delay_minutes=delay, extra_session=extra_session,
                cost_bp=cost_bp, sector_postures=Counter(r["posture"] for r in sectors),
                sector_dates=len({r["signal_date"] for r in sectors}),
                simulations={name: simulate(target, panel, cost_bp, details)
                             for name, target in strategies.items()},
                trimmed_assets_if_retained_gross=reductions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="Include trades, commit IDs and daily return inputs")
    parser.add_argument("--cost-bp", type=float, default=10)
    parser.add_argument("--delay-minutes", type=int, default=15)
    parser.add_argument("--extra-session", action="store_true", help="Defer execution one additional close")
    args = parser.parse_args()
    if not 0 <= args.cost_bp < 5000 or args.delay_minutes < 0:
        parser.error("Costs must be in [0, 5000) bp and delay must be non-negative")
    print(json.dumps(replay(args.delay_minutes, args.extra_session, args.cost_bp, args.details),
                     indent=2, default=str, allow_nan=False))


if __name__ == "__main__":
    main()
