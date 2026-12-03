"""Компоновщик FastAPI-сервера «Вектор» (Headless API + SSR-оболочка SPA)."""

from __future__ import annotations

from fastapi import FastAPI

from .api import (
    SseSafeGZipMiddleware,
    TrustedProxyHeadersMiddleware,
    create_api_app,
    register_http_proxy_and_gzip_middlewares,
)
from .config import ROOT_DIR, Settings, load_settings
from .shell import register_shell_routes


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or load_settings()
    app = create_api_app(settings, enable_cors=True)
    app.title = "Вектор"
    register_shell_routes(app, root_dir=ROOT_DIR, settings=settings)
    register_http_proxy_and_gzip_middlewares(app, settings)
    return app


app = create_app()

__all__ = [
    "SseSafeGZipMiddleware",
    "TrustedProxyHeadersMiddleware",
    "app",
    "create_app",
]
