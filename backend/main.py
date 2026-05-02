"""
SanitizeMe Backend API
FastAPI server that handles:
  - Data broker opt-out automation
  - Legal erasure request generation (DPDP/GDPR/CCPA)
  - Archive (Wayback / Common Crawl) removal
  - Breach monitoring
  - Removal request status tracking
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.broker_removal import router as broker_router
from api.legal_templates import router as legal_router
from api.archive_removal import router as archive_router
from api.breach_monitor import router as breach_router
from api.temp_email import router as email_router
from api.public_scan import router as scan_router
from api.account_discovery import router as discovery_router
from api.phone_discovery import router as phone_router
from api.report_generator import router as report_router
from api.oauth_integrations import router as oauth_router
from api.bulk_actions import router as bulk_router
from db.database import init_db
from scrapers.opt_out_runner import OptOutRunner


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    await init_db()
    yield
    # Cleanup on shutdown


app = FastAPI(
    title="SanitizeMe API",
    description="Digital identity erasure and sanitization backend",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(broker_router,    prefix="/api/brokers",    tags=["Data Brokers"])
app.include_router(legal_router,     prefix="/api/legal",      tags=["Legal Requests"])
app.include_router(scan_router,      prefix="/api/public",     tags=["Public Scan"])
app.include_router(archive_router,   prefix="/api/archives",   tags=["Archive Removal"])
app.include_router(breach_router,    prefix="/api/breach",     tags=["Breach Monitor"])
app.include_router(email_router,     prefix="/api/email",      tags=["Temp Email"])
app.include_router(discovery_router, prefix="/api/discovery",  tags=["Account Discovery"])
app.include_router(phone_router,     prefix="/api/phone",      tags=["Phone Discovery"])
app.include_router(report_router,    prefix="/api/report",     tags=["PDF Report"])
app.include_router(oauth_router,     prefix="/api/oauth",      tags=["OAuth Integrations"])
app.include_router(bulk_router,      prefix="/api/bulk",       tags=["Bulk Actions"])


@app.get("/health")
async def health():
    return {"status": "ok", "service": "SanitizeMe API"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
