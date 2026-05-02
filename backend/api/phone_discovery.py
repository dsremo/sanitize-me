"""
Phone Discovery API
POST /api/phone/scan        — async background job
GET  /api/phone/scan/{id}  — poll result
POST /api/phone/scan/sync  — blocking (dev/testing)
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from scrapers.phone_discovery import PhoneReport, get_phone_engine

router = APIRouter()

# In-memory job store (swap for Redis/DB in production)
_jobs: dict[str, dict] = {}


class PhoneScanRequest(BaseModel):
    phone: str
    numverify_api_key: Optional[str] = None
    truecaller_auth_token: Optional[str] = None


@router.post("/scan")
async def start_phone_scan(req: PhoneScanRequest, background_tasks: BackgroundTasks):
    """Start an async phone scan job. Returns job_id — poll /scan/{job_id} for results."""
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"status": "running", "phone": req.phone, "result": None, "error": None}
    background_tasks.add_task(_run_scan, job_id, req)
    return {"job_id": job_id, "status": "running", "message": f"Scan started for {req.phone}"}


@router.get("/scan/{job_id}")
async def get_phone_scan(job_id: str):
    """Poll scan result by job ID."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] == "running":
        return {"job_id": job_id, "status": "running"}
    if job["status"] == "error":
        return {"job_id": job_id, "status": "error", "error": job["error"]}
    return {"job_id": job_id, "status": "complete", "result": _serialize(job["result"])}


@router.post("/scan/sync")
async def sync_phone_scan(req: PhoneScanRequest):
    """Blocking scan (for dev/testing). Returns result immediately."""
    engine = get_phone_engine()
    if req.numverify_api_key:
        engine.numverify_key = req.numverify_api_key
    if req.truecaller_auth_token:
        engine.truecaller_token = req.truecaller_auth_token
    report = await engine.scan(req.phone)
    return _serialize(report)


# ─────────────────────────────────────────────────────────────────────────────

async def _run_scan(job_id: str, req: PhoneScanRequest):
    try:
        engine = get_phone_engine()
        if req.numverify_api_key:
            engine.numverify_key = req.numverify_api_key
        if req.truecaller_auth_token:
            engine.truecaller_token = req.truecaller_auth_token
        report = await engine.scan(req.phone)
        _jobs[job_id]["result"] = report
        _jobs[job_id]["status"] = "complete"
    except Exception as e:
        _jobs[job_id]["status"] = "error"
        _jobs[job_id]["error"] = str(e)


def _serialize(report: PhoneReport) -> dict:
    if report is None:
        return {}

    def _r(x):
        if hasattr(x, "__dict__"):
            return {k: _r(v) for k, v in x.__dict__.items()}
        if isinstance(x, list):
            return [_r(i) for i in x]
        if isinstance(x, dict):
            return {k: _r(v) for k, v in x.items()}
        return x

    return _r(report)
