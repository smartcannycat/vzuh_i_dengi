"""Use case for ingesting data batches and executing 6 Data Quality Gates."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.domain.entities import BranchProfile, CanonicalDataset, DQReport
from app.domain.ports import DatasetLoaderPort, DQValidatorPort
from app.infrastructure.db.repositories import InMemoryStateRepository


@dataclass(frozen=True)
class IngestOutcome:
    """Ingested canonical dataset paired with its DQ audit report."""

    run_id: str
    dataset: CanonicalDataset
    dq_report: DQReport


class IngestService:
    """Loads source data via injected adapter and enforces DQ-01..DQ-06."""

    def __init__(
        self,
        *,
        loader: DatasetLoaderPort,
        dq_engine: DQValidatorPort,
        state_repo: InMemoryStateRepository,
    ) -> None:
        self.loader = loader
        self.dq_engine = dq_engine
        self.state_repo = state_repo

    async def ingest_directory(
        self,
        source_dir: Path,
        branch: BranchProfile,
        *,
        data_version: str | None = None,
        dish_routes: Mapping[str, str] | None = None,
    ) -> IngestOutcome:
        """Load dataset, run DQ Gates, and persist DQ audit logs."""
        load_kwargs: dict[str, object] = {"data_version": data_version}
        if dish_routes is not None:
            load_kwargs["dish_routes"] = dish_routes
        dataset = self.loader.load(  # type: ignore[arg-type]
            source_dir, branch, **load_kwargs
        )
        report = self.dq_engine.validate(dataset)
        run_id = str(uuid.uuid4())
        await self.state_repo.save_dq_report(run_id, report)
        return IngestOutcome(run_id=run_id, dataset=dataset, dq_report=report)
