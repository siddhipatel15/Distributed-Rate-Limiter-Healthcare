"""Shared Pytest fixtures using real PostgreSQL and Redis instances."""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import httpx
import pytest_asyncio
import redis.asyncio as aioredis
from app.core.config import Settings
from app.core.security import hash_password
from app.main import create_app
from app.models.clinic import Clinic
from app.models.doctor import Doctor
from app.models.user import User, UserRole
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

TEST_DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://healthcare:test_password@localhost:5432/healthcare_test",
)
TEST_REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/1")


def build_test_settings(**overrides: Any) -> Settings:
    """Create isolated validated Settings for tests."""
    defaults: dict[str, Any] = {
        "app_env": "test",
        "database_url": TEST_DATABASE_URL,
        "redis_url": TEST_REDIS_URL,
        "jwt_secret_key": "test-jwt-secret-key-at-least-32-characters-long",
        "hmac_key": "test-hmac-secret-key-at-least-32-characters-long",
        "instance_id": "test-api-1",
        "rate_limit_enabled": True,
        "rate_limit_failure_mode": "closed",
        "fail_open_public_reads": False,
        "user_bucket_capacity": 10.0,
        "user_refill_tokens_per_second": 0.1,
        "ip_bucket_capacity": 50.0,
        "ip_refill_tokens_per_second": 0.5,
        "default_route_bucket_capacity": 100.0,
        "default_route_refill_tokens_per_second": 1.0,
        "doctors_bucket_capacity": 20.0,
        "doctors_refill_tokens_per_second": 0.5,
        "appointment_bucket_capacity": 10.0,
        "appointment_refill_tokens_per_second": 0.1,
        "auth_route_bucket_capacity": 30.0,
        "auth_route_refill_tokens_per_second": 1.0,
        "login_account_max_attempts": 5,
        "login_ip_max_attempts": 20,
        "login_window_seconds": 60,
        "login_max_failed_attempts": 5,
        "login_cooldown_seconds": 60,
        "idempotency_retention_hours": 168,
        "trusted_proxy_ips": "127.0.0.1,::1",
        "metrics_allowed_ips": "127.0.0.1,::1,172.16.0.0/12",
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest_asyncio.fixture
async def clean_redis() -> AsyncGenerator[aioredis.Redis, None]:
    """Provide a clean Redis test DB flushed before and after each test."""
    client = aioredis.from_url(TEST_REDIS_URL, encoding="utf-8", decode_responses=True)
    await client.flushdb()
    try:
        yield client
    finally:
        await client.flushdb()
        await client.aclose()


@pytest_asyncio.fixture
async def app_factory(clean_redis):
    """Factory creating independent FastAPI app instances sharing PG & Redis."""
    created_apps = []

    def _make(**overrides: Any):
        settings = build_test_settings(**overrides)
        app = create_app(settings_override=settings)
        created_apps.append(app)
        return app

    yield _make

    for app in created_apps:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()


@pytest_asyncio.fixture
async def app_instance(app_factory):
    return app_factory()


@pytest_asyncio.fixture
async def clean_db(app_instance) -> AsyncGenerator[AsyncSession, None]:
    """Truncate all domain tables before yielding a fresh async session."""
    async with app_instance.state.db_manager.session_factory() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE audit_logs, idempotency_records, "
                "appointments, doctors, clinics, users CASCADE"
            )
        )
        await session.commit()
        yield session


@pytest_asyncio.fixture
async def client(app_instance, clean_db) -> AsyncGenerator[httpx.AsyncClient, None]:
    transport = httpx.ASGITransport(app=app_instance, client=("198.51.100.10", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def seed_clinic_and_doctor(clean_db: AsyncSession) -> tuple[Clinic, Doctor]:
    clinic = Clinic(
        name="Test Navrangpura Clinic",
        address="CG Road, Ahmedabad",
        city="Ahmedabad",
        contact_number="+91-79-0000-0001",
        is_active=True,
    )
    clean_db.add(clinic)
    await clean_db.flush()

    doctor = Doctor(
        clinic_id=clinic.id,
        full_name="Dr. Test Cardiology",
        specialization="Cardiology",
        consultation_duration=30,
        is_available=True,
    )
    clean_db.add(doctor)
    await clean_db.commit()
    await clean_db.refresh(clinic)
    await clean_db.refresh(doctor)
    return clinic, doctor


@pytest_asyncio.fixture
async def create_user_and_token(app_instance, clean_db: AsyncSession):
    """Helper to create synthetic user directly in DB and return (User, jwt_token)."""

    async def _create(
        *,
        email: str | None = None,
        password: str = "StrongPass!2027",
        role: str = UserRole.PATIENT.value,
        full_name: str = "Synthetic User",
    ) -> tuple[User, str]:
        actual_email = (email or f"user-{uuid.uuid4().hex[:8]}@example.com").lower()
        user = User(
            full_name=full_name,
            email=actual_email,
            password_hash=await hash_password(password),
            role=role,
            is_active=True,
        )
        clean_db.add(user)
        await clean_db.commit()
        await clean_db.refresh(user)
        from app.core.security import create_access_token

        token, _ = create_access_token(
            subject=str(user.id),
            role=user.role,
            settings=app_instance.state.settings,
        )
        return user, token

    return _create
