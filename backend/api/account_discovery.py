"""Account discovery and deletion guide API endpoints."""

import asyncio
from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, EmailStr
from dataclasses import asdict
from scrapers.account_discovery import get_engine, DiscoveryReport

router = APIRouter()

# In-memory job store (use Redis in production)
_jobs: dict[str, dict] = {}


class ScanRequest(BaseModel):
    email: EmailStr


@router.post("/scan", summary="Start full account discovery scan")
async def start_scan(req: ScanRequest, background_tasks: BackgroundTasks):
    """
    Starts a full account discovery scan in the background.
    Returns a job_id — poll /scan/{job_id} for results.
    Takes 30-120 seconds (holehe checks 120+ sites).
    """
    job_id = f"scan_{req.email.replace('@','_').replace('.','_')}_{int(asyncio.get_event_loop().time())}"
    _jobs[job_id] = {"status": "running", "email": str(req.email), "result": None}

    background_tasks.add_task(_run_scan, job_id, str(req.email))
    return {
        "job_id": job_id,
        "status": "started",
        "message": "Full scan started. Checking 200+ services. Poll /api/discovery/scan/{job_id} for results.",
        "estimated_seconds": 90
    }


@router.get("/scan/{job_id}", summary="Get scan results")
async def get_scan_results(job_id: str):
    if job_id not in _jobs:
        raise HTTPException(404, "Job not found")

    job = _jobs[job_id]
    if job["status"] == "running":
        return {"status": "running", "message": "Still scanning — holehe is checking 120+ sites..."}

    if job["status"] == "error":
        return {"status": "error", "message": job.get("error", "Unknown error")}

    report: DiscoveryReport = job["result"]

    # Combine confirmed FOUND + unverified POSSIBLE (non-broker) so things like
    # ChatGPT/AI platforms and social sites with POSSIBLE status are not silently dropped.
    non_broker_possible = [a for a in report.possible if a.category != "data_broker"]
    all_display = report.found + non_broker_possible

    return {
        "status": "complete",
        "email": report.email,
        "scan_duration_seconds": report.scan_duration_seconds,
        "total_sites_checked": report.total_checked,
        "summary": report.summary,
        "found_accounts": [
            {
                "service": a.service,
                "category": a.category,
                "status": a.status,
                "evidence": a.evidence,
                "profile_url": a.profile_url,
                "delete_url": a.delete_url,
                "delete_difficulty": a.delete_difficulty,
                "delete_guide": a.delete_guide,
                "source": a.source
            }
            for a in all_display
        ],
        "data_brokers": [
            {
                "service": a.service,
                "search_url": a.profile_url,
                "delete_url": a.delete_url,
                "difficulty": a.delete_difficulty,
                "guide": a.delete_guide
            }
            for a in report.possible if a.category == "data_broker"
        ],
        "google_guide": [
            {
                "title": t.get("name", t.get("title", "")),
                "url": t.get("delete_url", t.get("url", "")),
                "description": f"{t.get('description', '')} — {t.get('action', '')}",
                "category": t.get("risk", "")
            }
            for t in (report.google_guide.get("tools", []) if isinstance(report.google_guide, dict) else report.google_guide)
        ],
        "breaches": report.breaches
    }


@router.post("/scan/sync", summary="Synchronous scan (waits for result — dev only)")
async def scan_sync(req: ScanRequest):
    """Blocks until scan completes. Use async version (/scan) in production."""
    engine = get_engine()
    report = await engine.scan(str(req.email))
    return {
        "status": "complete",
        "email": report.email,
        "scan_duration_seconds": report.scan_duration_seconds,
        "total_checked": report.total_checked,
        "summary": report.summary,
        "found_accounts": [
            {
                "service": a.service,
                "category": a.category,
                "status": a.status,
                "evidence": a.evidence,
                "delete_url": a.delete_url,
                "delete_difficulty": a.delete_difficulty,
                "delete_guide": a.delete_guide
            }
            for a in sorted(report.found, key=lambda x: x.delete_difficulty)
        ],
        "data_brokers": [
            {
                "service": a.service,
                "search_url": a.profile_url,
                "delete_url": a.delete_url,
                "difficulty": a.delete_difficulty,
                "guide": a.delete_guide
            }
            for a in report.possible if a.category == "data_broker"
        ],
        "google_guide": report.google_guide
    }


async def _run_scan(job_id: str, email: str):
    try:
        engine = get_engine()
        report = await engine.scan(email)
        _jobs[job_id] = {"status": "complete", "email": email, "result": report}
    except Exception as e:
        _jobs[job_id] = {"status": "error", "email": email, "error": str(e), "result": None}
