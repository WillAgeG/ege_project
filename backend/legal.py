"""Юридические документы «Вектор» (152-ФЗ, публичная оферта сервиса «Вектор ИИ», правила оплаты и возврата)."""

from __future__ import annotations

from html import escape
import os


TOP_SITE_NAV = (
    ("/", "Репетиторы"),
    ("/student?auth=register", "Для ученика"),
    ("/tutor?auth=register", "Для преподавателя"),
    ("/fees", "Условия оплаты"),
)

LEGAL_NAV = (
    ("/fees", "Условия оплаты", "fees"),
    ("/terms", "Публичная оферта", "terms"),
    ("/refunds", "Оплата и возврат", "refunds"),
    ("/privacy", "Политика конфиденциальности", "privacy"),
)


def _seller_requisites() -> dict[str, str]:
    """Читает реквизиты ИП из переменных окружения с безопасными дефолтами без ПДн."""
    return {
        "name": (os.environ.get("LEGAL_SELLER_NAME") or "").strip() or "ИП Шараборин Алексей",
        "inn": (os.environ.get("LEGAL_SELLER_INN") or "").strip(),
        "ogrnip": (os.environ.get("LEGAL_SELLER_OGRNIP") or "").strip(),
        "email": (os.environ.get("LEGAL_SELLER_EMAIL") or "").strip() or "willagegg@gmail.com",
        "phone": (os.environ.get("LEGAL_SELLER_PHONE") or "").strip(),
        "address": (os.environ.get("LEGAL_SELLER_ADDRESS") or "").strip(),
        "tax_regime": (os.environ.get("LEGAL_SELLER_TAX_REGIME") or "").strip()
        or "Налог на профессиональный доход (НПД, 422-ФЗ), без НДС",
    }


def _render_requisites_list_html(req: dict[str, str]) -> str:
    """Рендерит структурированный список реквизитов Исполнителя для юридических страниц."""
    inn_text = escape(req["inn"]) if req["inn"] else "указывается после внесения записи в ЕГРИП"
    ogrnip_text = escape(req["ogrnip"]) if req["ogrnip"] else "указывается после внесения записи в ЕГРИП"
    email_esc = escape(req["email"])
    rows = [
        f'<li><strong>Исполнитель / Продавец:</strong> {escape(req["name"])}</li>',
        f'<li><strong>Налоговый режим:</strong> {escape(req["tax_regime"])}</li>',
        "<li><strong>Основной ОКВЭД:</strong> 62.01 — Разработка компьютерного программного обеспечения</li>",
        f"<li><strong>ИНН:</strong> <span class=\"num\">{inn_text}</span></li>",
        f"<li><strong>ОГРНИП:</strong> <span class=\"num\">{ogrnip_text}</span></li>",
        f'<li><strong>E-mail для обращений и претензий:</strong> <a href="mailto:{email_esc}">{email_esc}</a></li>',
    ]
    if req["phone"]:
        phone_esc = escape(req["phone"])
        tel_href = escape("".join(ch for ch in req["phone"] if ch.isdigit() or ch == "+"))
        rows.append(f'<li><strong>Телефон:</strong> <a href="tel:{tel_href}" class="num">{phone_esc}</a></li>')
    if req["address"]:
        rows.append(f'<li><strong>Адрес / регион:</strong> {escape(req["address"])}</li>')
    return '<ul class="doc-req-list">' + "".join(rows) + "</ul>"


def _render_aside_requisites_html(req: dict[str, str]) -> str:
    """Рендерит компактную карточку реквизитов и поддержки для сайдбара."""
    email_esc = escape(req["email"])
    parts = [f'<div class="small"><b>{escape(req["name"])}</b></div>']
    if req["inn"]:
        parts.append(f'<div class="small muted num">ИНН: {escape(req["inn"])}</div>')
    if req["ogrnip"]:
        parts.append(f'<div class="small muted num">ОГРНИП: {escape(req["ogrnip"])}</div>')
    if req["phone"]:
        phone_esc = escape(req["phone"])
        tel_href = escape("".join(ch for ch in req["phone"] if ch.isdigit() or ch == "+"))
        parts.append(f'<a href="tel:{tel_href}" class="small num">{phone_esc}</a>')
    parts.append('<div class="small muted">Режим: НПД (422-ФЗ), без НДС</div>')
    parts.append(f'<a href="mailto:{email_esc}" class="small"><b>{email_esc}</b></a>')
    return "".join(parts)

