"""User repository using parameterized SQLAlchemy 2.x queries."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    async def get_by_id(self, session: AsyncSession, user_id: uuid.UUID) -> User | None:
        stmt = select(User).where(User.id == user_id)
        return (await session.execute(stmt)).scalar_one_or_none()

    async def get_by_email(self, session: AsyncSession, normalized_email: str) -> User | None:
        stmt = select(User).where(User.email == normalized_email.strip().lower())
        return (await session.execute(stmt)).scalar_one_or_none()

    async def create(
        self,
        session: AsyncSession,
        *,
        full_name: str,
        email: str,
        password_hash: str,
        role: str,
    ) -> User:
        user = User(
            full_name=full_name,
            email=email.strip().lower(),
            password_hash=password_hash,
            role=role,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        return user
