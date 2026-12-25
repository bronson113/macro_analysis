"""Render research-oriented macro reports and semantic notable-item state."""

import csv
import json
import os
import re
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from math import isfinite
from pathlib import Path
from tabulate import tabulate
from typing import Dict, Any, Iterable, Optional, List
from config import OUTPUT_DIR
from storage import MacroStorage
from analyzer import MacroAnalyzer
from macro_regime import CORE_SERIES_MAX_AGE_DAYS
from news_analyzer import source_in_scope
from source_health import SourceHealth


def fmt_num(val: Optional[float], fmt_spec: str = ":,.2f", suffix: str = "", prefix: str = "", default: str = "N/A") -> str:
    """Safely formats a numerical value with optional prefix/suffix or returns default if None."""
    if val is None or isinstance(val, bool):
        return default
    try:
        if not isfinite(val):
            return default
        format_str = "{" + fmt_spec + "}"
        return prefix + format_str.format(val) + suffix
    except Exception:
        return default


def md_cell(value: Any) -> str:
    """Escapes text for safe use inside Markdown table cells."""
    if value is None:
        return ""
    return str(value).replace("|", "\\|").replace("\n", " ")


RESEARCH_DISCLOSURE = (
    "Deterministic outputs are research heuristics, not trade instructions or a "
    "validated strategy. WATCH and AVOID indicate research priority only."
)

# These questions are limited to the interpretation of a withheld quadrant.
# They never enter the level classifier, sector scoring or notable-item state.
_NEUTRAL_QUESTIONS = {
    ("NEUTRAL", "SCARCE"): (
        "Is funding pressure reaching corporate borrowers? Persistent pressure in five-day "
        "funding spreads alongside wider high-yield OAS would support that reading. "
        "If funding spreads ease after month-end or holidays and credit spreads hold steady, "
        "calendar effects are a more plausible explanation."
    ),
    ("NEUTRAL", "ABUNDANT"): (
        "Is the high reserve proxy translating into easier credit? Trace changes in Fed assets, "
        "the Treasury account and overnight reverse repos. A sustained rise in the proxy alongside "
        "narrower credit spreads would support that view. A temporary Treasury drawdown "
        "alongside wider spreads would weaken it."
    ),
    ("NEUTRAL", "NEUTRAL"): (
        "Is demand weakening despite neutral policy and liquidity? Wider credit spreads "
        "alongside rising unemployment claims would support that concern. Narrower spreads "
        "and steady hiring would weaken it."
    ),
    ("RESTRICTIVE", "NEUTRAL"): (
        "Are higher refinancing costs straining borrowers? Compare new debt yields with the "
        "coupons on maturing debt. Higher replacement costs and falling interest coverage "
        "would support that concern. Stable coverage and lower issuance costs would weaken it."
    ),
    ("ACCOMMODATIVE", "NEUTRAL"): (
        "Is easier policy reaching businesses and supporting hiring? Falling borrowing costs "
        "and steady payroll growth would support that view. Wider credit spreads alongside "
        "rising unemployment claims would weaken it."
    ),
}


@dataclass(frozen=True)
class NotableItem:
    """A rendered notable item with semantic state used for comparison."""

    key: str
    fingerprint: str
    body: str

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)


def _as_notable_item(value: Any) -> Optional[NotableItem]:
    if isinstance(value, NotableItem):
        return value
    if not isinstance(value, dict):
        return None
    key = value.get("key")
    fingerprint = value.get("fingerprint")
    body = value.get("body")
    if not all(isinstance(item, str) for item in (key, fingerprint, body)):
        return None
    return NotableItem(key=key, fingerprint=fingerprint, body=body)


def apply_notable_change_labels(
    current_items: Iterable[NotableItem], previous_items: Iterable[Any]
) -> List[str]:
    """Label semantic notable-item changes while always rendering current bodies."""
    current_items = list(current_items)
    previous_by_key = {}
    previous_order = []
    for value in previous_items:
        item = _as_notable_item(value)
        if item is None or item.key in previous_by_key:
            continue
        previous_by_key[item.key] = item
        previous_order.append(item)

    if not previous_by_key:
        return [item.body for item in current_items]

    labeled = []
    current_keys = set()
    for item in current_items:
        current_keys.add(item.key)
        previous = previous_by_key.get(item.key)
        if previous is None:
            labeled.append(f"**New:** {item.body}")
        elif previous.fingerprint == item.fingerprint:
            labeled.append(f"**Unchanged:** {item.body}")
        else:
            labeled.append(f"**Changed:** {item.body} Previously: {previous.body}")

    for item in previous_order:
        if item.key not in current_keys:
            labeled.append(f"**Removed:** {item.body}")
    return labeled


