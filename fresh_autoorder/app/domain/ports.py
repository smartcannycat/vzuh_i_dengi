"""Architectural Protocol interfaces (ports) for DI."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Protocol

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
    """Estimates cumulative intraday sales profile W(h) on [10.0, 21.0]."""

    def fit(self, dataset: CanonicalDataset, *, train_end_date: dt.date) -> None:
        """Fit intraday profile strictly on clean days <= train_end_date."""

    def share_at(self, sku_id: str, hour: float) -> float:
        """Return cumulative daytime demand share W(h) in [0.0, 1.0]."""
