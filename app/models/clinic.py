"""Clinic ORM model."""

from __future__ import annotations

from sqlalchemy import Boolean, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Clinic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Healthcare clinic location."""

    __tablename__ = "clinics"
    __table_args__ = (
        Index("ix_clinics_city", "city"),
        Index("ix_clinics_is_active_city", "is_active", "city"),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    contact_number: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    doctors = relationship("Doctor", back_populates="clinic", lazy="raise")
