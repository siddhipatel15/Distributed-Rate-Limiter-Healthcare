"""Audit service ensuring redacted security and business event recording."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.audit_repository import AuditRepository


class AuditService:
    def __init__(self, repository: AuditRepository | None = None) -> None:
        self._repo = repository or AuditRepository()

    async def record(
        self,
        session: AsyncSession,
        *,
        user_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None,
        request_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self._repo.create(
            session,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
            metadata=metadata,
        )
