"""Contain unexpected request errors before the ASGI server can log their details."""

import logging
import os
import traceback
from typing import cast

from pydantic import ValidationError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from resbud_api.core.errors import api_error_payload, safe_http_error

logger = logging.getLogger("resbud_api.errors")


def _sanitized_exception_metadata(exc: Exception) -> tuple[str, str, str]:
    """Return content-free exception metadata (type, top frame, structural locs)."""
    exc_type = f"{type(exc).__module__}.{type(exc).__name__}"
    frame_info = "unknown"
    try:
        frames = traceback.extract_tb(exc.__traceback__)
        if frames:
            top = frames[-1]
            frame_info = f"{os.path.basename(top.filename)}:{top.lineno}:{top.name}"
    except Exception:
        frame_info = "unknown"

    detail_locs = "none"
    if isinstance(exc, ValidationError):
        parts: list[str] = []
        for err in exc.errors()[:5]:
            loc = ".".join(str(p) for p in err.get("loc", ()))
            err_type = str(err.get("type", "invalid"))
            parts.append(f"{loc}:{err_type}")
        if parts:
            detail_locs = ",".join(parts)

    return exc_type, frame_info, detail_locs


class SafeUnexpectedErrorMiddleware:
    """Return a generic error and log operational metadata without exception content."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def track_response(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, track_response)
        except Exception as exc:
            state = cast(dict[str, object], scope.get("state", {}))
            request_id = state.get("request_id", "unknown")
            route = scope.get("route")
            route_path = getattr(route, "path", "unmatched")
            exc_type, frame_info, detail_locs = _sanitized_exception_metadata(exc)
            logger.error(
                "unhandled_request_error request_id=%s method=%s route=%s exc_type=%s frame=%s detail_locs=%s",
                request_id,
                scope.get("method", "unknown"),
                route_path,
                exc_type,
                frame_info,
                detail_locs,
            )
            if response_started:
                return

            error = safe_http_error(500)
            payload = api_error_payload(error, str(request_id)).model_dump_json().encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": error.status,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(payload)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": payload})
