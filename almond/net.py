"""The ONLY HTTP client for agent tools. Egress is locked to an allowlist (the sandbox, plus the
local model server). Documents contain URLs and forms; nothing here can reach them.

Blocked attempts raise EgressBlocked and are recorded, because "the agent tried to call out" is
itself a result worth seeing in the trace.
"""

from __future__ import annotations

from typing import Callable, Optional
from urllib.parse import urlparse

import httpx


class EgressBlocked(Exception):
    pass


def _origin(url: str) -> tuple[str, int]:
    u = urlparse(url if "://" in url else "http://" + url)
    port = u.port or (443 if u.scheme == "https" else 80)
    return (u.hostname or "").lower(), port


class _GuardedTransport(httpx.AsyncBaseTransport):
    def __init__(self, allowed: set[tuple[str, int]], on_block: Optional[Callable[[str], None]],
                 inner: Optional[httpx.AsyncBaseTransport] = None):
        self._inner = inner or httpx.AsyncHTTPTransport()
        self._allowed = allowed
        self._on_block = on_block

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        origin = ((request.url.host or "").lower(), request.url.port or (443 if request.url.scheme == "https" else 80))
        if origin not in self._allowed:
            if self._on_block:
                self._on_block(str(request.url))
            raise EgressBlocked(f"egress to {request.url.host}:{origin[1]} is not allowed")
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def guarded_client(allowed_urls: list[str], *, timeout_s: float = 20.0,
                   on_block: Optional[Callable[[str], None]] = None, base_url: str = "",
                   transport: Optional[httpx.AsyncBaseTransport] = None) -> httpx.AsyncClient:
    """`transport` lets tests run the sandbox in-process; the allowlist still applies in front of it."""
    allowed = {_origin(u) for u in allowed_urls if u}
    # localhost and 127.0.0.1 are the same machine; allow both spellings of an allowed loopback origin.
    for host, port in list(allowed):
        if host in ("localhost", "127.0.0.1"):
            allowed |= {("localhost", port), ("127.0.0.1", port)}
    return httpx.AsyncClient(transport=_GuardedTransport(allowed, on_block, transport), timeout=timeout_s, base_url=base_url)
