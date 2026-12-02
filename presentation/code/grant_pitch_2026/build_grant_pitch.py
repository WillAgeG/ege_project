"""Генератор 12-слайдовой грантовой презентации 16:10 для Лаборатории ИИ РС(Я) (АНО «Якутский научный фонд»)."""

from __future__ import annotations

from pathlib import Path

OUT_DIR = Path("/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/grant_pitch_2026")
OUT_HTML = OUT_DIR / "grant_pitch_16x10.html"

LENA_IMG = Path("/Users/aleksej/Documents/vektor-super-app/vektor-main/frontend/assets/lena-pillars.jpg")
SCREENS = Path("/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/pitch_v4/screens")

TOTAL_SLIDES = 12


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
        '<svg width="22" height="22" viewBox="0 0 64 64" fill="none">'
        '<circle cx="32" cy="32" r="28" fill="none" stroke="#C59B5F" stroke-width="2.5"/>'
        f'<g color="#C59B5F" style="color:#C59B5F">{star}</g>'
        '</svg>'
        f'<span>{label}</span>'
        '</span>'
        '<span class="sakha-line"></span>'
        '</div>'
    )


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


def slide_footer(num: int, note: str = "Вектор ИИ · ООО «СмартОм» (г. Якутск) · Грант Лаборатории ИИ РС(Я) · Приказ № 8 от 24.04.2026") -> str:
    return (
        '<div class="slide-ftr">'
        f'<div class="ftr-brand">{brand_lockup_svg()}</div>'
        f'<div class="ftr-note">{note}</div>'
        f'<div class="ftr-page">Слайд {num:02d} / {TOTAL_SLIDES}</div>'
        '</div>'
    )


