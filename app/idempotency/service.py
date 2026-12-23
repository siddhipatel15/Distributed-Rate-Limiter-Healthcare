"""Transactional idempotency coordinator."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.idempotency.repository import IdempotencyRepository
from app.monitoring.metrics import IDEMPOTENCY_EVENTS_TOTAL
from app.utils.datetime import utc_now


@dataclass(frozen=True, slots=True)
class IdempotentExecutionResult:
    """Outcome of executing or replaying an idempotent write operation."""

    status_code: int
    body: dict[str, Any]
    replayed: bool


class IdempotencyService:
    """Coordinates single-transaction idempotency acquisition, replay, and completion."""

    def __init__(self, repository: IdempotencyRepository | None = None) -> None:
        self._repo = repository or IdempotencyRepository()

    async def execute(
        self,
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        operation_scope: str,
        idempotency_key: str,
        request_hash: str,
        retention_hours: int,
        instance_id: str,
        action: Callable[[], Awaitable[tuple[int, dict[str, Any], uuid.UUID | None]]],
    ) -> IdempotentExecutionResult:
        """Run `action` exactly once per (user_id, operation_scope, idempotency_key).

        Executes entirely inside the caller's database transaction. If `action` raises,
        the caller rolls back both the business change and the acquired idempotency row.
        """
        expires_at = utc_now() + timedelta(hours=retention_hours)
        acquired_id = await self._repo.try_acquire(
            session,
            user_id=user_id,
            operation_scope=operation_scope,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            expires_at=expires_at,
        )

        if acquired_id is None:
            existing = await self._repo.get_for_update(
                session,
                user_id=user_id,
                operation_scope=operation_scope,
                idempotency_key=idempotency_key,
            )
            if existing is not None:
                if existing.request_hash != request_hash:
                    IDEMPOTENCY_EVENTS_TOTAL.labels(
                        event="conflict",
                        operation_scope=operation_scope,
                        instance_id=instance_id,
                    ).inc()
                    raise ConflictError(
                        message=(
                            "Idempotency-Key was already used with a different request payload."
                        ),
                        code="IDEMPOTENCY_KEY_CONFLICT",
                    )
                if existing.completed_at is not None and existing.response_body is not None:
                    IDEMPOTENCY_EVENTS_TOTAL.labels(
                        event="replay",
                        operation_scope=operation_scope,
                        instance_id=instance_id,
                    ).inc()
                    return IdempotentExecutionResult(
                        status_code=existing.response_status_code or 200,
                        body=existing.response_body,
                        replayed=True,
                    )
                # Extremely rare: existing row is incomplete after conflict; abort cleanly.
                raise ConflictError(
                    message="Duplicate request is already being processed. Please retry.",
                    code="IDEMPOTENCY_IN_PROGRESS",
                )

            # Row disappeared between conflict and select; retry acquisition safely once.
            acquired_id = await self._repo.try_acquire(
                session,
                user_id=user_id,
                operation_scope=operation_scope,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                expires_at=expires_at,
            )
            if acquired_id is None:
                raise ConflictError(
                    message="Concurrent duplicate request conflict. Please retry.",
                    code="IDEMPOTENCY_CONFLICT",
                )

        status_code, response_body, resource_id = await action()
        await self._repo.complete(
            session,
            record_id=acquired_id,
            status_code=status_code,
            response_body=response_body,
            resource_id=resource_id,
        )
        IDEMPOTENCY_EVENTS_TOTAL.labels(
            event="created",
            operation_scope=operation_scope,
            instance_id=instance_id,
        ).inc()
        return IdempotentExecutionResult(
            status_code=status_code,
            body=response_body,
            replayed=False,
        )
