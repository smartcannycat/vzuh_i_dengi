"""Local artifact storage for trained GBDT + CQR + W(h) bundles (Phase 1 MVP)."""

from __future__ import annotations

import datetime as dt
import json
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.ml.cqr import CQRCalibrator
from app.ml.profile_wh import _BaseProfileMixin
from app.ml.quantile_gbdt import QuantileGridModel


@dataclass
class TrainedArtifactBundle:
    """Serialized ML pipeline state ready for inference and calibration."""

    model_version: str
    cal_date: dt.date
    train_start: dt.date
    train_end: dt.date
    model: QuantileGridModel
    cqr: CQRCalibrator
    profile_estimator: _BaseProfileMixin
    metrics: dict[str, Any]


class LocalArtifactStore:
    """Persists trained ML bundles and metadata JSON on local volume."""

    def __init__(self, artifacts_dir: Path) -> None:
        self.artifacts_dir = artifacts_dir

    def list_model_versions(self) -> list[str]:
        """Return saved model_version stems ordered newest-first by mtime."""
        if not self.artifacts_dir.exists():
            return []
        files = sorted(
            self.artifacts_dir.glob("*.pkl"),
            key=lambda p: (p.stat().st_mtime, p.name),
            reverse=True,
        )
        return [p.stem for p in files]

    def latest_model_version(self) -> str | None:
        """Return newest saved model_version if any bundle exists."""
        versions = self.list_model_versions()
        return versions[0] if versions else None

    def load_metadata(self, model_version: str) -> dict[str, Any]:
        """Load optional metadata JSON sidecar for model_version."""
        meta_path = self.artifacts_dir / f"{model_version}.meta.json"
        if not meta_path.exists():
            return {}
        loaded = json.loads(meta_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}

    def save_bundle(self, bundle: TrainedArtifactBundle) -> Path:
        """Write bundle pickle and human-readable metadata JSON."""
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        pkl_path = self.artifacts_dir / f"{bundle.model_version}.pkl"
        meta_path = self.artifacts_dir / f"{bundle.model_version}.meta.json"
        with pkl_path.open("wb") as handle:
            pickle.dump(bundle, handle)
        meta = {
            "model_version": bundle.model_version,
            "cal_date": bundle.cal_date.isoformat(),
            "train_start": bundle.train_start.isoformat(),
            "train_end": bundle.train_end.isoformat(),
            "metrics": bundle.metrics,
        }
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return pkl_path

    def load_bundle(self, model_version: str) -> TrainedArtifactBundle:
        """Load serialized bundle by model_version."""
        pkl_path = self.artifacts_dir / f"{model_version}.pkl"
        with pkl_path.open("rb") as handle:
            bundle = pickle.load(handle)
        if not isinstance(bundle, TrainedArtifactBundle):
            raise TypeError(f"Unexpected artifact type in {pkl_path}")
        return bundle