_BRAND_STAR_SVG = (
    '<svg class="brand-star" viewBox="0 0 64 64" width="34" height="34" fill="none" aria-hidden="true">'
    "<defs>"
    '<linearGradient id="vlg-base" gradientUnits="userSpaceOnUse" x1="8" y1="12" x2="58" y2="52">'
    '<stop offset="0%" stop-color="#4285f4"/>'
    '<stop offset="56%" stop-color="#2b7fff"/>'
    '<stop offset="100%" stop-color="#669df6"/>'
    "</linearGradient>"
    '<radialGradient id="vlg-red" gradientUnits="userSpaceOnUse" cx="16" cy="15" r="30">'
    '<stop offset="0%" stop-color="#ff5252" stop-opacity="1"/>'
    '<stop offset="46%" stop-color="#ea4335" stop-opacity=".92"/>'
    '<stop offset="100%" stop-color="#ea4335" stop-opacity="0"/>'
    "</radialGradient>"
    '<radialGradient id="vlg-amber" gradientUnits="userSpaceOnUse" cx="13" cy="47" r="29">'
    '<stop offset="0%" stop-color="#fbbc04" stop-opacity="1"/>'
    '<stop offset="48%" stop-color="#f9ab00" stop-opacity=".88"/>'
    '<stop offset="100%" stop-color="#fbbc04" stop-opacity="0"/>'
    "</radialGradient>"
    '<radialGradient id="vlg-green" gradientUnits="userSpaceOnUse" cx="32" cy="59" r="26">'
    '<stop offset="0%" stop-color="#34a853" stop-opacity=".96"/>'
    '<stop offset="44%" stop-color="#22c55e" stop-opacity=".68"/>'
    '<stop offset="100%" stop-color="#34a853" stop-opacity="0"/>'
    "</radialGradient>"
    "</defs>"
    '<path d="M32.00 4.40C33.25 4.40 35.57 16.51 39.60 18.84C43.63 21.16 55.28 17.12 55.90 18.20'
    'C56.53 19.28 47.20 27.35 47.20 32.00C47.20 36.65 56.53 44.72 55.90 45.80'
    'C55.28 46.88 43.63 42.84 39.60 45.16C35.57 47.49 33.25 59.60 32.00 59.60'
    'C30.75 59.60 28.43 47.49 24.40 45.16C20.37 42.84 8.72 46.88 8.10 45.80'
    'C7.47 44.72 16.80 36.65 16.80 32.00C16.80 27.35 7.47 19.28 8.10 18.20'
    'C8.72 17.12 20.37 21.16 24.40 18.84C28.43 16.51 30.75 4.40 32.00 4.40Z" fill="url(#vlg-base)"/>'
    '<path d="M32.00 4.40C33.25 4.40 35.57 16.51 39.60 18.84C43.63 21.16 55.28 17.12 55.90 18.20'
    'C56.53 19.28 47.20 27.35 47.20 32.00C47.20 36.65 56.53 44.72 55.90 45.80'
    'C55.28 46.88 43.63 42.84 39.60 45.16C35.57 47.49 33.25 59.60 32.00 59.60'
    'C30.75 59.60 28.43 47.49 24.40 45.16C20.37 42.84 8.72 46.88 8.10 45.80'
    'C7.47 44.72 16.80 36.65 16.80 32.00C16.80 27.35 7.47 19.28 8.10 18.20'
    'C8.72 17.12 20.37 21.16 24.40 18.84C28.43 16.51 30.75 4.40 32.00 4.40Z" fill="url(#vlg-red)"/>'
    '<path d="M32.00 4.40C33.25 4.40 35.57 16.51 39.60 18.84C43.63 21.16 55.28 17.12 55.90 18.20'
    'C56.53 19.28 47.20 27.35 47.20 32.00C47.20 36.65 56.53 44.72 55.90 45.80'
    'C55.28 46.88 43.63 42.84 39.60 45.16C35.57 47.49 33.25 59.60 32.00 59.60'
    'C30.75 59.60 28.43 47.49 24.40 45.16C20.37 42.84 8.72 46.88 8.10 45.80'
    'C7.47 44.72 16.80 36.65 16.80 32.00C16.80 27.35 7.47 19.28 8.10 18.20'
    'C8.72 17.12 20.37 21.16 24.40 18.84C28.43 16.51 30.75 4.40 32.00 4.40Z" fill="url(#vlg-amber)"/>'
    '<path d="M32.00 4.40C33.25 4.40 35.57 16.51 39.60 18.84C43.63 21.16 55.28 17.12 55.90 18.20'
    'C56.53 19.28 47.20 27.35 47.20 32.00C47.20 36.65 56.53 44.72 55.90 45.80'
    'C55.28 46.88 43.63 42.84 39.60 45.16C35.57 47.49 33.25 59.60 32.00 59.60'
    'C30.75 59.60 28.43 47.49 24.40 45.16C20.37 42.84 8.72 46.88 8.10 45.80'
    'C7.47 44.72 16.80 36.65 16.80 32.00C16.80 27.35 7.47 19.28 8.10 18.20'
    'C8.72 17.12 20.37 21.16 24.40 18.84C28.43 16.51 30.75 4.40 32.00 4.40Z" fill="url(#vlg-green)"/>'
    "</svg>"
)

_MOON_SVG = (
    '<svg class="ico-moon" viewBox="0 0 24 24" width="18" height="18" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>'
    "</svg>"
)

_SUN_SVG = (
    '<svg class="ico-sun" viewBox="0 0 24 24" width="18" height="18" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="4"/>'
    '<path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41'
    'M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>'
    "</svg>"
)


