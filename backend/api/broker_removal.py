"""Data broker opt-out API endpoints."""

from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, BackgroundTasks
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from db.database import get_db
from db.models import RemovalRequest
from scrapers.broker_list import BrokerListParser
from scrapers.opt_out_runner import OptOutRunner

router = APIRouter()


class StartRemovalRequest(BaseModel):
    name: str
    email: EmailStr
    phone: str | None = None
    frameworks: list[str] = ["DPDP", "GDPR", "CCPA"]


class RemovalStatusResponse(BaseModel):
    id: int
    broker_name: str
    broker_domain: str
    status: str
    submitted_at: datetime
    deadline_at: datetime | None
    notes: str


@router.post("/run", summary="Start automated opt-out run across all known brokers")
async def run_removal(
    req: StartRemovalRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Triggers the automated opt-out runner in the background.
    Returns immediately with a job ID; poll /status for progress.
    """
    background_tasks.add_task(_run_removal_job, req, db)
    return {
        "message": "Opt-out run started",
        "estimated_brokers": "200+",
        "note": "This will run for several minutes. Check /api/brokers/status for progress."
    }


async def _run_removal_job(req: StartRemovalRequest, db: AsyncSession):
    parser = BrokerListParser()
    brokers = await parser.load_all()

    runner = OptOutRunner(
        user_email=req.email,
        user_name=req.name,
        user_phone=req.phone,
        concurrency=8
    )
    results = await runner.run_all(brokers)

    # Persist results to DB
    for result in results:
        framework = req.frameworks[0] if req.frameworks else "GDPR"
        deadline_days = {"DPDP": 90, "GDPR": 30, "CCPA": 45}.get(framework, 30)

        entry = RemovalRequest(
            broker_name=result["broker"],
            broker_domain=result["domain"],
            request_type=framework,
            status=result["status"],
            submitted_at=datetime.utcnow(),
            deadline_at=datetime.utcnow() + timedelta(days=deadline_days),
            notes=result.get("reason", "")
        )
        db.add(entry)
    await db.commit()


@router.get("/status", response_model=list[RemovalStatusResponse])
async def get_status(db: AsyncSession = Depends(get_db)):
    """List all removal requests and their current status."""
    result = await db.execute(
        select(RemovalRequest).order_by(RemovalRequest.submitted_at.desc())
    )
    return result.scalars().all()


@router.get("/overdue", summary="List requests past their legal deadline")
async def get_overdue(db: AsyncSession = Depends(get_db)):
    """Returns brokers who have not responded within the legal deadline."""
    now = datetime.utcnow()
    result = await db.execute(
        select(RemovalRequest).where(
            RemovalRequest.deadline_at < now,
            RemovalRequest.status.not_in(["CONFIRMED", "VERIFIED"])
        )
    )
    overdue = result.scalars().all()
    return {
        "count": len(overdue),
        "overdue": [{"broker": r.broker_name, "deadline": r.deadline_at,
                     "days_overdue": (now - r.deadline_at).days} for r in overdue],
        "action": "Escalate to Data Protection Board of India (DPBI) for DPDP violations"
    }


@router.get("/brokers/list", summary="Fetch current list of known data brokers/apps")
async def list_brokers(
    sector: str | None = None,
    region: str | None = None,
    difficulty: str | None = None
):
    """
    List all known apps/brokers with opt-out links.

    Filter by:
    - sector: social_media | dating | gaming | streaming | ecommerce | food_delivery |
               travel | fintech | productivity | health | education | india_apps |
               data_broker | cloud_storage | messaging | news_media | advertising |
               content | freelance | security
    - region: GLOBAL | US | EU | IN
    - difficulty: EASY | MEDIUM | HARD | VERY_HARD
    """
    parser = BrokerListParser()
    brokers = await parser.load_all()

    if sector:
        brokers = [b for b in brokers if b.sector.lower() == sector.lower()]
    if region:
        brokers = [b for b in brokers if b.region.upper() == region.upper()]
    if difficulty:
        brokers = [b for b in brokers if b.difficulty.upper() == difficulty.upper()]

    # Group by sector for easy frontend consumption
    from collections import defaultdict
    by_sector: dict[str, list] = defaultdict(list)
    for b in brokers:
        by_sector[b.sector].append({
            "name": b.name,
            "domain": b.domain,
            "opt_out_url": b.opt_out_url,
            "method": b.opt_out_method,
            "difficulty": b.difficulty,
            "requires_account": b.requires_account,
            "requires_id": b.requires_id,
            "email_endpoint": b.email_endpoint,
            "legal_basis": b.legal_basis,
            "notes": b.notes,
            "region": b.region,
            "sector": b.sector
        })

    return {
        "total": len(brokers),
        "sectors": dict(by_sector),
        "sector_counts": {s: len(items) for s, items in by_sector.items()}
    }


@router.get("/brokers/sectors", summary="List available sectors and entry counts")
async def list_sectors():
    """Returns sector summary — useful for populating the dashboard sector picker."""
    parser = BrokerListParser()
    brokers = await parser.load_all()
    from collections import Counter
    counts = Counter(b.sector for b in brokers)
    return {
        "sectors": [
            {"sector": s, "count": c, "label": s.replace("_", " ").title()}
            for s, c in sorted(counts.items())
        ]
    }


@router.get("/brokers/{domain}", summary="Get opt-out details for a specific domain")
async def get_broker(domain: str):
    """Look up opt-out instructions for a specific app/broker by domain."""
    parser = BrokerListParser()
    brokers = await parser.load_all()
    match = next((b for b in brokers if domain.lower() in b.domain.lower()), None)
    if not match:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"No opt-out entry found for domain: {domain}")
    return {
        "name": match.name,
        "domain": match.domain,
        "opt_out_url": match.opt_out_url,
        "method": match.opt_out_method,
        "difficulty": match.difficulty,
        "requires_account": match.requires_account,
        "requires_id": match.requires_id,
        "email_endpoint": match.email_endpoint,
        "api_endpoint": match.api_endpoint,
        "legal_basis": match.legal_basis,
        "notes": match.notes,
        "region": match.region,
        "sector": match.sector
    }
