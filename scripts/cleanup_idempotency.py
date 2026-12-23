"""Delete expired idempotency response cache entries.

Permanent business-level duplicate prevention (`appointments(patient_id, client_operation_id)`)
is retained unaffected in PostgreSQL.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.core.database import DatabaseManager
from app.idempotency.repository import IdempotencyRepository


async def cleanup() -> None:
    settings = get_settings()
    db = DatabaseManager(settings)
    repo = IdempotencyRepository()
    try:
        async with db.session_factory() as session:
            deleted = await repo.delete_expired(session)
            await session.commit()
            print(f"Deleted {deleted} expired idempotency record(s).")
    finally:
        await db.dispose()


if __name__ == "__main__":
    asyncio.run(cleanup())