def _render_legal_page(
    *,
    active: str,
    title: str,
    badge: str,
    updated_at: str,
    eyebrow: str,
    chips: tuple[tuple[str, str], ...],
    lead: str,
    kpis: tuple[tuple[str, str, str], ...],
    toc: tuple[tuple[str, str], ...],
    cta_secondary: tuple[str, str],
    body_html: str,
) -> str:
    top_links = "".join(
        f'<a href="{href}">{escape(label)}</a>'
        for href, label in TOP_SITE_NAV
    )
    doc_tabs = "".join(
        (
            f'<a href="{href}" class="doc-tab{" is-active" if key == active else ""}"'
            f'{" aria-current=\"page\"" if key == active else ""}>{escape(label)}</a>'
        )
        for href, label, key in LEGAL_NAV
    )
    chips_html = "".join(
        f'<span class="chip {escape(tone)}">{escape(text)}</span>'
        for tone, text in chips
    )
    kpis_html = "".join(
        (
            '<div class="doc-kpi">'
            f'<span class="doc-kpi-val num">{escape(val)}</span>'
            f"<b>{escape(label)}</b>"
            f'<span class="doc-kpi-sub">{escape(sub)}</span>'
            "</div>"
        )
        for val, label, sub in kpis
    )
    toc_html = "".join(
        f'<a href="#{escape(sec_id)}" class="doc-toc-link">{escape(sec_label)}</a>'
        for sec_id, sec_label in toc
    )
    sec_label, sec_href = cta_secondary
    req = _seller_requisites()
    aside_req_html = _render_aside_requisites_html(req)
    email_esc = escape(req["email"])
    footer_req_bits = [escape(req["name"])]
    if req["inn"]:
        footer_req_bits.append(f"ИНН {escape(req['inn'])}")
    if req["ogrnip"]:
        footer_req_bits.append(f"ОГРНИП {escape(req['ogrnip'])}")
    footer_req_bits.append("НПД (422-ФЗ), без НДС")
    footer_req_line = " · ".join(footer_req_bits)

    return f"""<!doctype html>
<html lang="ru" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{escape(title)} — Вектор</title>
<meta name="color-scheme" content="light dark">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/svg+xml" href="/assets/favicon.svg?v=2">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32x32.png?v=2">
<link rel="icon" type="image/png" sizes="16x16" href="/assets/favicon-16x16.png?v=2">
<link rel="apple-touch-icon" sizes="180x180" href="/assets/apple-touch-icon.png?v=2">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Inter:wght@400;500;600;700;800&display=swap">
<script src="/core/legal-theme.js"></script>
<style>
:root {{
  --bg: #ffffff;
  --surface: #ffffff;
  --surface-2: #f4f6fa;
  --ink: #111622;
  --ink-2: #3f4756;
  --muted: #667085;
  --line: rgba(17, 22, 34, .10);
  --line-strong: rgba(17, 22, 34, .18);
  --accent: #0b57d0;
  --accent-hover: #0842a0;
  --accent-soft: #e8f0fe;
  --confirm: #15803d;
  --confirm-soft: #dcfce7;
  --pro: #7c3aed;
  --pro-soft: #f3e8ff;
  --pill-bg: #111622;
  --pill-ink: #ffffff;
  --shadow: 0 10px 28px -18px rgba(17, 22, 34, .14);
  --font-body: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  --font-mono: "IBM Plex Mono", ui-monospace, "Cascadia Mono", Consolas, monospace;
  color-scheme: light;
}}
:root[data-theme="dark"] {{
  --bg: #000000;
  --surface: #12151c;
  --surface-2: #1a1f2a;
  --ink: #f5f7fa;
  --ink-2: #cfd6e4;
  --muted: #98a2b3;
  --line: rgba(255, 255, 255, .12);
  --line-strong: rgba(255, 255, 255, .20);
  --accent: #1d7bff;
  --accent-hover: #0d67e8;
  --accent-soft: #102548;
  --confirm: #22c55e;
  --confirm-soft: #0c2b17;
  --pro: #a78bfa;
  --pro-soft: #21153b;
  --pill-bg: #ffffff;
  --pill-ink: #141517;
  --shadow: 0 12px 32px -18px rgba(0, 0, 0, .75);
  color-scheme: dark;
}}
* {{ box-sizing: border-box; }}
html, body {{ min-height: 100%; max-width: 100%; overflow-x: clip; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 15px/1.6 var(--font-body);
  -webkit-font-smoothing: antialiased;
  padding-bottom: calc(40px + env(safe-area-inset-bottom, 0px));
}}
a {{ color: var(--accent); text-underline-offset: 3px; }}
button {{ font: inherit; color: inherit; cursor: pointer; }}
h1, h2, h3 {{ margin: 0; text-wrap: balance; }}
p {{ margin: 0; }}
.num {{ font-variant-numeric: tabular-nums; }}
.small {{ font-size: 13px; }}
.muted {{ color: var(--muted); }}
.eyebrow {{
  font-family: var(--font-mono);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: .04em;
  text-transform: uppercase;
  color: var(--muted);
}}
.land-top {{
  position: sticky;
  top: env(safe-area-inset-top, 0px);
  z-index: 30;
  width: 100%;
  border-bottom: 1px solid var(--line);
  background: rgba(255, 255, 255, .94);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
}}
:root[data-theme="dark"] .land-top {{
  background: rgba(12, 14, 19, .90);
  border-bottom-color: rgba(255, 255, 255, .10);
}}
.land-top-inner {{
  width: 100%;
  max-width: 1260px;
  margin: 0 auto;
  padding: 12px max(16px, env(safe-area-inset-left, 0px)) 12px max(16px, env(safe-area-inset-right, 0px));
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}}
@media (min-width: 1360px) {{
  .land-top-inner,
  .land-page {{ max-width: 1340px; }}
}}
.brand-home-link {{
  display: inline-flex;
  align-items: center;
  gap: 10px;
  text-decoration: none;
  color: var(--ink);
  flex: none;
}}
.brand-wordmark {{
  font-size: 23px;
  font-weight: 700;
  letter-spacing: -.03em;
  line-height: 1;
  color: var(--ink);
}}
.land-links {{
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  flex: 1 1 auto;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: none;
}}
.land-links::-webkit-scrollbar {{ display: none; }}
.land-links a {{
  text-decoration: none;
  color: var(--ink-2);
  font-weight: 500;
  font-size: 13px;
  white-space: nowrap;
  padding: 5px 8px;
  border-radius: 8px;
  transition: color .14s ease, background-color .14s ease;
}}
.land-links a:hover {{
  color: var(--accent);
  background: var(--accent-soft);
}}
.land-top-actions {{
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}}
.icon-btn {{
  width: 34px;
  height: 34px;
  padding: 0;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--surface-2);
  color: var(--ink-2);
  display: grid;
  place-items: center;
  transition: border-color .15s ease, color .15s ease, background-color .15s ease;
}}
.icon-btn:hover {{
  border-color: var(--accent);
  color: var(--ink);
}}
:root:not([data-theme="dark"]) .ico-sun {{ display: none; }}
:root[data-theme="dark"] .ico-moon {{ display: none; }}
.btn-pill {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 34px;
  padding: 6px 16px;
  border-radius: 999px;
  border: 1px solid transparent;
  background: var(--accent);
  color: #ffffff;
  text-decoration: none;
  font-size: 13.5px;
  font-weight: 600;
  white-space: nowrap;
  transition: background-color .15s ease;
}}
.btn-pill:hover {{ background: var(--accent-hover); }}
@media (max-width: 760px) {{
  .land-links {{ display: none; }}
}}
.land-page {{
  width: 100%;
  max-width: 1260px;
  margin: 0 auto;
  padding: 24px max(16px, env(safe-area-inset-left, 0px)) 0 max(16px, env(safe-area-inset-right, 0px));
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 24px;
}}
.legal-tabs {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.doc-tab {{
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--surface-2);
  color: var(--ink-2);
  text-decoration: none;
  font-size: 13.5px;
  font-weight: 500;
  white-space: nowrap;
  transition: border-color .15s ease, color .15s ease, background-color .15s ease;
}}
.doc-tab:hover {{ border-color: var(--accent); color: var(--ink); }}
.doc-tab.is-active {{
  background: var(--pill-bg);
  border-color: var(--pill-bg);
  color: var(--pill-ink);
  font-weight: 600;
}}
.doc-hero {{
  display: grid;
  gap: 20px;
  padding: 28px;
  border-radius: 22px;
  border: 1px solid var(--line);
  background:
    radial-gradient(640px 260px at 96% 0%, color-mix(in srgb, var(--accent) 8%, transparent), transparent 70%),
    var(--surface);
  box-shadow: var(--shadow);
}}
.doc-hero-top {{ display: grid; gap: 10px; }}
.doc-chips {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}}
.chip {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 500;
  white-space: nowrap;
  background: var(--surface-2);
  color: var(--ink-2);
}}
.chip.accent {{ background: var(--accent-soft); color: var(--accent); }}
.chip.confirm {{ background: var(--confirm-soft); color: var(--confirm); }}
.chip.pro {{ background: var(--pro-soft); color: var(--pro); }}
.doc-hero-h1 {{
  font-size: clamp(26px, 3.4vw, 38px);
  line-height: 1.15;
  letter-spacing: -.02em;
  color: var(--ink);
  max-width: 24ch;
}}
.doc-hero-lead {{
  font-size: 16px;
  line-height: 1.58;
  color: var(--ink-2);
  max-width: 72ch;
}}
.doc-kpis {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}}
.doc-kpi {{
  display: grid;
  gap: 4px;
  align-content: start;
  padding: 16px 18px;
  border-radius: 16px;
  border: 1px solid var(--line);
  background: var(--surface-2);
}}
.doc-kpi-val {{
  font-size: clamp(24px, 2.8vw, 32px);
  font-weight: 800;
  line-height: 1.1;
  letter-spacing: -.02em;
  color: var(--ink);
}}
.doc-kpi b {{ font-size: 14px; color: var(--ink); }}
.doc-kpi-sub {{ font-size: 13px; color: var(--muted); }}
.doc-grid {{
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  gap: 20px;
  align-items: start;
}}
.doc-sections {{
  display: grid;
  gap: 14px;
  min-width: 0;
}}
.callout {{
  padding: 16px 20px;
  border-radius: 18px;
  border: 1px solid var(--line);
  background: var(--surface-2);
  color: var(--ink-2);
  font-size: 14.5px;
}}
.callout strong {{ color: var(--ink); }}
.callout.is-guar {{
  border-color: color-mix(in srgb, var(--confirm) 40%, var(--line));
  background: var(--confirm-soft);
  color: var(--ink);
}}
.doc-section {{
  display: grid;
  gap: 12px;
  padding: 22px 24px;
  border-radius: 18px;
  border: 1px solid var(--line);
  background: var(--surface);
  scroll-margin-top: 78px;
}}
.doc-sec-head {{
  display: flex;
  align-items: center;
  gap: 12px;
}}
.how-num {{
  width: 30px;
  height: 30px;
  border-radius: 50%;
  flex: none;
  display: grid;
  place-items: center;
  background: var(--accent-soft);
  color: var(--accent);
  font-family: var(--font-mono);
  font-weight: 600;
  font-size: 13px;
}}
.doc-section h2 {{
  font-size: 18px;
  line-height: 1.3;
  color: var(--ink);
}}
.doc-section p {{ color: var(--ink-2); font-size: 14.5px; }}
.doc-section ul,
.doc-section ol {{
  margin: 0;
  padding-left: 20px;
  display: grid;
  gap: 8px;
  color: var(--ink-2);
  font-size: 14.5px;
}}
.doc-section strong {{ color: var(--ink); }}
code {{
  font-family: var(--font-mono);
  font-size: 12.5px;
  padding: 2px 6px;
  border-radius: 6px;
  background: var(--surface-2);
  border: 1px solid var(--line);
  color: var(--ink);
}}
.doc-table-wrap {{
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--surface-2);
}}
.doc-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 13.5px;
  text-align: left;
}}
.doc-table th,
.doc-table td {{
  padding: 11px 14px;
  border-bottom: 1px solid var(--line);
  vertical-align: top;
}}
.doc-table tr:last-child td {{
  border-bottom: 0;
}}
.doc-table th {{
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: .03em;
  color: var(--muted);
  background: var(--surface);
}}
.doc-table td {{
  color: var(--ink-2);
}}
.doc-table td strong {{
  color: var(--ink);
}}
.doc-req-list {{
  list-style: none;
  padding-left: 0 !important;
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid var(--line);
  background: var(--surface-2);
}}
.doc-aside {{
  position: sticky;
  top: 78px;
  display: grid;
  gap: 12px;
}}
.doc-aside-card {{
  display: grid;
  gap: 10px;
  padding: 18px;
  border-radius: 18px;
  border: 1px solid var(--line);
  background: var(--surface);
}}
.doc-toc {{
  display: grid;
  gap: 4px;
}}
.doc-toc-link {{
  display: block;
  padding: 6px 8px;
  border-radius: 8px;
  text-decoration: none;
  color: var(--ink-2);
  font-size: 13.5px;
  font-weight: 500;
  transition: background-color .14s ease, color .14s ease;
}}
.doc-toc-link:hover {{
  background: var(--accent-soft);
  color: var(--accent);
}}
.doc-cta-band {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px 20px;
  padding: 22px 24px;
  border-radius: 18px;
  border: 1px solid var(--line);
  background: var(--surface-2);
}}
.doc-cta-band b {{ font-size: 16px; color: var(--ink); }}
.doc-cta-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}}
.btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 38px;
  padding: 8px 16px;
  border-radius: 999px;
  border: 1px solid transparent;
  background: var(--accent);
  color: #ffffff;
  text-decoration: none;
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
  transition: background-color .15s ease, border-color .15s ease, color .15s ease;
}}
.btn:hover {{ background: var(--accent-hover); }}
.btn.ghost {{
  background: var(--surface);
  color: var(--ink);
  border-color: var(--line-strong);
}}
.btn.ghost:hover {{
  border-color: var(--accent);
  color: var(--accent);
}}
.land-plain-line {{
  border: 0;
  height: 1px;
  background: var(--line-strong);
  margin: 6px 0 0;
}}
.land-footer {{
  display: flex;
  justify-content: center;
  padding: 6px 4px 12px;
}}
.land-footer-links {{
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px 22px;
}}
.land-foot-plain {{
  font-size: 13px;
  color: var(--muted);
  text-decoration: none;
}}
.land-foot-plain:hover {{
  color: var(--ink);
  text-decoration: underline;
}}
@media (max-width: 1024px) {{
  .doc-kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .doc-kpis > :last-child {{ grid-column: 1 / -1; }}
  .doc-grid {{ grid-template-columns: minmax(0, 1fr); }}
  .doc-aside {{ position: static; grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media (max-width: 640px) {{
  .land-page {{ gap: 18px; padding-top: 16px; }}
  .doc-hero {{ padding: 20px 16px; border-radius: 18px; }}
  .doc-kpis,
  .doc-aside {{ grid-template-columns: minmax(0, 1fr); }}
  .doc-kpis > :last-child {{ grid-column: auto; }}
  .doc-section,
  .doc-cta-band {{ padding: 18px 16px; }}
}}
</style>
</head>
<body>
<header class="land-top">
  <div class="land-top-inner">
    <a href="/" class="brand-home-link" aria-label="Вектор — на главную">
      {_BRAND_STAR_SVG}
      <span class="brand-wordmark">Вектор</span>
    </a>
    <nav class="land-links" aria-label="Разделы сайта">{top_links}</nav>
    <div class="land-top-actions">
      <button type="button" class="icon-btn" id="legal-theme-toggle" aria-label="Сменить тему">
        {_MOON_SVG}
        {_SUN_SVG}
      </button>
      <a href="/student?auth=login" class="btn-pill">Войти</a>
    </div>
  </div>
</header>

<main class="land-page">
  <nav class="legal-tabs" aria-label="Документы и условия">{doc_tabs}</nav>

  <section class="doc-hero" aria-label="{escape(title)}">
    <div class="doc-hero-top">
      <div class="doc-chips">{chips_html}</div>
      <div class="eyebrow">{escape(eyebrow)} · Обновлено {escape(updated_at)}</div>
      <h1 class="doc-hero-h1">{escape(title)}</h1>
      <p class="doc-hero-lead">{escape(lead)}</p>
    </div>
    <div class="doc-kpis">{kpis_html}</div>
  </section>

  <div class="doc-grid">
    <div class="doc-sections">{body_html}</div>
    <aside class="doc-aside" aria-label="Навигация по документу">
      <div class="doc-aside-card">
        <div class="eyebrow">Содержание</div>
        <nav class="doc-toc" aria-label="Разделы документа">{toc_html}</nav>
      </div>
      <div class="doc-aside-card">
        <div class="eyebrow">Реквизиты и поддержка</div>
        {aside_req_html}
        <a href="/terms" class="small">Публичная оферта →</a>
        <a href="/refunds" class="small">Оплата и возврат →</a>
      </div>
    </aside>
  </div>

  <section class="doc-cta-band" aria-label="Дальнейшие действия">
    <div class="stack" style="display:grid;gap:4px">
      <b>Остались вопросы по тарифам «Вектор ИИ», оплате или возврату?</b>
      <span class="small muted">{escape(badge)} · прозрачные условия доступа к платформе «Вектор».</span>
    </div>
    <div class="doc-cta-actions">
      <a href="/" class="btn">Перейти на платформу</a>
      <a href="{escape(sec_href)}" class="btn ghost">{escape(sec_label)}</a>
    </div>
  </section>

  <hr class="land-plain-line" aria-hidden="true">

  <footer class="land-footer small muted" style="flex-direction:column;align-items:center;gap:8px;text-align:center">
    <div class="land-footer-links">
      <a href="/" class="land-foot-plain">Главная</a>
      <a href="/fees" class="land-foot-plain">Условия оплаты</a>
      <a href="/terms" class="land-foot-plain">Публичная оферта</a>
      <a href="/refunds" class="land-foot-plain">Оплата и возврат</a>
      <a href="/privacy" class="land-foot-plain">Политика конфиденциальности</a>
      <a href="mailto:{email_esc}" class="land-foot-plain">Поддержка</a>
    </div>
    <div class="small muted num">{footer_req_line}</div>
  </footer>
</main>
</body>
</html>"""


