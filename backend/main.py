"""Компоновщик FastAPI-сервера «Вектор» (Headless API + SSR-оболочка SPA)."""

from __future__ import annotations

import ipaddress

from fastapi import FastAPI
from starlette.middleware.gzip import GZipMiddleware

from .api import create_api_app
from .api.auth_docs import _normalize_ip_literal, _trusted_proxy_networks, is_trusted_proxy_peer
from .config import ROOT_DIR, Settings, load_settings
from .shell import register_shell_routes


class TrustedProxyHeadersMiddleware:
    """Обрабатывает X-Forwarded-Proto / X-Forwarded-For от доверенных прокси (Granian behind Nginx/Railway)."""

    def __init__(self, app, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.trusted_nets = _trusted_proxy_networks(settings)

    async def __call__(self, scope, receive, send) -> None:
        stype = scope.get("type")
        if stype not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        peer_info = scope.get("client")
        peer_host = peer_info[0] if (isinstance(peer_info, (tuple, list)) and peer_info) else ""
        peer_port = int(peer_info[1]) if (isinstance(peer_info, (tuple, list)) and len(peer_info) > 1 and peer_info[1]) else 0

        if not is_trusted_proxy_peer(peer_host, self.settings):
            await self.app(scope, receive, send)
            return

        new_scope = dict(scope)
        new_scope["_vektor_trusted_proxy"] = True
        hdrs = {bytes(k).lower(): bytes(v) for k, v in (scope.get("headers") or ())}

        raw_proto = hdrs.get(b"x-forwarded-proto", b"").decode("latin-1", errors="ignore").split(",")[0].strip().lower()
        if stype == "http" and raw_proto in ("http", "https"):
            new_scope["scheme"] = raw_proto
        elif stype == "websocket" and raw_proto in ("http", "https", "ws", "wss"):
            new_scope["scheme"] = "wss" if raw_proto in ("https", "wss") else "ws"

        picked_ip = ""
        xff = hdrs.get(b"x-forwarded-for", b"").decode("latin-1", errors="ignore")
        if xff:
            valid_ips = [ip for part in xff.split(",") if (ip := _normalize_ip_literal(part))]
            for ip_str in reversed(valid_ips):
                addr = ipaddress.ip_address(ip_str)
                if not any(addr in net for net in self.trusted_nets):
                    picked_ip = ip_str
                    break
            if not picked_ip and valid_ips:
                picked_ip = valid_ips[-1]
        if not picked_ip:
            picked_ip = _normalize_ip_literal(hdrs.get(b"x-real-ip", b"").decode("latin-1", errors="ignore")) or ""
        if picked_ip:
            new_scope["client"] = (picked_ip, peer_port)

        await self.app(new_scope, receive, send)


class SseSafeGZipMiddleware:
    """Сжимает статику и API JSON через GZip, не буферизуя SSE и AI-потоки."""

    def __init__(self, app, minimum_size: int = 800) -> None:
        self.app = app
        self.gzip_app = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            path = scope.get("path", "")
            if (
                path.startswith((
                    "/api/realtime/stream",
                    "/api/ai/",
                    "/api/teacher-agent/files",
                    "/api/teacher-agent/uploads",
                ))
                or path.endswith("/stream")
            ):
                await self.app(scope, receive, send)
                return
        await self.gzip_app(scope, receive, send)


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or load_settings()
    app = create_api_app(settings, enable_cors=True)
    app.title = "Вектор"
    register_shell_routes(app, root_dir=ROOT_DIR, settings=settings)
    app.add_middleware(SseSafeGZipMiddleware, minimum_size=800)
    app.add_middleware(TrustedProxyHeadersMiddleware, settings=settings)
    return app


app = create_app()
