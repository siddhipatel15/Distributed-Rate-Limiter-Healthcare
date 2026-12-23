"""Audit log repository."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import redact_sensitive_data
from app.models.audit_log import AuditLog


class AuditRepository:
    async def create(
        self,
        session: AsyncSession,
        *,
        user_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None,
        request_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        sanitized = redact_sensitive_data(metadata or {})
        entry = AuditLog(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
            event_metadata=sanitized,
        )
        session.add(entry)
        await session.flush()
        return entry
