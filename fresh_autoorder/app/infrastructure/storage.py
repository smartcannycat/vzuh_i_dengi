"""Local artifact storage for trained GBDT + CQR + W(h) bundles (Phase 1 MVP)."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import pickle
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.errors import InvalidConfigurationError
from app.ml.cqr import CQRCalibrator
from app.ml.profile_wh import _BaseProfileMixin
from app.ml.quantile_gbdt import QuantileGridModel

_MODEL_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_model_version(model_version: str) -> str:
    """Reject path traversal or malformed model_version identifiers."""
    if not _MODEL_VERSION_RE.match(model_version) or ".." in model_version:
        raise InvalidConfigurationError(
            f"Invalid model_version: {model_version!r}",
            details={"pattern": _MODEL_VERSION_RE.pattern},
        )
    return model_version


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

    def __init__(self, artifacts_dir: Path, signing_key: str | None = None) -> None:
        self.artifacts_dir = artifacts_dir
        raw_key = (
            signing_key
            if signing_key is not None
            else os.environ.get("ML_ARTIFACT_SIGNING_KEY", "")
        ).strip()
        self._signing_key = raw_key.encode("utf-8") if raw_key else None

    def _compute_hmac(self, payload: bytes) -> str:
        assert self._signing_key is not None
        return hmac.new(self._signing_key, payload, hashlib.sha256).hexdigest()

    def _atomic_write_bytes(self, target: Path, payload: bytes, suffix: str) -> None:
        fd, tmp_path = tempfile.mkstemp(dir=self.artifacts_dir, suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
            os.replace(tmp_path, target)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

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

    def artifact_path(self, model_version: str, suffix: str = ".pkl") -> Path:
        """Resolve validated artifact path strictly inside artifacts_dir."""
        safe_ver = validate_model_version(model_version)
        base = self.artifacts_dir.resolve()
        candidate = (base / f"{safe_ver}{suffix}").resolve()
        if not candidate.is_relative_to(base):
            raise InvalidConfigurationError(
                f"model_version resolves outside artifacts_dir: {model_version!r}"
            )
        return candidate

    def load_metadata(self, model_version: str) -> dict[str, Any]:
        """Load optional metadata JSON sidecar for model_version."""
        meta_path = self.artifact_path(model_version, ".meta.json")
        if not meta_path.exists():
            return {}
        loaded = json.loads(meta_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}

    def save_bundle(self, bundle: TrainedArtifactBundle) -> Path:
        """Atomically write bundle pickle, optional HMAC signature, and metadata."""
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        pkl_path = self.artifact_path(bundle.model_version, ".pkl")
        sig_path = self.artifact_path(bundle.model_version, ".pkl.sig")
        meta_path = self.artifact_path(bundle.model_version, ".meta.json")
        raw_bytes = pickle.dumps(bundle)
        if self._signing_key is not None:
            sig_bytes = (self._compute_hmac(raw_bytes) + "\n").encode("ascii")
            self._atomic_write_bytes(sig_path, sig_bytes, ".sig.tmp")
        self._atomic_write_bytes(pkl_path, raw_bytes, ".pkl.tmp")
        meta = {
            "model_version": bundle.model_version,
            "cal_date": bundle.cal_date.isoformat(),
            "train_start": bundle.train_start.isoformat(),
            "train_end": bundle.train_end.isoformat(),
            "metrics": bundle.metrics,
        }
        self._atomic_write_bytes(
            meta_path, json.dumps(meta, indent=2).encode("utf-8"), ".meta.tmp"
        )
        return pkl_path

    def load_bundle(self, model_version: str) -> TrainedArtifactBundle:
        """Load serialized bundle by model_version, verifying HMAC if configured."""
        pkl_path = self.artifact_path(model_version, ".pkl")
        raw_bytes = pkl_path.read_bytes()
        if self._signing_key is not None:
            sig_path = self.artifact_path(model_version, ".pkl.sig")
            if not sig_path.exists():
                raise InvalidConfigurationError(
                    f"Missing HMAC signature for artifact: {model_version!r}"
                )
            try:
                expected_sig = sig_path.read_text(encoding="ascii").strip()
            except UnicodeDecodeError as exc:
                raise InvalidConfigurationError(
                    f"Malformed HMAC signature for artifact: {model_version!r}"
                ) from exc
            actual_sig = self._compute_hmac(raw_bytes)
            if not hmac.compare_digest(expected_sig, actual_sig):
                raise InvalidConfigurationError(
                    f"HMAC signature mismatch for artifact: {model_version!r}"
                )
        bundle = pickle.loads(raw_bytes)
        if not isinstance(bundle, TrainedArtifactBundle):
            raise TypeError(f"Unexpected artifact type in {pkl_path}")
        return bundle
