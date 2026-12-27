"""Request guards."""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class RequestGuard:
    """Limits body size and rejects state-changing requests from foreign web origins.

    CORS alone does not stop a web page from *sending* simple requests such as form uploads to a
    local server, so the Origin header of POST and DELETE requests is checked as well.
    """

    def __init__(self, app: ASGIApp, *, origins: list[str], max_bytes: int, max_upload_bytes: int):
        self.app = app
        self._origins = set(origins)
        self._max = max_bytes
        self._max_upload = max_upload_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin and origin not in self._origins and origin != f"http://{headers.get('host')}":
            await JSONResponse({"detail": "Origin not allowed"}, 403)(scope, receive, send)
            return
        multipart = headers.get("content-type", "").startswith("multipart/form-data")
        limit = self._max_upload + 10_000 if multipart else self._max
        too_large = JSONResponse({"detail": f"The request exceeds {limit} bytes"}, 413)
        length = headers.get("content-length", "")
        if length.isdigit() and int(length) > limit:
            await too_large(scope, receive, send)
            return
        # The declared length may be missing or wrong, so the body is counted while it is read.
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return
            body += message.get("body", b"")
            if len(body) > limit:
                await too_large(scope, receive, send)
                return
            if not message.get("more_body"):
                break
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
