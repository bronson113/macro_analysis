"""Durable CSV persistence and compact SQLite observation storage."""

import fcntl
import gzip
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple, Union

import pandas as pd

from config import (
    FRED_SERIES,
    HLW_RSTAR_SOURCE,
    INDICATORS_CSV,
    MARKET_SENTIMENT_INDICATORS,
    NEWS_CSV,
    OBSERVATIONS_DB,
    OBSERVATIONS_CSV,
    RUN_LOGS_CSV,
    SIGNALS_CSV,
    SNAPSHOTS_CSV,
    SOURCE_HEALTH_CSV,
    YAHOO_TICKERS,
)
from outcome_evaluation import SignalRecord
from macro_regime import observation_availability
from observation_sqlite import ObservationSQLiteStore
from source_health import SOURCE_HEALTH_COLUMNS, SourceHealth


CSV_SCHEMA_VERSION = 1
_DEFAULT_OBSERVATIONS_CSV = object()

OBSERVATION_METADATA_COLUMNS = [
    "release_date",
    "publication_date",
    "vintage_date",
    "source_url",
    "unit",
]

NEWS_COLUMNS = [
    "id", "date", "title", "summary", "source", "link", "category",
    "topic_tags", "interpretation_status", "published_at", "retrieved_at",
    "impact_score", "sentiment", "created_at",
]

CONSENSUS_COLUMNS = [
    "survey_reference_date",
    "survey_date",
    "publication_date",
    "release_date",
    "target_date",
    "horizon_months",
    "metric",
    "policy_basis",
    "expected_policy_rate",
    "expected_target_midpoint",
    "expected_dff",
    "expected_fed_assets",
    "median_value",
    "unit",
    "source_url",
    "parsing_status",
    "provider",
    "metrics_json",
    "updated_at",
]

SIGNAL_COLUMNS = [
    "signal_date", "sector_group", "instrument", "benchmark", "posture", "score",
    "coverage_pct", "uncertainty_json", "factor_snapshot_json", "created_at",
]

SNAPSHOT_COLUMNS = [
    "date", "net_liquidity", "fed_assets", "tga", "rrp", "treasury_10y", "treasury_2y",
    "spread_10y_2y", "high_yield_oas", "vix", "dxy", "sp500", "unemployment_rate",
    "cpi_yoy", "housing_yoy", "breakeven_10y", "m2_yoy", "policy_rate",
    "policy_rate_change_30d", "real_yield_10y", "cnn_fear_greed_index", "shiller_pe",
    "liquidity_regime", "yield_curve_regime", "credit_regime", "overall_regime", "created_at",
    # Level-based macro-regime fields.  Keep these scalar so CSV snapshots are
    # easy to inspect while the full structured result remains in the payload.
    "policy_state", "real_policy_rate", "rstar", "neutral_real_rate", "policy_gap",
    "policy_rstar", "r_star", "policy_real_rate", "policy_percentile",
    "policy_historical_percentile", "liquidity_state", "normalized_liquidity_pct_gdp",
    "liquidity_normalized_value", "liquidity_percentile", "liquidity_historical_median",
    "liquidity_normalized", "liquidity_current_percentile", "liquidity_historical_p40",
    "liquidity_historical_p60", "liquidity_threshold_40", "liquidity_threshold_60",
    "liquidity_p40", "liquidity_p60",
    "policy_momentum_30d", "policy_momentum_30d_value", "policy_momentum_90d",
    "policy_momentum_90d_value", "liquidity_momentum_30d", "liquidity_momentum_30d_value",
    "liquidity_momentum_90d", "liquidity_momentum_90d_value", "consensus_policy_direction",
    "consensus_balance_sheet_direction", "consensus_policy_quality",
    "consensus_balance_sheet_quality", "consensus_expected_policy_rate",
    "consensus_policy_basis", "consensus_expected_dff",
    "consensus_expected_fed_assets", "consensus_survey_date", "consensus_target_date",
    "consensus_survey_reference_date", "consensus_publication_date",
    "consensus_horizon_months", "consensus_metric", "consensus_unit",
    "consensus_source_url", "consensus_parsing_status", "consensus_provider",
    "consensus_age_days", "consensus_policy_date", "consensus_balance_sheet_date",
    "consensus_quality", "consensus_reasons",
    "quadrant_quality", "situation_id",
    "input_age_dff", "input_age_core_pce", "input_age_rstar", "input_age_fed_assets",
    "input_age_tga", "input_age_rrp", "input_age_nominal_gdp", "input_age_effr",
    "input_age_iorb", "input_age_sofr", "dff_age_days", "core_pce_age_days",
    "rstar_age_days", "fed_assets_age_days", "tga_age_days", "rrp_age_days",
    "nominal_gdp_age_days", "effr_age_days", "iorb_age_days", "sofr_age_days",
    "policy_history_start", "policy_history_end", "policy_history_count",
    "policy_sample_start", "policy_sample_end", "policy_sample_count",
    "policy_history_sample_start", "policy_history_sample_end", "policy_history_sample_count",
    "liquidity_history_start", "liquidity_history_end", "liquidity_history_count",
    "liquidity_sample_start", "liquidity_sample_end", "liquidity_sample_count",
    "liquidity_history_sample_start", "liquidity_history_sample_end",
    "liquidity_history_sample_count",
]

