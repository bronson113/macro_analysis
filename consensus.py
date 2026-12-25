"""Pure interpretation of market-consensus survey observations.

The survey is an optional forward-looking overlay.  It describes the
expected policy rate and Fed balance-sheet path, but it never determines
whether the current macro quadrant is actionable.
"""

from __future__ import annotations

import io
import math
import re
from typing import Any, Iterable, Mapping, Optional
from urllib.parse import urljoin, urlsplit

import pandas as pd
import requests

from config import NYFED_SME_SOURCE


CONSENSUS_MIN_HORIZON_MONTHS = 3
CONSENSUS_MAX_HORIZON_MONTHS = 9
CONSENSUS_TARGET_HORIZON_MONTHS = 6
CONSENSUS_MAX_AGE_DAYS = 120
CONSENSUS_POLICY_THRESHOLD_PP = 0.10
CONSENSUS_BALANCE_SHEET_THRESHOLD_PCT = 0.5

POLICY = "FED_FUNDS_RATE"
ASSETS = "FED_BALANCE_SHEET_ASSETS"


def _timestamp(value: Any) -> Optional[pd.Timestamp]:
    """Parse a date as a timezone-naive timestamp, or return ``None``."""

    try:
        parsed = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if pd.isna(parsed):
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.tz_convert(None)
    return parsed


def _finite_float(value: Any) -> Optional[float]:
    """Return a finite numeric value without accepting missing values."""

    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


def _horizon_months(value: Any) -> Optional[int]:
    """Normalize a survey horizon while retaining support for numeric strings."""

    numeric = _finite_float(value)
    if numeric is None:
        return None
    if not float(numeric).is_integer():
        return None
    return int(numeric)


def _row_horizon_months(
    row: Mapping[str, Any],
    survey_date: pd.Timestamp,
    target_date: Optional[pd.Timestamp],
    horizon_column: Any,
) -> Optional[int]:
    """Normalize canonical, textual, and official-workbook horizons."""
    direct = _horizon_months(row.get(horizon_column)) if horizon_column is not None else None
    if direct is not None:
        return direct
    raw = str(row.get(horizon_column) or "") if horizon_column is not None else ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*months?", raw, flags=re.IGNORECASE)
    if match:
        return _horizon_months(match.group(1))
    if target_date is None or target_date < survey_date:
        return None
    months = (target_date - survey_date).days / 30.4375
    return round(months)


def _empty_result(as_of: pd.Timestamp) -> dict[str, Any]:
    return {
        "as_of": as_of,
        "quality": "UNAVAILABLE",
        "reasons": [],
        "blocks_quadrant": False,
        "survey_date": None,
        "selected_survey_date": None,
        "reference_date": None,
        "survey_reference_date": None,
        "publication_date": None,
        "target_date": None,
        "selected_target_date": None,
        "horizon_months": None,
        "selected_horizon_months": None,
        "survey_age_days": None,
        "publication_age_days": None,
        "policy_quality": "UNAVAILABLE",
        "balance_sheet_quality": "UNAVAILABLE",
        "policy_basis": None,
        "expected_policy_rate": None,
        "expected_target_midpoint": None,
        "expected_dff": None,
        "expected_fed_assets": None,
        "current_dff": None,
        "current_fed_assets": None,
        "policy_change_pp": None,
        "balance_sheet_change_pct": None,
        "policy_direction": None,
        "balance_sheet_direction": None,
        "metric": None,
        "unit": None,
        "source_url": None,
        "parsing_status": None,
        "provider": None,
        "metrics": [],
        "excluded_metrics": [],
    }


def _direction_from_policy_delta(delta: float) -> str:
    threshold = CONSENSUS_POLICY_THRESHOLD_PP
    if delta < -threshold or math.isclose(delta, -threshold, rel_tol=0.0, abs_tol=1e-12):
        return "EASING"
    if delta > threshold or math.isclose(delta, threshold, rel_tol=0.0, abs_tol=1e-12):
        return "TIGHTENING"
    return "STABLE"


def _direction_from_balance_sheet_delta(delta_pct: float) -> str:
    threshold = CONSENSUS_BALANCE_SHEET_THRESHOLD_PCT
    if delta_pct < -threshold or math.isclose(
        delta_pct, -threshold, rel_tol=0.0, abs_tol=1e-12
    ):
        return "CONTRACTING"
    if delta_pct > threshold or math.isclose(
        delta_pct, threshold, rel_tol=0.0, abs_tol=1e-12
    ):
        return "EXPANDING"
    return "STABLE"


