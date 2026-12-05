"""Interactive web playground UI and offline FVA summary endpoints."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request  # type: ignore[import-not-found]
from fastapi.responses import HTMLResponse  # type: ignore[import-not-found]

_PLAYGROUND_PATH = Path(__file__).resolve().parent / "static" / "playground.html"


def _resolve_fva_dir(container: Any) -> Path:
    raw = os.environ.get("ML_FVA_DIR")
    if raw:
        return Path(raw)
    return container.settings.artifacts_dir.parent


def build_demo_router() -> APIRouter:
    """Serve zero-build Playground UI at / and FVA report summary JSON."""
    router = APIRouter(tags=["playground"])

    @router.get("/", response_class=HTMLResponse)
    async def playground_home() -> HTMLResponse:
        html = _PLAYGROUND_PATH.read_text(encoding="utf-8")
        return HTMLResponse(content=html)

    @router.get("/api/v1/demo/summary")
    async def demo_summary(request: Request) -> dict[str, Any]:
        c = request.app.state.container
        fva_dir = _resolve_fva_dir(c)
        synth_dir = c.settings.data_dir / "synthetic"
        scenarios_available = [
            name
            for name in ("base", "weak", "strong")
            if (synth_dir / name).exists()
        ]
        fva_reports: dict[str, Any] = {}
        for name in ("base", "weak", "strong"):
            report_path = fva_dir / f"fva_{name}.json"
            if report_path.exists():
                fva_reports[name] = json.loads(
                    report_path.read_text(encoding="utf-8")
                )
        return {
            "branch_id": "tukhachevskogo-31",
            "champion_version": c.state_repo.champion_version,
            "available_models": c.artifact_store.list_model_versions(),
            "available_scenarios": scenarios_available,
            "fva_reports": fva_reports,
        }

    return router