def _atomic_write_text(path: Path, content: str) -> None:
    """Replace a report artifact without exposing a partially-written file."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as temp_file:
        temp_file.write(content)
        temp_name = temp_file.name
    os.replace(temp_name, path)


class MacroReporter:
    def __init__(self, storage: Optional[MacroStorage] = None, analyzer: Optional[MacroAnalyzer] = None, output_dir: Optional[Path] = None, verbose: bool = True):
        self.storage = storage or MacroStorage()
        self.analyzer = analyzer or MacroAnalyzer(self.storage)
        self.output_dir = Path(output_dir) if output_dir is not None else OUTPUT_DIR
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.verbose = verbose

    @staticmethod
    def _score_bucket(score: Any) -> str:
        try:
            score = float(score)
        except (TypeError, ValueError):
            return "unknown"
        if score <= -6:
            return "strongly_negative"
        if score <= -2:
            return "negative"
        if score < 2:
            return "mixed"
        if score < 6:
            return "positive"
        return "strongly_positive"

    @staticmethod
    def _finite_float(value: Any) -> Optional[float]:
        """Return a finite float, excluding booleans and malformed values."""
        if isinstance(value, bool):
            return None
        try:
            result = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return result if isfinite(result) else None

    @classmethod
    def _usable_sector_assessments(cls, assessments: Any) -> List[Dict[str, Any]]:
        """Return copied, normalized assessments that meet the report contract."""
        if not isinstance(assessments, list):
            return []

        usable = []
        for input_index, assessment in enumerate(assessments):
            if not isinstance(assessment, dict):
                continue
            sector_group = assessment.get("sector_group")
            if not isinstance(sector_group, str) or not sector_group.strip():
                continue

            score = cls._finite_float(assessment.get("score"))
            score_range = assessment.get("score_range")
            if not isinstance(score_range, (list, tuple)) or len(score_range) != 2:
                continue
            low = cls._finite_float(score_range[0])
            high = cls._finite_float(score_range[1])
            coverage = cls._finite_float(assessment.get("coverage_pct"))
            if (
                score is None
                or low is None
                or high is None
                or low > high
                or coverage is None
                or not 0.0 <= coverage <= 100.0
            ):
                continue

            normalized = dict(assessment)
            normalized["score"] = score
            normalized["score_range"] = [low, high]
            normalized["coverage_pct"] = coverage
            posture = assessment.get("posture")
            normalized["posture"] = str(posture or "NEUTRAL").strip().upper()
            normalized["_input_index"] = input_index
            usable.append(normalized)
        return usable

    @staticmethod
    def _missing_reason(item: Any) -> Optional[str]:
        """Return a non-empty missing reason from a string or factor dictionary."""
        if isinstance(item, str):
            reason = item.strip()
            return reason or None
        if not isinstance(item, dict):
            return None
        for key in ("missing_reason", "explanation"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    @classmethod
    def _missing_items(cls, assessment: Dict[str, Any]) -> List[Any]:
        """Return candidate missing-evidence records without trusting their shape."""
        missing = assessment.get("missing_evidence")
        if isinstance(missing, (list, tuple)):
            items = list(missing)
        elif missing is None:
            items = []
        else:
            items = [missing]
        if items:
            return items

        factors = assessment.get("factors")
        if not isinstance(factors, (list, tuple)):
            return []
        return [
            factor
            for factor in factors
            if isinstance(factor, dict)
            and str(factor.get("quality", "")).lower() != "current"
        ]

    @classmethod
    def _dominant_missing_reason(
        cls, assessments: Iterable[Dict[str, Any]]
    ) -> tuple[Optional[str], int, int]:
        """Return the most common missing reason and its assessment coverage."""
        counts = Counter()
        first_seen = {}
        assessment_count = 0
        for assessment_count, assessment in enumerate(assessments, start=1):
            reasons = []
            seen_reasons = set()
            for item in cls._missing_items(assessment):
                reason = cls._missing_reason(item)
                if reason and reason not in seen_reasons:
                    seen_reasons.add(reason)
                    reasons.append(reason)
            for reason in reasons:
                if reason not in first_seen:
                    first_seen[reason] = len(first_seen)
                counts[reason] += 1

        if not counts:
            return None, 0, assessment_count
        reason = min(
            counts,
            key=lambda value: (-counts[value], first_seen[value]),
        )
        return reason, counts[reason], assessment_count

    @classmethod
    def _format_leading_factors(cls, assessment: Dict[str, Any]) -> str:
        """Format at most two current non-zero factors by weighted contribution."""
        if "factors" in assessment:
            factors = assessment.get("factors")
            if isinstance(factors, dict):
                factors = [factors]
            elif not isinstance(factors, (list, tuple)):
                factors = []
        else:
            factors = []
            for key in ("positive_factors", "negative_factors"):
                values = assessment.get(key)
                if isinstance(values, dict):
                    values = [values]
                if isinstance(values, (list, tuple)):
                    factors.extend(values)

        candidates = []
        for factor_index, factor in enumerate(factors):
            if not isinstance(factor, dict) or factor.get("quality") != "current":
                continue
            contribution = cls._finite_float(factor.get("contribution"))
            weight = cls._finite_float(factor.get("weight"))
            if contribution is None or weight is None or weight <= 0 or contribution == 0:
                continue
            weighted = contribution * weight
            if not isfinite(weighted):
                continue
            candidates.append((abs(weighted), factor_index, factor, weighted))

        candidates.sort(key=lambda item: (-item[0], item[1]))
        labels = {
            "macro_quadrant": "Macro quadrant",
            "liquidity": "Reserve liquidity",
            "credit": "High-yield credit spread",
            "valuation_percentile": "Valuation percentile",
            "real_yield": "10Y real yield",
            "housing": "Housing growth",
            "data_quality": "Data quality",
        }
        formatted = []
        ignored_units = {"regime", "quality", "unknown"}
        for _, _, factor, weighted in candidates[:2]:
            factor_id = factor.get("factor_id")
            if isinstance(factor_id, str) and factor_id.strip():
                label = labels.get(factor_id, factor_id.replace("_", " ").title())
            else:
                label = "Observed factor"
            label = md_cell(label)

            observed_value = factor.get("observed_value")
            has_value = observed_value is not None and str(observed_value) != ""
            value_text = md_cell(observed_value) if has_value else ""
            unit = factor.get("unit")
            unit_text = ""
            if has_value:
                if unit == "percent":
                    unit_text = "%"
                elif unit == "percent_yoy":
                    unit_text = "% YoY"
                elif unit is not None and str(unit).strip().lower() not in ignored_units:
                    unit_text = f" {md_cell(str(unit).strip())}"

            observed_text = f"{value_text}{unit_text}" if has_value else ""
            prefix = f"{label}: {observed_text}" if observed_text else label
            detail = f"{prefix} ({weighted:+.1f}"
            observed_at = factor.get("observed_at")
            if observed_at is not None and str(observed_at).strip():
                detail += f"; {md_cell(observed_at)}"
            formatted.append(detail + ")")

        return " · ".join(formatted) or "No differentiating observed factor"

    @classmethod
    def _primary_missing_reason(cls, assessment: Dict[str, Any]) -> str:
        """Return the highest-weight missing reason for one assessment."""
        candidates = []
        for item_index, item in enumerate(cls._missing_items(assessment)):
            reason = cls._missing_reason(item)
            if not reason:
                if isinstance(item, dict):
                    factor_id = item.get("factor_id")
                    if isinstance(factor_id, str) and factor_id.strip():
                        reason = factor_id.replace("_", " ").title()
            if not reason:
                continue
            weight = cls._finite_float(item.get("weight")) if isinstance(item, dict) else None
            candidates.append((-(weight if weight is not None and weight > 0 else 0.0), item_index, reason))
        if not candidates:
            return "None identified"
        candidates.sort(key=lambda item: (item[0], item[1]))
        return candidates[0][2]

    @classmethod
    def _sector_evidence_section(cls, assessments: Any) -> str:
        """Render a gated, selective sector evidence ranking section."""
        usable = cls._usable_sector_assessments(assessments)
        unique_by_group = {}
        for assessment in usable:
            unique_by_group.setdefault(assessment["sector_group"], assessment)
        usable = list(unique_by_group.values())
        if len(usable) >= 2:
            scores = [assessment["score"] for assessment in usable]
            score_spread = max(scores) - min(scores)
            score_spread_text = f"{score_spread:.1f}"
        else:
            score_spread = None
            score_spread_text = "Unavailable"

        has_directional_posture = any(
            assessment["posture"] in {"WATCH", "AVOID"} for assessment in usable
        )
        meaningfully_differentiated = (
            has_directional_posture
            and score_spread is not None
            and score_spread >= 4.0
        )
        if not meaningfully_differentiated:
            reason, reason_count, assessment_count = cls._dominant_missing_reason(usable)
            missing_text = ""
            coverage = [assessment["coverage_pct"] for assessment in usable]
            coverage_text = (
                f"{min(coverage):.1f}% to {max(coverage):.1f}%" if coverage else "Unavailable"
            )
            if reason:
                missing_text = (
                    f"\n- Dominant missing input: {md_cell(reason)} "
                    f"(`{reason_count}` of `{assessment_count}` sectors)"
                )
            return (
                "## 5. Sector Evidence Coverage\n\n"
                "No meaningful sector differentiation from current evidence.\n\n"
                f"- Usable assessments: `{len(usable)}`\n"
                f"- Factor coverage: `{coverage_text}`\n"
                f"- Score spread: `{score_spread_text}`"
                f"{' points' if score_spread is not None else ''}"
                f"{missing_text}\n"
            )

        unique_assessments = usable
        stronger_candidates = sorted(
            unique_assessments,
            key=lambda assessment: (-assessment["score"], assessment["_input_index"]),
        )
        weaker_candidates = sorted(
            unique_assessments,
            key=lambda assessment: (assessment["score"], assessment["_input_index"]),
        )

        # Choose the largest pair of capped, strictly separated score extremes.
        # Searching the stronger count is necessary when a tie occupies the
        # potential boundary: those tied groups must not spill onto the weaker
        # side merely to fill its remaining row capacity.
        max_stronger = min(3, len(unique_assessments) - 1)
        best_partition = None
        for stronger_count in range(1, max_stronger + 1):
            stronger_candidate_set = stronger_candidates[:stronger_count]
            stronger_groups = {
                assessment["sector_group"] for assessment in stronger_candidate_set
            }
            stronger_boundary = stronger_candidate_set[-1]["score"]
            weaker_pool = [
                assessment
                for assessment in weaker_candidates
                if assessment["sector_group"] not in stronger_groups
                and assessment["score"] < stronger_boundary
            ]
            weaker_candidate_set = weaker_pool[:3]
            partition_key = (
                len(stronger_candidate_set) + len(weaker_candidate_set),
                len(stronger_candidate_set),
            )
            if best_partition is None or partition_key > best_partition[0]:
                best_partition = (
                    partition_key,
                    stronger_candidate_set,
                    weaker_candidate_set,
                )

        _, stronger, weaker = best_partition
        selected_groups = {
            assessment["sector_group"] for assessment in stronger + weaker
        }
        score_counts = Counter(assessment["score"] for assessment in unique_assessments)

        def boundary_overflow(candidates, selected):
            if not selected:
                return 0
            boundary = selected[-1]["score"]
            selected_side_groups = {
                assessment["sector_group"] for assessment in selected
            }
            return sum(
                1
                for candidate in candidates
                if candidate["score"] == boundary
                and candidate["sector_group"] not in selected_side_groups
                and candidate["sector_group"] not in selected_groups
            )

        stronger_overflow = boundary_overflow(stronger_candidates, stronger)
        weaker_overflow = boundary_overflow(weaker_candidates, weaker)

        rows = []
        for side, selected in (("Stronger evidence", stronger), ("Weaker evidence", weaker)):
            for assessment in selected:
                tied = " (tied)" if score_counts[assessment["score"]] > 1 else ""
                score_text = md_cell(f"{assessment['score']:+.1f}")
                coverage_text = md_cell(f"{assessment['coverage_pct']:.1f}%")
                rows.append(
                    f"| {side}{tied} | {md_cell(assessment.get('sector_group'))} | "
                    f"{md_cell(assessment.get('instrument') or 'N/A')} | "
                    f"`{md_cell(assessment.get('posture') or 'NEUTRAL')}` | "
                    f"`{score_text}` | "
                    f"`{coverage_text}` | "
                    f"{cls._format_leading_factors(assessment)} | "
                    f"{md_cell(cls._primary_missing_reason(assessment))} |"
                )

        overflow_lines = []
        if stronger_overflow:
            overflow_lines.append(
                f"- Additional sectors tied at this score: `{stronger_overflow}` (stronger side)"
            )
        if weaker_overflow:
            overflow_lines.append(
                f"- Additional sectors tied at this score: `{weaker_overflow}` (weaker side)"
            )
        overflow_text = "\n".join(overflow_lines)
        if overflow_text:
            overflow_text = f"\n\n{overflow_text}"

        return (
            "## 5. Sector Evidence Ranking\n\n"
            "| Relative evidence | Sector / Group | Instrument | Posture | Score | Coverage | "
            "Leading observed factors | Primary missing input |\n"
            "| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |\n"
            + "\n".join(rows)
            + overflow_text
            + "\n\nThis ordering is relative research evidence, not an allocation recommendation; "
            "the score is not a forecast return.\n"
        )

    @classmethod
    def _constituent_evidence_section(cls, assessments: Any) -> str:
        """Collapse non-differentiated constituent evidence to a coverage note."""
        if not isinstance(assessments, list) or not assessments:
            return ""

        constituent_assessments = [
            assessment for assessment in assessments if isinstance(assessment, dict)
        ]
        if not constituent_assessments:
            return ""

        differentiated = [
            item for item in constituent_assessments
            if str(item.get("posture") or "").strip().upper() in {"WATCH", "AVOID"}
        ]

        if not differentiated:
            reason, reason_count, assessment_count = cls._dominant_missing_reason(
                constituent_assessments
            )
            reason_text = md_cell(reason or "None identified")
            return (
                "## 6. Constituent Evidence Coverage\n\n"
                f"Constituents evaluated: `{assessment_count}`\n\n"
                "Based on the available evidence, no company-level differentiation is supported yet.\n\n"
                f"- Dominant missing input: {reason_text} "
                f"(`{reason_count}` of `{assessment_count}` constituents)\n"
            )

        constituent_rows = []
        for assessment in differentiated:
            constituent_rows.append(
                f"| `{md_cell(assessment.get('ticker', ''))}` | "
                f"{md_cell(assessment.get('group', ''))} | "
                f"{md_cell(assessment.get('relative_valuation_status', ''))} | "
                f"`{md_cell(assessment.get('posture', ''))}` | "
                f"{cls._factor_descriptions(assessment.get('evidence'))} | "
                f"{cls._factor_descriptions(assessment.get('missing_evidence'))} |"
            )
        constituent_table_md = "\n".join(constituent_rows)
        return f"""