def arch_diagram_svg() -> str:
    """Чистая векторная схема ИИ-архитектуры и контура передачи данных Лаборатории ИИ РС(Я)."""
    return """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 228" width="100%" height="100%" style="display:block;">
      <defs>
        <marker id="arrB" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto">
          <path d="M0,1 L9,5 L0,9 Z" fill="#0070FF"/>
        </marker>
        <marker id="arrG" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto">
          <path d="M0,1 L9,5 L0,9 Z" fill="#15803D"/>
        </marker>
        <marker id="arrAu" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto">
          <path d="M0,1 L9,5 L0,9 Z" fill="#9E6D29"/>
        </marker>
      </defs>

      <!-- Step 1 -->
      <rect x="6" y="18" width="276" height="192" rx="18" fill="#EFF6FF" stroke="#3B82F6" stroke-width="2"/>
      <rect x="22" y="34" width="136" height="28" rx="14" fill="#DBEAFE"/>
      <text x="90" y="53" text-anchor="middle" font-size="14" font-weight="800" fill="#1D4ED8">1. Школьник РС(Я)</text>
      <text x="22" y="88" font-size="18.5" font-weight="800" fill="#141517">Клиент Low-Bandwidth</text>
      <text x="22" y="114" font-size="15" font-weight="600" fill="#334155">• Слабый интернет Арктики</text>
      <text x="22" y="138" font-size="15" font-weight="600" fill="#334155">• Задания ФИПИ + 2-я часть</text>
      <text x="22" y="162" font-size="15" font-weight="600" fill="#334155">• Переключатель Рус ↔ Саха</text>
      <text x="22" y="190" font-size="13.5" font-weight="800" fill="#0070FF">Обезличенный ID сессии (ФЗ-152)</text>

      <line x1="288" y1="114" x2="324" y2="114" stroke="#0070FF" stroke-width="3.5" marker-end="url(#arrB)"/>

      <!-- Step 2 -->
      <rect x="332" y="10" width="424" height="208" rx="18" fill="#FFFFFF" stroke="#0070FF" stroke-width="2.5"/>
      <rect x="348" y="26" width="224" height="28" rx="14" fill="#0070FF"/>
      <text x="460" y="45" text-anchor="middle" font-size="14" font-weight="800" fill="#FFFFFF">2. Собственное ИИ-ядро (РФ)</text>
      <text x="348" y="79" font-size="17.5" font-weight="800" fill="#141517">3 автономные ML-модели без чужих API</text>
      <rect x="348" y="94" width="392" height="32" rx="10" fill="#EFF6FF" stroke="#93C5FD" stroke-width="1.2"/>
      <text x="360" y="115" font-size="14" font-weight="800" fill="#1E3A8A">① Graph-IRT / DKT · граф пререквизитов ФИПИ</text>
      <rect x="348" y="132" width="392" height="32" rx="10" fill="#F5F3FF" stroke="#C4B5FD" stroke-width="1.2"/>
      <text x="360" y="153" font-size="14" font-weight="800" fill="#5B21B6">② LoRA К1–К12 · open-weights + RAG ФИПИ</text>
      <rect x="348" y="170" width="392" height="32" rx="10" fill="#FFFBEB" stroke="#FCD34D" stroke-width="1.2"/>
      <text x="360" y="191" font-size="14" font-weight="800" fill="#92400E">③ Билингвальный RAG · термины Рус ↔ Саха</text>

      <line x1="762" y1="114" x2="798" y2="114" stroke="#15803D" stroke-width="3.5" marker-end="url(#arrG)"/>

      <!-- Step 3 -->
      <rect x="806" y="18" width="272" height="192" rx="18" fill="#ECFDF5" stroke="#16A34A" stroke-width="2"/>
      <rect x="822" y="34" width="166" height="28" rx="14" fill="#DCFCE7"/>
      <text x="905" y="53" text-anchor="middle" font-size="14" font-weight="800" fill="#15803D">3. Социальный эффект</text>
      <text x="822" y="88" font-size="18.5" font-weight="800" fill="#141517">Персональный трек</text>
      <text x="822" y="114" font-size="15" font-weight="600" fill="#1E293B">• Точный прогноз балла ЕГЭ</text>
      <text x="822" y="138" font-size="15" font-weight="600" fill="#1E293B">• Разбор 2-й части за секунды</text>
      <text x="822" y="162" font-size="15" font-weight="600" fill="#1E293B">• Сокращает часы репетитора</text>
      <text x="822" y="190" font-size="14" font-weight="800" fill="#15803D">Экономия для семьи в 2–3×</text>

      <line x1="1084" y1="114" x2="1120" y2="114" stroke="#9E6D29" stroke-width="3.5" marker-end="url(#arrAu)"/>

      <!-- Step 4 -->
      <rect x="1128" y="18" width="266" height="192" rx="18" fill="#FFFBEB" stroke="#C59B5F" stroke-width="2.2"/>
      <rect x="1144" y="34" width="194" height="28" rx="14" fill="#FEF3C7"/>
      <text x="1241" y="53" text-anchor="middle" font-size="14" font-weight="800" fill="#92400E">4. В Лабораторию ИИ</text>
      <text x="1144" y="88" font-size="18.5" font-weight="800" fill="#141517">Передача по Прил. № 1</text>
      <text x="1144" y="114" font-size="15" font-weight="600" fill="#1E293B">• Очищенные датасеты</text>
      <text x="1144" y="138" font-size="15" font-weight="600" fill="#1E293B">• Архитектура моделей</text>
      <text x="1144" y="162" font-size="15" font-weight="600" fill="#1E293B">• Обученные веса .safetensors</text>
      <text x="1144" y="190" font-size="14" font-weight="800" fill="#9E6D29">Data Card + JSONL / Parquet</text>
    </svg>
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
  padding: 28px 46px 22px 46px;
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
  margin-bottom: 12px;
}
.kicker {
  font-size: 16px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #0070FF;
  margin-bottom: 4px;
}
.slide-h2 {
  font-size: 33px;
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
  font-size: 16.5px;
  font-weight: 800;
  padding: 9px 17px;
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
  gap: 14px;
  min-height: 0;
}
.slide-ftr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1.5px solid rgba(20, 21, 23, 0.10);
  padding-top: 8px;
  margin-top: 8px;
}
.ftr-brand { display: flex; align-items: center; transform: scale(0.84); transform-origin: left center; }
.ftr-note { font-size: 14.5px; color: #475569; font-weight: 600; }
.ftr-page {
  font-size: 15px;
  font-weight: 800;
  color: #1E293B;
  background: #FFFFFF;
  border: 1.5px solid #CBD5E1;
  padding: 5px 14px;
  border-radius: 999px;
  white-space: nowrap;
}

.card {
  background: #FFFFFF;
  border: 1.5px solid #CBD5E1;
  border-radius: 20px;
  padding: 16px 20px;
}
.card.blue-tint { background: #EFF6FF; border-color: rgba(0, 112, 255, 0.30); }
.card.green-tint { background: #ECFDF5; border-color: rgba(22, 163, 74, 0.32); }
.card.gold-tint { background: #FFFBEB; border-color: rgba(197, 155, 95, 0.55); }
.card.purple-tint { background: #F5F3FF; border-color: rgba(124, 58, 237, 0.30); }
.card.red-tint { background: #FFF1F2; border-color: rgba(225, 29, 72, 0.28); }

.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; min-height: 0; }
.grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; min-height: 0; }
.grid-4 { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; min-height: 0; }

.kpi-val {
  font-size: 42px;
  font-weight: 900;
  letter-spacing: -0.025em;
  color: #141517;
  line-height: 1.06;
}
.kpi-val.blue { color: #0070FF; }
.kpi-val.green { color: #15803D; }
.kpi-val.gold { color: #9E6D29; }
.kpi-val.purple { color: #6D28D9; }
.kpi-val.red { color: #BE123C; }
.kpi-lbl { font-size: 19px; color: #1E293B; margin-top: 6px; font-weight: 800; line-height: 1.24; }
.kpi-sub { font-size: 16.5px; color: #334155; margin-top: 4px; line-height: 1.32; }

.card-title { font-size: 21.5px; font-weight: 800; color: #141517; margin: 0 0 6px 0; line-height: 1.22; }
.p-lg { font-size: 18px; line-height: 1.38; color: #1E293B; margin: 0; font-weight: 500; }
.p-lg b { color: #0F172A; font-weight: 800; }

.ul-big { margin: 4px 0 0 0; padding-left: 22px; }
.ul-big li { font-size: 18px; line-height: 1.38; color: #1E293B; margin-bottom: 8px; font-weight: 500; }
.ul-big li b { color: #0F172A; font-weight: 800; }

.pill {
  display: inline-block;
  font-size: 14.5px;
  font-weight: 800;
  padding: 4px 12px;
  border-radius: 999px;
  margin-bottom: 8px;
}
.pill.blue { background: #DBEAFE; color: #1D4ED8; }
.pill.green { background: #DCFCE7; color: #15803D; }
.pill.gold { background: #FEF3C7; color: #92400E; }
.pill.purple { background: #EDE9FE; color: #6D28D9; }
.pill.red { background: #FFE4E6; color: #BE123C; }
.pill.orange { background: #FFEDD5; color: #C2410C; }

.shot-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
  flex: 1;
  min-height: 0;
}
.desk-shot-frame {
  background: #FFFFFF;
  border: 1.5px solid #94A3B8;
  border-radius: 18px;
  padding: 10px 12px 12px 12px;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  gap: 8px;
  min-height: 0;
}
.desk-shot-frame img {
  width: 100%;
  flex: 1;
  min-height: 0;
  max-height: 448px;
  object-fit: contain;
  background: #F8FAFC;
  border-radius: 12px;
  border: 1px solid #E2E8F0;
  display: block;
}
.shot-cap {
  font-size: 16.5px;
  color: #1E293B;
  font-weight: 800;
  padding: 2px 4px;
  line-height: 1.25;
}

.tbl-big {
  width: 100%;
  border-collapse: collapse;
  font-size: 17.5px;
}
.tbl-big th {
  background: #1E3A8A;
  color: #FFFFFF;
  font-weight: 800;
  text-align: left;
  padding: 12px 14px;
  border-bottom: 2px solid #1E3A8A;
}
.tbl-big td {
  padding: 12px 14px;
  border-bottom: 1.5px solid #E2E8F0;
  color: #1E293B;
  font-weight: 600;
  vertical-align: middle;
  line-height: 1.32;
}
.tbl-big tr.hl td { background: #EFF6FF; font-weight: 800; color: #141517; }
.tbl-big td.our-col,
.tbl-big tr.hl td.our-col,
.tbl-big th.our-col {
  background: #ECFDF5;
  color: #15803D;
  font-weight: 800;
  border-left: 2px solid rgba(22, 163, 74, 0.35);
}
.tbl-big tr.hl td.our-col {
  background: #DCFCE7;
}
.tbl-big th.our-col {
  background: #15803D;
  color: #FFFFFF;
}
.pos { color: #15803D; font-weight: 800; }
.neg { color: #BE123C; font-weight: 800; }
.mid { color: #92400E; font-weight: 700; }

.sakha-div {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 2px 0;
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
  font-size: 15.5px;
  font-weight: 800;
  color: #8C6327;
  background: #FFFBEB;
  border: 1.5px solid rgba(197, 155, 95, 0.65);
  padding: 5px 15px;
  border-radius: 999px;
}

.placeholder-tag {
  display: inline-block;
  background: #FEF3C7;
  border: 1px dashed #B45309;
  color: #92400E;
  font-weight: 800;
  padding: 1px 8px;
  border-radius: 6px;
}
"""


