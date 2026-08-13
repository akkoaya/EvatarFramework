"""Read-only REST endpoints for recorded benchmark runs."""

from __future__ import annotations

from typing import Any

from ..benchmark.report import list_runs, load_run_document, validate_run_id
from ..core.config import Settings


def create_benchmark_router(settings: Settings) -> Any:
    try:
        from fastapi import APIRouter, HTTPException
    except ImportError as exc:
        raise RuntimeError("fastapi is required for benchmark APIs") from exc

    router = APIRouter(prefix="/api")

    @router.get("/benchmarks")
    def benchmarks() -> dict[str, Any]:
        return {"items": [run.list_summary() for run in list_runs(settings.data_dir)]}

    @router.get("/benchmarks/{run_id}")
    def benchmark(run_id: str) -> dict[str, Any]:
        if not validate_run_id(run_id):
            raise HTTPException(status_code=404, detail="run not found")
        run = load_run_document(settings.data_dir, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        return run.to_dict()

    return router