def render_privacy_html() -> str:
    req = _seller_requisites()
    req_list_html = _render_requisites_list_html(req)
    body = f"""
<div class="callout">
  <strong>Кратко о 152-ФЗ:</strong> «Вектор» обрабатывает только те персональные данные, которые необходимы для авторизации, предоставления доступа к веб-платформе «Вектор ИИ», проведения расчётов через Т-Кассу (СБП / карты РФ) и сохранения вашего учебного прогресса. Базы данных пользователей локализованы на территории Российской Федерации в соответствии с ч. 5 ст. 18 Федерального закона № 152-ФЗ.
</div>

<section class="doc-section" id="operator">
  <div class="doc-sec-head"><span class="how-num">01</span><h2>Оператор персональных данных и общие положения</h2></div>
  <p>Настоящая Политика конфиденциальности (далее — «Политика») определяет порядок обработки и защиты персональных данных пользователей платформы <strong>«Вектор»</strong> (далее — «Оператор», «Платформа»), администрируемой <strong>{escape(req["name"])}</strong>, в соответствии с Федеральным законом от 27.07.2006 № 152-ФЗ «О персональных данных».</p>
  <p>Использование сайта, регистрация по номеру телефона (WhatsApp / Telegram OTP), вход через Google или Telegram, а также оформление и оплата подписки «Вектор ИИ» означает согласие Пользователя с настоящей Политикой.</p>
</section>

<section class="doc-section" id="categories">
  <div class="doc-sec-head"><span class="how-num">02</span><h2>Какие данные мы обрабатываем</h2></div>
  <ul>
    <li><strong>Регистрационные и контактные данные:</strong> имя или отображаемое имя, номер телефона, адрес электронной почты, идентификатор и username в Telegram / Google (при привязке аккаунта).</li>
    <li><strong>Учебный и рабочий профиль:</strong> город и часовой пояс (по умолчанию Якутск UTC+9 или выбранный город РФ), выбранные предметы, цели обучения и загружаемые учебные материалы.</li>
    <li><strong>Платёжные метаданные (без хранения PAN/CVC):</strong> идентификатор заказа, выбранный тариф подписки «Вектор ИИ», сумма, статус платежа, маскированные реквизиты карты (последние 4 цифры и платёжная система МИР/Visa/Mastercard) и номера электронных чеков НПД (422-ФЗ). Полные номера банковских карт и коды CVC/CVV на сервер Платформы не передаются и обрабатываются на стороне платёжного провайдера <strong>Т-Касса (АО «ТБанк»)</strong> по стандарту PCI-DSS.</li>
    <li><strong>Учебный прогресс и активность:</strong> результаты тестов ЕГЭ, история диалогов с ИИ-помощником, статистика использования квот и обращения в поддержку.</li>
    <li><strong>Технические данные и файлы cookies:</strong> сессионный cookie авторизации <code>pvm_session</code> (HttpOnly), локальное хранилище настроек интерфейса и аналитические события — строго с учётом вашего выбора в баннере согласия на cookies.</li>
  </ul>
</section>

<section class="doc-section" id="cookies">
  <div class="doc-sec-head"><span class="how-num">03</span><h2>Файлы cookies и веб-аналитика</h2></div>
  <ul>
    <li><strong>Строго необходимые cookies:</strong> обеспечивают вход в аккаунт, защиту от CSRF, корректную работу личного кабинета и сохранение выбранного согласия на cookies. Отключение делает авторизацию невозможной.</li>
    <li><strong>Аналитические и продуктовые cookies:</strong> помогают улучшать стабильность веб-платформы, тренажёра ЕГЭ и ИИ-помощника. Включаются и отключаются Пользователем в окне «Настройки cookies».</li>
  </ul>
</section>

<section class="doc-section" id="purposes">
  <div class="doc-sec-head"><span class="how-num">04</span><h2>Цели и сроки обработки</h2></div>
  <ul>
    <li>Идентификация Пользователя и предоставление доступа к личному кабинету, учебным материалам и подписке «Вектор ИИ».</li>
    <li>Заключение и исполнение договоров об оказании цифровых услуг (по <a href="/terms">Публичной оферте</a>), приём платежей через Т-Кассу (СБП и карты РФ), формирование чеков НПД (422-ФЗ) и проведение возвратов (по <a href="/refunds">Правилам оплаты и возврата</a>).</li>
    <li>Направление сервисных уведомлений о статусе подписки, оплатах и ответах поддержки.</li>
    <li>Данные хранятся до момента отзыва согласия или удаления аккаунта, а платёжные и налоговые записи — в сроки, установленные законодательством РФ (не менее 5 лет).</li>
  </ul>
</section>

<section class="doc-section" id="rights">
  <div class="doc-sec-head"><span class="how-num">05</span><h2>Права субъекта персональных данных и контакты Оператора</h2></div>
  <p>Пользователь вправе запросить сведения об обработке своих данных, экспортировать учебный прогресс (функция «Скачать резервную копию» в Профиле), уточнить данные, отозвать согласие на аналитические cookies или удалить аккаунт в Профиле. Срок ответа Оператора на обращение — до 10 рабочих дней.</p>
  {req_list_html}
</section>
"""
    return _render_legal_page(
        active="privacy",
        title="Политика конфиденциальности «Вектор»",
        badge="152-ФЗ · Персональные данные",
        updated_at="1 декабря 2026 г.",
        eyebrow="Защита данных · 152-ФЗ",
        chips=(
            ("confirm", "Локализация в РФ · ч. 5 ст. 18"),
            ("accent", "Т-Касса PCI-DSS без хранения карт"),
            ("pro", "Экспорт и удаление в 1 клик"),
        ),
        lead="Какие данные обрабатывает «Вектор», как защищены платежи через Т-Кассу (СБП и карты РФ) и как управлять настройками cookies или удалить аккаунт.",
        kpis=(
            ("152-ФЗ", "Хранение в РФ", "Локализация баз данных по ч. 5 ст. 18"),
            ("PCI-DSS", "Без хранения карт", "PAN и CVC не передаются на сервер"),
            ("до 10 дней", "Ответ оператора", "Экспорт прогресса и удаление в Профиле"),
        ),
        toc=(
            ("operator", "01. Оператор и положения"),
            ("categories", "02. Какие данные собираем"),
            ("cookies", "03. Cookies и аналитика"),
            ("purposes", "04. Цели и сроки хранения"),
            ("rights", "05. Права и реквизиты"),
        ),
        cta_secondary=("Оплата и возврат", "/refunds"),
        body_html=body,
    )


