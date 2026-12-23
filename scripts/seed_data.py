"""Idempotent synthetic data seeder for Ahmedabad multi-specialty clinics.

Uses synthetic healthcare data only. Safe to execute repeatedly without duplicates.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.core.database import DatabaseManager
from app.core.security import hash_password
from app.models.clinic import Clinic
from app.models.doctor import Doctor
from app.models.user import User, UserRole
from sqlalchemy import select

SYNTHETIC_CLINICS = [
    {
        "name": "Navrangpura Care Clinic",
        "address": "101 Heritage Plaza, CG Road, Navrangpura",
        "city": "Ahmedabad",
        "contact_number": "+91-79-2640-1001",
    },
    {
        "name": "Satellite Multi-Specialty Center",
        "address": "42 Jodhpur Cross Road, Satellite",
        "city": "Ahmedabad",
        "contact_number": "+91-79-2686-2002",
    },
    {
        "name": "Bopal Family Health Hub",
        "address": "18 South Bopal Main Road, Bopal",
        "city": "Ahmedabad",
        "contact_number": "+91-79-2970-3003",
    },
    {
        "name": "Maninagar Wellness Clinic",
        "address": "77 Kankaria Link Road, Maninagar",
        "city": "Ahmedabad",
        "contact_number": "+91-79-2545-4004",
    },
]

SYNTHETIC_DOCTORS = [
    ("Navrangpura Care Clinic", "Dr. Meera Shah", "Cardiology", 30),
    ("Navrangpura Care Clinic", "Dr. Rohan Mehta", "General Medicine", 15),
    ("Navrangpura Care Clinic", "Dr. Kavita Desai", "Dermatology", 20),
    ("Satellite Multi-Specialty Center", "Dr. Vivek Joshi", "Orthopedics", 30),
    ("Satellite Multi-Specialty Center", "Dr. Ananya Trivedi", "Pediatrics", 20),
    ("Bopal Family Health Hub", "Dr. Siddharth Patel", "General Medicine", 15),
    ("Bopal Family Health Hub", "Dr. Priya Nair", "ENT", 20),
    ("Maninagar Wellness Clinic", "Dr. Harshvardhan Gohil", "Neurology", 45),
]


async def seed() -> None:
    settings = get_settings()
    db = DatabaseManager(settings)

    admin_email = settings.seed_admin_email.strip().lower()
    admin_password = (
        settings.seed_admin_password or os.getenv("SEED_ADMIN_PASSWORD") or "DemoAdmin!2027"
    )
    patient_email = settings.seed_patient_email.strip().lower()
    patient_password = (
        settings.seed_patient_password or os.getenv("SEED_PATIENT_PASSWORD") or "DemoPatient!2027"
    )

    try:
        async with db.session_factory() as session:
            # Seed clinics
            clinic_map: dict[str, Clinic] = {}
            for data in SYNTHETIC_CLINICS:
                existing = (
                    await session.execute(select(Clinic).where(Clinic.name == data["name"]))
                ).scalar_one_or_none()
                if existing is None:
                    existing = Clinic(**data, is_active=True)
                    session.add(existing)
                    await session.flush()
                clinic_map[existing.name] = existing

            # Seed doctors
            for clinic_name, full_name, specialization, duration in SYNTHETIC_DOCTORS:
                clinic = clinic_map[clinic_name]
                existing_doc = (
                    await session.execute(
                        select(Doctor).where(
                            Doctor.clinic_id == clinic.id,
                            Doctor.full_name == full_name,
                        )
                    )
                ).scalar_one_or_none()
                if existing_doc is None:
                    session.add(
                        Doctor(
                            clinic_id=clinic.id,
                            full_name=full_name,
                            specialization=specialization,
                            consultation_duration=duration,
                            is_available=True,
                        )
                    )

            # Seed synthetic admin & demo patient accounts
            for email, full_name, role, password in (
                (admin_email, "Synthetic Clinic Admin", UserRole.ADMIN.value, admin_password),
                (
                    patient_email,
                    "Aarav Patel (Synthetic)",
                    UserRole.PATIENT.value,
                    patient_password,
                ),
            ):
                existing_user = (
                    await session.execute(select(User).where(User.email == email))
                ).scalar_one_or_none()
                if existing_user is None:
                    session.add(
                        User(
                            full_name=full_name,
                            email=email,
                            password_hash=await hash_password(password),
                            role=role,
                            is_active=True,
                        )
                    )

            await session.commit()
            print(
                f"Seed complete: {len(SYNTHETIC_CLINICS)} clinics, "
                f"{len(SYNTHETIC_DOCTORS)} doctors, synthetic admin & patient ready."
            )
    finally:
        await db.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
