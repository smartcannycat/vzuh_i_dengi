"""Tests for HMAC-SHA256 artifact integrity verification in LocalArtifactStore."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from app.core.errors import InvalidConfigurationError
from app.infrastructure.storage import LocalArtifactStore, TrainedArtifactBundle


def _dummy_bundle(version: str = "test-v1") -> TrainedArtifactBundle:
    return TrainedArtifactBundle(
        model_version=version,
        cal_date=dt.date(2026, 2, 1),
        train_start=dt.date(2026, 1, 1),
        train_end=dt.date(2026, 1, 31),
        model=None,  # type: ignore[arg-type]
        cqr=None,  # type: ignore[arg-type]
        profile_estimator=None,  # type: ignore[arg-type]
        metrics={"ok": True},
    )


def test_signed_artifact_roundtrip(tmp_path: Path) -> None:
    store = LocalArtifactStore(tmp_path, signing_key="secret-test-key")
    store.save_bundle(_dummy_bundle("signed-v1"))

    assert (tmp_path / "signed-v1.pkl.sig").exists()
    loaded = store.load_bundle("signed-v1")
    assert loaded.model_version == "signed-v1"
    assert loaded.metrics == {"ok": True}


def test_tampered_artifact_rejected_before_unpickle(tmp_path: Path) -> None:
    store = LocalArtifactStore(tmp_path, signing_key="secret-test-key")
    pkl_path = store.save_bundle(_dummy_bundle("tampered-v1"))
    pkl_path.write_bytes(b"corrupted-not-even-valid-pickle")

    with pytest.raises(InvalidConfigurationError, match="HMAC signature mismatch"):
        store.load_bundle("tampered-v1")


def test_missing_signature_rejected_when_signing_key_configured(tmp_path: Path) -> None:
    unsigned_store = LocalArtifactStore(tmp_path, signing_key="")
    unsigned_store.save_bundle(_dummy_bundle("unsigned-v1"))

    signed_store = LocalArtifactStore(tmp_path, signing_key="secret-test-key")
    with pytest.raises(InvalidConfigurationError, match="Missing HMAC signature"):
        signed_store.load_bundle("unsigned-v1")


def test_corrupted_non_ascii_signature_rejected(tmp_path: Path) -> None:
    store = LocalArtifactStore(tmp_path, signing_key="secret-test-key")
    store.save_bundle(_dummy_bundle("bad-sig-v1"))
    (tmp_path / "bad-sig-v1.pkl.sig").write_bytes(b"\xff\xfe\xfd")

    with pytest.raises(InvalidConfigurationError, match="Malformed HMAC signature"):
        store.load_bundle("bad-sig-v1")
