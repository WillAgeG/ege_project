"""SSR-оболочка SPA и allowlist-раздача статики (frontend/ и ux-ui/)."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from xml.sax.saxutils import escape as xml_escape

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response

from . import fast_json as json

from .api.auth_docs import public_base_url
from .config import ROOT_DIR, Settings, load_settings
from .legal import render_privacy_html, render_refunds_html, render_terms_html

SHELL_HEAD_OPEN = (
    "<!doctype html><html><head><meta charset=utf-8>"
    '<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover">'
    "<style>:root{color-scheme:light dark;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}"
    "body{margin:0;font:14px system-ui,sans-serif}img{max-width:100%}[hidden]{display:none!important}</style>"
)
SHELL_PREFIX = SHELL_HEAD_OPEN + "</head><body>"
BODY_CLOSE = "</body></html>"


SITE_TITLES = {
    "student": "Вектор — Ученик",
    "tutor": "Вектор — Преподаватель",
    "brandbook": "Вектор — Брендбук",
    "admin": "Вектор — Админ-панель",
}

BB_SUBSITE_TITLES = {
    "hub": "Обзор системы",
    "home": "Главная · Mobile & Desktop",
    "mobile": "Mobile Главная (390 px)",
    "desktop": "Desktop Главная (1440 px)",
    "landing": "Главная · Mobile & Desktop",
    "showcase": "Главная · Mobile & Desktop",
    "ui-kit": "UI Kit & Токены",
    "tokens": "UI Kit & Токены",
    "components": "UI Kit & Токены",
    "marketplace": "Маркетплейс & СБП",
    "product": "Маркетплейс & СБП",
    "payments": "Маркетплейс & СБП",
    "dataviz": "DataViz & Таблицы",
    "charts": "DataViz & Таблицы",
    "tables": "DataViz & Таблицы",
    "api": "API & Контракты",
    "architecture": "API & Контракты",
    "admin": "Admin UI Kit",
    "data": "Data Platform & ETL",
    "etl": "Data Platform & ETL",
    "telemetry": "Data Platform & ETL",
    "all": "Полный индекс",
}


_ASSET_HASH_CACHE: dict[str, tuple[int, int, str]] = {}
_LOCAL_ASSET_ATTR_RE = re.compile(
    r'(<(?:script|link)\b[^>]*(?:\bsrc|\bhref)=")([^"?#]+\.(?:js|css))(")',
    re.IGNORECASE,
)


def _file_version_hash(file_path: Path) -> str | None:
    try:
        st = file_path.stat()
    except OSError:
        return None
    if not file_path.is_file():
        return None
    cache_key = str(file_path)
    cached = _ASSET_HASH_CACHE.get(cache_key)
    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2]
    try:
        digest = hashlib.sha256(file_path.read_bytes()).hexdigest()[:10]
    except OSError:
        return None
    _ASSET_HASH_CACHE[cache_key] = (st.st_mtime_ns, st.st_size, digest)
    return digest


def _resolve_local_asset_path(root_dir: Path, raw_ref: str) -> Path | None:
    raw = str(raw_ref or "").strip()
    if not raw or raw.startswith(("http://", "https://", "//", "data:", "#", "mailto:", "tel:")):
        return None
    clean = raw.lstrip("/")
    if not clean or ".." in Path(clean).parts:
        return None
    if clean.startswith("ux-ui/"):
        base_dir = (root_dir / "ux-ui").resolve()
        candidate = (base_dir / clean[len("ux-ui/"):]).resolve()
    else:
        base_dir = (root_dir / "frontend").resolve()
        candidate = (base_dir / clean).resolve()
    if not candidate.is_relative_to(base_dir) or not candidate.is_file():
        return None
    return candidate


def _apply_asset_cache_busting(html: str, root_dir: Path) -> str:
    def _repl(match: re.Match[str]) -> str:
        prefix, url_path, suffix = match.group(1), match.group(2), match.group(3)
        asset_file = _resolve_local_asset_path(root_dir, url_path)
        if asset_file is None:
            return match.group(0)
        digest = _file_version_hash(asset_file)
        if not digest:
            return match.group(0)
        return f"{prefix}{url_path}?v={digest}{suffix}"

    return _LOCAL_ASSET_ATTR_RE.sub(_repl, html)


def render_index_html(
    root_dir: Path = ROOT_DIR,
    *,
    landing: bool = False,
    site: str | None = None,
    view: str | None = None,
    bb_site: str | None = None,
    dev_demo_mode: bool = False,
    yandex_metrika_id: str | None = None,
    yandex_metrika_webvisor: bool = False,
) -> str:
    del dev_demo_mode
    frontend_dir = root_dir / "frontend"
    raw = (frontend_dir / "index.html").read_text(encoding="utf-8")

    if view == "fees":
        page_title = "Вектор — Условия оплаты, эскроу и комиссия"
    elif view == "market":
        page_title = "Вектор — Поиск репетиторов"
    elif view == "teacher-agent":
        page_title = "Вектор — ИИ-помощник преподавателя"
    elif site == "brandbook" and bb_site and bb_site in BB_SUBSITE_TITLES:
        page_title = f"Вектор — Брендбук · {BB_SUBSITE_TITLES[bb_site]}"
    else:
        page_title = SITE_TITLES.get(site or "")
    if page_title:
        raw = raw.replace("<title>Вектор</title>", f"<title>{page_title}</title>", 1)

    host_cfg: dict[str, Any] = {"backend": True, "demoMode": False}
    if landing:
        host_cfg["landing"] = True
    if site:
        host_cfg["site"] = site
    if view:
        host_cfg["view"] = view
    if bb_site:
        host_cfg["bbSite"] = bb_site
    clean_ym = str(yandex_metrika_id or "").strip()
    if clean_ym.isdigit():
        host_cfg["ymId"] = clean_ym
        if yandex_metrika_webvisor:
            host_cfg["ymWebvisor"] = True
    host_json = json.dumps(host_cfg, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    flag_script = (
        f'<script id="ege-host-config" type="application/json">{host_json}</script>\n'
        '<script src="/core/host-config.js"></script>'
    )

    for target in ('<script src="data/tutors.js"></script>', '<script src="app.js"></script>'):
        if target in raw:
            raw = raw.replace(target, flag_script + "\n" + target, 1)
            break
    else:
        raw = raw + "\n" + flag_script

    if bb_site:
        raw = re.sub(
            r'((?:href|src)=")(?!(?:https?:|/|#|data:|mailto:|tel:))',
            r'\1/',
            raw,
        )

    if site == "admin":
        admin_css = '<link rel="stylesheet" href="/styles/admin.css">'
        if '<link rel="stylesheet" href="styles/homework-review.css">' in raw:
            raw = raw.replace(
                '<link rel="stylesheet" href="styles/homework-review.css">',
                '<link rel="stylesheet" href="styles/homework-review.css">\n' + admin_css,
                1,
            )
        else:
            raw = admin_css + "\n" + raw
        admin_js = '<script src="/views/admin-ai.js"></script>\n<script src="/views/admin.js"></script>'
        if '<script src="app.js"></script>' in raw:
            raw = raw.replace('<script src="app.js"></script>', admin_js + '\n<script src="app.js"></script>', 1)
        else:
            raw = raw + "\n" + admin_js

    raw = _apply_asset_cache_busting(raw, root_dir)

    for body_marker in ('<svg aria-hidden="true"', '<div class="site-boot-loader"'):
        if body_marker in raw:
            head_part, body_part = raw.split(body_marker, 1)
            return SHELL_HEAD_OPEN + "\n" + head_part + "</head><body>\n" + body_marker + body_part + BODY_CLOSE
    return SHELL_PREFIX + raw + BODY_CLOSE


def register_shell_routes(
    app: FastAPI,
    root_dir: Path = ROOT_DIR,
    settings: Settings | None = None,
) -> None:
    frontend_dir = root_dir / "frontend"
    ux_ui_dir = root_dir / "ux-ui"

    def _eff_settings() -> Settings:
        return settings or getattr(app.state, "settings", None) or load_settings()

    def _demo_flag() -> bool:
        return False

    def _analytics_kwargs() -> dict[str, Any]:
        acfg = getattr(_eff_settings(), "analytics", None)
        if not acfg:
            return {}
        return {
            "yandex_metrika_id": getattr(acfg, "yandex_metrika_id", None),
            "yandex_metrika_webvisor": bool(getattr(acfg, "yandex_metrika_webvisor", False)),
        }

    @app.get("/robots.txt", response_class=PlainTextResponse)
    async def robots_txt(request: Request) -> PlainTextResponse:
        base = public_base_url(request, _eff_settings())
        body = "\n".join(
            [
                "User-agent: *",
                "Allow: /",
                "Disallow: /api/",
                "Disallow: /docs",
                "Disallow: /redoc",
                "Disallow: /openapi.json",
                "Disallow: /design",
                "Disallow: /studio",
                "Disallow: /admin",
                "Disallow: /brandbook",
                f"Sitemap: {base}/sitemap.xml",
                "",
            ]
        )
        return PlainTextResponse(
            content=body,
            media_type="text/plain; charset=utf-8",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/shop-verification-{token}.txt", response_class=PlainTextResponse)
    async def pally_shop_verification(token: str) -> PlainTextResponse:
        clean = token.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", clean):
            raise HTTPException(status_code=404, detail="Not found")
        expected_code = f"shop-verification-{clean}"
        env_code = os.environ.get("PALLY_VERIFICATION_CODE", "").strip()
        if env_code and env_code == expected_code:
            return PlainTextResponse(content=expected_code, media_type="text/plain; charset=utf-8")
        candidate = frontend_dir / f"{expected_code}.txt"
        if candidate.is_file():
            return PlainTextResponse(
                content=candidate.read_text(encoding="utf-8").strip(),
                media_type="text/plain; charset=utf-8",
            )
        raise HTTPException(status_code=404, detail="Not found")

    @app.get("/sitemap.xml")
    async def sitemap_xml(request: Request) -> Response:
        base = public_base_url(request, _eff_settings())
        entries = (
            ("/", "daily", "1.0"),
            ("/landing", "daily", "0.9"),
            ("/market", "daily", "0.9"),
            ("/student", "weekly", "0.8"),
            ("/tutor", "weekly", "0.8"),
            ("/fees", "monthly", "0.6"),
            ("/terms", "monthly", "0.4"),
            ("/refunds", "monthly", "0.4"),
            ("/privacy", "monthly", "0.4"),
        )
        urls_xml = "".join(
            f"  <url><loc>{xml_escape(base + path)}</loc>"
            f"<changefreq>{freq}</changefreq><priority>{prio}</priority></url>\n"
            for path, freq, prio in entries
        )
        xml_body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{urls_xml}"
            "</urlset>\n"
        )
        return Response(
            content=xml_body,
            media_type="application/xml; charset=utf-8",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/", response_class=HTMLResponse)
    @app.get("/index.html", response_class=HTMLResponse)
    async def index_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, landing=False, dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/")
    @app.post("/index.html")
    async def index_post_redirect(request: Request) -> RedirectResponse:
        params: dict[str, str] = {}
        raw_status = str(request.query_params.get("pay_status") or "").strip().lower()
        if raw_status in ("success", "fail"):
            params["pay_status"] = raw_status
        inv_id = str(request.query_params.get("payment_intent") or "").strip()
        if not inv_id:
            try:
                form = await request.form()
                inv_id = str(form.get("InvId") or form.get("order_id") or "").strip()
            except Exception:
                inv_id = ""
        if inv_id and re.fullmatch(r"pi-[A-Za-z0-9_-]{3,80}", inv_id):
            params["payment_intent"] = inv_id
        target = f"/?{urlencode(params)}" if params else "/"
        return RedirectResponse(url=target, status_code=303)

    @app.get("/student", response_class=HTMLResponse)
    async def student_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, site="student", dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/tutor", response_class=HTMLResponse)
    @app.get("/teacher", response_class=HTMLResponse)
    @app.get("/cabinet", response_class=HTMLResponse)
    async def tutor_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, site="tutor", dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/admin", response_class=HTMLResponse)
    async def admin_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, site="admin", dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/teacher-agent", response_class=HTMLResponse)
    async def teacher_agent_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(
                root_dir,
                site="tutor",
                view="teacher-agent",
                dev_demo_mode=_demo_flag(),
                **_analytics_kwargs(),
            ),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/landing", response_class=HTMLResponse)
    async def landing_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, landing=True, dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/market", response_class=HTMLResponse)
    async def market_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, view="market", dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/brandbook", response_class=HTMLResponse)
    async def brandbook_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, site="brandbook", dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/brandbook/{subsite}", response_class=HTMLResponse)
    async def brandbook_subsite_page(subsite: str) -> HTMLResponse:
        slug = (subsite or "").strip().lower()
        if slug not in BB_SUBSITE_TITLES:
            raise HTTPException(status_code=404, detail="Not found")
        return HTMLResponse(
            content=render_index_html(
                root_dir,
                site="brandbook",
                bb_site=slug,
                dev_demo_mode=_demo_flag(),
                **_analytics_kwargs(),
            ),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/fees", response_class=HTMLResponse)
    async def fees_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_index_html(root_dir, view="fees", dev_demo_mode=_demo_flag(), **_analytics_kwargs()),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/privacy", response_class=HTMLResponse)
    async def privacy_page() -> HTMLResponse:
        return HTMLResponse(content=render_privacy_html(), headers={"Cache-Control": "no-cache"})

    @app.get("/terms", response_class=HTMLResponse)
    @app.get("/offer", response_class=HTMLResponse)
    async def terms_page() -> HTMLResponse:
        return HTMLResponse(content=render_terms_html(), headers={"Cache-Control": "no-cache"})

    @app.get("/refunds", response_class=HTMLResponse)
    @app.get("/escrow", response_class=HTMLResponse)
    async def refunds_page() -> HTMLResponse:
        return HTMLResponse(content=render_refunds_html(), headers={"Cache-Control": "no-cache"})

    @app.get("/favicon.ico")
    async def favicon_ico() -> FileResponse:
        ico = (frontend_dir / "assets" / "favicon.ico").resolve()
        if not ico.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(
            ico,
            media_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/apple-touch-icon.png")
    async def apple_touch_icon() -> FileResponse:
        png = (frontend_dir / "assets" / "apple-touch-icon.png").resolve()
        if not png.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(
            png,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/{asset_path:path}")
    async def static_assets(asset_path: str, request: Request) -> FileResponse:
        clean = asset_path.strip("/")
        media_type = "application/javascript; charset=utf-8"

        if clean.startswith("ux-ui/"):
            rest = clean[len("ux-ui/"):]
            if rest.startswith("styles/") and rest.endswith(".css"):
                target = (ux_ui_dir / rest).resolve()
                allowed_dir = (ux_ui_dir / "styles").resolve()
                media_type = "text/css; charset=utf-8"
            elif rest.startswith(("components/", "brandbook/")) and rest.endswith(".js"):
                sub = rest.split("/", 1)[0]
                target = (ux_ui_dir / rest).resolve()
                allowed_dir = (ux_ui_dir / sub).resolve()
            elif rest.startswith("assets/") and rest.lower().endswith((".svg", ".png", ".jpg", ".jpeg", ".webp")):
                target = (ux_ui_dir / rest).resolve()
                allowed_dir = (ux_ui_dir / "assets").resolve()
                media_type = "image/svg+xml; charset=utf-8" if target.suffix.lower() == ".svg" else "application/octet-stream"
            else:
                raise HTTPException(status_code=404, detail="Not found")
        elif clean in {"app.js", "bank-core.js"}:
            target = (frontend_dir / clean).resolve()
            allowed_dir = frontend_dir.resolve()
        elif clean.startswith("styles/") and clean.endswith(".css"):
            target = (frontend_dir / clean).resolve()
            allowed_dir = (frontend_dir / "styles").resolve()
            media_type = "text/css; charset=utf-8"
        elif clean.startswith(("core/", "views/", "data/", "subjects/")) and clean.endswith(".js"):
            top = clean.split("/", 1)[0]
            target = (frontend_dir / clean).resolve()
            allowed_dir = (frontend_dir / top).resolve()
        elif clean.startswith("assets/") and clean.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico")):
            target = (frontend_dir / clean).resolve()
            allowed_dir = (frontend_dir / "assets").resolve()
            ext = target.suffix.lower()
            if ext in {".jpg", ".jpeg"}:
                media_type = "image/jpeg"
            elif ext == ".png":
                media_type = "image/png"
            elif ext == ".webp":
                media_type = "image/webp"
            elif ext == ".ico":
                media_type = "image/x-icon"
            else:
                media_type = "image/svg+xml; charset=utf-8"
        else:
            raise HTTPException(status_code=404, detail="Not found")

        if not target.is_relative_to(allowed_dir) or not target.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        req_v = (request.query_params.get("v") or "").strip()
        cur_v = _file_version_hash(target) if req_v else None
        cache_hdr = (
            "public, max-age=31536000, immutable"
            if (req_v and cur_v and req_v == cur_v)
            else "no-cache"
        )
        return FileResponse(
            target,
            media_type=media_type,
            headers={"Cache-Control": cache_hdr},
        )
