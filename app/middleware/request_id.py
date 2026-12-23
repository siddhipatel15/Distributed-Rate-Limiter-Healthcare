"""Correlation request ID middleware."""

from __future__ import annotations

import re
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

_VALID_REQ_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Assigns or validates X-Request-ID and optional dev X-Instance-ID headers."""

    async def dispatch(self, request: Request, call_next) -> Response:
        incoming = request.headers.get("x-request-id")
        if incoming and _VALID_REQ_ID.match(incoming.strip()):
            request_id = incoming.strip()
        else:
            request_id = str(uuid.uuid4())
        request.state.request_id = request_id

        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request_id

        settings = getattr(request.app.state, "settings", None)
        if settings and settings.expose_instance_header:
            response.headers["X-Instance-ID"] = settings.instance_id
        return response