# Keep columns and versions in one place so new writers cannot silently drift apart.
CSV_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "indicators": {
        "version": CSV_SCHEMA_VERSION,
        "columns": ["key", "name", "source", "category", "frequency", "unit", "last_updated"],
    },
    "observations": {
        "version": CSV_SCHEMA_VERSION,
        "columns": [
            "indicator_key",
            "date",
            "value",
            *OBSERVATION_METADATA_COLUMNS,
            "updated_at",
        ],
    },
    "snapshots": {"version": CSV_SCHEMA_VERSION, "columns": SNAPSHOT_COLUMNS},
    "news": {"version": CSV_SCHEMA_VERSION, "columns": NEWS_COLUMNS},
    "consensus": {"version": CSV_SCHEMA_VERSION, "columns": CONSENSUS_COLUMNS},
    "run_logs": {
        "version": CSV_SCHEMA_VERSION,
        "columns": ["id", "run_time", "status", "records_updated", "message"],
    },
    "source_health": {"version": CSV_SCHEMA_VERSION, "columns": SOURCE_HEALTH_COLUMNS},
    "signals": {"version": CSV_SCHEMA_VERSION, "columns": SIGNAL_COLUMNS},
}


def atomic_write_csv(path: Union[str, Path], frame: pd.DataFrame) -> None:
    """Write a complete CSV then atomically replace ``path`` on the same filesystem.

    A failed write or replacement leaves the previously committed file untouched.  The
    temporary file is always removed, including when the caller intentionally tests a
    replacement failure.
    """
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb" if destination.suffix == ".gz" else "w",
            encoding=None if destination.suffix == ".gz" else "utf-8",
            newline=None if destination.suffix == ".gz" else "",
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            if destination.suffix == ".gz":
                with gzip.GzipFile(fileobj=temporary_file, mode="wb", compresslevel=9, mtime=0) as compressed:
                    frame.to_csv(compressed, index=False)
            else:
                frame.to_csv(temporary_file, index=False)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, destination)
        temporary_path = None
        # Persist the name update as well as the file data when the platform permits it.
        try:
            directory_fd = os.open(destination.parent, os.O_RDONLY)
        except OSError:
            directory_fd = None
        if directory_fd is not None:
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass


