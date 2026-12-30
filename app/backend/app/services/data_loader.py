"""Read-only CSV dataset ingestion with configurable schema mapping and caching."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from app.config import DATASET_SPECS, DatasetSpec, get_settings


@dataclass
class DatasetBundle:
    """In-memory bundle of loaded tables and metadata for a dataset mode."""

    mode: str
    data_dir: Path
    loaded_at: str
    tables: Dict[str, pd.DataFrame] = field(default_factory=dict)
    raw_records: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    missing_files: List[str] = field(default_factory=list)
    scenario_catalog: Dict[str, Any] = field(default_factory=dict)
    expected_trace_results: List[Dict[str, Any]] = field(default_factory=list)
    data_dictionary: Dict[str, List[Dict[str, str]]] = field(default_factory=dict)


def parse_data_dictionary(md_path: Path) -> Dict[str, List[Dict[str, str]]]:
    """Parse markdown data dictionary into per-table field/example definitions."""
    if not md_path.exists():
        return {}
    result: Dict[str, List[Dict[str, str]]] = {}
    current_table: Optional[str] = None
    for raw_line in md_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            current_table = line[3:].strip().replace(".csv", "")
            result[current_table] = []
        elif current_table and line.startswith("|") and not line.startswith("|---") and not line.startswith("| Field"):
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) >= 2:
                result[current_table].append({"field": parts[0], "example": parts[1]})
    return result


class DataLoader:
    """Loads and caches CSV datasets without modifying original source files."""

    def __init__(self, data_root: Optional[Path] = None, dictionary_path: Optional[Path] = None):
        settings = get_settings()
        self.data_root = (data_root or settings.data_root).resolve()
        self.dictionary_path = (dictionary_path or settings.data_dictionary_path).resolve()
        self._cache: Dict[str, DatasetBundle] = {}

    def clear_cache(self) -> None:
        self._cache.clear()

    def load_mode(self, mode: str = "demo", force_reload: bool = False) -> DatasetBundle:
        if mode not in ("demo", "extended"):
            raise ValueError(f"Unsupported dataset mode: {mode}")
        if not force_reload and mode in self._cache:
            return self._cache[mode]
        target_dir = self.data_root / mode
        bundle = self.load_directory(target_dir, mode=mode)
        self._cache[mode] = bundle
        return bundle

    def load_directory(
        self,
        target_dir: Path,
        mode: str = "demo",
        specs: Optional[List[DatasetSpec]] = None,
    ) -> DatasetBundle:
        if not target_dir.exists():
            raise FileNotFoundError(f"Dataset directory does not exist: {target_dir}")

        spec_list = specs or DATASET_SPECS
        loaded_at = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
        bundle = DatasetBundle(
            mode=mode,
            data_dir=target_dir,
            loaded_at=loaded_at,
            data_dictionary=parse_data_dictionary(self.dictionary_path),
        )

        for spec in spec_list:
            csv_path = target_dir / spec.filename
            if not csv_path.exists():
                bundle.missing_files.append(spec.filename)
                bundle.tables[spec.name] = pd.DataFrame(columns=spec.required_columns)
                bundle.raw_records[spec.name] = []
                continue

            df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
            if spec.column_aliases:
                df = df.rename(columns=spec.column_aliases)
            # Strip whitespace on string headers and values
            df.columns = [str(c).strip() for c in df.columns]
            for col in df.columns:
                df[col] = df[col].astype(str).str.strip()

            bundle.tables[spec.name] = df
            bundle.raw_records[spec.name] = df.to_dict(orient="records")

        catalog_path = target_dir / "scenario_catalog.json"
        if catalog_path.exists():
            bundle.scenario_catalog = json.loads(catalog_path.read_text(encoding="utf-8"))

        expected_path = target_dir / "expected_trace_results.json"
        if expected_path.exists():
            bundle.expected_trace_results = json.loads(expected_path.read_text(encoding="utf-8"))

        return bundle


_loader_singleton: Optional[DataLoader] = None


def get_data_loader() -> DataLoader:
    global _loader_singleton
    if _loader_singleton is None:
        _loader_singleton = DataLoader()
    return _loader_singleton
