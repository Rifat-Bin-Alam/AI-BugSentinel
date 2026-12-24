"""FastAPI application serving BugSentinel AI ML inference, history, settings, and simulations."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.jobs import ScanJobManager
from backend.schemas import (
    APP_VERSION,
    HealthResponse,
    SampleScanRequest,
    SettingsUpdateRequest,
    SimulationRequest,
)
from backend.services import MAX_UPLOAD_BYTES, WebDetectionService, _sanitize_error_message
from backend.storage import WebHistoryStore

logger = logging.getLogger("bugsentinel.web")

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND_DIST = _REPO_ROOT / "frontend" / "dist"

detection_service = WebDetectionService()
history_store = WebHistoryStore()
job_manager = ScanJobManager(max_workers=2)


def _get_cors_origins() -> list[str]:
    env_origins = os.environ.get("BUGSENTINEL_CORS_ORIGINS", "").strip()
    if env_origins:
        return [o.strip() for o in env_origins.split(",") if o.strip()]
    return [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    detection_service.load_model()
    yield
    job_manager.shutdown()


app = FastAPI(
    title="BugSentinel AI API",
    description="REST API wrapping the validated BugSentinel AI ML anomaly detection engine.",
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error")
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal server error: {_sanitize_error_message(exc)}"},
    )


@app.get("/api/health", response_model=HealthResponse)
def health() -> dict[str, Any]:
    return detection_service.get_health_info()


@app.get("/api/model/info")
def model_info() -> dict[str, Any]:
    if not detection_service.is_loaded:
        raise HTTPException(
            status_code=503, detail=detection_service.load_error or "Model not loaded"
        )
    return detection_service.get_model_info()


@app.get("/api/dashboard/summary")
def dashboard_summary(include_synthetic: bool = Query(default=False)) -> dict[str, Any]:
    summary = history_store.get_dashboard_summary(include_synthetic=include_synthetic)
    health_data = detection_service.get_health_info()
    model_holdout = None
    operating_points: dict[str, Any] = {}
    if detection_service.is_loaded:
        info = detection_service.get_model_info()
        model_holdout = info.get("holdout_metrics")
        operating_points = info.get("operating_points", {})
    summary["model_status"] = health_data
    summary["benchmark_holdout"] = model_holdout
    summary["operating_points"] = operating_points
    return summary


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return history_store.get_public_settings()


@app.put("/api/settings")
def update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
    patch = req.model_dump(exclude_unset=True)
    return history_store.update_settings(patch)


@app.post("/api/settings/reset")
def reset_settings() -> dict[str, Any]:
    return history_store.reset_settings()


@app.post("/api/scans/upload")
async def upload_and_scan(
    file: UploadFile = File(...),
    operating_point: str = Form(default="balanced_f1"),
    max_lines: int = Form(default=0),
    save_to_history: bool = Form(default=True),
    async_mode: bool = Form(default=True),
) -> dict[str, Any]:
    if not detection_service.is_loaded:
        raise HTTPException(
            status_code=503, detail=detection_service.load_error or "Model not loaded"
        )

    # Read at most MAX_UPLOAD_BYTES + 1 to prevent unbounded RAM allocation.
    raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size ({MAX_UPLOAD_BYTES // (1024 * 1024)} MiB).",
        )

    try:
        safe_name, lines = detection_service.validate_upload(file.filename or "upload.log", raw_bytes)
    except OverflowError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    file_size = len(raw_bytes)
    store = history_store

    def _run(progress_cb=None, cancel_event=None) -> dict[str, Any]:
        if cancel_event is not None and cancel_event.is_set():
            return {"cancelled": True}
        bundle = detection_service.scan_lines(
            lines=lines,
            source_name=safe_name,
            operating_point=operating_point,
            max_lines=max_lines,
            progress_cb=progress_cb,
        )
        if cancel_event is not None and cancel_event.is_set():
            return {"cancelled": True}
        scan_id = None
        if save_to_history:
            scan_id = store.record_scan(
                source_name=safe_name,
                file_size_bytes=file_size,
                duration_sec=bundle["duration_sec"],
                result_bundle=bundle,
                status="Completed",
                is_synthetic=False,
            )
        return {
            "scan_id": scan_id,
            "source_name": safe_name,
            "duration_sec": bundle["duration_sec"],
            "summary": bundle["summary"],
            "operating_point": bundle["operating_point"],
            "parse_stats": bundle.get("parse_stats", {}),
        }

    if async_mode:
        job = job_manager.submit(safe_name, _run)
        return {"mode": "async", **job}

    try:
        return {"mode": "sync", **_run()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Synchronous scan failed")
        raise HTTPException(
            status_code=500, detail=f"Scan failed: {_sanitize_error_message(exc)}"
        ) from exc


@app.post("/api/scans/sample")
def scan_sample(req: SampleScanRequest) -> dict[str, Any]:
    if not detection_service.is_loaded:
        raise HTTPException(
            status_code=503, detail=detection_service.load_error or "Model not loaded"
        )

    store = history_store

    def _run(progress_cb=None, cancel_event=None) -> dict[str, Any]:
        if cancel_event is not None and cancel_event.is_set():
            return {"cancelled": True}
        safe_name, file_size, bundle = detection_service.scan_sample_log(
            operating_point=req.operating_point,
            max_lines=req.max_lines,
            progress_cb=progress_cb,
        )
        if cancel_event is not None and cancel_event.is_set():
            return {"cancelled": True}
        scan_id = None
        if req.save_to_history:
            scan_id = store.record_scan(
                source_name=safe_name,
                file_size_bytes=file_size,
                duration_sec=bundle["duration_sec"],
                result_bundle=bundle,
                status="Completed",
                is_synthetic=False,
            )
        return {
            "scan_id": scan_id,
            "source_name": safe_name,
            "duration_sec": bundle["duration_sec"],
            "summary": bundle["summary"],
            "operating_point": bundle["operating_point"],
            "parse_stats": bundle.get("parse_stats", {}),
        }

    if req.async_mode:
        return {"mode": "async", **job_manager.submit("hdfs_sample.log", _run)}
    return {"mode": "sync", **_run()}


@app.get("/api/scans/jobs/{job_id}")
def get_scan_job(job_id: str) -> dict[str, Any]:
    job = job_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Scan job not found.")
    return job


@app.post("/api/scans/jobs/{job_id}/cancel")
def cancel_scan_job(job_id: str) -> dict[str, Any]:
    job = job_manager.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Scan job not found.")
    return job


@app.get("/api/history")
def list_history(
    include_synthetic: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=500),
    search: str = Query(default=""),
) -> dict[str, Any]:
    items = history_store.list_scans(
        include_synthetic=include_synthetic, limit=limit, search=search
    )
    return {"items": items, "total": len(items)}


@app.get("/api/history/{scan_id}")
def get_history_item(scan_id: int) -> dict[str, Any]:
    scan = history_store.get_scan(scan_id)
    if scan is None:
        raise HTTPException(status_code=404, detail="Scan not found.")
    bundle = scan.pop("result_bundle")
    scan["summary"] = bundle.get("summary", {})
    scan["operating_point_info"] = bundle.get("operating_point", {})
    scan["parse_stats"] = bundle.get("parse_stats", {})
    return scan


@app.get("/api/history/{scan_id}/results")
def get_scan_results(
    scan_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=10, le=200),
    search: str = Query(default=""),
    label: str = Query(default="All"),
    severity: str = Query(default="All"),
    sort_by: str = Query(default="anomaly_score"),
    sort_dir: str = Query(default="desc"),
) -> dict[str, Any]:
    res = history_store.query_results(
        scan_id=scan_id,
        page=page,
        page_size=page_size,
        search=search,
        label=label,
        severity=severity,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    if res is None:
        raise HTTPException(status_code=404, detail="Scan not found.")
    return res


@app.get("/api/history/{scan_id}/results/{entity_id}")
def get_detection_detail(scan_id: int, entity_id: str) -> dict[str, Any]:
    found = history_store.get_result_by_entity(scan_id, entity_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Detection record not found.")
    scan, record = found
    thr = scan["result_bundle"].get("operating_point", {}).get("anomaly_threshold")
    explanation = detection_service.build_detail_explanation(record, threshold=thr)
    return {
        "scan_id": scan_id,
        "source_name": scan["source_name"],
        "is_synthetic": scan["is_synthetic"],
        "operating_point": scan["result_bundle"].get("operating_point", {}),
        "record": record,
        "explanation_detail": explanation,
    }


@app.get("/api/history/{scan_id}/export")
def export_scan(
    scan_id: int, format: str = Query(default="json", pattern="^(csv|json)$")
) -> Response:
    scan = history_store.get_scan(scan_id)
    if scan is None:
        raise HTTPException(status_code=404, detail="Scan not found.")

    if format == "csv":
        data = detection_service.build_csv_bytes(scan["result_bundle"].get("predictions", []))
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="bugsentinel_scan_{scan_id}.csv"'},
        )

    data = detection_service.build_json_bytes(scan)
    return Response(
        content=data,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="bugsentinel_scan_{scan_id}.json"'},
    )


@app.delete("/api/history/{scan_id}")
def delete_scan(scan_id: int) -> dict[str, Any]:
    deleted = history_store.delete_scan(scan_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Scan not found.")
    return {"deleted": True, "scan_id": scan_id}


@app.delete("/api/history")
def clear_history() -> dict[str, Any]:
    count = history_store.clear_all()
    return {"cleared": True, "deleted_count": count}


@app.get("/api/simulation/scenarios")
def list_scenarios() -> dict[str, Any]:
    return {"scenarios": detection_service.list_simulation_scenarios()}


@app.post("/api/simulation/run")
def run_simulation(req: SimulationRequest) -> dict[str, Any]:
    if not detection_service.is_loaded:
        raise HTTPException(
            status_code=503, detail=detection_service.load_error or "Model not loaded"
        )
    try:
        result = detection_service.run_simulation(
            scenario_key=req.scenario_key,
            num_blocks=req.num_blocks,
            anomaly_ratio=req.anomaly_ratio,
            seed=req.seed,
            operating_point=req.operating_point,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    scan_id = None
    if req.save_to_history:
        scan_id = history_store.record_scan(
            source_name=result["source_name"],
            file_size_bytes=0,
            duration_sec=result["duration_sec"],
            result_bundle=result,
            status="Completed",
            is_synthetic=True,
        )

    return {
        "scan_id": scan_id,
        "is_synthetic": True,
        "scenario_key": result["scenario_key"],
        "scenario_title": result["scenario_title"],
        "seed": result["seed"],
        "duration_sec": result["duration_sec"],
        "operating_point": result["operating_point"],
        "summary": result["summary"],
        "evaluation_metrics": result["evaluation_metrics"],
        "predictions": result["predictions"],
        "sample_generated_logs": result["sample_generated_logs"],
        "total_generated_lines": result["total_generated_lines"],
    }


def _mount_frontend_spa(target_app: FastAPI, dist_dir: Path) -> None:
    """Mount built React SPA assets when BUGSENTINEL_SERVE_FRONTEND=1."""
    index_file = dist_dir / "index.html"
    assets_dir = dist_dir / "assets"
    if not index_file.exists():
        logger.warning("BUGSENTINEL_SERVE_FRONTEND=1 but frontend dist/index.html is missing.")
        return

    if assets_dir.exists():
        target_app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    dist_resolved = dist_dir.resolve()

    @target_app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (dist_resolved / full_path).resolve()
        if full_path and candidate.is_file() and dist_resolved in candidate.parents:
            return FileResponse(str(candidate))
        return FileResponse(str(index_file))


if os.environ.get("BUGSENTINEL_SERVE_FRONTEND", "").strip() == "1":
    _mount_frontend_spa(app, _FRONTEND_DIST)