def _records_as_dicts(records: Optional[Iterable[Mapping[str, Any]]]) -> list[Mapping[str, Any]]:
    if records is None:
        return []
    if isinstance(records, pd.DataFrame):
        return records.to_dict("records")
    try:
        return [record for record in records if isinstance(record, Mapping)]
    except TypeError:
        return []


def _is_official_workbook(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    return (
        parsed.hostname in {"newyorkfed.org", "www.newyorkfed.org"}
        and parsed.path.lower().endswith(".xlsx")
    )


def _horizon_rank(metric: Mapping[str, Any]) -> tuple[int, int]:
    months = metric["horizon_months"]
    return abs(months - CONSENSUS_TARGET_HORIZON_MONTHS), months


def _eligible(months: int) -> bool:
    return CONSENSUS_MIN_HORIZON_MONTHS <= months <= CONSENSUS_MAX_HORIZON_MONTHS


def _metric_rows(record: Mapping[str, Any], survey_date: pd.Timestamp) -> Iterable[dict[str, Any]]:
    """Read both normalized records and the original paired CSV format.

    Older workbook rows stored the *policy* horizon at the top level even
    when asset targets differed. Never apply it to a nested metric.
    """
    official = _is_official_workbook(record.get("source_url"))
    metrics = _records_as_dicts(record.get("metrics"))
    if not metrics and not official:
        # Canonical single-horizon rows are also accepted by direct callers.
        metrics = [
            {"metric": key, "value": record.get(field), "unit": unit,
             "target_date": record.get("target_date"), "horizon_months": record.get("horizon_months")}
            for key, field, unit in (
                (POLICY, "expected_dff", "percent"),
                (ASSETS, "expected_fed_assets", "billions_usd"),
            )
        ]

    for item in metrics:
        key = item.get("metric")
        if key not in (POLICY, ASSETS) or item.get("parsing_status", "OK") != "OK":
            continue
        horizon = _horizon_months(item.get("horizon_months"))
        value = _finite_float(item.get("value"))
        if horizon is None or value is None or (key == ASSETS and value <= 0):
            continue
        unit = "percent" if key == POLICY else "billions_usd"
        if item.get("unit") not in (None, unit):
            continue
        target = _timestamp(item.get("target_date"))
        if target is None:
            if official or item.get("target_date") is not None or not _eligible(horizon):
                continue
            target = survey_date + pd.DateOffset(months=horizon)

        metric = {
            "metric": key, "horizon_months": horizon, "target_date": target,
            "value": value, "unit": unit,
            "source_url": item.get("source_url") or record.get("source_url"),
            "parsing_status": "OK",
        }
        if item.get("period"):
            metric["period"] = item["period"]
        if key == POLICY:
            # Legacy NY Fed sheets recorded Excel fractions with no unit.
            if official and item.get("unit") is None and abs(value) <= 1:
                metric["value"] = value * 100
            metric["basis"] = item.get("basis") or ("TARGET_MIDPOINT" if official else "DFF")
            if metric["basis"] not in ("TARGET_MIDPOINT", "DFF"):
                continue
        yield metric


def _latest_survey(
    records: Optional[Iterable[Mapping[str, Any]]], analysis_date: pd.Timestamp
) -> Optional[tuple[pd.Timestamp, pd.Timestamp, Optional[str], list[dict[str, Any]]]]:
    """Choose the latest released survey, then its latest visible revision."""
    vintages: dict[tuple[pd.Timestamp, pd.Timestamp], list[dict[str, Any]]] = {}
    providers = {}
    for record in _records_as_dicts(records):
        survey = _timestamp(record.get("survey_date") or record.get("reference_date")
                            or record.get("survey_reference_date"))
        raw_publication = record.get("publication_date") or record.get("release_date")
        published = _timestamp(raw_publication)
        if survey is None or record.get("parsing_status", "OK") != "OK":
            continue
        if _is_official_workbook(record.get("source_url")):
            # A questionnaire date cannot establish results availability.
            if published is None or published <= survey:
                continue
        elif published is None:
            if raw_publication is not None:
                continue
            published = survey
        if survey <= published <= analysis_date:
            items = list(_metric_rows(record, survey))
            if items:
                key = (survey, published)
                vintages.setdefault(key, []).extend(items)
                providers[key] = record.get("provider")

    if not vintages:
        return None
    survey, published = max(vintages)
    items = vintages[survey, published]
    # Reprocessing a paired legacy row in normalized units can change the
    # CSV representation without changing the underlying survey release.
    for key in sorted(vintages, reverse=True)[1:]:
        if key[0] != survey or vintages[key] != items:
            break
        published = key[1]
    return survey, published, providers[survey, published], items


def interpret_consensus(
    records: Optional[Iterable[Mapping[str, Any]]],
    current_dff: Any,
    current_fed_assets: Any,
    as_of: Any,
) -> dict[str, Any]:
    """Compare two independent paths within the latest released survey.

    Neither path can change the quadrant. Missing targets never borrow a
    different horizon, another metric's date, or an older survey's forecast.
    """
    analysis_date = _timestamp(as_of)
    result = _empty_result(analysis_date if analysis_date is not None else pd.NaT)
    reasons = result["reasons"]
    if analysis_date is None:
        reasons.append("Invalid analysis date")
        return result

    latest = _latest_survey(records, analysis_date)
    if latest is None:
        reasons.append("No survey results available on or before the analysis date")
        return result

    survey, published, provider, items = latest
    age = (analysis_date.normalize() - survey.normalize()).days
    stale = age > CONSENSUS_MAX_AGE_DAYS
    result.update(
        survey_date=survey, selected_survey_date=survey, reference_date=survey,
        survey_reference_date=survey, publication_date=published, survey_age_days=age,
        publication_age_days=(analysis_date.normalize() - published.normalize()).days,
        current_dff=_finite_float(current_dff), current_fed_assets=_finite_float(current_fed_assets),
        source_url=items[0].get("source_url"), parsing_status="OK", provider=provider,
    )
    if stale:
        reasons.append(f"Survey is stale ({age} days since reference date, maximum {CONSENSUS_MAX_AGE_DAYS})")

    selected = {}
    for item in items:
        key = item["metric"]
        horizon = item["horizon_months"]
        if not _eligible(horizon) or (not stale and item["target_date"] <= analysis_date):
            reason = (f"{horizon}-month horizon outside 3–9 months" if not _eligible(horizon)
                      else "target has elapsed")
            result["excluded_metrics"].append({**item, "reason": reason})
            reasons.append(f"{'Policy' if key == POLICY else 'Fed assets'} excluded ({reason})")
            continue
        if key not in selected or _horizon_rank(item) < _horizon_rank(selected[key]):
            selected[key] = item

    policy = selected.get(POLICY)
    assets = selected.get(ASSETS)
    result["metrics"] = [item for item in (policy, assets) if item]
    # Preserve the original summary fields for single-horizon clients.
    primary = policy or assets
    if primary:
        result.update(
            target_date=primary["target_date"], selected_target_date=primary["target_date"],
            horizon_months=primary["horizon_months"], selected_horizon_months=primary["horizon_months"],
            metric=f"{POLICY}_AND_{ASSETS}" if policy and assets else primary["metric"],
            unit="percent_and_billions_usd" if policy and assets else primary["unit"],
            source_url=primary["source_url"],
        )

    current_rate = result["current_dff"]
    current_assets = result["current_fed_assets"]
    if not policy:
        reasons.append("No eligible policy median")
    elif stale:
        result["policy_quality"] = "STALE"
    elif current_rate is None:
        reasons.append("Current DFF is unavailable")
    else:
        value = policy["value"]
        delta = value - current_rate
        result.update(
            policy_quality="OK", policy_basis=policy["basis"], expected_policy_rate=value,
            policy_change_pp=round(delta, 3), policy_direction=_direction_from_policy_delta(delta),
        )
        if policy["basis"] == "TARGET_MIDPOINT":
            result["expected_target_midpoint"] = value
            reasons.append("The survey target midpoint versus current DFF is a proxy comparison")
        else:
            result["expected_dff"] = value

    if not assets:
        reasons.append("No eligible Fed assets median")
    elif stale:
        result["balance_sheet_quality"] = "STALE"
    elif current_assets is None or current_assets <= 0:
        reasons.append("Current Fed assets are unavailable or non-positive")
    else:
        value = assets["value"]
        delta_pct = 100.0 * (value - current_assets) / current_assets
        result.update(
            balance_sheet_quality="OK", expected_fed_assets=value,
            balance_sheet_change_pct=round(delta_pct, 3),
            balance_sheet_direction=_direction_from_balance_sheet_delta(delta_pct),
        )

    if stale:
        result["quality"] = "STALE"
    else:
        statuses = (result["policy_quality"], result["balance_sheet_quality"])
        result["quality"] = ("UNAVAILABLE", "PARTIAL", "OK")[statuses.count("OK")]
    return result


def _column_lookup(frame: pd.DataFrame) -> dict[str, Any]:
    """Map normalized column names to their original labels."""
    lookup: dict[str, Any] = {}
    for column in frame.columns:
        name = str(column).strip().lower().replace("-", "_").replace(" ", "_")
        lookup[name] = column
    return lookup


def parse_sme_frame(
    frame: pd.DataFrame,
    *,
    source_url: str,
    provider: str = "NY Fed Survey of Market Expectations",
    available_from: Any = None,
) -> list[dict[str, Any]]:
    """Normalize an SME fixture or workbook sheet at the storage boundary.

    Keep the nearest target per metric and vintage. If every horizon for a
    metric falls outside the supported window, retain its nearest raw row
    for audit but leave the corresponding projection unavailable.
    """
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("SME data contains no rows")
    lookup = _column_lookup(frame)

    def column(*names: str) -> Any:
        for name in names:
            if name in lookup:
                return lookup[name]
        return None

    survey_col = column(
        "survey_date",
        "survey_release_date",
        "reference_date",
        "survey_reference_date",
        "date",
    )
    publication_col = column(
        "publication_date",
        "release_date",
        "published_date",
    )
    # The official workbook's survey_release_date is the question distribution
    # date. It does not tell us when the completed results became public.
    workbook_layout = column("survey_release_date") is not None or _is_official_workbook(source_url)
    observed_availability = _timestamp(available_from)
    period_col = column("horizon")
    target_col = column("target_date", "horizon_date")
    horizon_col = column("horizon_months", "horizon", "months_ahead")
    metric_col = column("metric", "measure", "series")
    median_col = column(
        "median_value",
        "median",
        "value",
        "expected_value",
        "aggregation_value",
    )
    unit_col = column("unit", "units")
    dff_col = column("expected_dff", "expected_fed_funds_rate", "expected_policy_rate")
    assets_col = column("expected_fed_assets", "expected_balance_sheet_assets")
    subject_col = column("subject", "subject_group", "theme")
    aggregation_col = column("aggregation", "statistic")
    panel_col = column("panel_type", "panel")
    if survey_col is None or horizon_col is None:
        raise ValueError("SME data is missing survey reference date or horizon")

    grouped: dict[tuple[pd.Timestamp, pd.Timestamp], dict[str, dict[str, Any]]] = {}
    for _, row in frame.iterrows():
        survey_date = _timestamp(row.get(survey_col))
        publication_date = _timestamp(row.get(publication_col)) if publication_col else None
        if workbook_layout:
            if publication_date is None or (survey_date is not None and publication_date <= survey_date):
                publication_date = observed_availability
            if survey_date is not None and publication_date is not None and publication_date <= survey_date:
                continue
        elif publication_date is None and not publication_col:
            publication_date = survey_date
        target_date = _timestamp(row.get(target_col)) if target_col else None
        if survey_date is None or publication_date is None:
            continue
        horizon = _row_horizon_months(row, survey_date, target_date, horizon_col)
        if horizon is None:
            continue
        if target_date is None:
            if workbook_layout or target_col or not _eligible(horizon):
                continue
            target_date = survey_date + pd.DateOffset(months=horizon)
        metric = str(row.get(metric_col) or "").strip().upper()
        metric = metric.replace(" ", "_").replace("-", "_")
        subject = str(row.get(subject_col) or "").strip().lower() if subject_col else ""
        aggregation = str(row.get(aggregation_col) or "").strip().lower() if aggregation_col else ""
        panel = str(row.get(panel_col) or "").strip().lower() if panel_col else ""
        if panel and panel != "combined":
            continue
        median_value = _finite_float(row.get(median_col)) if median_col else None
        expected_rate = _finite_float(row.get(dff_col)) if dff_col else None
        expected_assets = _finite_float(row.get(assets_col)) if assets_col else None
        if aggregation and aggregation not in {"pctl50", "median"}:
            continue
        basis = "TARGET_MIDPOINT" if subject == "fed_funds_target_range" else "DFF"
        if expected_rate is None and subject in {"fed_funds_target_range", "fed_funds"} and median_value is not None:
            # The official workbook stores percentage rates as Excel fractions.
            expected_rate = median_value * 100 if abs(median_value) <= 1 else median_value
        elif expected_rate is None and metric in {POLICY, "DFF"}:
            expected_rate = median_value
        if expected_assets is None and (subject in {"fed_assets_total_assets", "fed_assets"}
                                        or metric == ASSETS):
            expected_assets = median_value

        for key, value in ((POLICY, expected_rate), (ASSETS, expected_assets)):
            if value is None or (key == ASSETS and value <= 0):
                continue
            unit = "percent" if key == POLICY else "billions_usd"
            if unit_col and pd.notna(row.get(unit_col)) and row[unit_col] not in {unit, "percent_and_billions_usd"}:
                continue
            item = {
                "metric": key, "value": value, "unit": unit,
                "target_date": target_date, "horizon_months": horizon,
                "source_url": source_url, "parsing_status": "OK",
            }
            if key == POLICY:
                item["basis"] = basis
            if period_col and re.fullmatch(r"\d{4} Q[1-4]", str(row.get(period_col))):
                item["period"] = row[period_col]
            selected = grouped.setdefault((survey_date, publication_date), {})
            if key not in selected or _horizon_rank(item) < _horizon_rank(selected[key]):
                selected[key] = item

    if not grouped:
        raise ValueError("SME data contains no supported policy or balance-sheet metrics")

    records = []
    for (survey_date, publication_date), nearest in grouped.items():
        # Any in-window horizon is necessarily closer to six than an
        # out-of-window one. Gate each winner before exposing its value.
        selected = {key: item for key, item in nearest.items() if _eligible(item["horizon_months"])}
        policy, assets = selected.get(POLICY), selected.get(ASSETS)
        primary = policy or assets or next(iter(nearest.values()))
        basis = policy["basis"] if policy else None
        records.append({
            "survey_date": survey_date,
            "survey_reference_date": survey_date,
            "publication_date": publication_date,
            "target_date": primary["target_date"],
            "horizon_months": primary["horizon_months"],
            "expected_dff": policy["value"] if basis == "DFF" else None,
            "expected_target_midpoint": policy["value"] if basis == "TARGET_MIDPOINT" else None,
            "policy_basis": basis,
            "expected_policy_rate": policy["value"] if policy else None,
            "expected_fed_assets": assets["value"] if assets else None,
            "metric": f"{POLICY}_AND_{ASSETS}" if policy and assets else primary["metric"],
            "unit": "percent_and_billions_usd" if policy and assets else primary["unit"],
            "source_url": source_url,
            "parsing_status": "OK",
            "provider": provider,
            "metrics": list(nearest.values()),
        })
    return records


class NewYorkFedSMEProvider:
    """Fetch the official NY Fed SME data file behind its landing page."""

    def __init__(
        self,
        *,
        source: Optional[Mapping[str, Any]] = None,
        data_url: Optional[str] = None,
        fetch_bytes: Optional[Any] = None,
        read_excel: Optional[Any] = None,
        timeout: int = 20,
    ):
        self.source = dict(source or NYFED_SME_SOURCE)
        self.data_url = data_url
        self.fetch_bytes = fetch_bytes or self._fetch_bytes
        self.read_excel = read_excel or pd.read_excel
        self.timeout = timeout

    def _fetch_bytes(self, url: str) -> bytes:
        response = requests.get(url, timeout=self.timeout)
        response.raise_for_status()
        return response.content

    @staticmethod
    def _discover_data_url(landing_url: str, content: bytes) -> Optional[str]:
        text = content.decode("utf-8", errors="ignore")
        match = re.search(r"href=[\"']([^\"']+(?:data|Data)\.xlsx)[\"']", text)
        return urljoin(landing_url, match.group(1)) if match else None

    def get_records(self, as_of: Any = None) -> list[dict[str, Any]]:
        landing_url = str(self.source["url"])
        data_url = self.data_url
        if data_url is None:
            landing = self.fetch_bytes(landing_url)
            data_url = self._discover_data_url(landing_url, landing)
            if data_url is None:
                raise ValueError("NY Fed SME landing page did not expose a supported data file")
        content = self.fetch_bytes(data_url)
        # Reports are date-granular. If we only know when we fetched the file,
        # allow it from the next UTC day, not from midnight before the fetch.
        available_from = pd.Timestamp.now(tz="UTC").normalize() + pd.Timedelta(days=1)
        frame = self.read_excel(io.BytesIO(content), sheet_name=0, header=0)
        records = parse_sme_frame(
            frame,
            source_url=data_url,
            available_from=available_from,
        )
        if as_of is None:
            return records
        analysis_date = _timestamp(as_of)
        if analysis_date is None:
            return []
        return [record for record in records if record["publication_date"] <= analysis_date]


__all__ = [
    "CONSENSUS_BALANCE_SHEET_THRESHOLD_PCT",
    "CONSENSUS_MAX_AGE_DAYS",
    "CONSENSUS_MAX_HORIZON_MONTHS",
    "CONSENSUS_MIN_HORIZON_MONTHS",
    "CONSENSUS_POLICY_THRESHOLD_PP",
    "CONSENSUS_TARGET_HORIZON_MONTHS",
    "NewYorkFedSMEProvider",
    "interpret_consensus",
    "parse_sme_frame",
]