## 6. Constituent Evidence Assessments

Showing {len(differentiated)} of {len(constituent_assessments)} companies with a distinct research posture. A discount to a historical peer relationship alone cannot establish a current discount to peers. Review earnings, leverage and structural risks separately.

| Ticker | Peer Cohort | Relative Valuation Status | Research Posture | Evidence | Missing Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
{constituent_table_md}
"""

    def _load_previous_notable_items(self, today_str: str) -> List[NotableItem]:
        """Load the newest dated semantic notable-state sidecar before today."""
        candidates = []
        for path in self.output_dir.glob("notable_state_*.json"):
            match = re.fullmatch(r"notable_state_(\d{4}-\d{2}-\d{2})\.json", path.name)
            if match and match.group(1) < today_str:
                candidates.append((match.group(1), path))
        if not candidates:
            return []
        _, path = max(candidates)
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(loaded, list):
            return []
        # Pre-evidence reports may have directional news notables.  Do not repeat
        # those retired fields as a "Removed" item in new report output.
        return [
            item
            for value in loaded
            if (item := _as_notable_item(value)) and not item.key.startswith("news:")
        ]

    def _write_notable_state(self, today_str: str, items: Iterable[NotableItem]) -> None:
        content = json.dumps([item.to_dict() for item in items], indent=2) + "\n"
        _atomic_write_text(self.output_dir / f"notable_state_{today_str}.json", content)
        _atomic_write_text(self.output_dir / "latest_notable_state.json", content)

    def _build_notable_items(self, analysis: Dict[str, Any]) -> List[NotableItem]:
        """Build rendered notables from stable structured fields, not prior prose."""
        macro_sit = analysis.get("macro_situation", {})
        assessments = analysis.get("evidence_assessments", [])
        market_details = analysis.get("market_details", {})
        items = []

        if macro_sit:
            name = md_cell(macro_sit.get("name", "N/A"))
            rates = md_cell(macro_sit.get("rates_label", "N/A"))
            liquidity = md_cell(macro_sit.get("bs_label", "N/A"))
            quality = md_cell(macro_sit.get("quality", "N/A"))
            description = md_cell(macro_sit.get("description", ""))
            body = f"**Macro:** Active quadrant is `{name}` ({rates}; {liquidity}). {description}".strip()
            if macro_sit.get("situation_id") == 0:
                body = "**Macro:** Situation 0. The level test withheld a quadrant."
            items.append(NotableItem(
                key="macro:regime",
                fingerprint=f"macro:regime|{name}|{rates}|{liquidity}|{quality}",
                body=body,
            ))

        material_assessments = [
            item
            for item in self._usable_sector_assessments(assessments)
            if item["posture"] in {"WATCH", "AVOID"}
        ]
        for assessment in material_assessments[:3]:
            sector = md_cell(assessment.get("sector_group", "Unknown sector"))
            posture = md_cell(assessment.get("posture", "NEUTRAL"))
            score = fmt_num(assessment.get("score"), ":.2f")
            score_range = assessment.get("score_range")
            if not isinstance(score_range, (list, tuple)):
                score_range = [None, None]
            low = fmt_num(score_range[0] if len(score_range) > 0 else None, ":.2f")
            high = fmt_num(score_range[1] if len(score_range) > 1 else None, ":.2f")
            coverage = fmt_num(assessment.get("coverage_pct"), ":.1f", "%")
            key = f"evidence:{sector.lower()}"
            items.append(NotableItem(
                key=key,
                fingerprint=f"{key}|{posture}|{self._score_bucket(assessment.get('score'))}",
                body=(f"**Evidence:** {sector} has `{posture}` research posture "
                      f"(score `{score}`, range `{low}` to `{high}`, coverage `{coverage}`)."),
            ))

        fg_value = market_details.get("cnn_fear_greed_index")
        fg_rating = market_details.get("cnn_fear_greed_rating")
        if fg_value is not None and fg_rating in {"Extreme Fear", "Extreme Greed"}:
            fg_display = fmt_num(fg_value, ":.2f")
            signal = md_cell(market_details.get("cnn_fear_greed_signal", ""))
            items.append(NotableItem(
                key="sentiment:cnn_fear_greed",
                fingerprint=f"sentiment:cnn_fear_greed|{fg_rating}",
                body=f"**Sentiment:** CNN Fear & Greed Index is `{fg_display}` (`{md_cell(fg_rating)}`). {signal}".strip(),
            ))

        shiller_pe = market_details.get("shiller_pe")
        shiller_rating = market_details.get("shiller_pe_rating")
        if shiller_pe is not None and shiller_rating in {"Expensive", "Very Expensive"}:
            shiller_display = fmt_num(shiller_pe, ":.2f")
            signal = md_cell(market_details.get("shiller_pe_signal", ""))
            items.append(NotableItem(
                key="valuation:shiller_pe",
                fingerprint=f"valuation:shiller_pe|{shiller_rating}",
                body=f"**Valuation:** Shiller PE Ratio is `{shiller_display}` (`{md_cell(shiller_rating)}`). {signal}".strip(),
            ))

        if not items:
            items.append(NotableItem(
                key="summary:none",
                fingerprint="summary:none",
                body="No notable macro, evidence, or context changes met the reporting threshold.",
            ))
        return items

    def _build_notable_summary_md(
        self, current_items: Iterable[NotableItem], previous_items: Iterable[NotableItem]
    ) -> str:
        labeled = apply_notable_change_labels(current_items, previous_items)
        return "## Notable Summary\n\n" + "\n".join(f"- {item}" for item in labeled) + "\n"

    @staticmethod
    def _factor_descriptions(items: Iterable[Any]) -> str:
        """Format factor explanations defensively for compact Markdown table cells."""
        if not isinstance(items, (list, tuple)):
            return "—"
        descriptions = []
        for item in items or []:
            if isinstance(item, dict):
                description = item.get("missing_reason") or item.get("explanation")
            else:
                description = item
            if description:
                descriptions.append(md_cell(description))
        return " ".join(descriptions) or "—"

    @staticmethod
    def _first_value(*values: Any) -> Any:
        """Return the first present value, retaining meaningful zero values."""
        for value in values:
            if value is not None and value != "":
                return value
        return None

    @staticmethod
    def _date_value(value: Any) -> str:
        """Render a structured observation date without leaking repr details."""
        if value is None or value == "":
            return "N/A"
        try:
            return value.strftime("%Y-%m-%d")
        except AttributeError:
            text = str(value)
            return text.split("T", 1)[0].split(" ", 1)[0]

    @staticmethod
    def _list_value(value: Any) -> List[Any]:
        return list(value) if isinstance(value, (list, tuple, set)) else []

    def _structured_regime(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize current and legacy analysis payloads at the report boundary."""
        regime = analysis.get("macro_regime")
        regime = dict(regime) if isinstance(regime, dict) else {}
        policy = regime.get("policy")
        if not isinstance(policy, dict) or not policy:
            policy = regime.get("policy_details")
        if not isinstance(policy, dict) or not policy:
            policy = analysis.get("policy_details")
        policy = dict(policy) if isinstance(policy, dict) else {}

        liquidity = regime.get("liquidity")
        if not isinstance(liquidity, dict) or not liquidity:
            liquidity = regime.get("liquidity_details")
        if not isinstance(liquidity, dict) or not liquidity:
            liquidity = analysis.get("liquidity_details")
        liquidity = dict(liquidity) if isinstance(liquidity, dict) else {}

        quadrant = regime.get("quadrant")
        if not isinstance(quadrant, dict) or not quadrant:
            quadrant = analysis.get("macro_situation")
        quadrant = dict(quadrant) if isinstance(quadrant, dict) else {}

        current_state = regime.get("current_state")
        if not isinstance(current_state, dict):
            current_state = analysis.get("current_state")
        current_state = dict(current_state) if isinstance(current_state, dict) else {}

        momentum = regime.get("momentum")
        if not isinstance(momentum, dict):
            momentum = analysis.get("momentum")
        momentum = dict(momentum) if isinstance(momentum, dict) else {}

        consensus = regime.get("consensus")
        if not isinstance(consensus, dict):
            consensus = analysis.get("consensus")
        consensus = dict(consensus) if isinstance(consensus, dict) else {}

        data_quality = regime.get("data_quality")
        if not isinstance(data_quality, dict):
            data_quality = analysis.get("data_quality")
        data_quality = dict(data_quality) if isinstance(data_quality, dict) else {}

        # The analyzer already publishes these aliases, but this fallback
        # keeps reports useful for legacy snapshot and test fixtures.
        policy.setdefault("state", self._first_value(
            current_state.get("policy_state"), current_state.get("policy")
        ))
        liquidity.setdefault("state", self._first_value(
            current_state.get("liquidity_state"), current_state.get("liquidity")
        ))
        quadrant.setdefault("situation_id", current_state.get("situation_id"))
        regime.update({
            "policy": policy,
            "liquidity": liquidity,
            "quadrant": quadrant,
            "current_state": current_state,
            "momentum": momentum,
            "consensus": consensus,
            "data_quality": data_quality,
        })
        return regime

    def _source_health(self, analysis: Dict[str, Any]) -> Dict[str, SourceHealth]:
        """Use only fetches known by the report day. Never quote provider errors verbatim."""
        as_of = self._date_value(analysis.get("summary", {}).get("date"))
        latest = {}

        def collect(records):
            for row in records:
                if not isinstance(row, dict):
                    continue
                item = SourceHealth.from_mapping(row)
                if not item.fetch_key or not item.fetch_time or item.fetch_time[:10] > as_of:
                    continue
                if not source_in_scope(item.fetch_key, as_of):
                    continue
                previous = latest.get(item.fetch_key)
                if previous is None or previous.fetch_time <= item.fetch_time:
                    latest[item.fetch_key] = item

        if isinstance(analysis.get("source_health"), list):
            collect(analysis["source_health"])
        elif getattr(self.storage, "source_health_csv", None):
            try:
                with open(self.storage.source_health_csv, encoding="utf-8", newline="") as ledger:
                    collect(csv.DictReader(ledger))
            except (OSError, ValueError, OverflowError, csv.Error):
                return {}
        return latest

    @staticmethod
    def _source_failures(health: Dict[str, SourceHealth]) -> Dict[str, SourceHealth]:
        return {
            key: row for key, row in health.items()
            if row.is_stale or row.status.upper() != "CURRENT"
        }

    def _momentum_markdown(self, regime: Dict[str, Any]) -> str:
        momentum = regime["momentum"]
        rows = [
            "## Momentum\n",
            "Changes use the last reading on or before each calendar cutoff. "
            "They do not change the quadrant. One pp is one percentage point.\n",
            "| Measure | Window | Direction | Change | Prior date | Prior value |",
            "| :--- | ---: | :--- | ---: | :--- | ---: |",
        ]
        for axis, label, unit, prior_unit in (
            ("policy", "Policy gap", " pp", " pp"),
            ("liquidity", "Reserve liquidity / GDP", " pp of GDP", "% of GDP"),
        ):
            measurement = regime[axis]
            overlay = momentum.get(axis)
            if not isinstance(overlay, dict):
                overlay = {}
            for horizon in ("30d", "90d"):
                def read(suffix):
                    key = horizon + suffix
                    return self._first_value(
                        overlay.get(key), measurement.get(f"momentum_{key}"),
                        momentum.get(f"{axis}_{key}"),
                    )

                change = fmt_num(read("_value"), ":+.3f", unit, default="UNAVAILABLE")
                prior = fmt_num(read("_prior_value"), ":.3f", prior_unit, default="UNAVAILABLE")
                direction = read("") if change != "UNAVAILABLE" else None
                rows.append(
                    f"| {label} | {horizon} | {md_cell(direction or 'UNAVAILABLE')} | "
                    f"{change} | {self._date_value(read('_date'))} | {prior} |"
                )
        return "\n".join(rows)

    def _consensus_markdown(self, consensus: Dict[str, Any]) -> str:
        quality = consensus.get("quality") or "UNAVAILABLE"
        survey_date = self._first_value(
            consensus.get("survey_reference_date"), consensus.get("reference_date"),
            consensus.get("selected_survey_date"), consensus.get("survey_date"),
        )
        metrics = {
            item.get("metric"): item for item in self._list_value(consensus.get("metrics"))
            if isinstance(item, dict)
        }
        policy_rate = self._first_value(
            consensus.get("expected_policy_rate"), consensus.get("expected_dff")
        )
        midpoint = consensus.get("policy_basis") == "TARGET_MIDPOINT"

        def projection(axis, label, name, value):
            metric = metrics.get(name, {})
            # Older payloads sometimes combined a short-dated assets estimate with
            # a valid policy path. Never borrow one metric's horizon for another.
            horizon = self._finite_float(metric.get("horizon_months"))
            target = metric.get("period") or metric.get("target_date")
            if not metrics:
                horizon = self._finite_float(self._first_value(
                    consensus.get("horizon_months"), consensus.get("selected_horizon_months")
                ))
                target = self._first_value(consensus.get("target_date"), consensus.get("selected_target_date"))
            status = consensus.get(axis + "_quality", quality)
            direction = self._first_value(consensus.get(axis + "_direction"), consensus.get(axis))
            if status == "STALE":
                return f"- **{label}** STALE"
            if (status not in {"OK", "PARTIAL"} or not direction or not target
                    or horizon is None or not 3 <= horizon <= 9 or value == "N/A"):
                return f"- **{label}** UNAVAILABLE"
            display_target = metric.get("period") or self._date_value(target)
            return f"- **{label}** {md_cell(direction)} · {value} · {md_cell(display_target)} ({horizon:g} months)"

        rows = [
            "## Market Consensus\n",
            "The New York Fed survey is a separate outlook. The balance-sheet projection "
            "covers Fed assets alone and excludes the Treasury account and overnight reverse repos.\n",
            projection("policy", "Policy consensus", "FED_FUNDS_RATE", fmt_num(policy_rate, ":.3f", "%")),
            projection("balance_sheet", "Fed balance-sheet consensus", "FED_BALANCE_SHEET_ASSETS",
                       fmt_num(consensus.get("expected_fed_assets"), ":,.2f", "B", "$")),
        ]
        reasons = self._list_value(consensus.get("reasons"))
        if midpoint and not any("midpoint" in str(reason).lower() for reason in reasons):
            rows.append("- The survey uses the target rate or range midpoint. Its comparison with current DFF is approximate.")
        if survey_date is not None:
            rows.append(
                f"- Survey dated {self._date_value(survey_date)} · results available "
                f"{self._date_value(consensus.get('publication_date'))} · {md_cell(quality)}"
            )
        if consensus.get("metric"):
            rows.append(
                f"- `{md_cell(consensus['metric'])}` · {md_cell(consensus.get('unit') or 'unit unavailable')} "
                f"· parsing {md_cell(consensus.get('parsing_status') or 'UNAVAILABLE')}"
            )
        source = consensus.get("source_url")
        if isinstance(source, str) and source.startswith("https://"):
            rows.append(f"- [Survey source]({source})")
        rows.extend(f"- {reason}" for reason in dict.fromkeys(md_cell(reason) for reason in reasons))
        return "\n".join(rows)

    def _quality_markdown(self, regime, health):
        quality = regime["data_quality"]
        policy = regime["policy"]
        liquidity = regime["liquidity"]
        overall = self._first_value(
            quality.get("quality"), quality.get("overall"), regime["quadrant"].get("quality"), "UNAVAILABLE"
        )
        rows = [
            "## Data Quality\n",
            f"**{md_cell(overall)}** · Policy {md_cell(policy.get('quality') or 'UNAVAILABLE')} "
            f"· Liquidity {md_cell(liquidity.get('quality') or 'UNAVAILABLE')}\n",
        ]
        reasons = []
        for source, fields in (
            (quality, ("reasons", "policy_reasons", "liquidity_reasons", "actionability_reasons", "missing_inputs", "conflicts")),
            (regime, ("missing_inputs", "conflicts")),
            (policy, ("reasons",)),
            (liquidity, ("reasons",)),
        ):
            for key in fields:
                reasons.extend(md_cell(item) for item in self._list_value(source.get(key)) if item)
        for reason in dict.fromkeys(reasons):
            if reason in {"EFFR_IORB", "SOFR_IORB"} and any(reason.replace("_", "-") in text for text in reasons):
                continue
            rows.append(f"- {reason}")
        ages = quality.get("input_ages") or quality.get("ages")
        if isinstance(ages, dict):
            labels = {
                "dff": "DFF", "core_pce": "core PCE", "rstar": "r-star",
                "fed_assets": "Fed assets", "tga": "TGA", "rrp": "aligned ON RRP",
                "nominal_gdp": "nominal GDP", "effr": "EFFR", "iorb": "IORB", "sofr": "SOFR",
            }
            readings = [
                f"{md_cell(labels.get(key, key))} {md_cell(value)}d"
                for key, value in ages.items() if value is not None
            ]
            if readings:
                rows.append("- **Input ages** · " + ", ".join(readings))
        dates = self._list_value(liquidity.get("corroboration_dates"))
        if len(dates) == 5:
            rows.append(
                f"- **Five-day funding averages** ({self._date_value(dates[0])} to {self._date_value(dates[-1])}) "
                f"· EFFR − IORB {fmt_num(liquidity.get('effr_iorb_spread_bp'), ':+.1f', ' bp')} "
                f"· SOFR − IORB {fmt_num(liquidity.get('sofr_iorb_spread_bp'), ':+.1f', ' bp')}"
            )
        else:
            rows.append("- **Five-day funding averages** UNAVAILABLE")
        unverified = []
        for label, measurement in (("Policy", policy), ("Liquidity", liquidity)):
            if measurement.get("history_vintage_status") == "UNVERIFIED":
                unverified.append(label.lower())
            excluded = measurement.get("future_rows_excluded")
            if isinstance(excluded, dict) and any(excluded.values()):
                counts = ", ".join(f"{md_cell(k)} ({md_cell(n)})" for k, n in excluded.items() if n)
                rows.append(f"- {label} excluded future observations for {counts}.")
        if unverified:
            rows.append(
                "- Original release vintages are unverified for "
                + " and ".join(unverified) + ". Historical comparisons may include revisions."
            )
        if not health:
            rows.append("- Source fetch history is unavailable.")
        for key, item in self._source_failures(health).items():
            status = "STALE" if item.is_stale else item.status
            rows.append(
                f"- **{md_cell(key)}** {md_cell(status)} · {md_cell(item.source)} "
                f"· last observation {self._date_value(item.observation_time)} "
                f"· {md_cell(item.error_category or item.status)}"
            )
        return "\n".join(rows)

    @classmethod
    def _neutral_question(cls, regime, health):
        """Require usable raw levels even if the matrix withheld the quadrant for neutrality."""
        quality = regime["data_quality"]
        quadrant = regime["quadrant"]
        liquidity = regime["liquidity"]
        if cls._source_failures(health).keys() & CORE_SERIES_MAX_AGE_DAYS.keys():
            return None
        for axis in ("policy", "liquidity"):
            raw = regime[axis].get("quality")
            if raw not in ("OK", "PARTIAL") or quality.get(f"{axis}_quality", raw) not in ("OK", "PARTIAL"):
                return None

        # The matrix can mark a neutral pair INSUFFICIENT_DATA even when
        # both measured inputs are OK. A conflict still takes precedence.
        neutral_only = quadrant.get("withheld_for_neutrality_only")
        if neutral_only is False:
            return None
        for status in (regime.get("quality"), quadrant.get("quality"), quality.get("quality"),
                       quality.get("overall"), quality.get("actionability_quality")):
            if status == "INSUFFICIENT_DATA" and neutral_only is True:
                continue
            if status not in (None, "OK", "PARTIAL"):
                return None
        flags = {
            str(flag) for source in (regime, quadrant, quality, liquidity)
            for flag in cls._list_value(source.get("conflicts"))
        }
        flags.update(str(flag) for flag in cls._list_value(liquidity.get("pressure_flags")))
        for flag in ("EFFR_IORB", "SOFR_IORB"):
            if liquidity.get(flag.lower() + "_pressure"):
                flags.add(flag)
        if len(flags) > 1 or flags - {"EFFR_IORB", "SOFR_IORB"}:
            return None
        return _NEUTRAL_QUESTIONS.get((str(regime["policy"].get("state")), str(liquidity.get("state"))))

    def _regime_sections_markdown(self, analysis: Dict[str, Any], health=None) -> str:
        """Render the five decision groups from structured regime measurements."""
        regime = self._structured_regime(analysis)
        policy = regime["policy"]
        liquidity = regime["liquidity"]
        quadrant = regime["quadrant"]
        policy_state = policy.get("state") or "UNAVAILABLE"
        liquidity_state = liquidity.get("state") or "UNAVAILABLE"
        situation_id = self._first_value(quadrant.get("situation_id"), "UNAVAILABLE")
        name = re.sub(r"^SITUATION \d+:\s*", "", str(quadrant.get("name") or ""))

        def sample(measurement):
            start = self._first_value(measurement.get("history_start"), measurement.get("history_sample_start"))
            end = self._first_value(measurement.get("history_end"), measurement.get("history_sample_end"))
            count = self._first_value(measurement.get("history_count"), measurement.get("history_sample_count"))
            return f"{self._date_value(start)} to {self._date_value(end)} · {md_cell(count if count is not None else 'N/A')} readings"

        def observed(measurement, key):
            dates = measurement.get("dates") or {}
            return self._date_value(self._first_value(measurement.get(f"{key}_date"), dates.get(key)))

        def billions(key):
            millions = self._finite_float(self._first_value(
                liquidity.get(key + "_millions"), liquidity.get(key + "_value"), liquidity.get(key)
            ))
            return fmt_num(millions / 1000 if millions is not None else None, ":,.3f", "B", "$")

        gap = self._first_value(policy.get("policy_gap"), policy.get("policy_gap_pct"))
        real_rate = self._first_value(policy.get("real_policy_rate"), policy.get("real_policy_rate_pct"))
        rstar = self._first_value(policy.get("rstar_value"), policy.get("rstar"), policy.get("neutral_real_rate"))
        dff = self._first_value(policy.get("dff_value"), policy.get("dff"))
        pce = self._first_value(policy.get("core_pce_yoy_pct"), policy.get("core_pce_yoy"))
        pct_gdp = self._first_value(liquidity.get("normalized_liquidity_pct_gdp"), liquidity.get("normalized_liquidity"))
        percentile = self._first_value(liquidity.get("current_percentile"), liquidity.get("liquidity_percentile"))
        p40 = self._first_value(liquidity.get("historical_p40"), liquidity.get("threshold_40"))
        p60 = self._first_value(liquidity.get("historical_p60"), liquidity.get("threshold_60"))
        rrp = self._first_value(liquidity.get("rrp_billions"), liquidity.get("rrp_value"), liquidity.get("rrp"))
        gdp = self._first_value(liquidity.get("nominal_gdp_billions"), liquidity.get("nominal_gdp_value"), liquidity.get("nominal_gdp"))

        current = f"""## Current State

**Situation {md_cell(situation_id)}** {md_cell(name)}

### Policy level · {md_cell(policy_state)}

The effective fed funds rate less core PCE inflation gives a real policy rate of **{fmt_num(real_rate, ':+.3f', '%')}**. Subtracting the estimated neutral real rate gives a gap of **{fmt_num(gap, ':+.3f', ' pp')}**. The neutral band runs from −0.50 to +0.50 percentage points, inclusive.

| Policy input | Value | Observation |
| :--- | ---: | :--- |
| Effective fed funds (DFF) | {fmt_num(dff, ':.3f', '%')} | {observed(policy, 'dff')} |
| Core PCE, year over year | {fmt_num(pce, ':.3f', '%')} | {observed(policy, 'core_pce')} |
| Neutral real rate (HLW r-star) | {fmt_num(rstar, ':+.3f', '%')} | {observed(policy, 'rstar')} |

Historical real-rate percentile {fmt_num(policy.get('historical_percentile'), ':.1f')} · {sample(policy)}. The percentile provides context only.

### Reserve Liquidity Level · {md_cell(liquidity_state)}

The aligned weekly proxy is **{fmt_num(liquidity.get('reserve_liquidity_billions'), ':,.3f', 'B', '$')}** or **{fmt_num(pct_gdp, ':.3f', '% of GDP')}** · percentile **{fmt_num(percentile, ':.1f')}**.

| Liquidity input | Value | Observation |
| :--- | ---: | :--- |
| Fed assets | {billions('fed_assets')} | {observed(liquidity, 'fed_assets')} |
| Less Treasury General Account | {billions('tga')} | {observed(liquidity, 'tga')} |
| Less overnight reverse repos | {fmt_num(rrp, ':,.3f', 'B', '$')} | {observed(liquidity, 'rrp')} |
| Nominal GDP | {fmt_num(gdp, ':,.3f', 'B', '$')} | {observed(liquidity, 'nominal_gdp')} |

P40 **{fmt_num(p40, ':.3f', '%')}** · Median **{fmt_num(liquidity.get('historical_median'), ':.3f', '%')}** · P60 **{fmt_num(p60, ':.3f', '%')}** of GDP. Liquidity is scarce at or below P40 and abundant at or above P60.

Weekly sample · {sample(liquidity)}."""

        interpretation = quadrant.get("description") or "No structured interpretation is available."
        if situation_id == 0:
            neutral = []
            if policy_state == "NEUTRAL":
                neutral.append("The policy gap is within the neutral band.")
            if liquidity_state == "NEUTRAL":
                neutral.append("Liquidity lies between the 40th and 60th percentiles.")
            if neutral:
                interpretation = " ".join(neutral) + " Both levels must be outside their neutral bands to select a quadrant."
        checks = {
            1: "Check whether hiring and high-yield credit support demand.",
            2: "Check real yields, the dollar and debt burdens before drawing a defensive sector conclusion.",
            3: "Check credit losses, deposit costs and funding pressure before interpreting bank margins.",
            4: "Check Fed assets, the Treasury account and reverse repos separately. Confirm any cyclical hypothesis against inflation, commodities and credit.",
        }
        risk = checks.get(situation_id, "Recheck both levels and funding pressure after the next release.")
        if health is None:
            health = self._source_health(analysis)
        question = self._neutral_question(regime, health) if situation_id == 0 else None
        follow_up = f"\n\n**Research question** · {question}" if question else f" {risk}"
        return "\n\n".join((
            current,
            self._momentum_markdown(regime),
            self._consensus_markdown(regime["consensus"]),
            f"## Interpretation\n\n{md_cell(interpretation)}{follow_up}",
            self._quality_markdown(regime, health),
        )) + "\n"

    def print_terminal_dashboard(self, analysis: Dict[str, Any]):
        """Prints a clean, institutional-grade ASCII dashboard to terminal."""
        summary = analysis["summary"]
        liq = analysis["liquidity_details"]
        policy = analysis.get("policy_details", {})
        yc = analysis["yield_curve_details"]
        credit = analysis["credit_details"]
        mkt = analysis["market_details"]
        macro = analysis["macro_details"]
        news_events = analysis.get("news_events", [])
        valuations = analysis.get("sector_valuations", [])
        ai_ecosystem = analysis.get("ai_ecosystem", [])
        evidence_assessments = analysis.get("evidence_assessments", [])
        constituent_assessments = analysis.get("constituent_assessments", [])
        macro_sit = analysis.get("macro_situation", {})

        print("\n" + "=" * 100)
        print(f"   DEFIANT GATEKEEPER 4-QUADRANT MACRO, SECTOR DISPERSION & TAX-AWARE DASHBOARD")
        print(f"                     Date: {summary.get('date', 'N/A')}")
        print("=" * 100)

        # Keep the console and Markdown surfaces on the same structured,
        # decision-order view of the level regime.
        print(self._regime_sections_markdown(analysis))

        # Check for data staleness
        is_stale = False
        try:
            latest_obs = self.storage.get_latest_observation('treasury_10y')
            if latest_obs and latest_obs.get('updated_at'):
                last_up = datetime.fromisoformat(latest_obs['updated_at'])
                if (datetime.now() - last_up).total_seconds() > 48 * 3600:
                    is_stale = True
        except Exception:
            pass

        if is_stale:
            print("\n" + "!" * 100)
            print("!!! WARNING: MACRO DATA MAY BE STALE (>48 HOURS OLD). PLEASE RUN FETCH JOB. !!!")
            print("!" * 100)


        # 0. Active Macro Situation Quadrant Banner
        if macro_sit:
            print(f"\n>>> ACTIVE QUADRANT: [{macro_sit.get('name', 'N/A')}]")
            print(f"    - {macro_sit.get('rates_label', '')}  |  {macro_sit.get('bs_label', '')}")
            print(f"    - Macro Signal: {macro_sit.get('description', '')}")
            print(f"    - Favored Sectors: {', '.join(macro_sit.get('favored_sectors', [])[:3])}")
            print("-" * 100)

        # Executive Summary Box
        print(f"\n[OVERALL MACRO REGIME]: {summary.get('overall_regime', 'N/A')}")
        print(f"[Liquidity Regime]:    {summary.get('liquidity_regime', 'N/A')}")
        print(f"[Yield Curve Regime]:  {summary.get('yield_curve_regime', 'N/A')}")
        print(f"[Credit Risk Regime]:   {summary.get('credit_regime', 'N/A')}")
        if mkt.get("cnn_fear_greed_index") is not None:
            print(f"[CNN Fear & Greed]:     {fmt_num(mkt.get('cnn_fear_greed_index'), ':.2f')} ({mkt.get('cnn_fear_greed_rating', 'N/A')})")
        if mkt.get("shiller_pe") is not None:
            print(f"[Shiller PE Ratio]:    {fmt_num(mkt.get('shiller_pe'), ':.2f')} ({mkt.get('shiller_pe_rating', 'N/A')})")
        print("-" * 100)

        # 1. Federal Reserve & Reserve Liquidity Proxy Table
        liq_table = [
            ["Reserve Liquidity Proxy", fmt_num(liq.get('net_liquidity'), ":,.2f", " B", prefix="$"), fmt_num(liq.get('change_30d_billion'), ":+.2f", " B (30d)")],
            ["Fed Total Assets", fmt_num(liq.get('fed_assets_billion'), ":,.2f", " B", prefix="$"), "Weekly FRED"],
            ["Treasury Gen Acct (TGA)", fmt_num(liq.get('tga_billion'), ":,.2f", " B", prefix="$"), "Fed Balance"],
            ["Reverse Repo (RRP)", fmt_num(liq.get('rrp_billion'), ":,.2f", " B", prefix="$"), "Overnight Facility"]
        ]
        print("\n--- 1. FEDERAL RESERVE & RESERVE LIQUIDITY PROXY ---")
        print(tabulate(liq_table, headers=["Metric", "Current Value", "Note"], tablefmt="grid"))

        # 2. Rates & Yield Curve Table
        yc_table = [
            ["Policy Rate", fmt_num(policy.get('policy_rate'), ":.2f", "%")],
            ["Policy Rate 30d Change", fmt_num(policy.get('policy_rate_change_30d'), ":+.2f", "%")],
            ["10Y Real Yield Proxy", fmt_num(policy.get('real_yield_10y'), ":+.2f", "%")],
            ["10-Year Treasury Yield", fmt_num(yc.get('treasury_10y'), ":.2f", "%")],
            ["2-Year Treasury Yield", fmt_num(yc.get('treasury_2y'), ":.2f", "%")],
            ["10Y - 2Y Yield Spread", fmt_num(yc.get('spread_10y_2y'), ":+.2f", "%")],
            ["10Y - 3M Yield Spread", fmt_num(yc.get('spread_10y_3m'), ":+.2f", "%")]
        ]
        print("\n--- 2. RATES & YIELD CURVE SLOPE ---")
        print(tabulate(yc_table, headers=["Indicator", "Value"], tablefmt="grid"))

        # 3. Sector Evidence Assessments
        if evidence_assessments:
            evidence_table = []
            for assessment in evidence_assessments:
                score_range = assessment.get("score_range") or [None, None]
                evidence_table.append([
                    assessment.get("sector_group", ""),
                    assessment.get("posture", ""),
                    fmt_num(assessment.get("score"), ":.2f"),
                    f"{fmt_num(score_range[0] if len(score_range) > 0 else None, ':.2f')} to {fmt_num(score_range[1] if len(score_range) > 1 else None, ':.2f')}",
                    fmt_num(assessment.get("coverage_pct"), ":.1f", "%"),
                    len(assessment.get("missing_evidence") or []),
                ])
            print("\n--- 3. SECTOR EVIDENCE ASSESSMENTS ---")
            print(tabulate(evidence_table, headers=["Sector Group", "Evidence Posture", "Score", "Uncertainty Range", "Coverage", "Missing Evidence"], tablefmt="grid"))

        # 4. Constituent Evidence Assessments
        if constituent_assessments:
            constituent_table = []
            for assessment in constituent_assessments[:6]:
                constituent_table.append([
                    assessment.get("ticker", ""),
                    assessment.get("group", ""),
                    assessment.get("relative_valuation_status", ""),
                    assessment.get("posture", ""),
                    len(assessment.get("missing_evidence") or []),
                ])
            print("\n--- 4. CONSTITUENT EVIDENCE ASSESSMENTS ---")
            print(tabulate(constituent_table, headers=["Ticker", "Peer Cohort", "Relative Valuation Status", "Research Posture", "Missing Evidence"], tablefmt="grid"))

        # 5. AI, Memory, Physical AI & Downstream Power/Cooling Ecosystem
        if ai_ecosystem:
            ai_table = []
            for g in ai_ecosystem:
                fwd_pe = fmt_num(g.get('avg_forward_pe'), ":.2f", "x")
                eve = fmt_num(g.get('avg_ev_ebitda'), ":.2f", "x")
                tickers_str = ", ".join([c["ticker"] for c in g.get("companies", [])])
                ai_table.append([g.get('group', ''), tickers_str, fwd_pe, eve, fmt_num(g.get('fair_fpe_norm'), ":.1f", "x"), g.get('valuation_status', '')])
            print("\n--- 5. AI, MEMORY, PHYSICAL AI (ROBOTICS) & DOWNSTREAM POWER/COOLING ECOSYSTEM ---")
            print(tabulate(ai_table, headers=["Supply Chain Sub-Group", "Key Tickers", "Avg Fwd P/E", "Avg EV/EBITDA", "Norm P/E", "Ecosystem Status"], tablefmt="grid"))

        print("\n" + "=" * 100 + "\n")

    def generate_markdown_report(self, analysis: Dict[str, Any]) -> str:
        """Publish one report and its comparison state without mutating the evidence."""
        today_str = analysis.get("summary", {}).get("date", datetime.now().strftime("%Y-%m-%d"))
        health = self._source_health(analysis)
        failures = self._source_failures(health)

        def observation(key):
            return self._date_value(health[key].observation_time) if key in health else "N/A"

        def context(section):
            return {k: v for k, v in analysis.get(section, {}).items() if k not in failures}

        liq = context("liquidity_details")
        policy = context("policy_details")
        yc = context("yield_curve_details")
        credit = context("credit_details")
        mkt = context("market_details")
        macro = context("macro_details")
        ai_ecosystem = analysis.get("ai_ecosystem", [])
        evidence_assessments = analysis.get("evidence_assessments", [])
        constituent_assessments = analysis.get("constituent_assessments", [])
        macro_sit = self._structured_regime(analysis)["quadrant"]

        # A lost feed is an evidence gap. Suppress carried values and dependent
        # diagnostic labels, leaving the independent level classifier untouched.
        if "cpi" in failures:
            macro.pop("cpi_yoy", None)
        for key, field in (("fed_total_assets", "fed_assets_billion"), ("tga_balance", "tga_billion"),
                           ("reverse_repo", "rrp_billion")):
            if key in failures:
                liq.pop(field, None)
                liq.pop("net_liquidity", None)
                liq.pop("change_30d_billion", None)
        if policy.get("source") in failures:
            policy.pop("policy_rate", None)
            policy.pop("policy_rate_change_30d", None)
        if "treasury_10y" in failures or "breakeven_10y" in failures:
            policy.pop("real_yield_10y", None)
        if yc.get("spread_10y_2y") is None:
            yc.pop("regime", None)
        if mkt.get("vix") is None:
            mkt.pop("vix_state", None)
        withheld_notables = set()
        for key, signal, notable_key in (
            ("cnn_fear_greed_index", "cnn_fear_greed_signal", "sentiment:cnn_fear_greed"),
            ("shiller_pe", "shiller_pe_signal", "valuation:shiller_pe"),
        ):
            if key in failures:
                mkt[signal] = f"Source unavailable. Last observation {observation(key)}."
                withheld_notables.add(notable_key)

        hypotheses = []
        if macro_sit.get("situation_id") in {1, 2, 3, 4}:
            for label, key in (
                ("Potential tailwinds", "favored_sectors"),
                ("Company characteristics", "favored_company_types"),
                ("Potential headwinds", "disfavored_sectors"),
            ):
                values = self._list_value(macro_sit.get(key))
                if values:
                    hypotheses.append(f"- **{label}** · " + ", ".join(md_cell(s) for s in values))
        hypothesis_md = "\n".join(hypotheses)
        sit_section_md = f"""## 1. Active Macro Situation — Risk Checks

Review labor, inflation, credit and valuation before drawing any sector conclusions. Taxes and holding periods can change the result for a 3–12 month horizon.

| Measure | Reading | Observation |
| :--- | ---: | :--- |
| Unemployment rate | {fmt_num(macro.get('unemployment_rate'), ':.1f', '%')} | {observation('unemployment_rate')} |
| [Real-time Sahm Rule](https://fred.stlouisfed.org/series/SAHMREALTIME) · threshold +0.50 pp | {fmt_num(macro.get('sahm_realtime'), ':+.2f', ' pp')} | {observation('sahm_realtime')} |
| Initial unemployment claims | {fmt_num(macro.get('initial_claims'), ':,.0f')} | {observation('initial_claims')} |
| CPI, year over year | {fmt_num(macro.get('cpi_yoy'), ':.2f', '%')} | {observation('cpi')} |

{hypothesis_md}""".strip()

        # Build the selective sector evidence markdown section.
        evidence_section_md = self._sector_evidence_section(evidence_assessments)

        # Build constituent evidence markdown section.
        constituent_section_md = self._constituent_evidence_section(constituent_assessments)

        # Build AI & Physical AI Ecosystem Markdown section
        ai_section_md = ""
        if ai_ecosystem:
            ai_rows = []
            for g in ai_ecosystem:
                fwd_pe = fmt_num(g.get('avg_forward_pe'), ":.2f", "x")
                eve = fmt_num(g.get('avg_ev_ebitda'), ":.2f", "x")
                tickers_str = ", ".join([f"`{c['ticker']}`" for c in g.get("companies", [])])
                ai_rows.append(f"| **{g.get('group','')}** | {tickers_str} | `{fwd_pe}` | `{eve}` | `{fmt_num(g.get('fair_fpe_norm'), ':.1f', 'x')}` | `{g.get('valuation_status','')}` |")
            ai_table_md = "\n".join(ai_rows)
            ai_section_md = f"""
## 7. AI, Memory, Physical AI (Robotics) & Downstream Power/Cooling Supply Chain

Tracking valuation multiples and downstream physical dependencies across compute, memory, robotics, power grid, thermal cooling, and critical materials:

| Ecosystem Sub-Group | Key Tickers | Avg Forward P/E | Avg EV / EBITDA | Historical Norm (P/E) | Supply Chain & Valuation Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
{ai_table_md}
"""

        net_liq_val = fmt_num(liq.get('net_liquidity'), ":,.2f", " B", prefix="$")
        change_30d_val = fmt_num(liq.get('change_30d_billion'), ":+.2f", " B")
        fed_assets_val = fmt_num(liq.get('fed_assets_billion'), ":,.2f", " B", prefix="$")
        tga_val = fmt_num(liq.get('tga_billion'), ":,.2f", " B", prefix="$")
        rrp_val = fmt_num(liq.get('rrp_billion'), ":,.2f", " B", prefix="$")

        policy_rate_val = fmt_num(policy.get('policy_rate'), ":.2f", "%")
        policy_change_val = fmt_num(policy.get('policy_rate_change_30d'), ":+.2f", " pp")
        real_yield_val = fmt_num(policy.get('real_yield_10y'), ":+.2f", "%")
        t10_val = fmt_num(yc.get('treasury_10y'), ":.2f", "%")
        t2_val = fmt_num(yc.get('treasury_2y'), ":.2f", "%")
        s10_2_val = fmt_num(yc.get('spread_10y_2y'), ":+.2f", " pp")
        s10_3m_val = fmt_num(yc.get('spread_10y_3m'), ":+.2f", " pp")

        hy_oas_val = fmt_num(credit.get('high_yield_oas'), ":.2f", "%")
        ig_oas_val = fmt_num(credit.get('invest_grade_oas'), ":.2f", "%")
        nfci_val = fmt_num(credit.get('chicago_fed_nfci'), ":.2f")

        vix_val = fmt_num(mkt.get('vix'), ":.2f")
        dxy_val = fmt_num(mkt.get('dxy'), ":.2f")
        sp500_val = fmt_num(mkt.get('sp500'), ":,.2f")
        crude_val = fmt_num(mkt.get('crude_oil'), ":.2f", prefix="$")
        gold_val = fmt_num(mkt.get('gold'), ":,.2f", prefix="$")
        copper_val = fmt_num(mkt.get('copper'), ":.2f", prefix="$")
        fear_greed_val = fmt_num(mkt.get('cnn_fear_greed_index'), ":.2f")
        fear_greed_signal = md_cell(mkt.get('cnn_fear_greed_signal', 'N/A'))
        shiller_pe_val = fmt_num(mkt.get('shiller_pe'), ":.2f", "x")
        shiller_pe_signal = md_cell(mkt.get('shiller_pe_signal', 'N/A'))
        current_notable_items = self._build_notable_items({**analysis, "market_details": mkt})
        previous_notable_items = [
            item for item in self._load_previous_notable_items(today_str)
            if item.key not in withheld_notables
        ]
        notable_summary_md = self._build_notable_summary_md(
            current_notable_items, previous_notable_items
        )
        regime_sections_md = self._regime_sections_markdown(analysis, health)

        report_content = f"""# Daily Macro Evidence Report ({today_str})

*Defiant Gatekeeper · 3–12 month research horizon*

> {RESEARCH_DISCLOSURE}

{regime_sections_md}
{notable_summary_md}
{sit_section_md}

## 2. Federal Reserve & Reserve Liquidity Proxy

This dollar estimate uses the latest available date for each component. Changes in overnight reverse repos can move it between weekly releases. The quadrant uses the aligned weekly ratio to GDP above. Neither estimate measures broad money or establishes that the Fed is buying assets.

| Component | Billions of USD | Observation |
| :--- | ---: | :--- |
| **Reserve Liquidity Proxy** | **{net_liq_val}** | 30-day change from the Fed assets reference date {change_30d_val} |
| Fed total assets | {fed_assets_val} | {observation('fed_total_assets')} |
| Treasury General Account | {tga_val} | {observation('tga_balance')} |
| Overnight reverse repos | {rrp_val} | {observation('reverse_repo')} |

## 3. Yield Curve & Interest Rates

| Rate or spread | Level | Context |
| :--- | ---: | :--- |
| Nominal policy rate | {policy_rate_val} | {md_cell(policy.get('source') or 'N/A')} |
| Nominal rate change over 30 days | {policy_change_val} | Separate from the real policy gap |
| 10Y real yield proxy | {real_yield_val} | 10Y Treasury minus 10Y breakeven |
| 10Y Treasury yield | {t10_val} | {observation('treasury_10y')} |
| 2Y Treasury yield | {t2_val} | {observation('treasury_2y')} |
| 10Y − 2Y spread | {s10_2_val} | {md_cell(yc.get('regime', 'N/A'))} |
| 10Y − 3M spread | {s10_3m_val} | {observation('spread_10y_3m')} |

## 4. Credit Markets & Risk Appetite

| Metric | Level | Observation |
| :--- | ---: | :--- |
| [ICE BofA US High Yield OAS](https://fred.stlouisfed.org/series/BAMLH0A0HYM2) | {hy_oas_val} | {observation('high_yield_oas')} |
| [ICE BofA AAA US Corporate OAS](https://fred.stlouisfed.org/series/BAMLC0A1CAAA) | {ig_oas_val} | {observation('invest_grade_oas')} |
| [Chicago Fed Adjusted National Financial Conditions Index](https://fred.stlouisfed.org/series/ANFCI) | {nfci_val} | {observation('chicago_fed_nfci')} |

A widening high-yield spread can flag credit stress. AAA covers only the highest-rated segment of investment grade. A positive adjusted index indicates tighter conditions than economic activity and inflation would suggest.

{evidence_section_md}
{constituent_section_md}
{ai_section_md}
## 8. Market Risk, Volatility & Commodities

| Indicator | Level | Context |
| :--- | ---: | :--- |
| CBOE Volatility (VIX) | {vix_val} | {md_cell(mkt.get('vix_state', 'N/A'))} |
| US Dollar Index (DXY) | {dxy_val} | {observation('dxy')} |
| S&P 500 Index | {sp500_val} | {observation('sp500')} |
| CNN Fear & Greed Index | {fear_greed_val} | {fear_greed_signal} |
| Shiller PE Ratio | {shiller_pe_val} | {shiller_pe_signal} |
| WTI crude oil | {crude_val} | {observation('crude_oil')} |
| Gold | {gold_val} | {observation('gold')} |
| Copper | {copper_val} | {observation('copper')} |
"""

        report_filename = self.output_dir / f"macro_report_{today_str}.md"
        latest_filename = self.output_dir / "latest_report.md"

        _atomic_write_text(report_filename, report_content)
        _atomic_write_text(latest_filename, report_content)
        self._write_notable_state(today_str, current_notable_items)

        if self.verbose:
            print(f"--> Daily Macro Evidence Report generated: {report_filename}")
        return str(report_filename)