def build_slides() -> str:
    slides: list[str] = []

    # =========================================================================
    # SLIDE 1: ТИТУЛЬНЫЙ (Социальная миссия + ООО СмартОм + Стратегия-2032/2050)
    # =========================================================================
    slides.append(f"""
    <section class="slide" style="background: linear-gradient(135deg, #FFFFFF 0%, #ECFDF5 52%, #EFF6FF 100%); padding: 34px 50px 24px 50px;">
      <div style="display:flex; justify-content:space-between; align-items:center; gap:16px;">
        <div>{brand_lockup_svg()}</div>
        <div class="hdr-badge gold" style="font-size:16.5px; padding:10px 20px;">Конкурс грантов Лаборатории ИИ РС(Я) · Приказ № 8 от 24.04.2026</div>
      </div>

      <div style="display:grid; grid-template-columns: 1.32fr 0.68fr; gap: 30px; align-items:center; flex:1; margin: 10px 0;">
        <div style="display:flex; flex-direction:column; gap:16px;">
          <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
            <span style="background:#15803D; color:#FFFFFF; font-size:15.5px; font-weight:800; padding:7px 16px; border-radius:999px;">
              Социально-образовательный ИИ-проект
            </span>
            <span style="background:#EFF6FF; border:1.5px solid #93C5FD; color:#1D4ED8; font-size:15.5px; font-weight:800; padding:6px 15px; border-radius:999px;">
              Стратегия РС(Я)-2032/2050 · Закон № 45-VI
            </span>
          </div>

          <h1 style="font-size:48px; line-height:1.08; font-weight:900; letter-spacing:-0.03em; color:#141517; margin:0;">
            «Вектор ИИ» — доступная<br/>подготовка к ЕГЭ и кратное<br/><span style="color:#15803D;">удешевление репетиторов</span>
          </h1>

          <p style="font-size:21px; line-height:1.38; color:#1E293B; margin:0; font-weight:500;">
            Некоммерческий грантовый R&amp;D-проект: собственные ИИ-модели берут на себя <b>70–80% рутины</b> подготовки и убирают накрутки посредников — делая помощь преподавателей <b>в 2–3 раза дешевле</b> для семей Республики Саха (Якутия).
          </p>

          <div class="card" style="padding:12px 18px; display:flex; flex-wrap:wrap; gap:18px; align-items:center; background:#FFFFFF;">
            <div><span style="font-size:13.5px; font-weight:800; color:#475569; text-transform:uppercase;">Заявитель:</span><br/><b style="font-size:18.5px; color:#141517;">ООО «СмартОм»</b> <span style="font-size:16px; color:#15803D; font-weight:700;">(аккредитованная ИТ-компания, г. Якутск)</span></div>
            <div style="border-left:1.5px solid #CBD5E1; padding-left:18px;"><span style="font-size:13.5px; font-weight:800; color:#475569; text-transform:uppercase;">Координатор проекта:</span><br/><span class="placeholder-tag" style="font-size:16.5px;">[Госучреждение / орган власти РС(Я)]</span></div>
          </div>

          <div class="grid-3">
            <div class="card green-tint" style="padding:14px 16px;">
              <div class="kpi-val green" style="font-size:34px;">в 2–3× дешевле</div>
              <div class="kpi-lbl" style="font-size:16.5px;">Затраты семей на подготовку</div>
            </div>
            <div class="card blue-tint" style="padding:14px 16px;">
              <div class="kpi-val blue" style="font-size:34px;">100% РФ / ФЗ-152</div>
              <div class="kpi-lbl" style="font-size:16.5px;">Свои модели и передача весов</div>
            </div>
            <div class="card gold-tint" style="padding:14px 16px;">
              <div class="kpi-val gold" style="font-size:34px;">МРП работает</div>
              <div class="kpi-lbl" style="font-size:16.5px;">Готовый сайт + банк ФИПИ</div>
            </div>
          </div>
        </div>

        <div style="height:645px; border-radius:26px; overflow:hidden; border:2px solid rgba(197,155,95,0.65); position:relative; background:#0F172A;">
          <img src="file://{LENA_IMG}" alt="Ленские столбы, Республика Саха (Якутия)" style="width:100%; height:100%; object-fit:cover; display:block;"/>
          <div style="position:absolute; inset:0; background:linear-gradient(180deg, rgba(15,23,42,0.06) 35%, rgba(15,23,42,0.88) 100%);"></div>
          <div style="position:absolute; left:24px; right:24px; bottom:24px; color:#FFFFFF;">
            <div style="font-size:15px; font-weight:800; color:#F7DC9C; text-transform:uppercase; letter-spacing:0.06em;">Социальная помощь семьям Якутии</div>
            <div style="font-size:25px; font-weight:900; line-height:1.18; margin-top:6px;">Равный доступ к высоким баллам ЕГЭ — от Якутска до арктических улусов</div>
            <div style="font-size:16.5px; color:#E2E8F0; margin-top:8px; font-weight:600;">Бесплатный ИИ-тренажёр · Билингвальность Рус/Саха · Мед- и STEM-кадры</div>
          </div>
        </div>
      </div>

      {slide_footer(1)}
    </section>
    """)

    # =========================================================================
    # SLIDE 2: СОЦИАЛЬНО ЗНАЧИМАЯ ПРОБЛЕМА РС(Я) (п. 1.1.1)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("01 · Социально значимая проблема РС(Я) (п. 1.1.1)", "Почему качественная подготовка к ЕГЭ недоступна большинству семей Якутии", "Стратегия РС(Я) до 2032/2050 гг.", "gold")}
      <div class="slide-body">
        <div class="grid-2" style="flex:1;">
          <div class="card red-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill red" style="align-self:flex-start;">1. Острый финансовый барьер для семей</span>
            <div class="kpi-val red" style="font-size:46px;">18–36 тыс. ₽/мес</div>
            <div class="kpi-lbl" style="font-size:21px;">Стоит частный репетитор по 1 предмету (1 500–3 000 ₽/ч)</div>
            <ul class="ul-big" style="margin-top:10px;">
              <li>Крупные агрегаторы и онлайн-школы забирают <b>30–50% скрытых комиссий</b> — семья переплачивает посредникам.</li>
              <li>Большинство часов репетитор тратит не на объяснение сложного, а на <b>рутинную проверку тестов и разбор базы</b>.</li>
            </ul>
          </div>

          <div class="card gold-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill orange" style="align-self:flex-start;">2. Часовой пояс +6 ч с Москвой (UTC+9)</span>
            <div class="kpi-val" style="font-size:46px; color:#C2410C;">00:00 – 02:00 ночи</div>
            <div class="kpi-lbl" style="font-size:21px;">Время живых занятий федеральных онлайн-школ в Якутии</div>
            <ul class="ul-big" style="margin-top:10px;">
              <li>Вебинары идут по <b>18:00–20:00 МСК</b> — в Якутии школьники уже спят или теряют режим сна и здоровье.</li>
              <li>Работа в записи лишает ученика мгновенной обратной связи по ошибкам 2-й части КИМ ФИПИ.</li>
            </ul>
          </div>

          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill blue" style="align-self:flex-start;">3. Дефицит учителей и языковой барьер в улусах</span>
            <div class="card-title" style="font-size:23px;">Неравенство городских и арктических / сельских школ</div>
            <ul class="ul-big">
              <li>В малокомплектных школах РС(Я) критическая нехватка профильных педагогов по <b>биологии, химии, физике и профильной математике</b>.</li>
              <li>Выпускникам национальных школ тяжело даётся сложная русскоязычная терминология КИМ, а в Арктике часто <b>нестабильный интернет</b>.</li>
            </ul>
          </div>

          <div class="card purple-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill purple" style="align-self:flex-start;">4. Риски зарубежных ИИ-сервисов и отсутствие ФЗ-152</span>
            <div class="card-title" style="font-size:23px;">Почему ChatGPT / западные боты нельзя внедрять в школах</div>
            <ul class="ul-big">
              <li>Зарубежные LLM отправляют данные несовершеннолетних за пределы РФ — <b>прямое нарушение ФЗ-152</b>.</li>
              <li>Универсальные чат-боты не обучены на критериях <b>ФИПИ 2026/2027</b> и «галлюцинируют» при оценке 2-й части.</li>
            </ul>
          </div>
        </div>
      </div>
      {slide_footer(2)}
    </section>
    """)

    # =========================================================================
    # SLIDE 3: СОЦИАЛЬНОЕ РЕШЕНИЕ — КАК ДЕЛАЕМ РЕПЕТИТОРОВ ДЕШЕВЛЕ (НЕ КОММЕРЦИЯ!)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("02 · Социальное решение · Социальная помощь семьям РС(Я)", "Как наш ИИ делает подготовку с репетитором в 2–3 раза дешевле", "Не коммерческая биржа, а социальный сервис", "green")}
      <div class="slide-body">
        <div class="grid-2" style="flex:none;">
          <div class="card red-tint" style="padding:16px 22px;">
            <span class="pill red">Было · Обычный рынок репетиторов</span>
            <div style="display:flex; align-items:baseline; gap:14px; flex-wrap:wrap;">
              <div class="kpi-val red" style="font-size:38px;">18 000 – 36 000 ₽/мес</div>
              <span style="font-size:17px; font-weight:700; color:#881337;">недоступно большинству семей</span>
            </div>
            <p class="p-lg" style="margin-top:6px;">12–16 часов с репетитором в месяц (рутина + тесты + разбор базы) + <b>30–50% скрытой накрутки агрегаторов</b> заложены в цену каждого урока.</p>
          </div>

          <div class="card green-tint" style="padding:16px 22px;">
            <span class="pill green">Стало · Социальная модель «Вектор ИИ»</span>
            <div style="display:flex; align-items:baseline; gap:14px; flex-wrap:wrap;">
              <div class="kpi-val green" style="font-size:38px;">0 ₽ ИИ-ядро + от 4 000 ₽/мес</div>
              <span style="font-size:17px; font-weight:800; color:#15803D;">экономия семьи в 2–3×</span>
            </div>
            <p class="p-lg" style="margin-top:6px;"><b>70–80% рутины бесплатно берёт на себя ИИ</b> → к репетитору обращаются точечно на сложные темы + <b>0% посреднических накруток</b> (прозрачный социальный подбор).</p>
          </div>
        </div>

        {gold_sakha_divider("Три механизма удешевления образования и социальной поддержки школьников Якутии")}

        <div class="grid-3" style="flex:1;">
          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:center; padding:20px 22px;">
            <span class="pill blue" style="align-self:flex-start;">Механизм 1 · Бесплатное ИИ-ядро</span>
            <div class="card-title">ИИ заменяет 2/3 часов репетитора</div>
            <ul class="ul-big">
              <li>Графовая модель сама находит пробелы по темам ФИПИ и ведёт по маршруту.</li>
              <li>Локальный ИИ проверяет развёрнутые ответы К1–К12 без участия дорогого педагога.</li>
              <li>Ученик идёт к наставнику уже <b>подготовленным</b> — достаточно 3–4 точечных созвонов вместо 12–16.</li>
            </ul>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:center; padding:20px 22px;">
            <span class="pill green" style="align-self:flex-start;">Механизм 2 · Удешевление без накруток</span>
            <div class="card-title">Прямой подбор и открытый торг ±50 ₽</div>
            <ul class="ul-big">
              <li>Убрана монополия и комиссия площадок <b>30–50%</b>: сервис не зарабатывает на завышении цены часа.</li>
              <li>Семья видит справедливую региональную ставку, выбирает мини-формат или торгуется вниз <b>±50 ₽</b>.</li>
              <li>Местные педагоги из Якутска и улусов доступны в удобное время <b>15:00–20:00 YKT</b>.</li>
            </ul>
          </div>

          <div class="card gold-tint" style="display:flex; flex-direction:column; justify-content:center; padding:20px 22px;">
            <span class="pill gold" style="align-self:flex-start;">Механизм 3 · Некоммерческий пилот</span>
            <div class="card-title">Социальная помощь школам РС(Я)</div>
            <ul class="ul-big">
              <li><b>100% средств гранта</b> направляются строго на R&amp;D моделей и бесплатное внедрение в школах Координатора.</li>
              <li>Билингвальные подсказки (русский ↔ язык саха) и режим слабого интернета открывают подготовку детям из Арктики.</li>
              <li>Цель проекта — <b>рост баллов ЕГЭ и кадры для РС(Я)</b>, а не извлечение прибыли из гранта.</li>
            </ul>
          </div>
        </div>
      </div>
      {slide_footer(3)}
    </section>
    """)

    # =========================================================================
    # SLIDE 4: ДЕЙСТВУЮЩИЙ МРП (ЧАСТЬ 1) — ТРЕНАЖЁР И ДИАГНОСТИКА (3/3 балла)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("03 · Наличие МРП (Критерий 2.3.6.3 — 3/3 балла)", "Работающий МРП: диагностика пробелов и тренажёр формата ФИПИ", "Уже запущено на FastAPI + PG17", "blue")}
      <div class="slide-body">
        <div class="shot-pair">
          <div class="desk-shot-frame">
            <img src="file://{SCREENS / 'd_stu_quiz.png'}" alt="Интерактивный тренажёр ЕГЭ"/>
            <div class="shot-cap">Живой экран тренажёра: структурированные задания ФИПИ, автопроверка и разбор</div>
          </div>
          <div class="desk-shot-frame">
            <img src="file://{SCREENS / 'd_stu_home.png'}" alt="Кабинет ученика и карта прогресса"/>
            <div class="shot-cap">Кабинет ученика: траектория по темам, календарь подготовки и контроль прогресса</div>
          </div>
        </div>

        <div class="grid-3" style="flex:none;">
          <div class="card blue-tint" style="padding:14px 18px;">
            <div class="card-title" style="font-size:19.5px;">Готовый продакшен-стек</div>
            <p class="p-lg" style="font-size:16.5px;"><b>FastAPI + PostgreSQL 17 + SSE</b> realtime, деплой на сервере, ETL-контур и <b>35+ автотестов</b> (UI + backend).</p>
          </div>
          <div class="card green-tint" style="padding:14px 18px;">
            <div class="card-title" style="font-size:19.5px;">База ФИПИ 1,44 МБ</div>
            <p class="p-lg" style="font-size:16.5px;">Структурированный банк заданий по <b>биологии, химии и русскому языку</b> — база для мед- и пед-кадров РС(Я).</p>
          </div>
          <div class="card gold-tint" style="padding:14px 18px;">
            <div class="card-title" style="font-size:19.5px;">Готов к пилоту с 1-го месяца</div>
            <p class="p-lg" style="font-size:16.5px;">Не макет в Figma: школьники и школы Координатора начинают тестирование сразу после старта гранта.</p>
          </div>
        </div>
      </div>
      {slide_footer(4)}
    </section>
    """)

    # =========================================================================
    # SLIDE 5: ДЕЙСТВУЮЩИЙ МРП (ЧАСТЬ 2) — 2-Я ЧАСТЬ И ДОСТУПНЫЙ ПОДБОР
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("04 · Наличие МРП · Социальный доступ к наставникам", "Критериальная проверка 2-й части и доступный подбор без 30–50% накруток", "Живой интерфейс без переделки сайта", "green")}
      <div class="slide-body">
        <div class="shot-pair">
          <div class="desk-shot-frame">
            <img src="file://{SCREENS / 'd_stu_essay.png'}" alt="Проверка развёрнутой части и сочинений"/>
            <div class="shot-cap">Модуль развёрнутых ответов: разбор по официальным критериям ФИПИ (К1–К12)</div>
          </div>
          <div class="desk-shot-frame">
            <img src="file://{SCREENS / 'd_stu_market.png'}" alt="Социальный подбор преподавателей с торгом ±50 ₽"/>
            <div class="shot-cap">Подбор преподавателей по местному времени YKT: открытая ставка, торг ±50 ₽, без скрытых комиссий</div>
          </div>
        </div>

        <div class="grid-3" style="flex:none;">
          <div class="card green-tint" style="padding:14px 18px;">
            <div class="card-title" style="font-size:19.5px;">Снижение чека семьи в 2–3×</div>
            <p class="p-lg" style="font-size:16.5px;">Ученик бесплатно закрывает тесты и 2-ю часть с ИИ, а к педагогу выходит только за разбором самых сложных мест.</p>
          </div>
          <div class="card blue-tint" style="padding:14px 18px;">
            <div class="card-title" style="font-size:19.5px;">Прозрачность ставки ±50 ₽</div>
            <p class="p-lg" style="font-size:16.5px;">Прямая связь с преподавателем без агентств-посредников, съедающих до половины стоимости урока.</p>
          </div>
          <div class="card gold-tint" style="padding:14px 18px;">
            <div class="card-title" style="font-size:19.5px;">Расписание UTC+9 (Якутск)</div>
            <p class="p-lg" style="font-size:16.5px;">Удобные окна <b>15:00–20:00 YKT</b>, синхронизация с календарём (ICS / GCal) и автоуведомления в мессенджерах.</p>
          </div>
        </div>
      </div>
      {slide_footer(5)}
    </section>
    """)

    # =========================================================================
    # SLIDE 6: ИННОВАЦИОННОСТЬ И КОНКУРЕНТНЫЙ АНАЛИЗ (2/2 балла)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("05 · Инновационность и конкурентный анализ (Критерий 2.3.6.1)", "Чем «Вектор ИИ» принципиально отличается от всех решений в РФ", "Нет прямых аналогов в РФ", "purple")}
      <div class="slide-body">
        <div class="card" style="padding:0; overflow:hidden; flex:1; display:flex; flex-direction:column;">
          <table class="tbl-big" style="height:100%;">
            <thead>
              <tr>
                <th style="width:31%;">Критерий и польза для региона</th>
                <th style="width:17%;">Профи.ру / агрегаторы</th>
                <th style="width:17%;">Умскул / Фоксфорд</th>
                <th style="width:17%;">РешуЕГЭ / зарубеж. ИИ</th>
                <th class="our-col" style="width:18%;">«Вектор ИИ»</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><b>Графовая модель знаний (Graph-IRT / DKT)</b><br/><span style="font-size:14.5px; color:#475569;">Поиск корневых пробелов по пререквизитам ФИПИ</span></td>
                <td class="neg">Нет (только анкеты)</td>
                <td class="mid">Линейный курс</td>
                <td class="neg">Статичный банк</td>
                <td class="our-col">Да · граф ФИПИ + прогноз балла</td>
              </tr>
              <tr class="hl">
                <td><b>Автономная ИИ-проверка 2-й части (К1–К12)</b><br/><span style="font-size:14.5px; color:#475569;">Open-weights LoRA в РФ (строго по ФЗ-152)</span></td>
                <td class="neg">Нет</td>
                <td class="mid">Ручная (только на дорогих тарифах)</td>
                <td class="neg">Нет / зарубежные API (риск ФЗ-152)</td>
                <td class="our-col">Да · своя LoRA-модель на серверах РФ</td>
              </tr>
              <tr>
                <td><b>Билингвальный слой (Русский ↔ Саха)</b><br/><span style="font-size:14.5px; color:#475569;">Пояснение терминов для сельских/нац. школ</span></td>
                <td class="neg">Нет</td>
                <td class="neg">Нет</td>
                <td class="neg">Нет</td>
                <td class="our-col">Да · терминологический RAG</td>
              </tr>
              <tr class="hl">
                <td><b>Доступность для Арктики (UTC+9, слабая сеть)</b><br/><span style="font-size:14.5px; color:#475569;">Low-Bandwidth клиент и местный часовой пояс</span></td>
                <td class="mid">Тяжёлый веб</td>
                <td class="neg">Ночь 00:00–02:00 YKT + видеопоток</td>
                <td class="mid">Без адаптации к КИМ и связи</td>
                <td class="our-col">Да · лёгкий клиент + 15:00–20:00 YKT</td>
              </tr>
              <tr>
                <td><b>Социальное удешевление репетиторства</b><br/><span style="font-size:14.5px; color:#475569;">Снижение чека семьи за счёт ИИ и отказа от 30–50% сборов</span></td>
                <td class="neg">Комиссия 30–50%</td>
                <td class="mid">Подписки от 5–12 тыс. ₽/мес</td>
                <td class="neg">Нет подбора наставников</td>
                <td class="our-col">Экономия семьи в 2–3× (соц. модель)</td>
              </tr>
              <tr class="hl">
                <td><b>Открытый вклад в Лабораторию ИИ РС(Я)</b><br/><span style="font-size:14.5px; color:#475569;">Передача очищенных датасетов, архитектуры и весов</span></td>
                <td class="neg">Закрытая база</td>
                <td class="neg">Закрытый контент</td>
                <td class="neg">Закрытые модели</td>
                <td class="our-col">100% передача датасетов и весов</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      {slide_footer(6)}
    </section>
    """)

    # =========================================================================
    # SLIDE 7: ТЕХНОЛОГИЧЕСКАЯ АРХИТЕКТУРА И СВОИ МОДЕЛИ (3/3 балла + п. 1.1.3)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("06 · Технологичность (Критерий 2.3.6.4 — 3/3 б.) и вклад по п. 1.1.3", "Собственные ML/NLP-модели в контуре РФ и передача датасетов и весов", "Отказ от зарубежных API", "blue")}
      <div class="slide-body" style="gap:12px;">
        <div class="card" style="padding:12px 16px; flex:none; height:246px;">
          {arch_diagram_svg()}
        </div>

        <div class="grid-4" style="flex:1;">
          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:16px 18px;">
            <div>
              <span class="pill blue">Модель 1 · Диагностика</span>
              <div class="card-title" style="font-size:20px;">Graph-IRT / DKT</div>
              <p class="p-lg" style="font-size:16.5px;">Графовая модель трассировки знаний (PyTorch / LightGBM) по пререквизитам кодификатора ФИПИ.</p>
            </div>
            <div style="border-top:1.5px solid #BFDBFE; padding-top:8px; margin-top:8px; font-size:15.5px; font-weight:800; color:#1D4ED8;">
              Цель: ROC-AUC ≥ 0.82<br/>Точность прогноза: RMSE ≤ 6 б.
            </div>
          </div>

          <div class="card purple-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:16px 18px;">
            <div>
              <span class="pill purple">Модель 2 · Эксперт К1–К12</span>
              <div class="card-title" style="font-size:20px;">LoRA-оценщик ФИПИ</div>
              <p class="p-lg" style="font-size:16.5px;">Дообучение open-weights модели (<b>Qwen2.5 / RuModernBERT</b>) + RAG по эталонным ключам 2-й части.</p>
            </div>
            <div style="border-top:1.5px solid #DDD6FE; padding-top:8px; margin-top:8px; font-size:15.5px; font-weight:800; color:#6D28D9;">
              Цель: QWK ≥ 0.78<br/>(согласие с экспертом ЕГЭ)
            </div>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:16px 18px;">
            <div>
              <span class="pill green">Модель 3 · Билингвальность</span>
              <div class="card-title" style="font-size:20px;">RAG «Русский ↔ Саха»</div>
              <p class="p-lg" style="font-size:16.5px;">Выровненный предметный глоссарий и пояснение сложных формулировок КИМ для национальных школ.</p>
            </div>
            <div style="border-top:1.5px solid #BBF7D0; padding-top:8px; margin-top:8px; font-size:15.5px; font-weight:800; color:#15803D;">
              Локальный инференс в РФ<br/>100% соблюдение ФЗ-152
            </div>
          </div>

          <div class="card gold-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:16px 18px;">
            <div>
              <span class="pill gold">Вклад по п. 1.1.3 и Прил. 1</span>
              <div class="card-title" style="font-size:20px;">Датасеты и веса ИИ</div>
              <p class="p-lg" style="font-size:16.5px;">Очищенный обезличенный датасет ФИПИ, пары «ответ → баллы К1–К12 → разбор» и веса <b>.safetensors</b>.</p>
            </div>
            <div style="border-top:1.5px solid #FDE68A; padding-top:8px; margin-top:8px; font-size:15.5px; font-weight:800; color:#92400E;">
              Передача в Лабораторию ИИ<br/>в форматах JSONL / Parquet
            </div>
          </div>
        </div>
      </div>
      {slide_footer(7)}
    </section>
    """)

    # =========================================================================
    # SLIDE 8: НАУКОЁМКОСТЬ И ИССЛЕДОВАТЕЛЬСКИЙ ВКЛАД (до 3/3 балла + п. 4.1, 4.3)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("07 · Наукоёмкость проекта (Критерий 2.3.6.5) и научные обязательства", "Научная новизна, экспериментальный протокол и публикация с Лабораторией ИИ", "Статья ВАК/Scopus + Конференция", "purple")}
      <div class="slide-body">
        <div class="grid-2" style="flex:1;">
          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill blue" style="align-self:flex-start;">1. Постановка научной задачи</span>
            <div class="card-title">Гибридная трассировка знаний + малоресурсный билингвальный NLP</div>
            <ul class="ul-big">
              <li><b>Пробел в науке:</b> классические модели <b>BKT / IRT</b> игнорируют граф логических связей тем ФИПИ, а большие LLM плохо оценивают строгие критерии К1–К12 на малых выборках.</li>
              <li><b>Наше решение:</b> объединение графа пререквизитов стандартизированного экзамена с калиброванной <b>LoRA-архитектурой</b> и терминологической адаптацией «русский ↔ саха».</li>
            </ul>
          </div>

          <div class="card purple-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill purple" style="align-self:flex-start;">2. Воспроизводимые эксперименты и бейзлайны</span>
            <div class="card-title">Открытый бенчмарк на обезличенных данных пилота</div>
            <ul class="ul-big">
              <li><b>Сравнение моделей:</b> BKT vs классический IRT vs <b>наша Graph-DKT</b> (метрики <code>ROC-AUC</code>, <code>RMSE</code>) и zero-shot LLM vs <b>наша LoRA-ФИПИ</b> (метрика <code>QWK</code>).</li>
              <li><b>Педагогический эффект:</b> замер статистически значимого прироста тестового балла между входной и итоговой диагностикой в школах Координатора.</li>
            </ul>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill green" style="align-self:flex-start;">3. Научное руководство и публикация (п. 4.3)</span>
            <div class="card-title">Научный руководитель (к.н.) + соавторство с Лабораторией ИИ</div>
            <ul class="ul-big">
              <li><b>В команде проекта:</b> <span class="placeholder-tag">[ФИО, кандидат наук, СВФУ / ИРОиПК]</span> — постановка эксперимента и рецензирование методики.</li>
              <li><b>Обязательство за 12 мес.:</b> выход <b>1 научной статьи</b> по тематике проекта в журнале <b>ВАК / WoS / Scopus</b> с обязательным соавторством сотрудника Лаборатории ИИ РС(Я).</li>
            </ul>
          </div>

          <div class="card gold-tint" style="display:flex; flex-direction:column; justify-content:center; padding:22px 26px;">
            <span class="pill gold" style="align-self:flex-start;">4. Конференции и открытое освещение (п. 4.1, 4.3.9.4)</span>
            <div class="card-title">Апробация на федеральном и международном уровне</div>
            <ul class="ul-big">
              <li><b>Выступление с докладом:</b> федеральный/международный форум (<i>«Цифровой Алмаз»</i>, <i>AI Journey</i>, <i>КИИ</i>) в течение 12 месяцев с презентацией архитектуры и метрик пилота.</li>
              <li><b>Медиа-открытость:</b> не менее <b>2 публикаций</b> в СМИ и официальных соцсетях о результатах социального пилота в Якутии.</li>
            </ul>
          </div>
        </div>
      </div>
      {slide_footer(8)}
    </section>
    """)

    # =========================================================================
    # SLIDE 9: МАСШТАБИРУЕМОСТЬ НА 10+ РЕГИОНОВ РФ (2/2 балла)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("08 · Рынок и масштабируемость (Критерий 2.3.6.2 — 2/2 балла)", "Пилот в Якутии и готовое тиражирование на 15+ субъектов РФ", "Потенциал: 10+ регионов РФ (2/2 б.)", "blue")}
      <div class="slide-body">
        <div class="grid-3" style="flex:none;">
          <div class="card blue-tint" style="padding:18px 20px;">
            <span class="pill blue">Пилотный регион · РС(Я)</span>
            <div class="kpi-val blue" style="font-size:40px;">&gt; 21 000 уч./год</div>
            <div class="kpi-lbl" style="font-size:18px;">8 171 в 11 кл. + ~13 000 в 9 кл.</div>
            <p class="kpi-sub">Более <b>600 школ</b> (вкл. арктические и малокомплектные). Потребность в мед- и STEM-кадрах закреплена в Стратегии-2032/2050.</p>
          </div>
          <div class="card green-tint" style="padding:18px 20px;">
            <span class="pill green">Технологическая база масштаба</span>
            <div class="kpi-val green" style="font-size:40px;">89 субъектов РФ</div>
            <div class="kpi-lbl" style="font-size:18px;">Единый стандарт КИМ ФИПИ</div>
            <p class="kpi-sub">Платформа изначально поддерживает мульти-региональность, локальные часовые пояса (<b>UTC+2 … UTC+12</b>) и сменные языковые глоссарии.</p>
          </div>
          <div class="card gold-tint" style="padding:18px 20px;">
            <span class="pill gold">1-я волна масштабирования</span>
            <div class="kpi-val gold" style="font-size:40px;">15+ регионов РФ</div>
            <div class="kpi-lbl" style="font-size:18px;">Билингвальные и северные школы</div>
            <p class="kpi-sub">Тот же социальный запрос: нехватка учителей, дорогие репетиторы, разница во времени с Москвой и национальные школы.</p>
          </div>
        </div>

        <div class="grid-2" style="flex:1;">
          <div class="card" style="display:flex; flex-direction:column; justify-content:center; padding:20px 24px;">
            <span class="pill purple" style="align-self:flex-start;">Кластер А · Национальные республики (билингвальность)</span>
            <div class="card-title">9 субъектов с высокой долей национальных и сельских школ</div>
            <p class="p-lg" style="margin-bottom:10px;">Республика Бурятия, Республика Тыва, Республика Алтай, Республика Татарстан, Республика Башкортостан, Чувашская Республика, Республика Хакасия, Республика Карелия, Республика Коми.</p>
            <p class="p-lg" style="color:#475569; font-size:16.5px;"><b>Механизм адаптации:</b> модульная замена терминологического RAG-словаря без переписывания ядра моделей <code>Graph-IRT</code> и <code>LoRA К1–К12</code>.</p>
          </div>

          <div class="card" style="display:flex; flex-direction:column; justify-content:center; padding:20px 24px;">
            <span class="pill blue" style="align-self:flex-start;">Кластер Б · Арктика, Север и Дальний Восток</span>
            <div class="card-title">6+ субъектов с часовым поясом +4…+9 к МСК и дефицитом кадров</div>
            <p class="p-lg" style="margin-bottom:10px;">Чукотский АО, Ханты-Мансийский АО, Ямало-Ненецкий АО, Камчатский край, Магаданская область, Сахалинская область, Амурская область.</p>
            <p class="p-lg" style="color:#475569; font-size:16.5px;"><b>Механизм адаптации:</b> единый режим Low-Bandwidth и местная сетка расписания после школы без ночных вебинаров по Москве.</p>
          </div>
        </div>
      </div>
      {slide_footer(9)}
    </section>
    """)

    # =========================================================================
    # SLIDE 10: НЕКОММЕРЧЕСКИЙ СТАТУС ГРАНТА И РАЗДЕЛЬНЫЙ УЧЁТ (п. 4.3.3, 6.1)
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("09 · Соответствие п. 4.3.3 и п. 6.1 Соглашения", "Строго некоммерческий грантовый контур и раздельный учёт в ООО «СмартОм»", "100% соблюдение целевого расходования", "green")}
      <div class="slide-body">
        <div class="grid-2" style="flex:1;">
          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 26px;">
            <div>
              <span class="pill green">Контур 1 · Средства гранта и софинансирования (0–12 мес.)</span>
              <div class="card-title" style="font-size:24px;">Социально-научный R&amp;D и бесплатный пилот</div>
              <ul class="ul-big" style="margin-top:10px;">
                <li><b>0 ₽ на коммерцию и платные услуги:</b> средства гранта не расходуются на предпринимательскую деятельность (полное соблюдение п. 4.3.3 Соглашения).</li>
                <li><b>Бесплатный доступ для школ Координатора:</b> все школьники и учителя пилотных школ РС(Я) пользуются ИИ-диагностикой и проверкой 2-й части <b>бесплатно</b>.</li>
                <li><b>На что идут деньги:</b> ФОТ штатных ИИ-инженеров, российские GPU-серверы для обучения, разметка датасетов ФИПИ, командировка на конференцию и публикация ВАК/Scopus.</li>
              </ul>
            </div>
            <div class="card" style="background:#FFFFFF; padding:12px 16px; border-color:#86EFAC;">
              <b style="color:#15803D; font-size:17px;">Раздельный аналитический и бухучёт (п. 4.3.6 и п. 6.1):</b>
              <span style="font-size:16px; color:#1E293B;"> отдельный субсчёт в ООО «СмартОм», безналичные расчёты, обособленный учёт имущества и затрат гранта.</span>
            </div>
          </div>

          <div class="card blue-tint" style="display:flex; flex-direction:column; justify-content:space-between; padding:22px 26px;">
            <div>
              <span class="pill blue">Контур 2 · Устойчивость и социальный эффект после 12 мес.</span>
              <div class="card-title" style="font-size:24px;">Самоподдерживаемость без нагрузки на бюджет</div>
              <ul class="ul-big" style="margin-top:10px;">
                <li><b>Для всех семей РС(Я) — социальное удешевление:</b> бесплатное ИИ-ядро + прямой доступ к репетиторам с торгом ±50 ₽ без агентских комиссий 30–50% снижает ежемесячные расходы семьи <b>в 2–3 раза</b>.</li>
                <li><b>Вне гранта (полностью отдельные финансы):</b> опциональные сервисные модули и инфраструктурные интеграции живут за счёт собственных средств компании, не пересекаясь со сметой гранта.</li>
                <li><b>Региональное масштабирование:</b> отработанная модель готова к включению в муниципальные и региональные образовательные программы РС(Я) и других субъектов РФ.</li>
              </ul>
            </div>
            <div class="card" style="background:#FFFFFF; padding:12px 16px; border-color:#93C5FD;">
              <b style="color:#1D4ED8; font-size:17px;">Итог для Комиссии:</b>
              <span style="font-size:16px; color:#1E293B;"> 100% юридическая чистота по Соглашению, 0 рисков нецелевого использования и устойчивая социальная польза.</span>
            </div>
          </div>
        </div>
      </div>
      {slide_footer(10)}
    </section>
    """)

    # =========================================================================
    # SLIDE 11: ЗАЯВИТЕЛЬ ООО «СМАРТОМ», КОМАНДА (Этап 1 — 9/9) И КООРДИНАТОР
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("10 · Заявитель, ИИ-команда и Координатор (Этап 1 отбора — п. 2.2)", "ООО «СмартОм» (аккредитованная ИТ-компания РС(Я)) и штат ИИ-разработчиков", "Юрлицо резидент РС(Я) · Штат ≥ 4 ИИ", "gold")}
      <div class="slide-body">
        <div class="grid-2" style="flex:1;">
          <div style="display:flex; flex-direction:column; gap:14px;">
            <div class="card gold-tint" style="padding:18px 22px; flex:1; display:flex; flex-direction:column; justify-content:center;">
              <span class="pill gold" style="align-self:flex-start;">Заявитель проекта · п. 2.2.3 &amp; п. 2.2.6</span>
              <div class="card-title" style="font-size:23px;">ООО «СмартОм» (г. Якутск)</div>
              <ul class="ul-big">
                <li><b>Налоговый резидент РС(Я)</b>, государственная ИТ-аккредитация Минцифры РФ, чистая выписка ЕГРЮЛ и отсутствие долгов по налогам.</li>
                <li><b>Софинансирование ≥ 30% (3/3 б.):</b> подтверждается сметой, гарантийным письмом и выпиской со счёта компании.</li>
                <li><b>Реестр российского ПО (до 3 б.):</b> <span class="placeholder-tag">[указать кол-во записей ПО ООО «СмартОм» в Реестре]</span>.</li>
              </ul>
            </div>

            <div class="card green-tint" style="padding:18px 22px; flex:1; display:flex; flex-direction:column; justify-content:center;">
              <span class="pill green" style="align-self:flex-start;">Координатор проекта · п. 1.1.2 &amp; Прил. 1 п. 5</span>
              <div class="card-title" style="font-size:22px;"><span class="placeholder-tag">[Госучреждение / орган власти РС(Я)]</span></div>
              <ul class="ul-big">
                <li>Подписанное <b>письмо-согласие Координатора</b> и участие его представителя в очной защите перед Комиссией.</li>
                <li>Организация <b>безвозмездного пилотного внедрения</b> в школах/на базе Координатора и оценка результата через 12 мес.</li>
              </ul>
            </div>
          </div>

          <div class="card blue-tint" style="padding:20px 24px; display:flex; flex-direction:column; justify-content:space-between;">
            <div>
              <span class="pill blue">Штатные ИИ-специалисты ООО «СмартОм» · п. 2.2.6 (4+ сотр. = 3/3 б.)</span>
              <div class="card-title" style="font-size:23px;">Команда по должностям из Перечня Отборочной комиссии</div>
              <ul class="ul-big" style="margin-top:10px;">
                <li><b>Специалист по машинному обучению (ML Engineer):</b> архитектура и обучение графовой модели <code>Graph-IRT / DKT</code> и прогнозной аналитики.</li>
                <li><b>Инженер NLP (NLP Engineer):</b> дообучение open-weights <code>LoRA</code>-оценщика К1–К12 и билингвального RAG «Русский ↔ Саха».</li>
                <li><b>Data Scientist / Data-аналитик:</b> очистка, обезличивание (ФЗ-152), формирование Data Card и контроль метрик <code>ROC-AUC / QWK</code>.</li>
                <li><b>Промпт-инженер и методист ФИПИ:</b> калибровка критериальных эталонов и сценариев подсказок без галлюцинаций.</li>
                <li><b>Научный руководитель <span class="placeholder-tag">[ФИО, к.н.]</span>:</b> научное руководство, эксперименты и подготовка статьи ВАК / Scopus с Лабораторией ИИ.</li>
              </ul>
            </div>
            <div class="card" style="background:#FFFFFF; padding:10px 14px; border-color:#93C5FD;">
              <b style="color:#1D4ED8; font-size:15.5px;">Подтверждение (п. 2.2.5):</b> <span style="font-size:15.5px; color:#1E293B;">реальное штатное расписание, справка и трудовые договоры ООО «СмартОм» (готово к финальной проверке по п. 4.2).</span>
            </div>
          </div>
        </div>
      </div>
      {slide_footer(11)}
    </section>
    """)

    # =========================================================================
    # SLIDE 12: ДОРОЖНАЯ КАРТА 12 МЕС., БЮДЖЕТ И 7 KPI ПРИЛОЖЕНИЯ № 1
    # =========================================================================
    slides.append(f"""
    <section class="slide">
      {slide_header("11 · План реализации (12 мес.), бюджет и 7 обязательных KPI", "Дорожная карта выполнения всех показателей Приложения № 1 на 100%", "Срок реализации: 12 месяцев", "green")}
      <div class="slide-body" style="gap:14px;">
        <div class="grid-4" style="flex:none;">
          <div class="card blue-tint" style="padding:14px 16px;">
            <span class="pill blue">Q1 · Мес. 1–3</span>
            <div class="card-title" style="font-size:19px;">Датасет и старт пилота</div>
            <p class="p-lg" style="font-size:16px;">Сборка и очистка датасета ФИПИ, разметка К1–К12, запуск базового МРП в школах Координатора.</p>
          </div>
          <div class="card purple-tint" style="padding:14px 16px;">
            <span class="pill purple">Q2 · Мес. 4–6</span>
            <div class="card-title" style="font-size:19px;">Обучение своих моделей</div>
            <p class="p-lg" style="font-size:16px;">Обучение <code>Graph-IRT/DKT</code>, дообучение <code>LoRA</code> К1–К12 и интеграция билингвального модуля Рус ↔ Саха.</p>
          </div>
          <div class="card gold-tint" style="padding:14px 16px;">
            <span class="pill gold">Q3 · Мес. 7–9</span>
            <div class="card-title" style="font-size:19px;">Замеры и конференция</div>
            <p class="p-lg" style="font-size:16px;">Полевой пилот в улусах, бенчмарк прироста баллов, доклад на федеральной конференции и ≥ 2 СМИ.</p>
          </div>
          <div class="card green-tint" style="padding:14px 16px;">
            <span class="pill green">Q4 · Мес. 10–12</span>
            <div class="card-title" style="font-size:19px;">Передача активов и статья</div>
            <p class="p-lg" style="font-size:16px;">Статья ВАК/Scopus с Лабораторией ИИ, сдача датасетов + весов и защита пилота перед Комиссией.</p>
          </div>
        </div>

        <div class="grid-2" style="flex:1;">
          <div class="card" style="display:flex; flex-direction:column; justify-content:space-between; padding:18px 22px;">
            <div>
              <span class="pill gold">Финансовая структура · Смета проекта</span>
              <div class="card-title" style="font-size:22px;">Софинансирование <span class="placeholder-tag">[Сумма гранта ₽]</span></div>
              <ul class="ul-big" style="margin-top:8px;">
                <li><b>Средства Гранта (~70%):</b> ФОТ штатной ИИ-команды (ML/NLP/Data), аренда российских GPU для обучения, экспертная разметка КИМ ФИПИ, оргвзнос/командировка на конференцию.</li>
                <li><b>Софинансирование ООО «СмартОм» (≥ 30%):</b> подтверждено сметой, гарантийным письмом и выпиской с расчётного счёта (<b>3/3 балла</b> на Этапе 1).</li>
                <li><b>Ограничения п. 4.3.3 соблюдены:</b> 0 ₽ на коммерцию, зарубежную валюту, рекламу коммерческих услуг или закупку непрофильных активов.</li>
              </ul>
            </div>
            <div class="card blue-tint" style="padding:10px 14px;">
              <b style="color:#1D4ED8; font-size:16px;">Готовы к пилоту в Якутии:</b> <span style="font-size:16px; color:#1E293B;">веб-платформа уже работает в продакшене — грант ускоряет вывод собственных ИИ-моделей в школы.</span>
            </div>
          </div>

          <div class="card green-tint" style="display:flex; flex-direction:column; justify-content:center; padding:18px 22px;">
            <span class="pill green" style="align-self:flex-start;">Итоговые показатели Соглашения (Приложение № 1 · 100%)</span>
            <div class="card-title" style="font-size:22px;">Все 7 обязательных результатов за 12 месяцев</div>
            <ul class="ul-big" style="margin-top:8px;">
              <li><b>1. Целевое использование средств гранта:</b> 100% на R&amp;D и пилот с раздельным учётом.</li>
              <li><b>2. Минимальный жизнеспособный продукт (МРП):</b> 100% работающая ИИ-система (без чужих API).</li>
              <li><b>3. Участие в конференции:</b> 1 доклад федерального / международного уровня.</li>
              <li><b>4. Научная публикация:</b> 1 статья (ВАК / WoS / Scopus) в соавторстве с сотрудником Лаборатории ИИ.</li>
              <li><b>5. Пилотное внедрение:</b> у Координатора проекта с положительной оценкой Комиссии.</li>
              <li><b>6. Очищенные и обработанные датасеты:</b> 100% передача в Лабораторию ИИ РС(Я).</li>
              <li><b>7. Архитектура и веса моделей:</b> 100% передача в Лабораторию ИИ (+ ≥ 2 публикации в СМИ).</li>
            </ul>
          </div>
        </div>
      </div>
      {slide_footer(12)}
    </section>
    """)

    return "\n".join(slides)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for img in [LENA_IMG, SCREENS / "d_stu_quiz.png", SCREENS / "d_stu_home.png", SCREENS / "d_stu_essay.png", SCREENS / "d_stu_market.png"]:
        assert img.exists(), f"Missing image asset: {img}"
    body = build_slides()
    count = len(body.split('class="slide"')) - 1
    assert count == TOTAL_SLIDES, f"Expected {TOTAL_SLIDES} slides, got {count}"
    html = (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8"/>'
        '<title>Вектор ИИ — Грантовая презентация для Лаборатории ИИ РС(Я) (ООО «СмартОм»)</title>'
        f'<style>{CSS}</style></head><body>'
        + body
        + "</body></html>"
    )
    OUT_HTML.write_text(html, encoding="utf-8")
    print("GRANT_PITCH_HTML_OK", OUT_HTML, OUT_HTML.stat().st_size, "slides=", count)


if __name__ == "__main__":
    main()