def render_terms_html() -> str:
    req = _seller_requisites()
    req_list_html = _render_requisites_list_html(req)
    email_esc = escape(req["email"])
    body = f"""
<div class="callout">
  <strong>Публичная оферта (ст. 435, 437–438 ГК РФ):</strong> Настоящий документ является официальным предложением <strong>{escape(req["name"])}</strong> (платформа «Вектор», режим НПД по 422-ФЗ) заключить договор об оказании цифровых услуг по предоставлению доступа к веб-сервису и ИИ-помощнику «Вектор ИИ». Оплата выбранного тарифа через Т-Кассу признаётся полным и безоговорочным акцептом Оферты.
</div>

<section class="doc-section" id="subject">
  <div class="doc-sec-head"><span class="how-num">01</span><h2>Предмет оферты и описание программного сервиса</h2></div>
  <p><strong>Исполнитель ({escape(req["name"])})</strong> предоставляет Пользователю (физическому лицу) возмездный или бесплатный доступ к собственной веб-платформе «Вектор ИИ» (ОКВЭД 62.01 — разработка компьютерного программного обеспечения), включающей учебный тренажёр, рабочее пространство для анализа документов и встроенного ИИ-помощника.</p>
  <p>Все платные расчёты на сайте в рамках настоящей Оферты осуществляются исключительно за собственные цифровые подписки «Вектор ИИ» на 30 календарных дней с прямым приёмом платежей в пользу Исполнителя (без агентских удержаний и посреднических расчётов).</p>
</section>

<section class="doc-section" id="pricing">
  <div class="doc-sec-head"><span class="how-num">02</span><h2>Тарифы, стоимость и состав подписок</h2></div>
  <p>Стоимость подписки выражена в рублях РФ и НДС не облагается в связи с применением Исполнителем специального налогового режима «Налог на профессиональный доход» (Федеральный закон от 27.11.2018 № 422-ФЗ). Срок действия платной подписки — <strong>30 календарных дней</strong> с момента активации, скрытых доплат нет.</p>
  <div class="doc-table-wrap">
    <table class="doc-table">
      <thead>
        <tr>
          <th>Тариф</th>
          <th>Стоимость</th>
          <th>Срок</th>
          <th>Состав сервиса «Вектор ИИ»</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td><strong>Бесплатный</strong></td>
          <td class="num"><strong>0 ₽</strong></td>
          <td>Навсегда</td>
          <td>Базовый доступ к веб-платформе, учебному тренажёру и модели GigaChat 3 напрямую из браузера.</td>
        </tr>
        <tr>
          <td><strong>Старт</strong></td>
          <td class="num"><strong>490 ₽</strong></td>
          <td>30 дней</td>
          <td>Доступ к 11 языковым моделям платформы (Opus 5.5, Sonnet 5.5, Sol, DeepSeek V4 Pro, Gemini 3 Flash и быстрым), базовые квоты (1×).</td>
        </tr>
        <tr>
          <td><strong>Про</strong></td>
          <td class="num"><strong>1 990 ₽</strong></td>
          <td>30 дней</td>
          <td>Все передовые модели платформы, включая Claude Fable 5.2 и GPT-6 Astra, расширенные квоты (5× выше «Старта») за счёт умного кэширования контекста.</td>
        </tr>
        <tr>
          <td><strong>Максимум</strong></td>
          <td class="num"><strong>9 900 ₽</strong></td>
          <td>30 дней</td>
          <td>Все передовые модели платформы без 5-часовых ограничений, максимальный недельный запас квот (25×).</td>
        </tr>
      </tbody>
    </table>
  </div>
</section>

<section class="doc-section" id="delivery">
  <div class="doc-sec-head"><span class="how-num">03</span><h2>Порядок оплаты, чеки НПД и электронная доставка</h2></div>
  <ul>
    <li><strong>Способы оплаты:</strong> через Систему быстрых платежей (<strong>СБП</strong>, комиссия для плательщика — 0%) и банковскими картами РФ (<strong>МИР, Visa, Mastercard</strong>) через платёжный шлюз <strong>Т-Касса (АО «ТБанк»)</strong> по защищённому протоколу с поддержкой PCI-DSS и 3-D Secure.</li>
    <li><strong>Электронная доставка:</strong> подписка «Вектор ИИ» является цифровой услугой без физической доставки. Доступ активируется автоматически в личном кабинете на сайте сразу после подтверждения платежа банком (как правило, в течение 5–30 секунд).</li>
    <li><strong>Фискальный чек НПД:</strong> по каждому оплаченному заказу Исполнитель формирует электронный чек плательщика НПД в системе ФНС «Мой налог» (422-ФЗ) и при необходимости направляет его на email Пользователя.</li>
  </ul>
</section>

<section class="doc-section" id="rights">
  <div class="doc-sec-head"><span class="how-num">04</span><h2>Регистрация, права сторон и возврат средств</h2></div>
  <ul>
    <li>Регистрация осуществляется по номеру телефона РФ с подтверждением через WhatsApp/Telegram-бот, либо через Google / Telegram OAuth.</li>
    <li>Несовершеннолетние Пользователи вправе использовать бесплатные разделы самостоятельно; оплата подписок совершается в пределах мелких бытовых сделок либо с согласия родителей / законных представителей (ст. 26, 28 ГК РФ).</li>
    <li>Пользователь обязуется не передавать учётные данные третьим лицам и не использовать автоматизированный парсинг API с превышением штатной нагрузки личного кабинета.</li>
    <li>Условия отказа от услуги и возврата денежных средств регулируются <a href="/refunds">Правилами оплаты и возврата средств</a> (ст. 32 ЗоЗПП), а обработка персональных данных — <a href="/privacy">Политикой конфиденциальности (152-ФЗ)</a>.</li>
  </ul>
</section>

<section class="doc-section" id="requisites">
  <div class="doc-sec-head"><span class="how-num">05</span><h2>Интеллектуальная собственность, споры и реквизиты Исполнителя</h2></div>
  <p>Программный код, дизайн-система, промпт-шаблоны и методические материалы Платформы охраняются законодательством РФ об интеллектуальной собственности. Досудебный претензионный порядок обязателен: обращения и претензии направляются на <a href="mailto:{email_esc}">{email_esc}</a> и рассматриваются в течение 10 рабочих дней.</p>
  {req_list_html}
  <p>Связанные документы: <a href="/refunds">Правила оплаты и возврата</a> · <a href="/privacy">Политика конфиденциальности (152-ФЗ)</a>.</p>
</section>
"""
    return _render_legal_page(
        active="terms",
        title="Публичная оферта на доступ к сервису «Вектор ИИ»",
        badge="ГК РФ ст. 437 · ИП на НПД (422-ФЗ)",
        updated_at="1 декабря 2026 г.",
        eyebrow="Публичная оферта · ГК РФ ст. 435–438",
        chips=(
            ("accent", "Подписка 30 дней · от 490 ₽"),
            ("confirm", "СБП 0% · Карты МИР / Visa / Mastercard"),
            ("pro", "ИП на НПД · чек 422-ФЗ"),
        ),
        lead="Официальное предложение на подключение тарифов веб-сервиса «Вектор ИИ» (490 ₽ / 1 990 ₽ / 9 900 ₽), порядок оплаты через Т-Кассу (СБП и карты РФ), мгновенная активация и реквизиты Исполнителя.",
        kpis=(
            ("0 ₽", "Базовый тариф", "Веб-платформа, тренажёр и GigaChat 3 бесплатно"),
            ("490–9 900 ₽", "Тарифы «Вектор ИИ»", "Старт 490 ₽ · Про 1 990 ₽ · Максимум 9 900 ₽ / 30 дн."),
            ("Мгновенно", "Электронная доставка", "Активация доступа в личном кабинете после оплаты"),
        ),
        toc=(
            ("subject", "01. Предмет оферты и сервис"),
            ("pricing", "02. Тарифы и стоимость"),
            ("delivery", "03. Оплата и доставка доступа"),
            ("rights", "04. Регистрация и возврат"),
            ("requisites", "05. Споры и реквизиты"),
        ),
        cta_secondary=("Оплата и возврат", "/refunds"),
        body_html=body,
    )


