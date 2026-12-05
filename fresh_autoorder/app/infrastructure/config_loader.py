"""Branch, variant, and training YAML config loaders (PyYAML + stdlib fallback)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.errors import InvalidConfigurationError
from app.domain.entities import (
    BranchProfile,
    MarkdownPolicyMode,
    WorkshopConstraint,
)


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:idx]
    return line


def _parse_scalar(token: str) -> Any:
    raw = token.strip()
    if raw in {"null", "Null", "NULL", "~", ""}:
        return None
    if raw in {"true", "True", "TRUE"}:
        return True
    if raw in {"false", "False", "FALSE"}:
        return False
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in inner.split(",")]
    if (raw.startswith('"') and raw.endswith('"')) or (
        raw.startswith("'") and raw.endswith("'")
    ):
        return raw[1:-1]
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """Minimal indentation-based YAML subset parser for service configs."""
    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        cleaned = _strip_yaml_comment(raw_line).rstrip()
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        lines.append((indent, cleaned.strip()))

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        is_list = lines[idx][1].startswith("- ")
        if is_list:
            items: list[Any] = []
            while idx < len(lines) and lines[idx][0] >= min_indent:
                indent, content = lines[idx]
                if indent > min_indent or not content.startswith("- "):
                    break
                items.append(_parse_scalar(content[2:]))
                idx += 1
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(lines) and lines[idx][0] >= min_indent:
            indent, content = lines[idx]
            if indent > min_indent or content.startswith("- "):
                break
            key, sep, rest = content.partition(":")
            if not sep:
                raise InvalidConfigurationError(f"Invalid YAML line: {content}")
            key = key.strip()
            rest = rest.strip()
            if rest:
                mapping[key] = _parse_scalar(rest)
                idx += 1
            else:
                if idx + 1 < len(lines) and lines[idx + 1][0] > indent:
                    nested, idx = parse_block(idx + 1, lines[idx + 1][0])
                    mapping[key] = nested
                else:
                    mapping[key] = None
                    idx += 1
        return mapping, idx

    parsed, _ = parse_block(0, 0)
    if not isinstance(parsed, dict):
        raise InvalidConfigurationError("Top-level YAML config must be a mapping")
    return parsed


def load_yaml_mapping(path: Path) -> dict[str, Any]:
    """Load YAML mapping using PyYAML when installed or stdlib subset parser."""
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError:
        return _parse_simple_yaml(text)
    loaded = yaml.safe_load(text)
    if not isinstance(loaded, dict):
        raise InvalidConfigurationError(f"{path}: expected top-level YAML mapping")
    return loaded


def load_branch_profile(config_path: Path) -> BranchProfile:
    """Load and validate a BranchProfile from YAML."""
    cfg = load_yaml_mapping(config_path)
    try:
        branch_id = str(cfg.get("branch_id") or cfg["store_id"])
        workshops_raw = cfg.get("workshops") or cfg.get("suppliers")
        if not isinstance(workshops_raw, dict) or not workshops_raw:
            raise InvalidConfigurationError("Branch config must define workshops")
        workshops = {
            str(ws_id): WorkshopConstraint(
                workshop_id=str(ws_id),
                lead_time_days=int(vals["lead_time_days"]),
                cut_off_time=str(vals["cut_off_time"]),
                pack_size=int(vals.get("pack_size", 1)),
                min_order_value_mov_kopecks=int(
                    vals.get("min_order_value_mov_kopecks", 0)
                ),
                delivery_days_mask=int(vals.get("delivery_days_mask", 127)),
            )
            for ws_id, vals in workshops_raw.items()
        }
        popular_names = frozenset(
            str(name) for name in (cfg.get("popular_sku_names") or [])
        )
        shelf_raw = cfg.get("shelf_capacity_vol")
        return BranchProfile(
            branch_id=branch_id,
            city_id=str(cfg["city_id"]),
            timezone=str(cfg["timezone"]),
            store_format=str(cfg["store_format"]),
            opens_at=str(cfg["opens_at"]),
            markdown_at=str(cfg["markdown_at"]),
            closes_at=str(cfg["closes_at"]),
            shelf_capacity_vol=None if shelf_raw is None else float(shelf_raw),
            markdown_policy_mode=MarkdownPolicyMode(str(cfg["markdown_policy_mode"])),
            alpha_md=float(cfg.get("alpha_md", 0.35)),
            workshops=workshops,
            popular_sku_names=popular_names,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidConfigurationError(
            f"Invalid branch configuration in {config_path}: {exc}"
        ) from exc


def load_variants_config(config_path: Path) -> dict[str, dict[str, float]]:
    """Load lean / balance / stock variant economic modifiers from YAML."""
    cfg = load_yaml_mapping(config_path)
    variants = cfg.get("variants")
    if not isinstance(variants, dict) or not variants:
        raise InvalidConfigurationError(
            f"{config_path}: expected non-empty 'variants' mapping"
        )
    return {
        str(name): {str(k): float(v) for k, v in params.items()}
        for name, params in variants.items()
    }


def load_training_config(config_path: Path) -> dict[str, Any]:
    """Load ML training, CQR calibration, and MILP configuration from YAML."""
    cfg = load_yaml_mapping(config_path)
    required = {
        "quantiles_milp",
        "quantiles_scenarios_20",
        "uncensoring",
        "cqr",
        "milp",
        "lgbm_presets",
    }
    missing = sorted(required - cfg.keys())
    if missing:
        raise InvalidConfigurationError(
            f"{config_path}: missing required training sections {missing}"
        )
    return cfg
