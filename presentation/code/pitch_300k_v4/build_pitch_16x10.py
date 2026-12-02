"""Генератор 36-слайдовой презентации «Вектор ЕГЭ 2.0» в формате 16:10 с крупной типографикой под проектор."""

from __future__ import annotations

from pathlib import Path

ROOT = Path("/Users/aleksej/Documents/my_projects/Preparation")
PITCH_DIR = Path("/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/pitch_v4")
OUT_HTML = PITCH_DIR / "pitch_deck_16x10.html"

LENA_IMG = ROOT / "frontend" / "assets" / "lena-pillars.jpg"
SCREENS = PITCH_DIR / "screens"
CHARTS = PITCH_DIR / "charts"


def sakha_star_core_svg() -> str:
    pts = [(1.55, 3.55), (1.55, 12.80), (10.80, 22.05), (10.80, 12.80)]
    petals = []
    for sa, sb in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        p1 = " ".join(f"{32 + sa * a:.2f},{32 - sb * b:.2f}" for a, b in pts)
        p2 = " ".join(f"{32 + sa * b:.2f},{32 - sb * a:.2f}" for a, b in pts)
        petals.append(f'<polygon points="{p1}" fill="currentColor" stroke="none"/>')
        petals.append(f'<polygon points="{p2}" fill="currentColor" stroke="none"/>')
    cardinals = [
        "32,4.50 36.06,8.56 32,12.62 27.94,8.56",
        "51.38,32 55.44,27.94 59.50,32 55.44,36.06",
        "32,51.38 36.06,55.44 32,59.50 27.94,55.44",
        "4.50,32 8.56,27.94 12.62,32 8.56,36.06",
    ]
    c_html = "".join(f'<polygon points="{p}" fill="currentColor" stroke="none"/>' for p in cardinals)
    center = '<path d="M32 29.30L34.70 32 32 34.70 29.30 32ZM32 30.50L30.50 32 32 33.50 33.50 32Z" fill="currentColor" fill-rule="evenodd" stroke="none"/>'
    return "".join(petals) + c_html + center


def brand_lockup_svg() -> str:
    star = sakha_star_core_svg()
    ring, bg_c, wm, acc = "#141517", "#FFFFFF", "#141517", "#0070FF"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="186" height="36" viewBox="0 0 260 64" fill="none">'
        f'<circle cx="32" cy="32" r="28" fill="{bg_c}" stroke="{ring}" stroke-width="2.5"/>'
        f'<g color="{ring}" style="color:{ring}">{star}</g>'
        '<g transform="translate(76, 15) scale(1.18)" stroke-width="2.55" stroke-linecap="round" stroke-linejoin="round">'
        f'<g stroke="{wm}" fill="none">'
        '<path d="M3 22.5V6h7.2l2.6 2.6v3.2l-2.4 2.4H3"/>'
        '<path d="M10.4 14.2l3 2.6v3.2l-2.6 2.5H3"/>'
        '<path d="M17.5 16.4H27v-2.9L24.5 11H20l-2.5 2.5V20l2.5 2.5h5l1.8-1.8"/>'
        '<path d="M31.5 11v11.5M40.8 11l-6.6 5.7 7 5.8M31.5 16.7h3"/>'
        '<path d="M44.5 11h11M50 11v11.5"/>'
        '<path d="M61 11h5l2.5 2.5V20L66 22.5h-5L58.5 20v-6.5Z"/>'
        '<path d="M73 11v16.5M73 11h7.2l2.6 2.6v6.3l-2.6 2.6H73"/>'
        '</g>'
        f'<polygon points="90,11.6 93,14.6 90,17.6 87,14.6" fill="{acc}"/>'
        f'<g stroke="{acc}" fill="none">'
        '<path d="M108 6h-8.2L97.5 8.3v11.9l2.3 2.3H108M97.5 14.2h8.5"/>'
        '<path d="M113.5 22.5V8.3l2.3-2.3h8"/>'
        '<path d="M128.5 6h9l2.7 2.7v11.1l-2.7 2.7h-9M130.5 14.2h9.7"/>'
        '</g></g></svg>'
    )


def gold_sakha_divider(label: str) -> str:
    star = sakha_star_core_svg()
    return (
        '<div class="sakha-div">'
        '<span class="sakha-line"></span>'
        '<span class="sakha-badge">'
        '<svg width="24" height="24" viewBox="0 0 64 64" fill="none">'
        '<circle cx="32" cy="32" r="28" fill="none" stroke="#C59B5F" stroke-width="2.5"/>'
        f'<g color="#C59B5F" style="color:#C59B5F">{star}</g>'
        '</svg>'
        f'<span>{label}</span>'
        '</span>'
        '<span class="sakha-line"></span>'
        '</div>'
    )


TOTAL_SLIDES = 36


def slide_header(kicker: str, title: str, right_badge: str = "", badge_cls: str = "") -> str:
    rb = f'<div class="hdr-badge {badge_cls}">{right_badge}</div>' if right_badge else ""
    return (
        '<div class="slide-hdr">'
        '<div style="min-width:0">'
        f'<div class="kicker">{kicker}</div>'
        f'<h2 class="slide-h2">{title}</h2>'
        '</div>'
        f'{rb}'
        '</div>'
    )


def slide_footer(num: int, note: str = "Вектор ЕГЭ 2.0 · г. Якутск · Бюджет 300 000 ₽ · Старт 30.11.2026") -> str:
    return (
        '<div class="slide-ftr">'
        f'<div class="ftr-brand">{brand_lockup_svg()}</div>'
        f'<div class="ftr-note">{note}</div>'
        f'<div class="ftr-page">Слайд {num:02d} / {TOTAL_SLIDES}</div>'
        '</div>'
    )


def chart_slide(
    num: int,
    kicker: str,
    title: str,
    badge: str,
    badge_cls: str,
    chart_file: str,
    cards: list[tuple[str, str, str, str]],
) -> str:
    """Один крупный график на весь слайд + 3 широкие плашки выводов снизу."""
    cards_html = "".join(
        f'<div class="card {tint}" style="padding:14px 18px;">'
        f'<div class="card-title" style="font-size:22px; margin-bottom:4px;">{c_title}</div>'
        f'<p class="p-lg" style="font-size:18.5px; line-height:1.34;">{c_text}</p>'
        '</div>'
        for tint, c_title, c_text, _ in cards
    )
    return f"""
    <section class="slide">
      {slide_header(kicker, title, badge, badge_cls)}
      <div class="slide-body" style="gap:14px;">
        <div class="chart-hero-box">
          <img src="file://{CHARTS / chart_file}" alt="{title}"/>
        </div>
        <div class="grid-3" style="flex:none;">
          {cards_html}
        </div>
      </div>
      {slide_footer(num)}
    </section>
    """


def desktop_screen_slide(
    num: int,
    kicker: str,
    title: str,
    badge: str,
    badge_cls: str,
    screen_file: str,
    screen_cap: str,
    points: list[tuple[str, str, str, str, str]],
) -> str:
    """Крупный скриншот слева (Desktop 16:10 / Tablet) + 3 крупные карточки тезисов справа."""
    pts_html = "".join(
        f'<div class="card {tint}" style="flex:1; display:flex; flex-direction:column; justify-content:center; padding:16px 20px;">'
        f'<div><span class="pill {p_cls}">{pill}</span></div>'
        f'<div class="card-title">{p_title}</div>'
        f'<p class="p-lg">{p_body}</p>'
        '</div>'
        for tint, p_cls, pill, p_title, p_body in points
    )
    return f"""
    <section class="slide">
      {slide_header(kicker, title, badge, badge_cls)}
      <div class="slide-body">
        <div class="desk-split">
          <div class="desk-shot-frame">
            <img src="file://{SCREENS / screen_file}" alt="{title}"/>
            <div class="shot-cap">{screen_cap}</div>
          </div>
          <div style="display:flex; flex-direction:column; gap:14px; min-height:0;">
            {pts_html}
          </div>
        </div>
      </div>
      {slide_footer(num)}
    </section>
    """


def mobile_dual_slide(
    num: int,
    kicker: str,
    title: str,
    badge: str,
    badge_cls: str,
    phones: list[tuple[str, str]],
    points: list[tuple[str, str, str, str, str]],
) -> str:
    """2 крупных смартфона (390×844) слева + 3 крупные карточки тезисов справа (или 1 огромный смартфон по центру слева)."""
    if len(phones) == 1:
        f1, c1 = phones[0]
        left_html = f"""
        <div class="phones-single">
          <div class="phone-wrap">
            <div class="phone-bezel single">
              <img src="file://{SCREENS / f1}" alt="{c1}"/>
            </div>
            <div class="phone-cap">{c1}</div>
          </div>
        </div>"""
        split_cls = "mob-split-single"
    else:
        p_html = "".join(
            f'<div class="phone-wrap">'
            f'<div class="phone-bezel"><img src="file://{SCREENS / pf}" alt="{pc}"/></div>'
            f'<div class="phone-cap">{pc}</div>'
            f'</div>'
            for pf, pc in phones
        )
        left_html = f'<div class="phones-pair">{p_html}</div>'
        split_cls = "mob-split"

    pts_html = "".join(
        f'<div class="card {tint}" style="flex:1; display:flex; flex-direction:column; justify-content:center; padding:18px 22px;">'
        f'<div><span class="pill {p_cls}">{pill}</span></div>'
        f'<div class="card-title">{p_title}</div>'
        f'<p class="p-lg">{p_body}</p>'
        '</div>'
        for tint, p_cls, pill, p_title, p_body in points
    )
    return f"""
    <section class="slide">
      {slide_header(kicker, title, badge, badge_cls)}
      <div class="slide-body">
        <div class="{split_cls}">
          {left_html}
          <div style="display:flex; flex-direction:column; gap:16px; min-height:0;">
            {pts_html}
          </div>
        </div>
      </div>
      {slide_footer(num)}
    </section>
    """