class MacroStorage:
    """Read and mutate CSV ledgers and the SQLite observation store."""

    def __init__(
        self,
        indicators_csv=INDICATORS_CSV,
        observations_csv=_DEFAULT_OBSERVATIONS_CSV,
        observations_db=OBSERVATIONS_DB,
        snapshots_csv=SNAPSHOTS_CSV,
        news_csv=NEWS_CSV,
        run_logs_csv=RUN_LOGS_CSV,
        signals_csv=None,
        source_health_csv=None,
        consensus_csv=None,
    ):
        # RLock allows one public mutation to update multiple files without self-deadlock.
        self._lock = threading.RLock()
        self.indicators_csv = str(indicators_csv)
        self._uses_sqlite_observations = (
            observations_csv is _DEFAULT_OBSERVATIONS_CSV or observations_csv is None
        )
        legacy_observations_path = (
            OBSERVATIONS_CSV
            if observations_csv is _DEFAULT_OBSERVATIONS_CSV or observations_csv is None
            else observations_csv
        )
        self.observations_csv = str(legacy_observations_path)
        self.observations_db = str(observations_db)
        self._observation_store = (
            ObservationSQLiteStore(self.observations_db)
            if self._uses_sqlite_observations
            else None
        )
        self.snapshots_csv = str(snapshots_csv)
        self.news_csv = str(news_csv)
        self.run_logs_csv = str(run_logs_csv)
        self.signals_csv = str(
            signals_csv
            if signals_csv is not None
            else Path(self.snapshots_csv).parent / Path(SIGNALS_CSV).name
        )
        self.source_health_csv = str(
            source_health_csv
            if source_health_csv is not None
            else Path(self.snapshots_csv).parent / Path(SOURCE_HEALTH_CSV).name
        )
        self.consensus_csv = str(
            consensus_csv
            if consensus_csv is not None
            else Path(self.snapshots_csv).parent / "consensus.csv"
        )
        self._csv_paths = {
            "indicators": Path(self.indicators_csv),
            "observations": Path(self.observations_csv),
            "snapshots": Path(self.snapshots_csv),
            "news": Path(self.news_csv),
            "run_logs": Path(self.run_logs_csv),
            "source_health": Path(self.source_health_csv),
            "signals": Path(self.signals_csv),
            "consensus": Path(self.consensus_csv),
        }
        self._read_cache: Dict[str, Tuple[int, pd.DataFrame]] = {}
        if (
            observations_csv is _DEFAULT_OBSERVATIONS_CSV
            and Path(self.observations_csv).exists()
            and self._observation_store is not None
            and self._observation_store.is_empty
        ):
            self.migrate_observations_csv(self.observations_csv)
        self._init_csvs()

    @staticmethod
    def _safe_concat(dfs: List[pd.DataFrame]) -> pd.DataFrame:
        non_empty = [
            df for df in dfs
            if df is not None and not df.empty and not df.dropna(how="all").empty
        ]
        if not non_empty:
            return pd.DataFrame()
        if len(non_empty) == 1:
            return non_empty[0].copy()
        return pd.concat(non_empty, ignore_index=True)

    @staticmethod
    def _upsert_rows(
        existing: pd.DataFrame, incoming: pd.DataFrame, key_columns: List[str]
    ) -> pd.DataFrame:
        """Update matching rows without discarding columns omitted by the writer.

        CSV schema migration deliberately retains operator-owned columns.  A normal
        writer knows only its canonical fields, so replacing an entire duplicate row
        would erase those retained values.  This helper updates only the fields the
        caller actually supplied while it is still inside the file-lock transaction.
        """
        if existing.empty:
            return incoming.drop_duplicates(subset=key_columns, keep="last").copy()
        if incoming.empty:
            return existing.drop_duplicates(subset=key_columns, keep="last").copy()

        # Deduplicate existing and incoming keeping last
        dedup_existing = existing.drop_duplicates(subset=key_columns, keep="last").copy()
        dedup_incoming = incoming.drop_duplicates(subset=key_columns, keep="last").copy()

        # Ensure all columns from incoming exist in dedup_existing
        missing_in_existing = [col for col in dedup_incoming.columns if col not in dedup_existing.columns]
        if missing_in_existing:
            missing_df = pd.DataFrame(
                {col: pd.Series(pd.NA, index=dedup_existing.index) for col in missing_in_existing}
            )
            dedup_existing = pd.concat([dedup_existing, missing_df], axis=1)

        def to_hashable(val: Any) -> Any:
            if val is None or pd.isna(val):
                return None
            return str(val)

        # Build key dictionary from existing for O(1) matching
        existing_keys: Dict[Tuple[Any, ...], int] = {}
        for idx, row in enumerate(dedup_existing[key_columns].itertuples(index=False)):
            k = tuple(to_hashable(v) for v in row)
            existing_keys[k] = idx

        update_existing_indices: List[int] = []
        update_incoming_indices: List[int] = []
        new_incoming_indices: List[int] = []

        for idx, row in enumerate(dedup_incoming[key_columns].itertuples(index=False)):
            k = tuple(to_hashable(v) for v in row)
            if k in existing_keys:
                update_existing_indices.append(existing_keys[k])
                update_incoming_indices.append(idx)
            else:
                new_incoming_indices.append(idx)

        # Vectorized update of matched rows
        if update_existing_indices:
            update_cols = [c for c in dedup_incoming.columns if c not in key_columns]
            for col in update_cols:
                if not pd.api.types.is_object_dtype(dedup_existing[col]):
                    dedup_existing[col] = dedup_existing[col].astype(object)
                incoming_vals = dedup_incoming[col].iloc[update_incoming_indices].values
                col_pos = dedup_existing.columns.get_loc(col)
                dedup_existing.iloc[update_existing_indices, col_pos] = incoming_vals

        # Append brand new non-matching rows in batch
        if new_incoming_indices:
            new_rows = dedup_incoming.iloc[new_incoming_indices].copy()
            new_rows = new_rows.reindex(columns=dedup_existing.columns)
            dedup_existing = pd.concat([dedup_existing, new_rows], ignore_index=True)

        return dedup_existing

    @staticmethod
    def _schema_columns(schema_name: str) -> List[str]:
        return list(CSV_SCHEMAS[schema_name]["columns"])

    @contextmanager
    def _file_lock(self, path: Path) -> Iterator[None]:
        """Acquire a process-cooperative sibling lock for one CSV mutation."""
        path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = path.with_name(f"{path.name}.lock")
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _read_csv_unlocked(self, path: Path, schema_name: str) -> pd.DataFrame:
        path_str = str(path)
        try:
            mtime_ns = path.stat().st_mtime_ns
            cached = self._read_cache.get(path_str)
            if cached is not None and cached[0] == mtime_ns:
                return cached[1].copy()
            frame = pd.read_csv(path, low_memory=False)
            normalized = self._normalize_schema(frame, schema_name)
            self._read_cache[path_str] = (mtime_ns, normalized)
            return normalized.copy()
        except (FileNotFoundError, pd.errors.EmptyDataError):
            self._read_cache.pop(path_str, None)
            frame = pd.DataFrame()
            return self._normalize_schema(frame, schema_name)

    def _normalize_schema(self, frame: pd.DataFrame, schema_name: str) -> pd.DataFrame:
        """Add canonical columns before retained unknown columns without dropping data."""
        canonical = self._schema_columns(schema_name)
        missing = [column for column in canonical if column not in frame.columns]
        if missing:
            missing_df = pd.DataFrame(
                {col: pd.Series(pd.NA, index=frame.index) for col in missing}
            )
            normalized = pd.concat([frame, missing_df], axis=1)
        else:
            normalized = frame.copy()
        unknown = [column for column in normalized.columns if column not in canonical]
        return normalized[canonical + unknown]

    def _ensure_schema(self, path: Path, schema_name: str) -> None:
        with self._lock:
            with self._file_lock(path):
                try:
                    existing = pd.read_csv(path, low_memory=False)
                except (FileNotFoundError, pd.errors.EmptyDataError):
                    existing = pd.DataFrame()
                normalized = self._normalize_schema(existing, schema_name)
                if not path.exists() or list(existing.columns) != list(normalized.columns):
                    atomic_write_csv(path, normalized)

    def _mutate_csv(
        self,
        path: Path,
        schema_name: str,
        mutation: Callable[[pd.DataFrame], pd.DataFrame],
    ) -> pd.DataFrame:
        """Read, mutate, fsync, and replace one CSV while its sibling lock is held."""
        with self._lock:
            with self._file_lock(path):
                existing = self._read_csv_unlocked(path, schema_name)
                updated = self._normalize_schema(mutation(existing.copy()), schema_name)
                atomic_write_csv(path, updated)
                return updated

    def _init_csvs(self) -> None:
        """Create and migrate every managed CSV through the same atomic writer."""
        for schema_name, path in self._csv_paths.items():
            if schema_name == "observations" and self._uses_sqlite_observations:
                continue
            self._ensure_schema(path, schema_name)
        self._seed_indicator_metadata()

    def _seed_indicator_metadata(self) -> None:
        now = datetime.now().isoformat()
        records = []
        for key, info in FRED_SERIES.items():
            records.append({
                "key": key,
                "name": info["name"],
                "source": "FRED",
                "category": self._categorize_key(key),
                "frequency": info.get("frequency", "daily"),
                "unit": info.get("unit") or info.get("unit_scale"),
                "last_updated": now,
            })
        records.append({
            "key": "rstar",
            "name": "Holston-Laubach-Williams Natural Rate of Interest",
            "source": HLW_RSTAR_SOURCE.get("source", "NY Fed HLW"),
            "category": "Federal Reserve & Liquidity",
            "frequency": HLW_RSTAR_SOURCE.get("frequency", "quarterly"),
            "unit": HLW_RSTAR_SOURCE.get("unit", "percent"),
            "last_updated": now,
        })
        for key, ticker in YAHOO_TICKERS.items():
            records.append({
                "key": key,
                "name": f"{key.upper()} ({ticker})",
                "source": "YAHOO",
                "category": "Market Prices",
                "frequency": "daily",
                "unit": None,
                "last_updated": now,
            })
        for key, info in MARKET_SENTIMENT_INDICATORS.items():
            records.append({
                "key": key,
                "name": info["name"],
                "source": info["source"],
                "category": info.get("category", "Market Sentiment"),
                "frequency": info.get("frequency", "daily"),
                "unit": info.get("unit"),
                "last_updated": now,
            })
        seeded = pd.DataFrame(records)

        def add_or_refresh(existing: pd.DataFrame) -> pd.DataFrame:
            # Refresh only declared metadata.  Keeping the existing row preserves
            # operator-owned columns that the built-in seed cannot know about.
            refreshed = existing.drop_duplicates(subset=["key"], keep="last").copy()
            known_keys = set(refreshed["key"].dropna())
            new_rows = []
            for record in records:
                key = record["key"]
                if key in known_keys:
                    mask = refreshed["key"] == key
                    for column, value in record.items():
                        # Legacy sparse columns can be inferred as float because they
                        # contained only empty values; metadata is textual.
                        if not pd.api.types.is_object_dtype(refreshed[column]):
                            refreshed[column] = refreshed[column].astype(object)
                        refreshed.loc[mask, column] = value
                else:
                    new_rows.append(record)
            return self._safe_concat([refreshed, pd.DataFrame(new_rows)])

        self._mutate_csv(self._csv_paths["indicators"], "indicators", add_or_refresh)

    @staticmethod
    def _categorize_key(key: str) -> str:
        if any(token in key for token in ["fed", "repo", "tga", "m2", "deposits", "effr", "dff"]):
            return "Federal Reserve & Liquidity"
        if any(token in key for token in ["treasury", "spread"]):
            return "Rates & Yield Curve"
        if any(token in key for token in ["oas", "yield", "chicago_fed"]):
            return "Credit & Financial Conditions"
        if any(token in key for token in ["payrolls", "unemployment", "claims", "wage", "openings"]):
            return "Labor Market"
        if any(token in key for token in ["cpi", "pce", "breakeven"]):
            return "Inflation"
        if any(token in key for token in ["fear_greed", "sentiment"]):
            return "Market Sentiment"
        return "Economic Growth"

    def _prepare_observations(
        self,
        indicator_key: str,
        df_obs: pd.DataFrame,
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> pd.DataFrame:
        """Normalize one writer frame while retaining its additional columns."""
        if df_obs is None or df_obs.empty:
            return pd.DataFrame()
        to_save = df_obs.copy()
        to_save["indicator_key"] = indicator_key
        metadata_defaults = {
            "release_date": None,
            "publication_date": None,
            "vintage_date": None,
            "source_url": None,
            "unit": None,
        }
        metadata_defaults.update(metadata or {})
        for column, default in metadata_defaults.items():
            if column not in to_save.columns:
                to_save[column] = default
        for column in ("date", *OBSERVATION_METADATA_COLUMNS[:3]):
            if column in to_save.columns:
                parsed = pd.to_datetime(to_save[column], errors="coerce")
                to_save[column] = parsed.dt.strftime("%Y-%m-%d")
        to_save["updated_at"] = datetime.now().isoformat()
        canonical = self._schema_columns("observations")
        for column in canonical:
            if column not in to_save.columns:
                to_save[column] = pd.NA
        unknown = [column for column in to_save.columns if column not in canonical]
        return to_save[canonical + unknown]

    def _merge_observation_rows(
        self, existing: pd.DataFrame, incoming: pd.DataFrame
    ) -> pd.DataFrame:
        existing = self._normalize_schema(existing, "observations")
        keys = ["indicator_key", "date", *OBSERVATION_METADATA_COLUMNS[:3]]
        # A newly published vintage usually has no overlap. Let pandas check
        # the complete revision key before building a Python index of every row.
        if not existing.empty and set(existing.columns) == set(incoming.columns):
            combined = pd.concat([existing, incoming], ignore_index=True)
            if not combined.duplicated(keys).any():
                return combined
        # Same-day reruns and operator-owned columns need a field-wise merge.
        updated = self._upsert_rows(existing, incoming, keys)
        return self._normalize_schema(updated, "observations")

    def save_observation_batches(
        self, batches: Mapping[str, pd.DataFrame]
    ) -> int:
        """Save multiple indicator frames with one ledger write or DB transaction."""
        prepared = {}
        for key, observations in batches.items():
            frame = self._prepare_observations(key, observations)
            if not frame.empty:
                prepared[key] = frame
        return self._save_prepared_observation_batches(prepared)

    def _save_prepared_observation_batches(
        self, prepared: Mapping[str, pd.DataFrame]
    ) -> int:
        """Persist normalized frames without repeating timestamp/schema work."""
        if not prepared:
            return 0

        if self._observation_store is not None:
            self._observation_store.update_batches(prepared, self._merge_observation_rows)
        else:
            def save(existing: pd.DataFrame) -> pd.DataFrame:
                updated = self._normalize_schema(existing, "observations")
                for indicator_key, incoming in prepared.items():
                    matched = updated["indicator_key"].astype("string").eq(indicator_key)
                    current = updated.loc[matched]
                    other = updated.loc[~matched]
                    merged = self._merge_observation_rows(current, incoming)
                    updated = self._safe_concat([other, merged])
                return updated

            self._mutate_csv(self._csv_paths["observations"], "observations", save)

        updated_keys = set(prepared)

        def update_metadata(existing: pd.DataFrame) -> pd.DataFrame:
            now = datetime.now().isoformat()
            existing.loc[existing["key"].isin(updated_keys), "last_updated"] = now
            return existing

        self._mutate_csv(self._csv_paths["indicators"], "indicators", update_metadata)
        return sum(len(frame) for frame in prepared.values())

    def save_observations(
        self,
        indicator_key: str,
        df_obs: pd.DataFrame,
        *,
        release_date: Optional[Any] = None,
        publication_date: Optional[Any] = None,
        vintage_date: Optional[Any] = None,
        source_url: Optional[str] = None,
        unit: Optional[str] = None,
    ) -> int:
        """Persist observations without collapsing distinct source vintages."""
        metadata = {
            "release_date": release_date,
            "publication_date": publication_date,
            "vintage_date": vintage_date,
            "source_url": source_url,
            "unit": unit,
        }
        prepared = self._prepare_observations(indicator_key, df_obs, metadata)
        if prepared.empty:
            return 0
        return self._save_prepared_observation_batches({indicator_key: prepared})

    def migrate_observations_csv(self, source: Union[str, Path]) -> int:
        """Import a legacy CSV, verify its rows, and leave the source untouched."""
        if self._observation_store is None:
            raise ValueError("CSV migration requires the SQLite observation backend")
        source_path = Path(source)
        frame = pd.read_csv(source_path, low_memory=False)
        if "indicator_key" not in frame.columns:
            raise ValueError(f"Observation source has no indicator_key column: {source_path}")
        expected = self._normalize_schema(frame, "observations")
        expected_keys = expected["indicator_key"].dropna().astype(str).unique().tolist()
        if expected["indicator_key"].isna().any():
            raise ValueError("Observation source contains rows without indicator_key")
        by_indicator = {
            key: expected.loc[expected["indicator_key"].astype(str) == key].reset_index(drop=True)
            for key in expected_keys
        }

        if self._observation_store.is_empty:
            imported = self._observation_store.replace_all(by_indicator)
            if imported != len(expected):
                raise RuntimeError(
                    f"SQLite migration imported {imported} rows; expected {len(expected)}"
                )

        # Verify each source series as an exact prefix. This also permits a
        # repeat migration after newer rows have been appended to SQLite.
        for key, source_rows in by_indicator.items():
            stored_rows = self._normalize_schema(
                self._observation_store.read_indicator(key), "observations"
            )
            if len(stored_rows) < len(source_rows):
                raise RuntimeError(f"SQLite migration is missing rows for {key}")
            columns = list(source_rows.columns)
            source_csv = source_rows[columns].to_csv(index=False, lineterminator="\n")
            stored_csv = stored_rows[columns].iloc[: len(source_rows)].to_csv(
                index=False, lineterminator="\n"
            )
            if source_csv != stored_csv:
                raise RuntimeError(f"SQLite migration verification failed for {key}")

        if self._observation_store.row_count < len(expected):
            raise RuntimeError("SQLite migration row count is smaller than the source")
        return len(expected)

    def _read_observation_indicator(self, indicator_key: str) -> pd.DataFrame:
        if self._observation_store is not None:
            frame = self._observation_store.read_indicator(indicator_key)
            return self._normalize_schema(frame, "observations")
        frame = self._read_csv_unlocked(self._csv_paths["observations"], "observations")
        return frame.loc[frame["indicator_key"] == indicator_key].copy()

    def get_all_observations(self) -> pd.DataFrame:
        """Bulk-read all observations for reporting and validation tools."""
        if self._observation_store is not None:
            frame = self._observation_store.read_all()
            return self._normalize_schema(frame, "observations")
        with self._lock:
            return self._read_csv_unlocked(self._csv_paths["observations"], "observations")

    def save_news_events(self, news_items: List[Dict[str, Any]]) -> int:
        if not news_items:
            return 0
        new_rows = []
        for item in news_items:
            new_rows.append({
                # On first use _safe_concat omits the empty ledger, so the
                # incoming frame must carry the ID column for assignment.
                "id": pd.NA,
                "date": item.get("date", datetime.now().strftime("%Y-%m-%d")),
                "title": item["title"],
                "summary": item.get("summary", ""),
                "source": item.get("source", "News"),
                "link": item.get("link", ""),
                "category": item.get("category", "General Macro"),
                "topic_tags": self._serialize_topic_tags(item.get("topic_tags", [])),
                "interpretation_status": item.get("interpretation_status", "uninterpreted"),
                "published_at": item.get("published_at"),
                "retrieved_at": item.get("retrieved_at"),
                "impact_score": item.get("impact_score"),
                "sentiment": item.get("sentiment"),
                "created_at": datetime.now().isoformat(),
            })
        to_save = pd.DataFrame(new_rows)
        inserted = 0

        def save(existing: pd.DataFrame) -> pd.DataFrame:
            nonlocal inserted
            existing_keys = set(zip(existing["title"], existing["date"]))
            inserted = sum((row["title"], row["date"]) not in existing_keys for row in new_rows)
            max_id = existing["id"].max() if not existing.empty and pd.notna(existing["id"].max()) else 0
            combined = self._safe_concat([existing, to_save]).drop_duplicates(
                subset=["title", "date"], keep="first"
            )
            missing_ids = combined["id"].isna()
            if missing_ids.any():
                combined.loc[missing_ids, "id"] = range(
                    int(max_id) + 1, int(max_id) + 1 + int(missing_ids.sum())
                )
            return combined

        self._mutate_csv(self._csv_paths["news"], "news", save)
        return inserted

    def get_recent_news(self, limit: int = 15) -> List[Dict[str, Any]]:
        with self._lock:
            frame = self._read_csv_unlocked(self._csv_paths["news"], "news")
        if frame.empty:
            return []
        frame = frame.sort_values(by=["date", "id"], ascending=[False, False]).head(limit)
        records = frame.to_dict("records")
        for record in records:
            record["topic_tags"] = self._deserialize_topic_tags(record.get("topic_tags"))
            if self._is_missing(record.get("interpretation_status")):
                record["interpretation_status"] = "legacy_uninterpreted"
            for field in ("impact_score", "sentiment"):
                if self._is_missing(record.get(field)):
                    record[field] = None
            if record["interpretation_status"] == "legacy_uninterpreted":
                # Retired directional values remain in historical CSVs for auditability,
                # but legacy context must never republish them.
                record["impact_score"] = None
                record["sentiment"] = None
            for field in ("published_at", "retrieved_at"):
                if self._is_missing(record.get(field)):
                    record[field] = None
        return records

    @staticmethod
    def _serialize_topic_tags(tags: Any) -> str:
        if isinstance(tags, str):
            try:
                tags = json.loads(tags)
            except json.JSONDecodeError:
                tags = []
        if not isinstance(tags, (list, tuple, set)):
            tags = []
        return json.dumps(
            sorted({str(tag) for tag in tags if tag is not None and str(tag)}),
            ensure_ascii=False,
            separators=(",", ":"),
        )

    @staticmethod
    def _deserialize_topic_tags(value: Any) -> List[str]:
        if isinstance(value, (list, tuple, set)):
            return sorted({str(tag) for tag in value if tag is not None and str(tag)})
        if MacroStorage._is_missing(value):
            return []
        try:
            parsed = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return []
        if not isinstance(parsed, list):
            return []
        return sorted({str(tag) for tag in parsed if tag is not None and str(tag)})

    @staticmethod
    def _is_missing(value: Any) -> bool:
        return value is None or (
            not isinstance(value, (list, tuple, set, dict)) and pd.isna(value)
        )

    def get_latest_observation(
        self, indicator_key: str, *, as_of: Optional[Any] = None,
    ) -> Optional[Dict[str, Any]]:
        """Read the latest available value. Omit as_of for a raw provider audit."""
        filtered = self._read_observation_indicator(indicator_key)
        if filtered.empty:
            return None
        filtered = filtered.copy()
        filtered["_observation_date"] = pd.to_datetime(filtered["date"], errors="coerce")
        if as_of is not None:
            cutoff = pd.Timestamp(as_of).normalize()
            filtered = filtered.loc[filtered["_observation_date"] <= cutoff].copy()
            filtered["_availability_date"] = observation_availability(filtered)
            if filtered["_availability_date"].notna().any():
                filtered = filtered.loc[filtered["_availability_date"] <= cutoff]
        if filtered.empty:
            return None
        # Only the newest economic date needs a revision sort.
        filtered = filtered.loc[filtered["_observation_date"] == filtered["_observation_date"].max()].copy()
        if filtered.empty:
            return None
        if as_of is None:
            filtered["_availability_date"] = observation_availability(filtered)
        filtered = filtered.sort_values(["_availability_date", "updated_at"], ascending=False, na_position="last")
        return filtered.iloc[0].drop(labels=["_observation_date", "_availability_date"]).to_dict()

    def get_observation_revisions(
        self, indicator_key: str, date: Optional[Any] = None
    ) -> pd.DataFrame:
        """Return all stored vintages for an indicator, including legacy rows."""
        filtered = self._read_observation_indicator(indicator_key)
        if date is not None:
            target = pd.Timestamp(date).normalize()
            dates = pd.to_datetime(filtered["date"], errors="coerce").dt.normalize()
            filtered = filtered.loc[dates == target]
        if filtered.empty:
            return filtered
        filtered["date"] = pd.to_datetime(filtered["date"], errors="coerce")
        for column in OBSERVATION_METADATA_COLUMNS[:3]:
            filtered[column] = pd.to_datetime(filtered[column], errors="coerce")
        return filtered.sort_values(["date", "vintage_date", "publication_date", "release_date"])

    def get_indicator_series(
        self,
        indicator_key: str,
        limit: Optional[int] = 365,
        *,
        as_of: Optional[Any] = None,
        include_metadata: bool = False,
        allow_legacy: bool = False,
    ) -> pd.DataFrame:
        """Return one visible vintage per observation date.

        With ``as_of`` supplied, only rows whose release/publication/vintage
        metadata is on or before that date are eligible.  Legacy rows lacking
        all three fields are excluded unless ``allow_legacy`` is explicitly
        requested; even then they are used only when the indicator has no
        metadata-bearing rows, preserving a conservative mixed-vintage read.
        """
        filtered = self._read_observation_indicator(indicator_key)
        if filtered.empty:
            columns = ["date", "value"]
            if include_metadata:
                columns.extend(OBSERVATION_METADATA_COLUMNS)
            return pd.DataFrame(columns=columns)
        filtered = filtered.copy()
        filtered["date"] = pd.to_datetime(filtered["date"], errors="coerce")
        filtered = filtered.dropna(subset=["date"])
        filtered["_availability_date"] = observation_availability(filtered)
        if as_of is not None:
            analysis_date = pd.Timestamp(as_of).normalize()
            has_known_vintage = filtered["_availability_date"].notna()
            if allow_legacy and not has_known_vintage.any():
                visible = filtered["date"] <= analysis_date
            else:
                visible = (filtered["date"] <= analysis_date) & (filtered["_availability_date"] <= analysis_date)
            filtered = filtered.loc[visible]
        if filtered.empty:
            columns = ["date", "value"]
            if include_metadata:
                columns.extend(OBSERVATION_METADATA_COLUMNS)
            return pd.DataFrame(columns=columns)

        # A series consumer sees the latest visible vintage for each economic
        # observation date, while get_observation_revisions retains every row.
        filtered = filtered.sort_values(
            ["date", "_availability_date", "updated_at"],
            ascending=[True, True, True],
            na_position="first",
        ).drop_duplicates(subset=["date"], keep="last")
        if limit is not None:
            filtered = filtered.sort_values("date", ascending=False).head(limit)
        if include_metadata:
            for column in OBSERVATION_METADATA_COLUMNS[:3]:
                filtered[column] = pd.to_datetime(filtered[column], errors="coerce")
        columns = ["date", "value"]
        if include_metadata:
            columns.extend(OBSERVATION_METADATA_COLUMNS)
        return filtered.sort_values("date").reset_index(drop=True)[columns]

    def save_consensus_records(self, records: List[Mapping[str, Any]]) -> int:
        """Persist NY Fed SME records with publication and target metadata."""
        if not records:
            return 0
        rows: list[dict[str, Any]] = []
        for record in records:
            if not isinstance(record, Mapping):
                continue
            row = {column: record.get(column) for column in CONSENSUS_COLUMNS}
            row["survey_reference_date"] = record.get(
                "survey_reference_date",
                record.get("reference_date", record.get("survey_date")),
            )
            row["survey_date"] = record.get("survey_date", row["survey_reference_date"])
            row["release_date"] = record.get("release_date")
            row["metrics_json"] = json.dumps(
                record.get("metrics") or [],
                ensure_ascii=False,
                separators=(",", ":"),
                default=str,
            )
            row["updated_at"] = datetime.now().isoformat()
            for column in (
                "survey_reference_date",
                "survey_date",
                "publication_date",
                "release_date",
                "target_date",
            ):
                if row[column] is not None and not self._is_missing(row[column]):
                    try:
                        row[column] = pd.Timestamp(row[column]).strftime("%Y-%m-%d")
                    except (TypeError, ValueError):
                        row[column] = None
            rows.append(row)
        if not rows:
            return 0
        incoming = pd.DataFrame(rows, columns=CONSENSUS_COLUMNS)

        def save(existing: pd.DataFrame) -> pd.DataFrame:
            key = ["survey_reference_date", "target_date", "horizon_months", "metric", "source_url"]
            payload = [
                "policy_basis", "expected_policy_rate", "expected_target_midpoint",
                "expected_dff", "expected_fed_assets", "median_value", "unit", "metrics_json",
            ]
            # Identical daily downloads retain their earliest observed availability.
            # A changed payload gets its own date instead of rewriting history.
            pending = incoming.copy()
            if not existing.empty:
                eligible = existing.loc[
                    existing["publication_date"].notna()
                    & (existing["publication_date"] > existing["survey_reference_date"])
                ].sort_values("publication_date")
                for index, row in pending.iterrows():
                    if self._is_missing(row["publication_date"]):
                        continue
                    matches = eligible
                    for column in key:
                        value = row[column]
                        if self._is_missing(value):
                            matches = matches.loc[matches[column].isna()]
                        else:
                            matches = matches.loc[matches[column] == value]
                    if matches.empty:
                        continue
                    latest = matches.iloc[-1]
                    if all(
                        (self._is_missing(row[column]) and self._is_missing(latest[column]))
                        or (
                            not self._is_missing(row[column])
                            and not self._is_missing(latest[column])
                            and row[column] == latest[column]
                        )
                        for column in payload
                    ):
                        pending.at[index, "publication_date"] = min(
                            row["publication_date"], latest["publication_date"]
                        )
            return self._upsert_rows(existing, pending, [*key, "publication_date"])

        self._mutate_csv(self._csv_paths["consensus"], "consensus", save)
        return len(rows)

    def get_consensus_records(self, as_of: Optional[Any] = None, **_kwargs) -> List[Dict[str, Any]]:
        """Return the newest visible consensus rows for an optional as-of date."""
        with self._lock:
            frame = self._read_csv_unlocked(self._csv_paths["consensus"], "consensus")
        if frame.empty:
            return []
        frame = frame.copy()
        for column in (
            "survey_reference_date",
            "survey_date",
            "publication_date",
            "release_date",
            "target_date",
        ):
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
        if as_of is not None:
            analysis_date = pd.Timestamp(as_of).normalize()
            # Unknown publication dates are deliberately excluded from
            # historical reads; consensus cannot be safely point-in-time
            # selected without an availability date.
            frame = frame.loc[
                frame["publication_date"].notna()
                & (frame["publication_date"] <= analysis_date)
            ]
        if frame.empty:
            return []
        frame = frame.sort_values(
            ["publication_date", "target_date", "updated_at"],
            ascending=[True, True, True],
            na_position="last",
        )
        records: list[dict[str, Any]] = []
        for record in frame.to_dict("records"):
            metrics_json = record.pop("metrics_json", "")
            try:
                record["metrics"] = json.loads(metrics_json) if metrics_json else []
            except (TypeError, json.JSONDecodeError):
                record["metrics"] = []
            record.pop("updated_at", None)
            for key in ("survey_date", "survey_reference_date", "publication_date", "release_date", "target_date"):
                if pd.isna(record.get(key)):
                    record[key] = None
            records.append(record)
        return records

    def save_daily_snapshot(self, snapshot_data: Dict[str, Any]) -> None:
        to_save = pd.DataFrame([snapshot_data])
        if "created_at" not in to_save.columns:
            to_save["created_at"] = datetime.now().isoformat()

        def save(existing: pd.DataFrame) -> pd.DataFrame:
            return self._upsert_rows(existing, to_save, ["date"])

        self._mutate_csv(self._csv_paths["snapshots"], "snapshots", save)

    def get_recent_snapshots(self, limit: int = 30) -> pd.DataFrame:
        with self._lock:
            frame = self._read_csv_unlocked(self._csv_paths["snapshots"], "snapshots")
        if frame.empty:
            return frame
        return frame.sort_values(by="date", ascending=False).head(limit).reset_index(drop=True)

    def save_signal_assessments(
        self, assessments: List[Dict[str, Any]], signal_date: Optional[str] = None
    ) -> int:
        if not assessments:
            return 0
        rows = []
        for assessment in assessments:
            candidate = dict(assessment)
            if signal_date is not None:
                candidate["signal_date"] = signal_date
            try:
                record = SignalRecord.from_mapping(candidate)
            except (TypeError, ValueError):
                continue
            values = record.to_mapping()
            rows.append({
                "signal_date": values["signal_date"],
                "sector_group": values["sector_group"],
                "instrument": values["instrument"],
                "benchmark": values["benchmark"],
                "posture": values["posture"],
                "score": values["score"],
                "coverage_pct": values["coverage_pct"],
                "uncertainty_json": self._stable_json(values["score_range"]),
                "factor_snapshot_json": self._stable_json(values["factor_snapshot"]),
                "created_at": datetime.now().isoformat(),
            })
        if not rows:
            return 0
        ledger_key = ["signal_date", "sector_group", "instrument", "benchmark"]
        inserted = 0

        def save(existing: pd.DataFrame) -> pd.DataFrame:
            nonlocal inserted
            existing = existing.drop_duplicates(subset=ledger_key, keep="first")
            existing_keys = {tuple(row[column] for column in ledger_key) for row in existing.to_dict("records")}
            new_rows = []
            for row in rows:
                record_key = tuple(row[column] for column in ledger_key)
                if record_key not in existing_keys:
                    new_rows.append(row)
                    existing_keys.add(record_key)
            inserted = len(new_rows)
            return self._safe_concat([existing, pd.DataFrame(new_rows, columns=SIGNAL_COLUMNS)])

        self._mutate_csv(self._csv_paths["signals"], "signals", save)
        return inserted

    def get_signal_assessments(self) -> List[Dict[str, Any]]:
        with self._lock:
            frame = self._read_csv_unlocked(self._csv_paths["signals"], "signals")
        if frame.empty:
            return []
        records = []
        for row in frame.sort_values(["signal_date", "sector_group", "instrument"]).to_dict("records"):
            try:
                record = SignalRecord.from_mapping({
                    "signal_date": row.get("signal_date"),
                    "sector_group": row.get("sector_group"),
                    "instrument": row.get("instrument"),
                    "benchmark": row.get("benchmark"),
                    "posture": row.get("posture"),
                    "score": row.get("score"),
                    "coverage_pct": row.get("coverage_pct"),
                    "uncertainty": self._load_json(row.get("uncertainty_json"), []),
                    "factor_snapshot": self._load_json(row.get("factor_snapshot_json"), {}),
                })
            except (TypeError, ValueError):
                continue
            records.append(record.to_mapping())
        return records

    @staticmethod
    def _stable_json(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)

    @staticmethod
    def _load_json(value: Any, fallback: Any) -> Any:
        if MacroStorage._is_missing(value):
            return fallback
        try:
            return json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return fallback

    def log_run(self, status: str, records_updated: int, message: str) -> None:
        def save(existing: pd.DataFrame) -> pd.DataFrame:
            max_id = existing["id"].max() if not existing.empty and pd.notna(existing["id"].max()) else 0
            row = pd.DataFrame([{
                "id": int(max_id) + 1,
                "run_time": datetime.now().isoformat(),
                "status": status,
                "records_updated": records_updated,
                "message": message,
            }])
            return self._safe_concat([existing, row])

        self._mutate_csv(self._csv_paths["run_logs"], "run_logs", save)

    def save_source_health(
        self,
        health: Optional[Union[SourceHealth, Mapping[str, Any]]] = None,
        **values: Any,
    ) -> Dict[str, Any]:
        """Append one immutable source-result record to the health ledger."""
        if health is None:
            health = SourceHealth(**values)
        elif isinstance(health, Mapping):
            health = SourceHealth.from_mapping(health)
        if not isinstance(health, SourceHealth):
            raise TypeError("health must be a SourceHealth record or mapping")
        row = pd.DataFrame([health.to_mapping()])

        def save(existing: pd.DataFrame) -> pd.DataFrame:
            return self._safe_concat([existing, row])

        self._mutate_csv(self._csv_paths["source_health"], "source_health", save)
        return health.to_mapping()

    def get_latest_source_health(
        self, source: Optional[str] = None, fetch_key: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            frame = self._read_csv_unlocked(self._csv_paths["source_health"], "source_health")
        if source is not None:
            frame = frame[frame["source"] == source]
        if fetch_key is not None:
            frame = frame[frame["fetch_key"] == fetch_key]
        if frame.empty:
            return None
        latest = frame.sort_values("fetch_time", ascending=False).iloc[0].to_dict()
        return SourceHealth.from_mapping(latest).to_mapping()
