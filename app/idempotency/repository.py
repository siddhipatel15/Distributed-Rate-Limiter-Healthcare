"""PostgreSQL repository for durable idempotency records."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.idempotency import IdempotencyRecord
from app.utils.datetime import utc_now


class IdempotencyRepository:
    """Low-level conflict-safe SQL helpers operating inside caller's DB transaction."""

    async def try_acquire(
        self,
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        operation_scope: str,
        idempotency_key: str,
        request_hash: str,
        expires_at: datetime,
    ) -> uuid.UUID | None:
        """Attempt to insert a pending record; returns new ID if acquired, else None."""
        record_id = uuid.uuid4()
        stmt = (
            insert(IdempotencyRecord)
            .values(
                id=record_id,
                user_id=user_id,
                operation_scope=operation_scope,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                expires_at=expires_at,
            )
            .on_conflict_do_nothing(constraint="uq_idempotency_user_scope_key")
            .returning(IdempotencyRecord.id)
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_for_update(
        self,
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        operation_scope: str,
        idempotency_key: str,
    ) -> IdempotencyRecord | None:
        """Fetch existing record with FOR UPDATE lock to coordinate concurrent retries."""
        stmt = (
            select(IdempotencyRecord)
            .where(
                IdempotencyRecord.user_id == user_id,
                IdempotencyRecord.operation_scope == operation_scope,
                IdempotencyRecord.idempotency_key == idempotency_key,
            )
            .with_for_update()
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    async def complete(
        self,
        session: AsyncSession,
        *,
        record_id: uuid.UUID,
        status_code: int,
        response_body: dict[str, Any],
        resource_id: uuid.UUID | None,
    ) -> None:
        """Mark an idempotency record completed within the same DB transaction."""
        stmt = (
            update(IdempotencyRecord)
            .where(IdempotencyRecord.id == record_id)
            .values(
                response_status_code=status_code,
                response_body=response_body,
                resource_id=resource_id,
                completed_at=utc_now(),
            )
        )
        await session.execute(stmt)

    async def delete_expired(self, session: AsyncSession, *, before: datetime | None = None) -> int:
        """Delete expired response cache records (business constraints remain durable)."""
        cutoff = before or utc_now()
        stmt = delete(IdempotencyRecord).where(IdempotencyRecord.expires_at < cutoff)
        result = await session.execute(stmt)
        return int(result.rowcount or 0)