CSS = """
@page {
  size: 16in 10in;
  margin: 0;
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;
  color: #141517;
  background: #FFFFFF;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.slide {
  width: 16in;
  height: 10in;
  padding: 30px 48px 24px 48px;
  background: #F4F5F7;
  position: relative;
  overflow: hidden;
  page-break-after: always;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.slide:last-child { page-break-after: auto; }

.slide-hdr {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 14px;
}
.kicker {
  font-size: 16.5px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #0070FF;
  margin-bottom: 4px;
}
.slide-h2 {
  font-size: 35px;
  line-height: 1.14;
  font-weight: 900;
  letter-spacing: -0.02em;
  color: #141517;
  margin: 0;
}
.hdr-badge {
  background: #EFF6FF;
  border: 2px solid rgba(0, 112, 255, 0.28);
  color: #0070FF;
  font-size: 17px;
  font-weight: 800;
  padding: 10px 18px;
  border-radius: 999px;
  white-space: nowrap;
  flex: none;
}
.hdr-badge.gold {
  background: #FFFBEB;
  border-color: rgba(197, 155, 95, 0.65);
  color: #7A521C;
}
.hdr-badge.green {
  background: #ECFDF5;
  border-color: rgba(22, 163, 74, 0.35);
  color: #15803D;
}
.hdr-badge.purple {
  background: #F5F3FF;
  border-color: rgba(124, 58, 237, 0.35);
  color: #6D28D9;
}

.slide-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 0;
}
.slide-ftr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1.5px solid rgba(20, 21, 23, 0.10);
  padding-top: 8px;
  margin-top: 10px;
}
.ftr-brand { display: flex; align-items: center; transform: scale(0.85); transform-origin: left center; }
.ftr-note { font-size: 15px; color: #475569; font-weight: 600; }
.ftr-page {
  font-size: 15.5px;
  font-weight: 800;
  color: #1E293B;
  background: #FFFFFF;
  border: 1.5px solid #CBD5E1;
  padding: 5px 14px;
  border-radius: 999px;
}

.card {
  background: #FFFFFF;
  border: 1.5px solid #CBD5E1;
  border-radius: 20px;
  padding: 18px 22px;
}
.card.blue-tint { background: #EFF6FF; border-color: rgba(0, 112, 255, 0.30); }
.card.green-tint { background: #ECFDF5; border-color: rgba(22, 163, 74, 0.32); }
.card.gold-tint { background: #FFFBEB; border-color: rgba(197, 155, 95, 0.55); }
.card.purple-tint { background: #F5F3FF; border-color: rgba(124, 58, 237, 0.30); }

.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; min-height: 0; }
.grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; min-height: 0; }
.grid-4 { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; min-height: 0; }
.grid-6 { display: grid; grid-template-columns: repeat(3, 1fr); grid-template-rows: 1fr 1fr; gap: 16px; flex: 1; min-height: 0; }

.kpi-val {
  font-size: 46px;
  font-weight: 900;
  letter-spacing: -0.025em;
  color: #141517;
  line-height: 1.06;
}
.kpi-val.blue { color: #0070FF; }
.kpi-val.green { color: #15803D; }
.kpi-val.gold { color: #9E6D29; }
.kpi-val.purple { color: #6D28D9; }
.kpi-lbl { font-size: 20px; color: #1E293B; margin-top: 8px; font-weight: 800; line-height: 1.25; }
.kpi-sub { font-size: 18px; color: #334155; margin-top: 6px; line-height: 1.35; }

.card-title { font-size: 23.5px; font-weight: 800; color: #141517; margin: 0 0 8px 0; line-height: 1.22; }
.p-lg { font-size: 20px; line-height: 1.40; color: #1E293B; margin: 0; font-weight: 500; }
.p-lg b { color: #0F172A; font-weight: 800; }

.ul-big { margin: 6px 0 0 0; padding-left: 24px; }
.ul-big li { font-size: 20px; line-height: 1.42; color: #1E293B; margin-bottom: 10px; font-weight: 500; }
.ul-big li b { color: #0F172A; font-weight: 800; }

.pill {
  display: inline-block;
  font-size: 15.5px;
  font-weight: 800;
  padding: 5px 12px;
  border-radius: 999px;
  margin-bottom: 8px;
}
.pill.blue { background: #DBEAFE; color: #1D4ED8; }
.pill.green { background: #DCFCE7; color: #15803D; }
.pill.gold { background: #FEF3C7; color: #92400E; }
.pill.purple { background: #EDE9FE; color: #6D28D9; }
.pill.red { background: #FFE4E6; color: #BE123C; }
.pill.orange { background: #FFEDD5; color: #C2410C; }

/* График на весь слайд */
.chart-hero-box {
  flex: 1;
  min-height: 0;
  background: #FFFFFF;
  border: 1.5px solid #CBD5E1;
  border-radius: 20px;
  padding: 12px 16px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.chart-hero-box img {
  width: 100%;
  height: 100%;
  max-height: 550px;
  object-fit: contain;
  display: block;
}

/* Десктопный скриншот слева + тезисы справа */
.desk-split {
  flex: 1;
  display: grid;
  grid-template-columns: 1.52fr 0.78fr;
  gap: 20px;
  min-height: 0;
  align-items: stretch;
}
.desk-shot-frame {
  background: #FFFFFF;
  border: 1.5px solid #94A3B8;
  border-radius: 20px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  min-height: 0;
}
.desk-shot-frame img {
  width: 100%;
  flex: 1;
  min-height: 0;
  max-height: 645px;
  object-fit: contain;
  background: #F8FAFC;
  border-radius: 12px;
  border: 1px solid #E2E8F0;
  display: block;
}
.shot-cap {
  font-size: 17.5px;
  color: #1E293B;
  font-weight: 800;
  padding: 2px 6px;
  line-height: 1.25;
}

/* Смартфоны слева + тезисы справа */
.mob-split {
  flex: 1;
  display: grid;
  grid-template-columns: 1.15fr 0.85fr;
  gap: 22px;
  min-height: 0;
  align-items: center;
}
.mob-split-single {
  flex: 1;
  display: grid;
  grid-template-columns: 0.82fr 1.18fr;
  gap: 26px;
  min-height: 0;
  align-items: center;
}
.phones-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
  align-items: start;
  justify-items: center;
}
.phones-single {
  display: flex;
  justify-content: center;
  align-items: center;
}
.phone-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}
.phone-bezel {
  background: #141517;
  padding: 9px;
  border-radius: 30px;
  border: 2px solid #334155;
  display: inline-block;
}
.phone-bezel img {
  height: 595px;
  width: auto;
  max-width: 100%;
  border-radius: 22px;
  display: block;
  object-fit: contain;
  background: #FFFFFF;
}
.phone-bezel.single img {
  height: 635px;
}
.phone-cap {
  font-size: 17.5px;
  font-weight: 800;
  color: #141517;
  text-align: center;
  line-height: 1.25;
}

/* Крупные таблицы под проектор */
.tbl-big {
  width: 100%;
  border-collapse: collapse;
  font-size: 18.5px;
}
.tbl-big th {
  background: #1E3A8A;
  color: #FFFFFF;
  font-weight: 800;
  text-align: left;
  padding: 11px 13px;
  border-bottom: 2px solid #1E3A8A;
}
.tbl-big th.r, .tbl-big td.r { text-align: right; font-variant-numeric: tabular-nums; }
.tbl-big td {
  padding: 11px 13px;
  border-bottom: 1.5px solid #E2E8F0;
  color: #1E293B;
  font-weight: 600;
  vertical-align: middle;
}
.tbl-big tr.hl td { background: #EFF6FF; font-weight: 800; color: #141517; }
.tbl-big tr.hl-green td { background: #ECFDF5; font-weight: 900; color: #15803D; }
.pos { color: #15803D; font-weight: 800; }
.neg { color: #BE123C; font-weight: 800; }

/* Тарифы Bento 3+2 */
.bento-plans {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 16px;
  min-height: 0;
}
.bento-plans > .card { grid-column: span 2; display: flex; flex-direction: column; justify-content: space-between; }
.bento-plans > .card.wide { grid-column: span 3; }

/* Sakha divider */
.sakha-div {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 4px 0;
}
.sakha-line {
  flex: 1;
  height: 2px;
  background: rgba(197, 155, 95, 0.55);
}
.sakha-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 16.5px;
  font-weight: 800;
  color: #8C6327;
  background: #FFFBEB;
  border: 1.5px solid rgba(197, 155, 95, 0.65);
  padding: 6px 16px;
  border-radius: 999px;
}
"""


