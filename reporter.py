"""Render research-oriented macro reports and semantic notable-item state."""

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


def fmt_num(val: Optional[float], fmt_spec: str = ":,.2f", suffix: str = "", prefix: str = "", default: str = "N/A") -> str:
    """Safely formats a numerical value with optional prefix/suffix or returns default if None."""
    if val is None:
        return default
    try:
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

        return "<br>".join(formatted) or "No differentiating observed factor"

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
        if not isinstance(assessments, list) or not assessments:
            return ""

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
            if reason:
                missing_text = (
                    f"\n- Dominant missing input: {md_cell(reason)} "
                    f"(`{reason_count}` of `{assessment_count}` sectors)"
                )
            return (
                "## 5. Sector Evidence Ranking\n\n"
                "> **No meaningful sector differentiation from current evidence.** "
                "All sector views remain research-neutral or the score dispersion is "
                "too small to support a useful ranking.\n\n"
                f"- Usable assessments: `{len(usable)}`\n"
                f"- Score spread: `{score_spread_text}`"
                f"{' points' if score_spread is not None else ''}"
                f"{missing_text}\n\n"
                f"> {RESEARCH_DISCLOSURE}\n"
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
            "The following ordering summarizes relative research evidence only; it "
            "does not imply a forecast or allocation.\n\n"
            "| Relative evidence | Sector / Group | Instrument | Posture | Score | Coverage | "
            "Leading observed factors | Primary missing input |\n"
            "| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |\n"
            + "\n".join(rows)
            + overflow_text
            + "\n\nThis ordering is relative research evidence, not an allocation recommendation; "
            "the score is not a forecast return.\n\n"
            f"> {RESEARCH_DISCLOSURE}\n"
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

        def has_non_empty_factor_list(value: Any) -> bool:
            return isinstance(value, (list, tuple)) and bool(value)

        differentiated = any(
            str(assessment.get("posture") or "").strip().upper() in {"WATCH", "AVOID"}
            or has_non_empty_factor_list(assessment.get("evidence"))
            or has_non_empty_factor_list(assessment.get("positive_factors"))
            or has_non_empty_factor_list(assessment.get("negative_factors"))
            for assessment in constituent_assessments
        )

        if not differentiated:
            reason, reason_count, assessment_count = cls._dominant_missing_reason(
                constituent_assessments
            )
            reason_text = md_cell(reason or "None identified")
            return (
                "## 6. Constituent Evidence Coverage\n\n"
                f"Constituents evaluated: `{assessment_count}`\n\n"
                "Current inputs do not support company-level differentiation yet. "
                "In other words, no company-level differentiation is supported yet.\n\n"
                f"- Dominant missing input: {reason_text} "
                f"(`{reason_count}` of `{assessment_count}` constituents)\n"
            )

        constituent_rows = []
        for assessment in constituent_assessments:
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

Constituent review compares each company with its focused peer cohort and requires sufficient historical relative evidence.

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
            items.append(NotableItem(
                key="macro:regime",
                fingerprint=f"macro:regime|{name}|{rates}|{liquidity}|{quality}",
                body=f"**Macro:** Active quadrant is `{name}` ({rates}; {liquidity}). {description}".strip(),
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
        return "<br>".join(descriptions) or "—"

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

    def _regime_sections_markdown(self, analysis: Dict[str, Any]) -> str:
        """Render the five decision groups from structured regime measurements."""
        regime = self._structured_regime(analysis)
        policy = regime["policy"]
        liquidity = regime["liquidity"]
        quadrant = regime["quadrant"]
        momentum = regime["momentum"]
        consensus = regime["consensus"]
        quality = regime["data_quality"]

        policy_state = self._first_value(policy.get("state"), "N/A")
        liquidity_state = self._first_value(liquidity.get("state"), "N/A")
        situation_id = self._first_value(quadrant.get("situation_id"), "N/A")
        situation_name = self._first_value(quadrant.get("name"), "N/A")

        policy_momentum = momentum.get("policy")
        if not isinstance(policy_momentum, dict):
            policy_momentum = {}
        liquidity_momentum = momentum.get("liquidity")
        if not isinstance(liquidity_momentum, dict):
            liquidity_momentum = {}

        # Explicit per-axis values keep 30- and 90-day overlays auditable even
        # when a producer only includes the compact nested representation.
        def momentum_row(label: str, measurement: Dict[str, Any], overlay: Dict[str, Any], horizon: str) -> str:
            state = self._first_value(
                overlay.get(horizon),
                measurement.get(f"momentum_{horizon}d"),
                momentum.get(f"{label.lower()}_{horizon}d"),
            )
            value = self._first_value(
                overlay.get(f"{horizon}_value"),
                measurement.get(f"momentum_{horizon}d_value"),
                momentum.get(f"{label.lower()}_{horizon}d_value"),
            )
            date = self._first_value(
                overlay.get(f"{horizon}_date"),
                measurement.get(f"momentum_{horizon}d_date"),
                momentum.get(f"{label.lower()}_{horizon}d_date"),
            )
            value_text = fmt_num(value, ":+.3f", default="N/A")
            return f"- **{label} {horizon}:** `{md_cell(state or 'N/A')}`; change `{value_text}`; prior date `{self._date_value(date)}`."

        policy_dates = policy.get("dates") if isinstance(policy.get("dates"), dict) else {}
        liquidity_dates = liquidity.get("dates") if isinstance(liquidity.get("dates"), dict) else {}
        policy_history_start = self._first_value(policy.get("history_start"), policy.get("history_sample_start"))
        policy_history_end = self._first_value(policy.get("history_end"), policy.get("history_sample_end"))
        liquidity_history_start = self._first_value(liquidity.get("history_start"), liquidity.get("history_sample_start"))
        liquidity_history_end = self._first_value(liquidity.get("history_end"), liquidity.get("history_sample_end"))

        current_state_md = f"""
## Current State

Policy stance measures the nominal policy rate minus core PCE inflation minus the estimated neutral real rate (r-star). Neutral means this gap is within ±0.50 percentage points; it does not mean nominal interest rates are low. Unavailable means the required evidence cannot support a classification.

- **Quadrant:** `Situation {md_cell(situation_id)}` — `{md_cell(situation_name)}`.
- **Policy level:** `{md_cell(policy_state)}`. Real policy rate: `{fmt_num(policy.get('real_policy_rate'), ':+.3f', ' pp')}`; neutral real rate (r-star): `{fmt_num(self._first_value(policy.get('rstar_value'), policy.get('neutral_real_rate')), ':+.3f', ' pp')}`; policy gap: `{fmt_num(policy.get('policy_gap'), ':+.3f', ' pp')}`; classification threshold: `±0.50 pp`.
  - Current inputs — Nominal policy rate (DFF): `{fmt_num(self._first_value(policy.get('dff_value'), policy.get('dff')), ':.3f', '%')}`; core PCE YoY: `{fmt_num(self._first_value(policy.get('core_pce_yoy_pct'), policy.get('core_pce_yoy')), ':.3f', '%')}`; r-star: `{fmt_num(self._first_value(policy.get('rstar_value'), policy.get('rstar')), ':+.3f', ' pp')}`.
  - Observation dates — DFF: `{self._date_value(self._first_value(policy.get('dff_date'), policy_dates.get('dff')))}`; core PCE: `{self._date_value(self._first_value(policy.get('core_pce_date'), policy_dates.get('core_pce')))}`; r-star: `{self._date_value(self._first_value(policy.get('rstar_date'), policy_dates.get('rstar')))}`.
  - Historical sample: `{self._date_value(policy_history_start)}` through `{self._date_value(policy_history_end)}`; count `{md_cell(self._first_value(policy.get('history_count'), 0))}`.
- **Reserve-liquidity level:** `{md_cell(liquidity_state)}`. Current normalized value: `{fmt_num(self._first_value(liquidity.get('normalized_liquidity_pct_gdp'), liquidity.get('normalized_liquidity')), ':,.3f', '% of GDP')}`; historical percentile: `{fmt_num(self._first_value(liquidity.get('current_percentile'), liquidity.get('liquidity_percentile')), ':.1f', 'th')}`; thresholds: P40 `{fmt_num(self._first_value(liquidity.get('historical_p40'), liquidity.get('threshold_40')), ':,.3f')}`, P60 `{fmt_num(self._first_value(liquidity.get('historical_p60'), liquidity.get('threshold_60')), ':,.3f')}`.
  - Current inputs — Fed assets: `{fmt_num(self._first_value(liquidity.get('fed_assets_millions'), liquidity.get('fed_assets_value'), liquidity.get('fed_assets')), ':,.2f', ' M')}`; TGA: `{fmt_num(self._first_value(liquidity.get('tga_millions'), liquidity.get('tga_value'), liquidity.get('tga')), ':,.2f', ' M')}`; ON RRP: `{fmt_num(self._first_value(liquidity.get('rrp_billions'), liquidity.get('rrp_value'), liquidity.get('rrp')), ':,.2f', ' B')}`; nominal GDP: `{fmt_num(self._first_value(liquidity.get('nominal_gdp_billions'), liquidity.get('nominal_gdp_value'), liquidity.get('nominal_gdp')), ':,.2f', ' B')}`.
  - Observation dates — Fed assets: `{self._date_value(self._first_value(liquidity.get('fed_assets_date'), liquidity_dates.get('fed_assets')))}`; TGA: `{self._date_value(self._first_value(liquidity.get('tga_date'), liquidity_dates.get('tga')))}`; ON RRP: `{self._date_value(self._first_value(liquidity.get('rrp_date'), liquidity_dates.get('rrp')))}`; nominal GDP: `{self._date_value(self._first_value(liquidity.get('nominal_gdp_date'), liquidity_dates.get('nominal_gdp')))}`.
  - Historical sample: `{self._date_value(liquidity_history_start)}` through `{self._date_value(liquidity_history_end)}`; count `{md_cell(self._first_value(liquidity.get('history_count'), liquidity.get('history_sample_count'), 0))}`.
""".strip() + "\n"

        momentum_md = f"""
## Momentum

Momentum is a separate overlay and does not change the current level-based quadrant.
{momentum_row('Policy', policy, policy_momentum, '30d')}
{momentum_row('Policy', policy, policy_momentum, '90d')}
{momentum_row('Liquidity', liquidity, liquidity_momentum, '30d')}
{momentum_row('Liquidity', liquidity, liquidity_momentum, '90d')}
""".strip() + "\n"

        consensus_quality = self._first_value(consensus.get("quality"), "UNAVAILABLE")
        consensus_reasons = self._list_value(consensus.get("reasons"))
        consensus_reason_text = "; ".join(md_cell(reason) for reason in consensus_reasons) or "None reported"
        def forecast_timing(metric_name: str) -> str:
            metric_data = next(
                (item for item in self._list_value(consensus.get("metrics"))
                 if isinstance(item, dict) and item.get("metric") == metric_name),
                {},
            )
            target = metric_data.get("period") or self._date_value(metric_data.get("target_date"))
            horizon = metric_data.get("horizon_months")
            horizon_label = "N/A" if horizon is None else f"{horizon} {'month' if horizon == 1 else 'months'}"
            return f"target: `{md_cell(target)}`; horizon: `{horizon_label}`"

        consensus_md = f"""
## Consensus

Market consensus is a forward-looking overlay and never changes the current quadrant.
- **Policy consensus:** `{md_cell(self._first_value(consensus.get('policy_direction'), consensus.get('policy'), 'N/A'))}`; expected Fed funds target or midpoint `{fmt_num(consensus.get('expected_dff'), ':,.3f', '%')}`; {forecast_timing('FED_FUNDS_RATE')}.
- **Fed balance-sheet consensus:** `{md_cell(self._first_value(consensus.get('balance_sheet_direction'), consensus.get('balance_sheet'), 'N/A'))}`; expected Fed assets `{fmt_num(consensus.get('expected_fed_assets'), ':,.2f', ' B')}`; {forecast_timing('FED_BALANCE_SHEET_ASSETS')}.
- **Survey reference/results available from:** `{self._date_value(self._first_value(consensus.get('survey_reference_date'), consensus.get('reference_date'), consensus.get('selected_survey_date'), consensus.get('survey_date')))}` / `{self._date_value(consensus.get('publication_date'))}`; quality: `{md_cell(consensus_quality)}`.
- **Metric / unit:** `{md_cell(consensus.get('metric') or 'N/A')}` / `{md_cell(consensus.get('unit') or 'N/A')}`; parsing status: `{md_cell(consensus.get('parsing_status') or 'N/A')}`; provider: `{md_cell(consensus.get('provider') or 'N/A')}`.
- **Source URL:** `{md_cell(consensus.get('source_url') or 'N/A')}`.
- **Consensus reasons:** {consensus_reason_text}.
""".strip() + "\n"

        favored = ", ".join(md_cell(item) for item in self._list_value(quadrant.get("favored_sectors"))) or "None listed"
        company_types = ", ".join(md_cell(item) for item in self._list_value(quadrant.get("favored_company_types"))) or "None listed"
        disfavored = ", ".join(md_cell(item) for item in self._list_value(quadrant.get("disfavored_sectors"))) or "None listed"
        interpretation_md = f"""
## Interpretation

- **Macro interpretation:** {md_cell(quadrant.get('description') or 'No structured interpretation is available.')}
- **Favored sector hypotheses:** {favored}.
- **Preferred company characteristics:** {company_types}.
- **Disfavored sector hypotheses:** {disfavored}.
- **Quality caveat:** sector mappings are research hypotheses; independent evidence factors remain visible below.
""".strip() + "\n"

        quality_reasons = self._list_value(quality.get("reasons"))
        quality_reasons.extend(self._list_value(quality.get("policy_reasons")))
        quality_reasons.extend(self._list_value(quality.get("liquidity_reasons")))
        quality_reasons.extend(self._list_value(quality.get("actionability_reasons")))
        quality_reasons.extend(self._list_value(quality.get("missing_inputs")))
        quality_reasons.extend(self._list_value(quality.get("conflicts")))
        quality_reasons.extend(self._list_value(regime.get("missing_inputs")))
        quality_reasons.extend(self._list_value(regime.get("conflicts")))
        quality_reason_text = "; ".join(md_cell(reason) for reason in quality_reasons) or "None reported"
        input_ages = quality.get("input_ages") or quality.get("ages") or {}
        age_text = ", ".join(
            f"{md_cell(key)} `{md_cell(value)}` days"
            for key, value in input_ages.items()
            if value is not None
        ) or "Unavailable"
        data_quality_md = f"""
## Data Quality

- **Overall quality:** `{md_cell(self._first_value(quality.get('quality'), quality.get('overall'), quadrant.get('quality'), 'UNAVAILABLE'))}`; policy quality: `{md_cell(policy.get('quality') or 'N/A')}`; liquidity quality: `{md_cell(liquidity.get('quality') or 'N/A')}`.
- **Input ages:** {age_text}.
- **Reasons, missing inputs, and conflicts:** {quality_reason_text}.
""".strip() + "\n"

        return "\n".join((current_state_md, momentum_md, consensus_md, interpretation_md, data_quality_md))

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
        """Generates a detailed Markdown report file with 100% defensive format protection."""
        today_str = analysis.get("summary", {}).get("date", datetime.now().strftime("%Y-%m-%d"))
        summary = analysis.get("summary", {})
        liq = analysis.get("liquidity_details", {})
        policy = analysis.get("policy_details", {})
        yc = analysis.get("yield_curve_details", {})
        credit = analysis.get("credit_details", {})
        mkt = analysis.get("market_details", {})
        macro = analysis.get("macro_details", {})
        news_events = analysis.get("news_events", [])
        valuations = analysis.get("sector_valuations", [])
        ai_ecosystem = analysis.get("ai_ecosystem", [])
        evidence_assessments = analysis.get("evidence_assessments", [])
        constituent_assessments = analysis.get("constituent_assessments", [])
        macro_sit = analysis.get("macro_situation", {})

        stale_warning_md = ""
        try:
            latest_obs = self.storage.get_latest_observation('treasury_10y')
            if latest_obs and latest_obs.get('updated_at'):
                last_up = datetime.fromisoformat(latest_obs['updated_at'])
                if (datetime.now() - last_up).total_seconds() > 48 * 3600:
                    stale_warning_md = "\n> [!WARNING]\n> **DATA STALENESS DETECTED**: The underlying macro data hasn't been updated in over 48 hours. Run the fetch job to ensure accuracy.\n"
        except Exception:
            pass


        # Build 4 Macro Situations Section
        sit_section_md = ""
        if macro_sit:
            fav_sec_list = "\n".join([f"- {s}" for s in macro_sit.get("favored_sectors", [])])
            fav_comp_list = "\n".join([f"- {c}" for c in macro_sit.get("favored_company_types", [])])
            dis_sec_list = "\n".join([f"- {d}" for d in macro_sit.get("disfavored_sectors", [])])

            sit_section_md = f"""
## 1. Active Macro Situation (2x2 Matrix Analysis)

> [!IMPORTANT]
> **Active Quadrant**: `{macro_sit.get('name', 'N/A')}`
> - **Rates Stance**: `{macro_sit.get('rates_label', 'N/A')}`
> - **Reserve Liquidity Level**: `{macro_sit.get('bs_label', 'N/A')}`
> - **Macro Environment**: {macro_sit.get('description', '')}

### Sector & Company Type Alignment for Current Situation

#### Favored Sectors
{fav_sec_list}

#### Preferred Company Characteristics
{fav_comp_list}

#### Disfavored / High Risk Sectors
{dis_sec_list}
"""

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
        policy_change_val = fmt_num(policy.get('policy_rate_change_30d'), ":+.2f", "%")
        real_yield_val = fmt_num(policy.get('real_yield_10y'), ":+.2f", "%")
        t10_val = fmt_num(yc.get('treasury_10y'), ":.2f", "%")
        t2_val = fmt_num(yc.get('treasury_2y'), ":.2f", "%")
        s10_2_val = fmt_num(yc.get('spread_10y_2y'), ":+.2f", "%")
        s10_3m_val = fmt_num(yc.get('spread_10y_3m'), ":+.2f", "%")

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
        shiller_pe_val = fmt_num(mkt.get('shiller_pe'), ":.2f")
        shiller_pe_signal = md_cell(mkt.get('shiller_pe_signal', 'N/A'))
        current_notable_items = self._build_notable_items(analysis)
        previous_notable_items = self._load_previous_notable_items(today_str)
        notable_summary_md = self._build_notable_summary_md(
            current_notable_items, previous_notable_items
        )
        regime_sections_md = self._regime_sections_markdown(analysis)

        report_content = f"""# Daily Macro Evidence Report ({today_str})
*Automated Capture Engine & Institutional Research Framework (Defiant Gatekeeper)*
> {RESEARCH_DISCLOSURE}
{stale_warning_md}
---
{notable_summary_md}
---
{regime_sections_md}
---
{sit_section_md}
---

## 2. Federal Reserve & Reserve Liquidity Proxy

Reserve liquidity proxy is calculated as `Fed Total Assets - TGA Balance - Reverse Repo Facility (RRP)`. It is a useful banking-system liquidity heuristic, not a complete measure of money supply or global liquidity.

| Component | Value (Billions USD) | Notes / Description |
| :--- | :--- | :--- |
| **Reserve Liquidity Proxy** | **{net_liq_val}** | **30-Day Change: {change_30d_val}** |
| Fed Total Assets | {fed_assets_val} | Total Balance Sheet Size |
| Treasury General Account (TGA) | {tga_val} | Treasury Cash Buffer at Fed |
| Reverse Repo Facility (RRP) | {rrp_val} | Overnight Liquidity Drain |

---

## 3. Yield Curve & Interest Rates

The yield curve slope is a key indicator of economic cycle transitions and recession risk, especially when confirmed by labor, credit, and earnings data.

| Rate / Spread | Current Level | Institutional Signal |
| :--- | :--- | :--- |
| **Policy Rate** | `{policy_rate_val}` | Source: `{policy.get('source', 'N/A')}` / Stance: `{policy.get('policy_stance', 'N/A')}` |
| **Policy Rate 30d Change** | `{policy_change_val}` | Momentum diagnostic overlay; the matrix uses the real-policy gap level |
| **10Y Real Yield Proxy** | `{real_yield_val}` | 10Y Treasury minus 10Y breakeven |
| **10-Year Treasury Yield** | `{t10_val}` | Benchmark Long Rate |
| **2-Year Treasury Yield** | `{t2_val}` | Short Rate / Fed Expectations |
| **10Y - 2Y Spread** | `{s10_2_val}` | **Regime: {yc.get('regime', 'N/A')}** |
| **10Y - 3M Spread** | `{s10_3m_val}` | Classic Recession Gauge |

---

## 4. Credit Markets & Risk Appetite

Credit spreads measure corporate risk premiums and systemic financial tightness.

| Metric | Current Value | Threshold Benchmark |
| :--- | :--- | :--- |
| **ICE BofA High Yield OAS** | `{hy_oas_val}` | Normal: <4.5%, Stress: >5.0%, Panic: >8.0% |
| **Investment Grade OAS** | `{ig_oas_val}` | High Quality Corporate Premium |
| **Chicago Fed Financial Conditions** | `{nfci_val}` | Negative = Loose, Positive = Tight |

---
{evidence_section_md}
---
{constituent_section_md}
---
{ai_section_md}
---

## 8. Market Risk, Volatility & Commodities

| Asset / Risk Gauge | Current Price / Level | Signal |
| :--- | :--- | :--- |
| **CBOE Volatility (VIX)** | `{vix_val}` | `{mkt.get('vix_state', 'N/A')}` |
| **US Dollar Index (DXY)** | `{dxy_val}` | Global Currency Tightness |
| **S&P 500 Index** | `{sp500_val}` | US Equity Benchmark |
| **CNN Fear & Greed Index** | `{fear_greed_val}` | `{fear_greed_signal}` |
| **Shiller PE Ratio** | `{shiller_pe_val}` | `{shiller_pe_signal}` |
| **WTI Crude Oil** | `{crude_val}` | Energy Cost Drivers |
| **Gold** | `{gold_val}` | Monetary Protection / Safe Haven |
| **Copper** | `{copper_val}` | Industrial Demand Indicator |

---
*{RESEARCH_DISCLOSURE}*
"""

        report_filename = self.output_dir / f"macro_report_{today_str}.md"
        latest_filename = self.output_dir / "latest_report.md"

        _atomic_write_text(report_filename, report_content)
        _atomic_write_text(latest_filename, report_content)
        self._write_notable_state(today_str, current_notable_items)

        if self.verbose:
            print(f"--> Daily Macro Evidence Report generated: {report_filename}")
        return str(report_filename)
