"""Doctor ORM model."""

from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Doctor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Doctor practicing at a specific clinic."""

    __tablename__ = "doctors"
    __table_args__ = (
        UniqueConstraint("id", "clinic_id", name="uq_doctors_id_clinic_id"),
        CheckConstraint(
            "consultation_duration >= 5 AND consultation_duration <= 240",
            name="ck_doctors_consultation_duration",
        ),
        Index("ix_doctors_clinic_id", "clinic_id"),
        Index("ix_doctors_specialization", "specialization"),
        Index("ix_doctors_clinic_specialization", "clinic_id", "specialization"),
    )

    clinic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("clinics.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    specialization: Mapped[str] = mapped_column(String(100), nullable=False)
    consultation_duration: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    clinic = relationship("Clinic", back_populates="doctors", lazy="raise")