def build_slides() -> str:
    slides: list[str] = []

    # =========================================================================
    # SLIDE 1: ТИТУЛЬНЫЙ (16:10)
    # =========================================================================
    slides.append(f"""
    <section class="slide" style="background: linear-gradient(135deg, #FFFFFF 0%, #EFF6FF 60%, #FFFBEB 100%); padding: 40px 54px 28px 54px;">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <div>{brand_lockup_svg()}</div>
        <div class="hdr-badge gold" style="font-size:19px; padding:12px 22px;">Старт: 30 ноября 2026 · г. Якутск (UTC+9)</div>
      </div>

      <div style="display:grid; grid-template-columns: 1.28fr 0.72fr; gap: 34px; align-items:center; flex:1;">
        <div style="display:flex; flex-direction:column; gap:20px;">
          <div style="display:inline-block; align-self:flex-start; background:#0070FF; color:#FFFFFF; font-size:17px; font-weight:800; padding:8px 18px; border-radius:999px;">
            Презентация проекта, UX/UI и финансовой модели
          </div>
          <h1 style="font-size:54px; line-height:1.06; font-weight:900; letter-spacing:-0.03em; color:#141517; margin:0;">
            ИИ-подготовка к ЕГЭ<br/>и СБП-маркетплейс<br/><span style="color:#0070FF;">в г. Якутске</span>
          </h1>
          <p style="font-size:23px; line-height:1.42; color:#1E293B; margin:0; font-weight:500;">
            Готовая платформа с ИИ-тренажёром сочинений, подбором репетиторов с торгом <b>±100 ₽</b>, приёмом оплат только по СБП (<b>6%–8%</b>) и авточеком НПД.
          </p>
          <div class="grid-3" style="margin-top:6px;">
            <div class="card blue-tint" style="padding:18px 20px;">
              <div class="kpi-val blue" style="font-size:40px;">300 000 ₽</div>
              <div class="kpi-lbl" style="font-size:18.5px;">Бюджет запуска</div>
            </div>
            <div class="card green-tint" style="padding:18px 20px;">
              <div class="kpi-val green" style="font-size:40px;">+457 690 ₽</div>
              <div class="kpi-lbl" style="font-size:18.5px;">Чистая прибыль 6 м.</div>
            </div>
            <div class="card gold-tint" style="padding:18px 20px;">
              <div class="kpi-val gold" style="font-size:40px;">+152,6%</div>
              <div class="kpi-lbl" style="font-size:18.5px;">ROE за полгода</div>
            </div>
          </div>
        </div>

        <div style="height:640px; border-radius:26px; overflow:hidden; border:2px solid rgba(197,155,95,0.60); position:relative; background:#0F172A;">
          <img src="file://{LENA_IMG}" alt="Ленские столбы, Якутия" style="width:100%; height:100%; object-fit:cover; display:block;"/>
          <div style="position:absolute; inset:0; background:linear-gradient(180deg, rgba(15,23,42,0.08) 35%, rgba(15,23,42,0.88) 100%);"></div>
          <div style="position:absolute; left:24px; right:24px; bottom:24px; color:#FFFFFF;">
            <div style="font-size:16px; font-weight:800; color:#F7DC9C; text-transform:uppercase; letter-spacing:0.06em;">Сделано в Якутии</div>
            <div style="font-size:28px; font-weight:900; line-height:1.18; margin-top:6px;">36 слайдов 16:10 · крупный шрифт под проектор</div>
            <div style="font-size:18px; color:#E2E8F0; margin-top:6px; font-weight:600;">Desktop + Mobile · 10 экранов ученика · P&amp;L и ROE</div>
          </div>
        </div>
      </div>

      {slide_footer(1, "Вектор ЕГЭ 2.0 · г. Якутск · Готовый продукт (http://127.0.0.1:8770/)")}
    </section>
    """)

    # =========================================================================
    # SLIDE 2: РЫНОК ЯКУТСКА И БОЛЬ +6 ЧАСОВ
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("01 · Рынок и проблема времени", "Почему г. Якутск (UTC+9) — идеальный город для запуска 30 ноября", "Разница с Москвой: +6 часов", "gold")}
      <div class="slide-body">
        <div class="grid-2" style="flex:1;">
          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:center; padding:26px 28px;">
            <span class="pill blue" style="align-self:flex-start;">Объём рынка Республики Саха (Якутия)</span>
            <div class="kpi-val blue" style="font-size:56px; margin-top:8px;">245 млн ₽ / год</div>
            <div class="kpi-lbl" style="font-size:24px;">SAM только в г. Якутске (~54 школы)</div>
            <ul class="ul-big" style="margin-top:14px;">
              <li><b>2 790</b> выпускников 11 класса + <b>>4 000</b> девятиклассников.</li>
              <li>Вся Якутия (TAM со 2-го года) = <b>686 млн ₽ / год</b> (8 171 в 11 кл.).</li>
            </ul>
          </div>

          <div class="card gold-tint" style="display:flex; flex-direction:column; justify-content:center; padding:26px 28px;">
            <span class="pill orange" style="align-self:flex-start;">Главная боль школьников Якутска</span>
            <div class="kpi-val" style="font-size:52px; color:#C2410C; margin-top:8px;">00:00 – 02:00 ночи</div>
            <div class="kpi-lbl" style="font-size:24px;">Во столько идут эфиры онлайн-школ МСК</div>
            <ul class="ul-big" style="margin-top:14px;">
              <li>Московские гиганты работают по <b>18:00–20:00 МСК</b> — наши дети уже спят.</li>
              <li>У «Вектор ЕГЭ» свободное окно ровно <b>15:00–20:00 YKT</b>.</li>
            </ul>
          </div>

          <div class="card" style="display:flex; flex-direction:column; justify-content:center; padding:24px 28px;">
            <span class="pill green" style="align-self:flex-start;">Три волны спроса с 30 ноября 2026</span>
            <ul class="ul-big" style="margin-top:8px;">
              <li><b>Декабрь:</b> Итоговое сочинение → вход через бесплатный ИИ-тренажёр.</li>
              <li><b>До 1 февраля:</b> жёсткий дедлайн выбора ЕГЭ → пик записи на уроки.</li>
              <li><b>Февраль–Май:</b> ученики не бросают подготовку до экзаменов.</li>
            </ul>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:center; padding:24px 28px;">
            <span class="pill green" style="align-self:flex-start;">Почему уходят с обычных досок</span>
            <ul class="ul-big" style="margin-top:8px;">
              <li>На досках Ykt и чатах нет гарантий, расписания и защиты предоплаты.</li>
              <li>А крупные маркетплейсы берут <b>20%–35%</b> комиссии — репетиторы уводят учеников.</li>
              <li>Наша ставка <b>6%–8% по СБП</b> делает увод невыгодным.</li>
            </ul>
          </div>
        </div>
      </div>
      {slide_footer(2)}
    </section>
    """)

    # =========================================================================
    # SLIDE 3: ГРАФИК 1 — СЕЗОННОСТЬ И СТАРТ 30 НОЯБРЯ
    # =========================================================================
    slides.append(chart_slide(
        3,
        "01 · График воронки спроса",
        "Прогноз роста аудитории со старта 30 ноября 2026 до мая 2027",
        "MAU 480 → 2 600 чел.",
        "",
        "c1_seasonality.png",
        [
            ("blue-tint", "Декабрь · 480 MAU", "Бесплатный тренажёр Итогового сочинения собирает первых выпускников без дорогой рекламы.", ""),
            ("purple-tint", "Февраль · Пик после 1 фев", "Дедлайн выбора предметов ЕГЭ поднимает платные подписки до 193 активных учеников.", ""),
            ("green-tint", "Май · 474 подписки", "290 чел. на «ИИ-Старт» (390 ₽) + 184 ученика с репетиторами 1-на-1 и в мини-группах.", ""),
        ],
    ))

    # =========================================================================
    # SLIDE 4: МЕХАНИКА БЕЗ БЕСПЛАТНЫХ 15-МИН СОЗВОНОВ
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("02 · Механика первой сделки", "Почему мы убрали «бесплатный 15-минутный созвон» и порог 5 000 ₽", "Конверсия ×3,7 выше", "green")}
      <div class="slide-body">
        <div class="card gold-tint" style="padding:18px 24px;">
          <p class="p-lg" style="font-size:21px;">
            <b>Почему 15-мин созвон в Телемосте не работает:</b> за 2 минуты педагог и мама обмениваются номерами и уходят мимо сайта, а сильные репетиторы не тратят вечер бесплатно. <b>Наше решение — 4-шаговая СБП-воронка:</b>
          </p>
        </div>
        <div class="grid-4" style="flex:1;">
          <div class="card" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <div class="kpi-val blue" style="font-size:48px;">01</div>
              <div class="card-title" style="margin-top:10px;">Видео-визитка 60 сек в анкете</div>
              <p class="p-lg" style="margin-top:8px;">Мама и школьник смотрят голос, темп и стиль разбора педагога <b>за 0 ₽ до оплаты</b> — пустые созвоны не нужны.</p>
            </div>
            <span class="pill blue" style="align-self:flex-start;">Фильтр до заявки</span>
          </div>

          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <div class="kpi-val blue" style="font-size:48px;">02</div>
              <div class="card-title" style="margin-top:10px;">Пробный 60 мин за 990 ₽ по СБП</div>
              <p class="p-lg" style="margin-top:8px;">Вместо барьера <b>5 000 ₽</b> старт стоит всего <b>990 ₽</b> на СБП-эскроу со <b>100% гарантией</b> бесплатной замены педагога.</p>
            </div>
            <span class="pill green" style="align-self:flex-start;">Вход легче в 5 раз</span>
          </div>

          <div class="card" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <div class="kpi-val" style="color:#C2410C; font-size:48px;">03</div>
              <div class="card-title" style="margin-top:10px;">Шлюз контактов (WA · TG · MAX)</div>
              <p class="p-lg" style="margin-top:8px;">Прямые мессенджеры скрыты до бронирования слота от <b>990 ₽</b>. Часть сбора подбора берётся сразу с 1-го урока.</p>
            </div>
            <span class="pill orange" style="align-self:flex-start;">Антифрод контактов</span>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <div class="kpi-val green" style="font-size:48px;">04</div>
              <div class="card-title" style="margin-top:10px;">Переход 65% в абонемент</div>
              <p class="p-lg" style="margin-top:8px;">После пробника мама берёт пакет <b>4 590 ₽</b> или мини-группу <b>2 190 ₽</b> — внутри уже включён «ИИ-Старт» и автоотчёт.</p>
            </div>
            <span class="pill green" style="align-self:flex-start;">Удержание пары</span>
          </div>
        </div>
      </div>
      {slide_footer(4)}
    </section>
    """)

    # =========================================================================
    # SLIDES 5–8: ПУБЛИЧНЫЙ САЙТ (DESKTOP 3 + MOBILE 1)
    # =========================================================================
    slides.append(desktop_screen_slide(
        5,
        "03 · Публичный сайт (Desktop)",
        "Главная витрина, Ленские столбы и живой виджет торга ±100 ₽",
        "Готово на :8770",
        "green",
        "d_pub_hero.png",
        "Главная страница /landing — Light Brandbook, калькулятор ставок и часов 10:00–20:00",
        [
            ("blue-tint", "blue", "Первое впечатление", "Якутский визуальный код", "Региональный брендинг (Ленские столбы, орнамент Саха «Сөп») сразу вызывает доверие у родителей Якутска."),
            ("", "gold", "Интерактив до входа", "Ползунок 10:00–20:00 и ±100 ₽", "Школьник и мама двигают удобный час и ставку прямо на первом экране без регистрации."),
            ("green-tint", "green", "Агрегатор 2 480+ анкет", "Ykt · TG · WA · MAX в одном месте", "Единая база очищена от дублей и неактуальных объявлений с честным коридором цены."),
        ],
    ))

    slides.append(desktop_screen_slide(
        6,
        "03 · Публичный сайт (Desktop)",
        "Линейка 5 СБП-тарифов (390–8 900 ₽) и схема защиты баланса",
        "Только СБП · 0% карты",
        "",
        "d_pub_plans.png",
        "Сетка 3+2 тарифов и 4-шаговая карточка #sbp-escrow-explainer прямо на лендинге",
        [
            ("purple-tint", "purple", "5 ступеней входа", "От 390 ₽ до 8 900 ₽", "Вместо одного барьера 5 000 ₽ доступны ИИ-Старт (390 ₽), Пробный (990 ₽), Мини-группа (2 190 ₽) и пакеты 1-на-1."),
            ("", "green", "Платёжка под рукой", "Блок «Как проходит СБП-эскроу»", "Прямо под тарифами показаны банки (АЭБ, Сбер, Т-Банк, ВТБ), заморозка по урокам и 100% гарантия замены."),
            ("blue-tint", "blue", "Безопасно для родителя", "Нет переплаты за карты", "Отказ от карточного эквайринга убирает скрытые наценки и экономит деньги платформе и педагогу."),
        ],
    ))

    slides.append(desktop_screen_slide(
        7,
        "03 · Платёжная система /fees (Desktop)",
        "Прозрачная схема СБП-сплита, поурочный эскроу и авточек НПД",
        "5% сервис + 1% СБП",
        "green",
        "d_pub_fees.png",
        "Страница /fees — правила эскроу, старт 990 ₽, доплаты от 100 ₽ и калькулятор ставки",
        [
            ("green-tint", "green", "94% чистыми педагогу", "5% сервис + 1% банковский СБП", "Репетитор получает почти полную ставку, плюс автоматический чек самозанятого в ФНС «Мой налог»."),
            ("", "blue", "Поурочная заморозка", "Отмена ≥ 4 ч → 100% возврат", "Деньги лежат на защищённом балансе и списываются только после проведённого занятия."),
            ("purple-tint", "purple", "Живой калькулятор", "Любая ставка 800–2 000 ₽", "До оплаты мама и преподаватель видят точный расчёт до рубля и условия PRO 1 490 ₽/мес."),
        ],
    ))

    slides.append(mobile_dual_slide(
        8,
        "03 · Публичный сайт (Mobile 390px)",
        "Адаптивный лендинг на смартфоне: первый экран и СБП-тарифы",
        "82% трафика со смартфонов",
        "gold",
        [("v4_mob_01_hero.png", "Главный экран на 390×844"), ("m2_plans.png", "СБП-тарифы 2 190 / 4 590 ₽")],
        [
            ("blue-tint", "blue", "Ничего не разъезжается", "Нативная мобильная сетка", "Липкая кнопка «Подобрать →» внизу экрана ведёт сразу к каталогу репетиторов в 1 тап."),
            ("", "green", "Крупные кнопки СБП", "Удобно маме с телефона", "По клику на тариф открывается мгновенный QR или кнопка мобильного банка (АЭБ / Сбер / Т-Банк)."),
            ("gold-tint", "gold", "Якутская адаптация", "Быстро при слабом 4G", "Лёгкий чистый интерфейс без тяжёлых фреймворков открывается моментально даже за городом."),
        ],
    ))

    # =========================================================================
    # SLIDES 9–18: КАБИНЕТ УЧЕНИКА — РОВНО 10 ОТДЕЛЬНЫХ СЛАЙДОВ!
    # =========================================================================
    slides.append(desktop_screen_slide(
        9,
        "04 · Кабинет ученика (01 / 10 · Desktop)",
        "Главный дашборд: прогресс ЕГЭ-2027 и маршрут подготовки",
        "Ученик · Главная",
        "",
        "d_stu_home.png",
        "Дашборд ученика: готовность по Биологии, Русскому и Химии + баланс СБП слева снизу",
        [
            ("blue-tint", "blue", "Верхняя воронка", "Три предмета ЕГЭ бесплатно", "Школьник видит свой текущий балл, прогресс тем и сразу получает персональный шаг «Что дальше»."),
            ("", "green", "Виджет баланса", "Слева снизу на Desktop", "Кошелёк СБП всегда под рукой рядом с переключением ролей, не мешая решению задач."),
            ("gold-tint", "gold", "Прямой мостик в подбор", "Кнопка «Нужен репетитор?»", "Если тема даётся тяжело, ученик в 1 клик переходит в поисковик преподавателей на нужный предмет."),
        ],
    ))

    slides.append(desktop_screen_slide(
        10,
        "04 · Кабинет ученика (02 / 10 · Desktop)",
        "Адаптивный банк заданий ЕГЭ-2027 с мгновенным разбором",
        "Ученик · Тесты ЕГЭ",
        "green",
        "d_stu_quiz.png",
        "Тренажёр заданий ФИПИ: пошаговый прогресс-бар, баллы и объяснение правильного ответа",
        [
            ("green-tint", "green", "2 182+ реальных заданий", "Форматы первой и второй части", "Последовательности, числа, развёрнутые ответы и ловушки КИМ ФИПИ 2027."),
            ("", "blue", "Мгновенная обратная связь", "Верно / ошибка с пояснением", "Ученик сразу видит правило и ссылку на нужный раздел справочника — ошибки уходят в повтор."),
            ("purple-tint", "purple", "Монетизация через ИИ-Старт", "390 ₽/мес за безлимит", "Бесплатный пробник доказывает пользу за 5 минут и конвертирует 8,5% школьников в подписку 390 ₽."),
        ],
    ))

    slides.append(desktop_screen_slide(
        11,
        "04 · Кабинет ученика (03 / 10 · Desktop)",
        "ИИ-тренажёр сочинения (Задание 27 · К1–К12) к Итоговому сочинению",
        "Ученик · Сочинение",
        "purple",
        "d_stu_essay.png",
        "Тренажёр Задания 27: исходные тексты, план-клише, банк аргументов и проверка К1–К12",
        [
            ("purple-tint", "purple", "Главный крючок декабря", "Старт к Итоговому сочинению", "В начале декабря 11-классники массово ищут проверку сочинений — наш тренажёр даёт её за 5 секунд."),
            ("", "blue", "Себестоимость ~0,02 ₽", "На модели Gemini Decision 1", "Гибрид SQL-шаблонов и лёгкого ИИ обходится платформе всего в ~18 ₽/мес на активного подписчика."),
            ("green-tint", "green", "Отчёт родителю", "Прозрачность баллов К1–К12", "Понятный разбор ошибок по критериям ЕГЭ показывает маме ценность платформы и репетитора."),
        ],
    ))

    slides.append(desktop_screen_slide(
        12,
        "04 · Кабинет ученика (04 / 10 · Desktop)",
        "Офлайн-справочник: мгновенный поиск по правилам и таблицам",
        "Ученик · Справочник",
        "",
        "d_stu_guide.png",
        "Поиск по 94 конспектам (митоз, фотосинтез, гидролиз, ОВР, ударения) без обращения к ИИ",
        [
            ("blue-tint", "blue", "Нулевая стоимость запроса", "Поиск 0 ₽ без нейросети", "Вся база терминов, таблиц растворимости, исключений и клише работает мгновенно и бесплатно."),
            ("", "gold", "Теги и фильтрация", "Быстрые чипы в 1 клик", "Связан с каждым тестом: нажал «Открыть конспект» при ошибке — сразу читаешь нужное правило."),
            ("green-tint", "green", "Готово для улусов", "Работает при слабой сети", "Даже школьники в районах Якутии с медленным интернетом спокойно готовятся по таблицам."),
        ],
    ))

    slides.append(desktop_screen_slide(
        13,
        "04 · Кабинет ученика (05 / 10 · Desktop)",
        "Поисковик репетиторов: фильтры Якутск, часы 10:00–20:00 и PRO",
        "Ученик · Поисковик",
        "green",
        "d_stu_market.png",
        "Вкладка «Репетиторы»: живой поиск, быстрые фильтры, таблица откликов и сетка часов 10:00–20:00",
        [
            ("blue-tint", "blue", "Умный поиск и чипы", "Город · предмет · ставка · сегодня", "Фильтр «Якутск (UTC+9)» и ползунок 10:00–20:00 сразу отбирают свободных преподавателей."),
            ("", "purple", "Видео-визитки и PRO-ряд", "Видно темп речи до оплаты", "Каждая анкета снабжена пометкой видео-визитки 60 сек, а лидеры закреплены в «Верхней полосе PRO»."),
            ("green-tint", "green", "Таблица своих откликов", "Статус и цена в 1 строке", "Показывает статус каждой заявки («На рассмотрении» / «Подтвердил») и замороженную сумму."),
        ],
    ))

    slides.append(desktop_screen_slide(
        14,
        "04 · Кабинет ученика (06 / 10 · Desktop)",
        "Модалка записи: выбор дня, линейка часа и торг ±100 ₽ / Пробный 990 ₽",
        "Ученик · Бронирование",
        "",
        "v4_stu_06_book_modal.png",
        "Модалка «Запись к преподавателю»: кружочки дней, линейка 10:00–20:00 и степпер цены",
        [
            ("blue-tint", "blue", "Два сценария входа", "Пробный 990 ₽ или своя ставка", "Переключатель вверху: «Обычный урок» с шагом −100 / +100 ₽ либо «Пробный 60 мин за 990 ₽»."),
            ("", "gold", "Интуитивное время", "Кружочки дней + линейка 10–20", "Видно только реальные свободные слоты педагога в часовом поясе Якутска (UTC+9)."),
            ("green-tint", "green", "Никаких скрытых комиссий", "Цена для ученика прозрачна", "Школьник видит ровно финальную цену часа без сложных таблиц расщепления платежа."),
        ],
    ))

    slides.append(desktop_screen_slide(
        15,
        "04 · Кабинет ученика (07 / 10 · Desktop)",
        "Модалка «Баланс и пополнение по СБП»: поурочный эскроу и 5 пакетов",
        "Ученик · Платёжка СБП",
        "green",
        "v4_stu_07_sbp_modal.png",
        "Окно СБП-пополнения: защита депозита, старт от 990 ₽, «ИИ-Старт 390 ₽» и доплаты от 100 ₽",
        [
            ("green-tint", "green", "Только СБП в интерфейсе", "АЭБ · Сбер · Т-Банк · ВТБ", "Прямое пояснение прямо в модалке: оплата по СБП без карточных переплат и защита на эскроу."),
            ("", "blue", "Порог снижен в 5 раз", "990 ₽ старт → далее от 100 ₽", "Вместо 5 000 ₽ на старте достаточно 990 ₽ для 1-го урока; повторные доплаты открываются от 100 ₽."),
            ("purple-tint", "purple", "Антифрод контактов", "Чёткое правило WA/TG/MAX", "Прямо перед оплатой пользователь понимает: мессенджеры откроются сразу после брони слота."),
        ],
    ))

    slides.append(desktop_screen_slide(
        16,
        "04 · Кабинет ученика (08 / 10 · Desktop)",
        "Раздел «Учёба»: расписание недели и шлюз контактов WA / TG / MAX",
        "Ученик · Расписание",
        "",
        "v4_stu_08_study.png",
        "Вкладка «Учёба»: недельный календарь занятий и открытые кнопки связи с преподавателем",
        [
            ("green-tint", "green", "Contact Escrow в деле", "WA / TG / MAX открыты после брони", "Как только слот и пробный 990 ₽ забронированы в эскроу, в строке урока появляются кнопки связи."),
            ("", "blue", "Недельное расписание", "Эта неделя и следующая", "Все подтверждённые и ожидающие занятия собраны в одном адаптивном календаре."),
            ("gold-tint", "gold", "«Ищу преподавателя»", "Обратный аукцион заявок", "Если нет времени искать вручную — ученик оставляет заявку по предметам, и педагоги откликаются сами."),
        ],
    ))

    slides.append(mobile_dual_slide(
        17,
        "04 · Кабинет ученика (09 / 10 · Mobile 390px)",
        "Мобильный кабинет ученика: поисковик репетиторов и тест ЕГЭ",
        "82% школьников с телефона",
        "gold",
        [("m4_stu_market.png", "Поисковик анкет (390px)"), ("m5_stu_quiz.png", "Решение теста ЕГЭ (390px)")],
        [
            ("blue-tint", "blue", "Поисковик в 1 руку", "Быстрые фильтры сверху", "Строка поиска, чипы «Биология / + Якутск», текущий СБП-тариф и кнопка «Пополнить» помещаются без горизонтального скролла."),
            ("", "green", "Тесты в автобусе и школе", "Удобный ввод ответа", "Подсказка из справочника открывается прямо под вопросом — школьник решает 10–15 задач по дороге домой."),
            ("purple-tint", "purple", "Баланс справа сверху", "Единый топбар 390px", "Текущий остаток СБП («8 440 ₽») и быстрая кнопка «+» закреплены в правом верхнем углу экрана."),
        ],
    ))

    slides.append(mobile_dual_slide(
        18,
        "04 · Кабинет ученика (10 / 10 · Mobile 390px)",
        "Мобильная «Учёба» (чаты WA / TG / MAX) и мобильная СБП-оплата",
        "Полный цикл на смартфоне",
        "green",
        [("m6_stu_study.png", "Вкладка «Учёба» (390px)"), ("v4_mob_03_fees.png", "СБП-эскроу и правила (390px)")],
        [
            ("green-tint", "green", "Карточная адаптация", "Таблица 3/5/7 кол. → карточки", "На экране смартфона строка расписания превращается в аккуратную карточку с крупными кнопками WhatsApp, Telegram и MAX."),
            ("", "blue", "Прозрачная СБП-памятка", "Маме легко разобраться", "Родитель со своего телефона видит 4 простых шага защиты средств до нажатия кнопки оплаты."),
            ("gold-tint", "gold", "10 экранов ученика готовы", "Проверены автотестами", "Весь путь от первого теста до регулярных уроков с репетитором работает и на ПК, и на смартфоне."),
        ],
    ))

    # =========================================================================
    # SLIDES 19–24: КАБИНЕТ ПРЕПОДАВАТЕЛЯ (DESKTOP + MOBILE), BRANDBOOK, ADMIN, СТЕК
    # =========================================================================
    slides.append(desktop_screen_slide(
        19,
        "05 · Кабинет преподавателя (Desktop)",
        "Входящие заявки учеников с торгом ±100 ₽, авто-24ч и док баланса",
        "Live SSE + Календарь .ics",
        "",
        "d_tut_reqs.png",
        "Рабочее место репетитора: счётчики заявок, кнопки «Подтвердить / ±100 ₽», автоподнятие раз в 24 ч",
        [
            ("blue-tint", "blue", "Сразу видно чистую ставку", "Фильтр и встречный торг", "Преподаватель видит предложенную ставку, формат и слот, может сдвинуть цену на ±100 ₽ или подтвердить в 1 клик."),
            ("", "gold", "«Актуален сегодня» и PRO", "Живой рост позиций", "Кнопка поднятия каждые 4 часа бесплатна, а «Верхняя полоса PRO» фиксирует карточку наверху предмета."),
            ("green-tint", "green", "Док выплат справа снизу", "Кнопка «Вывести» навиду", "Доступный остаток на СБП и сумма в резерве урока отображаются отдельно от блока учеников (см. также слайд 20)."),
        ],
    ))

    slides.append(desktop_screen_slide(
        20,
        "05 · Кабинет преподавателя (Desktop)",
        "Кошелёк репетитора: 95% база, выводы на СБП/АЭБ и планировщик цели",
        "Мин. вывод 500 ₽ · Чек НПД",
        "green",
        "d_tut_payout.png",
        "Раздел «Выплаты и статистика» + автоматический график цели дохода и автоподнятие 24 ч",
        [
            ("green-tint", "green", "Вывод от 500 ₽ на СБП", "АЭБ (Алмазэргиэнбанк) и банки РФ", "Средства размораживаются сразу после урока и выводятся по номеру телефона без задержек."),
            ("", "blue", "Автоматический чек НПД", "0 ручной бухгалтерии", "При выплате самозанятому платформа формирует чек ФНС «Мой налог» автоматически."),
            ("purple-tint", "purple", "Трекер учеников (WA/TG/MAX)", "Во встроенной CRM педагога", "В соседней вкладке «Мои ученики» — маски телефонов, прогресс баллов и напоминания в мессенджеры за 1 ч."),
        ],
    ))

    slides.append(mobile_dual_slide(
        21,
        "05 · Кабинет преподавателя (Mobile 390px)",
        "Мобильный кошелёк педагога: статистика 95% и кнопка «Вывести» сверху",
        "Все расчёты в телефоне",
        "",
        [("m8_tut_payout.png", "Кабинет преподавателя · Выплаты на 390×844")],
        [
            ("green-tint", "green", "Кнопка «Вывести» всегда сверху", "В топбаре справа (Mobile)", "На узком экране 390px баланс и зелёная кнопка «Вывести» автоматически переезжают наверх в правый угол."),
            ("", "blue", "4 главные цифры сразу", "Доход 95% · Уроки · Прогноз · Ставка", "Без мелкого шрифта: чистый заработок за цикл, средняя ставка и сумма на руки по СБП видны с первого взгляда."),
            ("gold-tint", "gold", "Нижняя панель 5 разделов", "Заявки · Календарь · Ученики · Профиль · Выплаты", "Репетитор принимает заявки между школьными или вузовскими парами за 10 секунд."),
        ],
    ))

    slides.append(desktop_screen_slide(
        22,
        "06 · Дизайн-система и UI-Kit",
        "Собственный Brandbook (@vektor-ege/ui-kit) — единый код дизайна",
        "27 компонентов UI-Kit",
        "purple",
        "d_bb_charts.png",
        "Портал /brandbook: единые токены Светлой/Тёмной темы, каталог 27 компонентов и стенд СБП",
        [
            ("purple-tint", "purple", "Единый источник правды", "Без разрозненных правок", "Все карточки сайта, кнопки Саха, таблицы 3/5/7 колонок и модалки СБП берутся из одного UI-Kit."),
            ("", "blue", "Независимый пакет", "Сервис ui-kit на :8772", "Полностью изолирован от API (нет лишних сетевых вызовов) — дизайн масштабируется на новые страницы за минуты."),
            ("green-tint", "green", "Проверено на доступность", "Контраст WCAG AA + A11y", "Крупные кликабельные зоны, высокая читаемость цифр и единый цветовой код статусов."),
        ],
    ))

    slides.append(desktop_screen_slide(
        23,
        "06 · Панель управления /admin",
        "Админ-панель: живой контроль GMV, сплита 95% / 5%, анкет и Outbox",
        "PostgreSQL 17 + Live SSE",
        "",
        "d_adm_overview.png",
        "Вкладка «Обзор» в /admin: оборот GMV, доля выплат 95%, доход платформы 5%, каналы трафика и RBAC",
        [
            ("blue-tint", "blue", "Аудит каждого рубля", "GMV · Выплаты · Сбор · Заявки", "Владелец бизнеса в реальном времени видит оборот, чистую комиссию и очередь событий в Kafka Outbox."),
            ("", "purple", "Аналитика каналов", "TG · MAX · Ykt · WhatsApp", "Видно долю лидов по каждому источнику Якутска для точной корректировки рекламного бюджета."),
            ("green-tint", "green", "RBAC и модерация", "5 ролевых вкладок", "Быстрое управление анкетами репетиторов, проверкой выплат НПД и правами аккаунтов."),
        ],
    ))

    # =========================================================================
    # SLIDE 24: АРХИТЕКТУРА 7 РЕПОЗИТОРИЕВ (КРУПНАЯ СХЕМА)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("06 · Технологический фундамент", "Готовый стек из 7 модулей: запас мощности на всю Якутию и РФ", "Работает локально и на VPS", "blue")}
      <div class="slide-body">
        <div class="grid-6">
          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
              <span class="pill blue">01 · Веб-приложение (:8770)</span>
              <div class="card-title">Frontend SPA + Тренажёр</div>
              <p class="p-lg">Весь сайт без тяжёлых сборщиков: лендинг, кабинет ученика, кабинет репетитора и СБП-чекаут.</p>
            </div>
            <div class="p-lg" style="font-size:17px; color:#1D4ED8;"><b>Быстрая загрузка на любом телефоне</b></div>
          </div>

          <div class="card purple-tint" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
              <span class="pill purple">02 · Бизнес-API (:8771)</span>
              <div class="card-title">Headless FastAPI + SSE</div>
              <p class="p-lg">Мгновенные уведомления о заявках, календарные фиды .ics (UTC+9 ↔ UTC+3) и шлюз СБП.</p>
            </div>
            <div class="p-lg" style="font-size:17px; color:#6D28D9;"><b>Синхронизация в реальном времени</b></div>
          </div>

          <div class="card" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
              <span class="pill gold">03 · Дизайн-система (:8772)</span>
              <div class="card-title">@vektor-ege/ui-kit</div>
              <p class="p-lg">27 компонентов, 6 типов DataViz-графиков и брендбук. Проверено 33+ автотестами и jsc.</p>
            </div>
            <div class="p-lg" style="font-size:17px; color:#92400E;"><b>Единый интерфейс везде</b></div>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
              <span class="pill green">04 · База данных (:5432)</span>
              <div class="card-title">PostgreSQL 17 Dual-Write</div>
              <p class="p-lg">Надёжное хранение пользователей, бронирований, балансов эскроу и таблицы outbox.kafka_outbox.</p>
            </div>
            <div class="p-lg" style="font-size:17px; color:#15803D;"><b>Не теряется ни одна транзакция</b></div>
          </div>

          <div class="card" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
              <span class="pill orange">05 · ETL и Антифрод</span>
              <div class="card-title">Polars arm64 + Airflow</div>
              <p class="p-lg">Обработка событий на скорости ~8–11 млн строк/с: расчёт удержания, скоринг отмен и анти-увод.</p>
            </div>
            <div class="p-lg" style="font-size:17px; color:#C2410C;"><b>Автопоиск аномалий в 1 клик</b></div>
          </div>

          <div class="card gold-tint" style="display:flex; flex-direction:column; justify-content:space-between;">
            <div>
              <span class="pill gold">06 · Аналитика и ИИ (:3000)</span>
              <div class="card-title">Grafana BI + Gemini Decision 1</div>
              <p class="p-lg">Живые дашборды P&amp;L и проверка сочинений К1–К12 стоимостью ~0,02 ₽ за проверку.</p>
            </div>
            <div class="p-lg" style="font-size:17px; color:#8C6327;"><b>Рекордно низкий расход на ИИ</b></div>
          </div>
        </div>
      </div>
      {slide_footer(24)}
    </section>
    """)

    # =========================================================================
    # SLIDE 25: ТАРИФНАЯ ЛЕСТНИЦА УЧЕНИКА (5 КРУПНЫХ КАРТОЧЕК)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("07 · Продуктовая и тарифная матрица", "5 понятных тарифов B2C с чекаутом только через СБП", "Порог снижен 5 000 → 990 ₽", "blue")}
      <div class="slide-body">
        <div class="bento-plans">
          <div class="card purple-tint">
            <div>
              <span class="pill purple">Массовый вход · 8,5% конв.</span>
              <div class="card-title">ИИ-Старт ЕГЭ</div>
              <div class="kpi-val purple" style="font-size:44px; margin:6px 0;">390 ₽/мес</div>
            </div>
            <p class="p-lg">Безлимит вариантов ЕГЭ-2027 и ИИ-проверка сочинений К1–К12. Монетизирует тех, кто готовится сам (себестоимость ~18 ₽/мес).</p>
          </div>

          <div class="card blue-tint">
            <div>
              <span class="pill blue">Лёгкий старт · 2,2% конв.</span>
              <div class="card-title">Пробный 60 мин</div>
              <div class="kpi-val blue" style="font-size:44px; margin:6px 0;">990 ₽</div>
            </div>
            <p class="p-lg">Полноценный первый час диагностики со 100% бесплатной заменой педагога. Открывает WA / TG / MAX в «Учёбе».</p>
          </div>

          <div class="card green-tint">
            <div>
              <span class="pill green">Хит экономии · 1,9% конв.</span>
              <div class="card-title">Мини-группа Саха</div>
              <div class="kpi-val green" style="font-size:44px; margin:6px 0;">2 190 ₽</div>
            </div>
            <p class="p-lg">4 урока в группе 3–5 чел. = <b>548 ₽/урок</b>! ИИ-Старт включён бесплатно. Сбор платформы 8%, доход педагога ~2 015 ₽/ч.</p>
          </div>

          <div class="card wide">
            <div>
              <div style="display:flex; justify-content:space-between; align-items:center;">
                <span class="pill blue" style="margin:0;">Базовый абонемент 1-на-1</span>
                <span class="pill green" style="margin:0;">Сбор 5% + 1% СБП</span>
              </div>
              <div style="display:flex; align-items:baseline; gap:18px; margin-top:10px;">
                <div class="card-title" style="margin:0;">Стандарт · 4 урока</div>
                <div class="kpi-val" style="font-size:46px;">4 590 ₽</div>
              </div>
            </div>
            <p class="p-lg"><b>~1 148 ₽/ч</b> (выгоднее разовых 1 200 ₽). Поурочная заморозка депозита, «ИИ-Старт» (390 ₽) бесплатно, автоотчёт маме в Telegram и доплаты от 100 ₽.</p>
          </div>

          <div class="card wide gold-tint">
            <div>
              <div style="display:flex; justify-content:space-between; align-items:center;">
                <span class="pill gold" style="margin:0;">Флагман · Макс. Float</span>
                <span class="pill green" style="margin:0;">Кэшбэк 2% баллами</span>
              </div>
              <div style="display:flex; align-items:baseline; gap:18px; margin-top:10px;">
                <div class="card-title" style="margin:0;">Интенсив · 8 уроков</div>
                <div class="kpi-val gold" style="font-size:46px;">8 900 ₽</div>
              </div>
            </div>
            <p class="p-lg">2 урока в неделю до ЕГЭ с фиксацией ставки преподавателя, приоритетной заменой за 15 мин и максимальным неснижаемым пулом для дохода Float.</p>
          </div>
        </div>
      </div>
      {slide_footer(25)}
    </section>
    """)

    # =========================================================================
    # SLIDE 26: ГРАФИК 2 — КОНВЕРСИЯ В ОПЛАТУ
    # =========================================================================
    slides.append(chart_slide(
        26,
        "07 · График конверсии",
        "Снижение стартового порога увеличивает конверсию в оплату в 3,7–14,2 раза",
        "8,5% в ИИ-Старт · 2,2% в Пробник",
        "purple",
        "c2_conversion.png",
        [
            ("purple-tint", "ИИ-Старт 390 ₽ · 8,5%", "В 14,2× выше старого депозита: каждый 12-й школьник после пробника оплачивает подписку.", ""),
            ("blue-tint", "Пробный 990 ₽ · 2,2%", "В 3,7× выше порога 5 000 ₽: 990 ₽ мама оплачивает в СБП не задумываясь.", ""),
            ("green-tint", "474 подписки к маю", "61% пользователей на ИИ-Старте, 19% в мини-группах Саха и 20% на пакетах 1-на-1.", ""),
        ],
    ))

    # =========================================================================
    # SLIDE 27: МОНЕТИЗАЦИЯ B2B + ЗАКОННЫЕ НАЛОГИ 0-1% ЯКУТИИ
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("08 · Монетизация репетиторов и налоги", "Подписка «Верхняя полоса PRO» (1 490 ₽/мес) и законные 0–1% ИТ-налога РС(Я)", "100% легально · без 115-ФЗ", "green")}
      <div class="slide-body">
        <div class="grid-2" style="flex:1;">
          <div style="display:flex; flex-direction:column; gap:16px;">
            <div class="card">
              <span class="pill blue">Тариф 1 для преподавателя</span>
              <div style="display:flex; align-items:baseline; justify-content:space-between; gap:12px;">
                <div class="card-title">«Свободный старт»</div>
                <div class="kpi-val blue" style="font-size:36px;">0 ₽/мес</div>
              </div>
              <p class="p-lg" style="margin-top:8px;">Ноль риска на входе: 490 ₽ с 1-го пробного (990 ₽) + 490 ₽ с 1-го пакета ученика, далее удержание всего <b>6% («5% сервис + 1% СБП»)</b>.</p>
            </div>

            <div class="card purple-tint" style="flex:1; display:flex; flex-direction:column; justify-content:center;">
              <span class="pill purple" style="align-self:flex-start;">Тариф 2 · Основной драйвер SaaS</span>
              <div style="display:flex; align-items:baseline; justify-content:space-between; gap:12px;">
                <div class="card-title">«Верхняя полоса PRO»</div>
                <div class="kpi-val purple" style="font-size:36px;">1 490 ₽/мес</div>
              </div>
              <ul class="ul-big" style="margin-top:8px;">
                <li>Закрепление вверху предмета Якутска (или <b>3 900 ₽ за 3 мес.</b>).</li>
                <li>Скидка <b>50%</b> на сбор подбора и право вести <b>мини-группы (8%)</b>.</li>
                <li><b>Мини-группа 4 уч. × 548 ₽ = ~2 015 ₽/ч чистыми</b> педагогу!</li>
              </ul>
            </div>
          </div>

          <div style="display:flex; flex-direction:column; gap:16px;">
            <div class="card" style="padding:18px 20px;">
              <div class="pill green">Законная налоговая модель в г. Якутске</div>
              <table class="tbl-big" style="font-size:17.5px; margin-top:4px;">
                <thead>
                  <tr><th>Схема приёма денег</th><th>Статус</th><th class="r">Реальный налог</th></tr>
                </thead>
                <tbody>
                  <tr><td>Личная карта физлица</td><td class="neg">Блок 115-ФЗ</td><td class="neg">Штрафы + блок</td></tr>
                  <tr><td>НПД / АУСН агента</td><td class="neg">Запрещено законом</td><td class="neg">Пересчёт ФНС</td></tr>
                  <tr class="hl"><td>ИП УСН 6% Агент + СБП</td><td class="pos">Белый старт Год 1</td><td class="pos">0 ₽ сверху*</td></tr>
                  <tr class="hl-green"><td>РС(Я) УСН 1% ИТ-SaaS</td><td class="pos">Закон РС(Я) № 1231-З</td><td class="pos">1% (до 5,74М ₽ — 0 ₽)**</td></tr>
                </tbody>
              </table>
            </div>

            <div class="card green-tint" style="flex:1; display:flex; flex-direction:column; justify-content:center; padding:18px 22px;">
              <p class="p-lg" style="font-size:19px;">
                <b>*Почему в Год 1 налог к доплате = 0 ₽:</b> при агентском СБП-сплите налог платится <b>только с комиссии и подписок</b> (799,7 тыс. ₽ × 6% = 48 тыс. ₽), что полностью перекрывается вычетом фикс. взносов ИП (<b>57 390 ₽</b> по ст. 346.21 НК РФ)!
              </p>
            </div>
          </div>
        </div>
      </div>
      {slide_footer(27)}
    </section>
    """)

    # =========================================================================
    # SLIDE 28: ГРАФИК 3 — УДЕРЖАНИЕ ПАР И FLOAT
    # =========================================================================
    slides.append(chart_slide(
        28,
        "08 · Удержание пар и финансовый рычаг Float",
        "Депозитная модель + комиссия 6–8% удерживают 58% пар до 32-го урока",
        "Удержание 58% + Float 15% год.",
        "green",
        "c3_retention.png",
        [
            ("green-tint", "58% доходят до мая", "Вместо обрыва на 2-м уроке (9% на досках) авансовый депозит и кэшбэк 2% фиксируют пару до самого ЕГЭ.", ""),
            ("blue-tint", "Увод невыгоден при 6%", "Ради экономии ~70 ₽/ч репетитору невыгодно рисковать блокировкой в Polars Early-Drop и потерей PRO-полосы.", ""),
            ("gold-tint", "Float 15% годовых", "Размещение остатков депозитов в овернайте (70% T+1) даёт до +5 640 ₽/мес — покрывает весь хостинг и ИИ.", ""),
        ],
    ))

    # =========================================================================
    # SLIDE 29: ГРАФИК 4 — LTV vs CAC
    # =========================================================================
    slides.append(chart_slide(
        29,
        "09 · Юнит-экономика 1 ученика за 6 месяцев",
        "Доход платформы (LTV) превышает стоимость привлечения (CAC) в 2,5–3,5 раза",
        "LTV / CAC = 2,6× – 3,5×",
        "green",
        "c4_unit_ltv_cac.png",
        [
            ("purple-tint", "ИИ-Старт · LTV 1 580 ₽", "При органическом CAC 450 ₽ (школьный ИИ-пробник) окупается за первый же месяц (3,5×).", ""),
            ("blue-tint", "Пакет 1-на-1 · LTV 3 140 ₽", "На дистанции Дек–Май даёт 3 140 ₽ маржи при CAC 1 200 ₽ (2,6×). Быстрый возврат за счёт сбора подбора.", ""),
            ("green-tint", "Мини-группа · 7 160 ₽ с 4 чел.", "Один слот группы из 4 учеников приносит платформе 7 160 ₽ за сезон и ~2 015 ₽/ч преподавателю.", ""),
        ],
    ))

    # =========================================================================
    # SLIDE 30: ЭКОНОМИКА РЕКЛАМЫ НА 4 ШКОЛЬНЫХ КЛАССА (100 УЧЕНИКОВ)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("09 · Реалистичный расчёт школьной рекламы", "Воронка привлечения в Якутске на примере 4 выпускных классов (100 учеников)", "Бюджет рекламы окупается уже на ИИ-Старте", "blue")}
      <div class="slide-body">
        <div class="grid-4" style="flex:1;">
          <div class="card" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <span class="pill blue">Шаг 1 · Охват в школе</span>
              <div class="kpi-val" style="font-size:52px; margin-top:8px;">100 чел.</div>
              <div class="kpi-lbl">4 класса · затраты ~3 500 ₽</div>
            </div>
            <p class="p-lg">Школьники-амбассадоры раздают QR-карточки городского ИИ-пробника (50 ₽ за друга, полиграфия + чаты).</p>
          </div>

          <div class="card purple-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <span class="pill purple">Шаг 2 · Проходят пробник</span>
              <div class="kpi-val purple" style="font-size:52px; margin-top:8px;">15–22 чел.</div>
              <div class="kpi-lbl">Бесплатно по QR · ссылка маме</div>
            </div>
            <p class="p-lg">Получают мгновенный разбор и кнопку <b>«Отправить отчёт пробелов маме в WhatsApp / Telegram»</b>.</p>
          </div>

          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <span class="pill blue">Шаг 3 · Покупают «ИИ-Старт»</span>
              <div class="kpi-val blue" style="font-size:52px; margin-top:8px;">8–9 чел.</div>
              <div class="kpi-lbl">390 ₽/мес → +12 640 ₽ LTV</div>
            </div>
            <p class="p-lg"><b>Уже на этом этапе весь бюджет 3 500 ₽ окупается в 3,6 раза!</b> Без продажи дорогих уроков в лоб.</p>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 20px;">
            <div>
              <span class="pill green">Шаг 4 · Идут к репетитору</span>
              <div class="kpi-val green" style="font-size:52px; margin-top:8px;">2 чел.</div>
              <div class="kpi-lbl">Пробник 990 ₽ → +5 000 ₽+ чистыми</div>
            </div>
            <p class="p-lg">Оплачивают пробный 990 ₽, переходят в абонемент <b>4 590 ₽</b> или мини-группу <b>2 190 ₽</b> → чистая прибыль.</p>
          </div>
        </div>

        <div class="card gold-tint" style="padding:18px 24px;">
          <p class="p-lg" style="font-size:21px;">
            <b>Итог на каждые 100 охваченных выпускников в Якутске:</b> при рекламных затратах <b>~3 500–4 500 ₽</b> совокупный чистый доход за 6 месяцев составляет <b>~17 600 ₽</b> (ROMI когорты <b>+290% .. +380%</b> даже при консервативной конверсии!).
          </p>
        </div>
      </div>
      {slide_footer(30)}
    </section>
    """)

    # =========================================================================
    # SLIDE 31: ПЕРВОНАЧАЛЬНЫЕ ЗАТРАТЫ И БЮДЖЕТ 300 000 ₽
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("10 · Смета инвестиционного бюджета", "Точное распределение 300 000 ₽ запуска по месяцам и задачам", "Запас прочности: ×2,9 к просадке", "gold")}
      <div class="slide-body">
        <div class="card" style="padding:14px 18px;">
          <table class="tbl-big">
            <thead>
              <tr>
                <th>Статья первоначальных и стартовых затрат</th>
                <th>Период</th>
                <th>Измеримый результат</th>
                <th class="r">Сумма</th>
                <th class="r">Доля</th>
              </tr>
            </thead>
            <tbody>
              <tr class="hl"><td>1. CPA-сеть амбассадоров (школы) + призы ИИ-пробника</td><td>Дек – Мар</td><td>35 школ (50 ₽ за друга + 500 ₽ за урок)</td><td class="r">115 000 ₽</td><td class="r">38,3%</td></tr>
              <tr><td>2. Посевы в родительских TG/WA-чатах + ретаргет</td><td>Дек – Фев</td><td>Выход на мам 10–11 кл. до 1 февраля</td><td class="r">75 000 ₽</td><td class="r">25,0%</td></tr>
              <tr class="hl-green"><td>3. Неснижаемый резерв ликвидности и гарантий 990 ₽</td><td>Весь сезон</td><td>Моментальные замены + кассовый буфер</td><td class="r">27 000 ₽</td><td class="r">9,0%</td></tr>
              <tr><td>4. Юридический пакет (ИП, оферты, 152-ФЗ, СБП API)</td><td>До 28 нояб.</td><td>Легальный сплит + вычет взносов 57 390 ₽</td><td class="r">25 000 ₽</td><td class="r">8,3%</td></tr>
              <tr><td>5. Привлечение и видео-визитки 50 преподавателей</td><td>До 30 нояб.</td><td>Учителя СВФУ и лицеев, сетка 10:00–20:00</td><td class="r">22 000 ₽</td><td class="r">7,3%</td></tr>
              <tr><td>6. Полиграфия (QR-карточки А6, плакаты в точках)</td><td>Нояб – Янв</td><td>Офлайн-воронка входа в тренажёр</td><td class="r">18 000 ₽</td><td class="r">6,0%</td></tr>
              <tr><td>7. Серверная инфраструктура (VPS РФ, домен, Gemini API)</td><td>Нояб – Май</td><td>Хостинг 6 мес. + ~100 тыс. проверок К1–К12</td><td class="r">18 000 ₽</td><td class="r">6,0%</td></tr>
              <tr class="hl"><td>ИТОГО ИНВЕСТИЦИОННЫЙ БЮДЖЕТ</td><td>Сезон 26/27</td><td>Пиковая просадка в январе: −103 438 ₽</td><td class="r pos">300 000 ₽</td><td class="r">100,0%</td></tr>
            </tbody>
          </table>
        </div>

        <div class="grid-3">
          <div class="card blue-tint">
            <div class="kpi-val blue" style="font-size:40px;">65 000 ₽</div>
            <div class="kpi-lbl">Нужно до старта 30 ноября</div>
            <div class="kpi-sub">Юр. пакет (25к) + старт полиграфии (12к) + 50 педагогов (22к) + VPS (6к).</div>
          </div>
          <div class="card green-tint">
            <div class="kpi-val green" style="font-size:40px;">190 000 ₽</div>
            <div class="kpi-lbl">Поэтапный маркетинг Дек–Мар</div>
            <div class="kpi-sub">Тратится порциями по факту реальной конверсии, не сжигается сразу.</div>
          </div>
          <div class="card gold-tint">
            <div class="kpi-val gold" style="font-size:40px;">~196 560 ₽</div>
            <div class="kpi-lbl">Остаток буфера прочности</div>
            <div class="kpi-sub">Капитал почти в 3 раза превышает пиковую кассовую просадку (−103,4к ₽).</div>
          </div>
        </div>
      </div>
      {slide_footer(31)}
    </section>
    """)

    # =========================================================================
    # SLIDE 32: ПОМЕСЯЧНЫЙ P&L ДЕК 2026 - МАЙ 2027 (КРУПНАЯ ТАБЛИЦА)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("11 · Финансовый план P&L (Дек 2026 – Май 2027)", "Помесячный прогноз оборота (GMV), выручки и чистой прибыли", "Прибыль за 6 мес.: +457 690 ₽", "green")}
      <div class="slide-body">
        <div class="card" style="padding:14px 18px;">
          <table class="tbl-big">
            <thead>
              <tr>
                <th>Месяц</th>
                <th class="r">MAU</th>
                <th class="r">Репет. / ИИ</th>
                <th class="r">PRO</th>
                <th class="r">Общий GMV</th>
                <th class="r">Выручка</th>
                <th class="r">Затраты</th>
                <th class="r">Итог мес.</th>
                <th class="r">Накопл. итог</th>
              </tr>
            </thead>
            <tbody>
              <tr><td>Дек 2026</td><td class="r">480</td><td class="r">18 / 25</td><td class="r">0</td><td class="r">107 090 ₽</td><td class="r">25 885 ₽</td><td class="r">128 000 ₽</td><td class="r neg">−102 115 ₽</td><td class="r neg">−102 115 ₽</td></tr>
              <tr><td>Янв 2027</td><td class="r">850</td><td class="r">44 / 60</td><td class="r">10</td><td class="r">258 620 ₽</td><td class="r">66 677 ₽</td><td class="r">68 000 ₽</td><td class="r neg">−1 323 ₽</td><td class="r neg">−103 438 ₽</td></tr>
              <tr><td>Фев 2027</td><td class="r">1 420</td><td class="r">78 / 115</td><td class="r">18</td><td class="r">448 530 ₽</td><td class="r">113 655 ₽</td><td class="r">52 000 ₽</td><td class="r pos">+61 655 ₽</td><td class="r neg">−41 783 ₽</td></tr>
              <tr class="hl"><td>Мар 2027</td><td class="r">1 950</td><td class="r">120 / 175</td><td class="r">26</td><td class="r">669 990 ₽</td><td class="r">161 850 ₽</td><td class="r">40 000 ₽</td><td class="r pos">+121 850 ₽</td><td class="r pos">+80 067 ₽</td></tr>
              <tr><td>Апр 2027</td><td class="r">2 380</td><td class="r">160 / 240</td><td class="r">34</td><td class="r">873 080 ₽</td><td class="r">205 655 ₽</td><td class="r">30 000 ₽</td><td class="r pos">+175 655 ₽</td><td class="r pos">+255 722 ₽</td></tr>
              <tr><td>Май 2027</td><td class="r">2 600</td><td class="r">184 / 290</td><td class="r">38</td><td class="r">985 360 ₽</td><td class="r">225 968 ₽</td><td class="r">24 000 ₽</td><td class="r pos">+201 968 ₽</td><td class="r pos">+457 690 ₽</td></tr>
              <tr class="hl-green"><td>ИТОГО 6м</td><td class="r">2 600</td><td class="r">Пик 474</td><td class="r">38</td><td class="r">3 342 670 ₽</td><td class="r">799 690 ₽</td><td class="r">342 000 ₽</td><td class="r pos">+457 690 ₽</td><td class="r pos">+457 690 ₽</td></tr>
            </tbody>
          </table>
        </div>

        <div class="grid-3">
          <div class="card blue-tint">
            <div class="kpi-val blue" style="font-size:38px;">3,34 млн ₽</div>
            <div class="kpi-lbl">Оборот уроков и подписок (GMV)</div>
            <div class="kpi-sub">Через СБП-сплит на расчётные счета без рисков 115-ФЗ.</div>
          </div>
          <div class="card green-tint">
            <div class="kpi-val green" style="font-size:38px;">Март 2027</div>
            <div class="kpi-lbl">Полная точка безубыточности</div>
            <div class="kpi-sub">Уже на 4-й месяц работы накопленный итог выходит в +80 067 ₽.</div>
          </div>
          <div class="card gold-tint">
            <div class="kpi-val gold" style="font-size:38px;">201 968 ₽/мес</div>
            <div class="kpi-lbl">Чистый поток в мае 2027</div>
            <div class="kpi-sub">Учтены 6% инд., 8% мини-группы, PRO 1 490 ₽, ИИ 390 ₽ и Float.</div>
          </div>
        </div>
      </div>
      {slide_footer(32)}
    </section>
    """)

    # =========================================================================
    # SLIDE 33: ГРАФИК 5 — ПОМЕСЯЧНЫЙ P&L И CASH FLOW
    # =========================================================================
    slides.append(chart_slide(
        33,
        "11 · График P&L и Cash Flow",
        "Выход в операционный плюс в феврале и возврат инвестиций в марте",
        "Пик просадки −103к ₽ → Май +458к ₽",
        "green",
        "c5_monthly_pnl.png",
        [
            ("blue-tint", "Декабрь · 128к затрат", "Включает весь предстарт 65 000 ₽ и декабрьский маркетинг. Уже с февраля затраты падают до 52к ₽.", ""),
            ("green-tint", "Февраль · +61 655 ₽", "Операционная точка безубыточности пройдена на 3-й месяц. В марте накопленный кэш-флоу +80 067 ₽.", ""),
            ("gold-tint", "Май · +457 690 ₽", "К маю выручка достигает 226к ₽/мес при операционных затратах всего 24к ₽/мес.", ""),
        ],
    ))

    # =========================================================================
    # SLIDE 34: МАРЖА, ЧИСТАЯ РЕНТАБЕЛЬНОСТЬ, ROE И ROIC (КРУПНЫЙ СЛАЙД)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("12 · Эффективность капитала", "Маржинальность бизнеса, ROE на 300 000 ₽ и отдача на пиковый кэш", "Мультипликатор капитала ×2,53", "purple")}
      <div class="slide-body">
        <div class="grid-2" style="flex:1;">
          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:24px 28px;">
            <div>
              <span class="pill green">01 · Валовая маржа (Gross Margin)</span>
              <div class="kpi-val green" style="font-size:62px; margin:8px 0;">91,4%</div>
              <div class="kpi-lbl" style="font-size:23px;">Доля валовой прибыли после прямых издержек</div>
            </div>
            <p class="p-lg">Из <b>799 690 ₽</b> выручки прямые затраты сервиса (API ИИ ~16к ₽, VPS, гарантийный буфер и СБП) — лишь <b>68 700 ₽</b> (8,6%). Нет штата дорогих методистов.</p>
          </div>

          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:24px 28px;">
            <div>
              <span class="pill blue">02 · Чистая маржа выручки (Net Margin)</span>
              <div class="kpi-val blue" style="font-size:62px; margin:8px 0;">57,2% → 89,4%</div>
              <div class="kpi-lbl" style="font-size:23px;">Средняя за 6 мес. 57,2% · в мае 89,4%</div>
            </div>
            <p class="p-lg">За весь сезон (с учётом запуска и маркетинга): <b>457 690 / 799 690 = 57,2%</b>. В мае: <b>201 968 / 225 968 = 89,4%</b>.</p>
          </div>

          <div class="card purple-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:24px 28px;">
            <div>
              <span class="pill purple">03 · Доходность капитала инвестора (ROE)</span>
              <div class="kpi-val purple" style="font-size:62px; margin:8px 0;">+152,6%</div>
              <div class="kpi-lbl" style="font-size:23px;">За 6 месяцев (~305% в пересчёте годовых)</div>
            </div>
            <p class="p-lg">Вложено <b>300 000 ₽</b> → заработано <b>+457 690 ₽</b> чистыми. Итоговый капитал на счёте растёт с 300 000 ₽ до <b>757 690 ₽</b> (рост ×2,53).</p>
          </div>

          <div class="card gold-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:24px 28px;">
            <div>
              <span class="pill gold">04 · Отдача на задействованный кэш (ROIC)</span>
              <div class="kpi-val gold" style="font-size:62px; margin:8px 0;">442,5%</div>
              <div class="kpi-lbl" style="font-size:23px;">К реальной пиковой просадке 103 438 ₽</div>
            </div>
            <p class="p-lg">Максимальный отток в январе составил всего <b>103 438 ₽</b> (1/3 от бюджета). На каждый реально потраченный рубль вернулось <b>4,43 ₽</b> прибыли.</p>
          </div>
        </div>
      </div>
      {slide_footer(34)}
    </section>
    """)

    # =========================================================================
    # SLIDE 35: ГРАФИК 6 — ДИНАМИКА NET MARGIN И РОСТА КАПИТАЛА (ROE)
    # =========================================================================
    slides.append(chart_slide(
        35,
        "12 · График маржинальности и ROE",
        "Рост капитала проекта (300 000 → 757 690 ₽) и чистой маржи до 89,4%",
        "Капитал ×2,53 за 6 месяцев",
        "purple",
        "c6_margin_roe.png",
        [
            ("gold-tint", "Буфер никогда не сгорает", "Ниже отметки 196 562 ₽ капитал не опускается даже на пике январских расходов.", ""),
            ("green-tint", "Рост капитала +152,6%", "С марта база капитала обгоняет старт (380к → 556к → 758к ₽) и генерирует свободный кэш на экспансию в улусы.", ""),
            ("purple-tint", "Маржа 54% → 89,4%", "Высокая доля повторных оплат + SaaS PRO + 0–1% налог ИТ-УСН дают почти 90 копеек прибыли с рубля в мае.", ""),
        ],
    ))

    # =========================================================================
    # SLIDE 36: ДОРОЖНАЯ КАРТА ДО 30 НОЯБРЯ И ОФФЕР ПРЕПОДАВАТЕЛЮ
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("13 · План старта 30 ноября и партнёрство", "Что делаем в ближайшие 14 дней и предложение первому эксперту", "Старт: 30 ноября 2026", "gold")}
      <div class="slide-body">
        <div class="grid-3">
          <div class="card">
            <span class="pill blue">Неделя 1 · 16–22 ноября</span>
            <div class="card-title">Финализация СБП и оферты</div>
            <p class="p-lg">Подключение СБП-сплита (0,7%) и ИП-оферты. Витрина 390–8 900 ₽ и шлюз контактов уже готовы на сайте.</p>
          </div>
          <div class="card">
            <span class="pill green">Неделя 2 · 23–29 ноября</span>
            <div class="card-title">50 анкет + видео-визитки</div>
            <p class="p-lg">Запись 45–60 сек роликов с первыми педагогами Якутска и запуск амбассадоров в 10 школах.</p>
          </div>
          <div class="card gold-tint">
            <span class="pill gold">Старт · 30 ноября 2026</span>
            <div class="card-title">Городской ИИ-пробник</div>
            <p class="p-lg">Открытый марафон по Итоговому сочинению, первые пробные 990 ₽ и декабрьские мини-группы.</p>
          </div>
        </div>

        {gold_sakha_divider("Специальное предложение первому преподавателю-эксперту (партнёру запуска)")}

        <div class="grid-2" style="flex:1;">
          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill green" style="align-self:flex-start;">Что получает преподаватель-партнёр</span>
            <ul class="ul-big" style="margin-top:8px;">
              <li><b>Бесплатная «Верхняя полоса PRO» на 3 месяца</b> (экономия 3 900 ₽) и статус эксперта-сооснователя в Якутске.</li>
              <li><b>0 ₽ сбора за первых 10 учеников</b> и льготное удержание <b>6% («5% + 1% СБП»)</b> на весь учебный год.</li>
              <li><b>Набор мини-групп по 4 уч. (~2 015 ₽/ч чистыми)</b> и автонапоминания в WA/TG/MAX без рутины.</li>
            </ul>
          </div>

          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill blue" style="align-self:flex-start;">3 простых шага до 30 ноября</span>
            <ul class="ul-big" style="margin-top:8px;">
              <li><b>1. Методическая сверка:</b> проверить 1–2 эталонных пробника ЕГЭ-2027 в нашем тренажёре.</li>
              <li><b>2. Эталонная 60-сек визитка:</b> записать короткое приветствие — пример для новых репетиторов города.</li>
              <li><b>3. Открытые слоты 15:00–20:00 YKT:</b> выделить 4–8 часов в неделю для первых декабрьских заявок.</li>
            </ul>
          </div>
        </div>
      </div>
      {slide_footer(36, "Вектор ЕГЭ 2.0 · Готово к запуску 30.11.2026 · Живой стенд: http://127.0.0.1:8770/")}
    </section>
    """)

    return "\n".join(slides)


def main() -> None:
    assert len(build_slides().split('class="slide"')) - 1 == TOTAL_SLIDES, "Slide count mismatch!"
    html = (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8"/>'
        '<title>Вектор ЕГЭ 2.0 — Проекторная презентация 16:10 (36 слайдов · Якутск)</title>'
        f'<style>{CSS}</style></head><body>'
        + build_slides()
        + "</body></html>"
    )
    OUT_HTML.write_text(html, encoding="utf-8")
    print("PITCH_16X10_HTML_OK", OUT_HTML, OUT_HTML.stat().st_size)


if __name__ == "__main__":
    main()
