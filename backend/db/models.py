"""Database models for removal request tracking."""

from datetime import datetime
from sqlalchemy import String, Integer, DateTime, Boolean, Text, Float
from sqlalchemy.orm import Mapped, mapped_column
from db.database import Base


class RemovalRequest(Base):
    """Tracks a single opt-out request to a data broker or platform."""
    __tablename__ = "removal_requests"

    id:             Mapped[int]      = mapped_column(Integer, primary_key=True, autoincrement=True)
    broker_name:    Mapped[str]      = mapped_column(String(256))
    broker_domain:  Mapped[str]      = mapped_column(String(256))
    request_type:   Mapped[str]      = mapped_column(String(64))    # GDPR, DPDP, CCPA, DIRECT
    status:         Mapped[str]      = mapped_column(String(64), default="PENDING")
    # PENDING → SUBMITTED → CONFIRMED → VERIFIED → FAILED → ESCALATED
    submitted_at:   Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    confirmed_at:   Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deadline_at:    Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    escalated_at:   Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    confirmation_ref: Mapped[str]    = mapped_column(String(512), default="")
    notes:          Mapped[str]      = mapped_column(Text, default="")
    auto_recheck:   Mapped[bool]     = mapped_column(Boolean, default=True)
    recheck_after:  Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ArchiveRemoval(Base):
    """Tracks Wayback Machine / Common Crawl removal requests."""
    __tablename__ = "archive_removals"

    id:           Mapped[int]      = mapped_column(Integer, primary_key=True, autoincrement=True)
    source:       Mapped[str]      = mapped_column(String(64))    # WAYBACK, COMMON_CRAWL
    target_url:   Mapped[str]      = mapped_column(Text)
    status:       Mapped[str]      = mapped_column(String(64), default="PENDING")
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    resolved_at:  Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes:        Mapped[str]      = mapped_column(Text, default="")


class BreachEvent(Base):
    """Records detected breach events for an identity."""
    __tablename__ = "breach_events"

    id:              Mapped[int]      = mapped_column(Integer, primary_key=True, autoincrement=True)
    email:           Mapped[str]      = mapped_column(String(512))
    breach_name:     Mapped[str]      = mapped_column(String(256))
    breach_domain:   Mapped[str]      = mapped_column(String(256))
    breach_date:     Mapped[str]      = mapped_column(String(64))
    pwn_count:       Mapped[int]      = mapped_column(Integer, default=0)
    data_classes:    Mapped[str]      = mapped_column(Text)          # JSON array
    severity:        Mapped[str]      = mapped_column(String(32))
    detected_at:     Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    remediated:      Mapped[bool]     = mapped_column(Boolean, default=False)
    remediated_at:   Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
