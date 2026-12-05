"""Shared repository paths and YAML scenario configuration loader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

PKG_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = PKG_ROOT.parent
CONFIGS_DIR = PKG_ROOT / "configs"
CATALOG_PATH = REPO_ROOT / "data" / "sku_catalog_v1.csv"
RAW_DATA_DIR = REPO_ROOT / "data" / "raw"
WEATHER_PARQUET_PATH = RAW_DATA_DIR / "open_meteo_vl_2024_2026.parquet"
WEATHER_CSV_PATH = RAW_DATA_DIR / "open_meteo_vl_2024_2026.csv"
SYNTH_OUT_ROOT = REPO_ROOT / "data" / "synthetic"
FIDELITY_REPORT_PATH = SYNTH_OUT_ROOT / "reconciliation_and_fidelity_report.md"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, val in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(val, dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def load_config(config_path: Path) -> dict[str, Any]:
    """Load YAML config with recursive single-parent `inherits` deep-merge support."""
    with config_path.open("r", encoding="utf-8") as handle:
        cfg: dict[str, Any] = yaml.safe_load(handle)
    if "inherits" in cfg:
        parent_path = config_path.parent / cfg.pop("inherits")
        parent_cfg = load_config(parent_path)
        return _deep_merge(parent_cfg, cfg)
    return cfg
