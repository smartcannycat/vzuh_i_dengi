"""Architectural Protocol interfaces (ports) for DI."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from app.domain.entities import BranchProfile, CanonicalDataset, DQReport


class DatasetLoaderPort(Protocol):
    """Loads raw source data into a normalized leakage-free CanonicalDataset."""

    def load(
        self,
        source_dir: Path,
        branch: BranchProfile,
        *,
        data_version: str | None = None,
    ) -> CanonicalDataset:
        """Load and normalize dataset from source_dir."""


class DQValidatorPort(Protocol):
    """Runs blocking Data Quality Gates on a CanonicalDataset."""

    def validate(self, dataset: CanonicalDataset) -> DQReport:
        """Validate dataset and return structured DQReport."""


class ProfileEstimatorPort(Protocol):
    """Estimates cumulative intraday sales profile W(h) on [opens, markdown]."""

    def fit(self, dataset: CanonicalDataset, *, train_end_date: dt.date) -> None:
        """Fit intraday profile strictly on clean days <= train_end_date."""

    def share_at(self, sku_id: str, hour: float) -> float:
        """Return cumulative daytime demand share W(h) in [0.0, 1.0]."""


class StateRepositoryPort(Protocol):
    """Persistence port for DQ logs, registry, CQR state, runs, and feedback."""

    @property
    def champion_version(self) -> str | None:
        """Return currently active cached CHAMPION model_version if known."""

    async def ping(self) -> bool:
        """Check storage readiness (SELECT 1 for PostgreSQL, True for memory)."""

    async def save_dq_report(self, run_id: str, report: DQReport) -> None:
        """Persist DQ-01..DQ-06 audit results."""

    async def register_model(
        self,
        *,
        model_version: str,
        backend: str,
        status: str,
        train_start: dt.date,
        train_end: dt.date,
        backtest_nv_loss_rub: str,
        fva_vs_baseline_rub: str,
        artifact_uri: str,
    ) -> None:
        """Register model metadata; promote to CHAMPION when status='CHAMPION'."""

    async def save_profile_wh(self, rows: Sequence[dict[str, Any]]) -> None:
        """Persist fitted intraday W(h) hierarchy rows."""

    async def save_cqr_state(
        self,
        *,
        cal_date: dt.date,
        model_version: str,
        rows: Sequence[dict[str, Any]],
    ) -> None:
        """Persist CQR calibration quantile shifts."""

    async def get_by_idempotency(
        self, idempotency_key: str, request_hash: str
    ) -> Any:
        """Fetch existing ForecastRun or raise IdempotencyConflictError."""

    async def save_run(
        self, run: Any, items: Sequence[dict[str, Any]] = ()
    ) -> None:
        """Persist ForecastRun and line-item ForecastItem rows."""

    async def get_run(self, run_id: str) -> Any:
        """Retrieve ForecastRun by run_id or raise ResourceNotFoundError."""

    async def save_feedback_override(self, record: dict[str, Any]) -> None:
        """Append manager override feedback event."""

    async def save_monitoring_metrics(self, metrics: dict[str, Any]) -> None:
        """Save latest evaluation / drift snapshot."""

    async def get_monitoring_metrics(self) -> dict[str, Any]:
        """Return aggregated runtime, FVA, and drift metrics."""