def render_refunds_html() -> str:
    req = _seller_requisites()
    req_list_html = _render_requisites_list_html(req)
    email_esc = escape(req["email"])
    body = f"""
<div class="callout is-guar">
  <strong>Прозрачная оплата через Т-Кассу и возврат по ст. 32 ЗоЗПП:</strong> Подписка «Вектор ИИ» оплачивается по СБП (0%) или банковской картой РФ (МИР, Visa, Mastercard). При техническом сбое активации или отказе от неиспользованной услуги вы можете оформить возврат строго на исходный банковский счёт или карту.
</div>

<section class="doc-section" id="payment-methods">
  <div class="doc-sec-head"><span class="how-num">01</span><h2>Способы оплаты и безопасность платежей</h2></div>
  <ol>
    <li><strong>Платёжный партнёр — Т-Касса (АО «ТБанк»):</strong> приём платежей осуществляется через Систему быстрых платежей (<strong>СБП</strong> по QR-коду или в приложении банка, комиссия 0%) и банковскими картами РФ (<strong>МИР, Visa, Mastercard</strong>).</li>
    <li><strong>Безопасность PCI-DSS:</strong> передача данных защищена TLS-шифрованием; реквизиты карты вводятся на защищённой платёжной странице банка и не сохраняются на сервере «Вектор».</li>
    <li><strong>Мгновенное получение услуги:</strong> сразу после успешного списания подписка «Вектор ИИ» (Старт 490 ₽, Про 1 990 ₽ или Максимум 9 900 ₽ на 30 дней) активируется в личном кабинете и формируется чек НПД (422-ФЗ).</li>
  </ol>
</section>

<section class="doc-section" id="grounds">
  <div class="doc-sec-head"><span class="how-num">02</span><h2>Основания для возврата средств (ст. 32 ЗоЗПП)</h2></div>
  <ul>
    <li><strong>Полный возврат 100%:</strong> если после подтверждённого списания доступ к подписке не был активирован из-за технического сбоя, произошло ошибочное двойное списание либо Пользователь отказался от подписки в течение 14 календарных дней до начала расходования платных квот.</li>
    <li><strong>Пропорциональный возврат:</strong> при отказе от уже начатой подписки в течение оплаченного 30-дневного периода возвращается стоимость неиспользованного остатка за вычетом фактически оказанного объёма цифровых услуг.</li>
    <li><strong>Длительная недоступность сервиса:</strong> при непрерывном техническом сбое на стороне платформы длительностью более 24 часов Пользователь вправе выбрать продление подписки либо возврат за период простоя.</li>
  </ul>
</section>

<section class="doc-section" id="how-to-refund">
  <div class="doc-sec-head"><span class="how-num">03</span><h2>Порядок оформления заявки и сроки зачисления</h2></div>
  <ul>
    <li>Направьте обращение на <a href="mailto:{email_esc}">{email_esc}</a> с темой «Возврат по подписке», указав дату и сумму платежа, номер заказа (или телефон/логин аккаунта) и причину возврата.</li>
    <li><strong>Срок рассмотрения заявки:</strong> до 3 рабочих дней (не более 10 календарных дней в соответствии с законодательством РФ).</li>
    <li><strong>Зачисление средств (115-ФЗ):</strong> возврат оформляется через шлюз <strong>Т-Касса</strong> строго на тот же банковский счёт СБП или исходную карту РФ, с которых выполнялась оплата. По СБП средства поступают обычно за 1–3 рабочих дня, на банковскую карту — за 3–10 банковских дней в зависимости от банка-эмитента.</li>
  </ul>
</section>

<section class="doc-section" id="requisites">
  <div class="doc-sec-head"><span class="how-num">04</span><h2>Ограничения и реквизиты Исполнителя</h2></div>
  <ul>
    <li>Возврат не производится по полностью завершившемуся 30-дневному периоду подписки при надлежаще предоставленном доступе, а также при нарушении правил Оферты (передача аккаунта третьим лицам, автоматизированная накрутка запросов).</li>
  </ul>
  {req_list_html}
  <p>Смотрите также: <a href="/terms">Публичная оферта</a> · <a href="/privacy">Политика конфиденциальности (152-ФЗ)</a>.</p>
</section>
"""
    return _render_legal_page(
        active="refunds",
        title="Правила оплаты и возврата средств",
        badge="ЗоЗПП ст. 32 · Т-Касса (СБП и карты РФ)",
        updated_at="1 декабря 2026 г.",
        eyebrow="Оплата и возврат · 115-ФЗ и ЗоЗПП",
        chips=(
            ("confirm", "СБП 0% · Карты МИР / Visa / Mastercard"),
            ("accent", "Возврат по ст. 32 ЗоЗПП"),
            ("pro", "Возврат на исходный счёт через Т-Кассу"),
        ),
        lead="Как проходит оплата подписки «Вектор ИИ» через Т-Кассу (СБП и карты РФ), в каких случаях оформляется полный или пропорциональный возврат и в какие сроки зачисляются деньги.",
        kpis=(
            ("до 3 дней", "Рассмотрение заявки", "В рабочие дни по обращению на email"),
            ("1–3 дня", "Зачисление по СБП", "На исходный банковский счёт плательщика"),
            ("3–10 дней", "Возврат на карту РФ", "По регламенту банка-эмитента (115-ФЗ)"),
        ),
        toc=(
            ("payment-methods", "01. Способы оплаты и безопасность"),
            ("grounds", "02. Основания возврата (ЗоЗПП)"),
            ("how-to-refund", "03. Оформление и сроки"),
            ("requisites", "04. Ограничения и реквизиты"),
        ),
        cta_secondary=("Публичная оферта", "/terms"),
        body_html=body,
    )
