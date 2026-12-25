"""Fail CI when the daily pipeline lacks fresh data required by the macro skill."""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from config import OBSERVATIONS_DB, SOURCE_HEALTH_CSV
from macro_regime import (
    CORE_PCE_MAX_AGE_DAYS, DFF_MAX_AGE_DAYS, EFFR_MAX_AGE_DAYS,
    FED_ASSETS_MAX_AGE_DAYS, IORB_MAX_AGE_DAYS, NOMINAL_GDP_MAX_AGE_DAYS,
    RRP_MAX_AGE_DAYS, RSTAR_MAX_AGE_DAYS, SOFR_MAX_AGE_DAYS, TGA_MAX_AGE_DAYS,
    observation_availability,
)
from observation_sqlite import read_observations


CORE_SERIES_MAX_AGE_DAYS = {
    "fed_total_assets": FED_ASSETS_MAX_AGE_DAYS,
    "tga_balance": TGA_MAX_AGE_DAYS,
    "reverse_repo": RRP_MAX_AGE_DAYS,
    "nominal_gdp": NOMINAL_GDP_MAX_AGE_DAYS,
    "dff": DFF_MAX_AGE_DAYS,
    "core_pce": CORE_PCE_MAX_AGE_DAYS,
    "rstar": RSTAR_MAX_AGE_DAYS,
}
CORROBORATION_MAX_AGE_DAYS = {
    "effr": EFFR_MAX_AGE_DAYS,
    "iorb": IORB_MAX_AGE_DAYS,
    "sofr": SOFR_MAX_AGE_DAYS,
}
SERIES_LIMITS = {**CORE_SERIES_MAX_AGE_DAYS, **CORROBORATION_MAX_AGE_DAYS}
LIQUIDITY_SERIES = ("fed_total_assets", "tga_balance", "reverse_repo")
LOOKBACK_DAYS = 30
EXPECTED_UNITS = {
    "fed_total_assets": {"millions"},
    "tga_balance": {"millions"},
    "reverse_repo": {"billions"},
    "nominal_gdp": {"billions"},
    "dff": {"percent"},
    "effr": {"percent"},
    "iorb": {"percent"},
    "sofr": {"percent"},
    "core_pce": {"index"},
    "rstar": {"percent"},
}


def validate_observations(
    path: Path,
    today: date | None = None,
    source_health_path: Path | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[str]:
    """Return blocking failures. Corroboration and exclusions are warnings."""
    today = today or date.today()
    if warnings is None:
        warnings = []
    if not path.exists():
        return [f"Missing observations file: {path}"]

    frame = read_observations(path, keys=SERIES_LIMITS)
    required_columns = {"indicator_key", "date", "value"}
    missing_columns = required_columns - set(frame.columns)
    if missing_columns:
        return [f"Observations file missing columns: {', '.join(sorted(missing_columns))}"]

    frame = frame.loc[frame["indicator_key"].isin(SERIES_LIMITS)].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce", utc=True).dt.tz_convert(None)
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["date"])
    frame["available"] = observation_availability(frame)

    errors: list[str] = []
    series_frames: dict[str, pd.DataFrame] = {}
    cutoff_date = pd.Timestamp(today)
    for key, max_age_days in SERIES_LIMITS.items():
        issues = warnings if key in CORROBORATION_MAX_AGE_DAYS else errors
        series = frame.loc[frame["indicator_key"] == key]
        if series["available"].notna().any():
            series = series.dropna(subset=["available"])
        future = (series["date"] > cutoff_date) | (series["available"] > cutoff_date)
        if future.any():
            warnings.append(f"{key}: excluded {int(future.sum())} future observation or vintage rows")
        series = series.loc[~future].sort_values(["date", "available"], kind="stable")
        series = series.drop_duplicates("date", keep="last")
        series_frames[key] = series
        if series.empty:
            issues.append(f"{key}: no observations available by {today}")
            continue

        if series["value"].isna().any() or series["value"].isin([float("inf"), float("-inf")]).any():
            issues.append(f"{key}: a non-finite value is present")
        latest = series.iloc[-1]["date"].date()
        age_days = (today - latest).days
        if age_days > max_age_days:
            issues.append(
                f"{key}: latest observation {latest} is stale "
                f"({age_days} days old; maximum {max_age_days})"
            )

        if key == "nominal_gdp" and (series["value"] <= 0).any():
            errors.append("nominal_gdp: non-positive GDP value is invalid")
        if key == "nominal_gdp":
            mis_scaled = series.loc[
                ~series["value"].between(1_000.0, 1_000_000.0)
            ]
            if not mis_scaled.empty and (series["value"] > 0).all():
                errors.append(
                    "nominal_gdp: value appears mis-scaled for billions "
                    "(expected roughly 1,000 to 1,000,000)"
                )
        if "unit" in series.columns:
            units = {
                str(unit).strip().lower()
                for unit in series["unit"].dropna()
                if str(unit).strip()
            }
            expected = EXPECTED_UNITS.get(key, set())
            if expected and units and not units.issubset(expected):
                issues.append(
                    f"{key}: unexpected source unit(s) {', '.join(sorted(units))}; "
                    f"expected {', '.join(sorted(expected))}"
                )

    if source_health_path is not None:
        health_path = Path(source_health_path)
        if not health_path.exists():
            errors.append(f"source health: missing health file {health_path}")
        else:
            try:
                health = pd.read_csv(health_path, low_memory=False)
            except (OSError, pd.errors.EmptyDataError) as error:
                errors.append(f"source health: could not read health file ({error})")
                health = pd.DataFrame()
            if health.empty or "fetch_key" not in health.columns:
                errors.append("source health: file has no fetch_key records")
            else:
                if "fetch_time" in health.columns:
                    health = health.sort_values("fetch_time", kind="stable")
                latest_health = health.drop_duplicates("fetch_key", keep="last")
                for key in SERIES_LIMITS:
                    issues = warnings if key in CORROBORATION_MAX_AGE_DAYS else errors
                    row = latest_health[latest_health["fetch_key"] == key]
                    if row.empty:
                        issues.append(f"{key}: source health record is missing")
                        continue
                    status = str(row.iloc[-1].get("status", "")).upper()
                    stale = str(row.iloc[-1].get("is_stale", "")).lower() in {"true", "1", "yes"}
                    if status != "CURRENT" or stale:
                        issues.append(
                            f"{key}: source health is not current (status={status or 'UNKNOWN'})"
                        )

    for key in (*LIQUIDITY_SERIES, "dff"):
        series = series_frames.get(key)
        if series is None or series.empty:
            continue
        latest = series.iloc[-1]["date"]
        cutoff = latest - timedelta(days=LOOKBACK_DAYS)
        if series[series["date"] <= cutoff].empty:
            errors.append(
                f"{key}: no observation on or before {cutoff} for the "
                f"{LOOKBACK_DAYS}-day trend calculation"
            )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--observations",
        type=Path,
        default=OBSERVATIONS_DB,
        help="Path to macro observations SQLite database or legacy CSV",
    )
    args = parser.parse_args()

    warnings: list[str] = []
    errors = validate_observations(
        args.observations,
        source_health_path=SOURCE_HEALTH_CSV,
        warnings=warnings,
    )
    for warning in warnings:
        print(f"Warning: {warning}")
    if errors:
        print("Fresh macro data validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Fresh macro data validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
