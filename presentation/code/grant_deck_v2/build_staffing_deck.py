#!/usr/bin/env python3
"""Build the Vektor Staffing Schedule presentation (staffing_deck.html)."""

from pathlib import Path

DIR = Path(
    "/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/grant_deck_v2"
)
OUT_HTML = DIR / "staffing_deck.html"
TOTAL_SLIDES = 2

STAR6_PATH = (
    "M32.00 4.40C33.25 4.40 35.57 16.51 39.60 18.84C43.63 21.16 55.28 17.12 55.90 18.20"
    "C56.53 19.28 47.20 27.35 47.20 32.00C47.20 36.65 56.53 44.72 55.90 45.80"
    "C55.28 46.88 43.63 42.84 39.60 45.16C35.57 47.49 33.25 59.60 32.00 59.60"
    "C30.75 59.60 28.43 47.49 24.40 45.16C20.37 42.84 8.72 46.88 8.10 45.80"
    "C7.47 44.72 16.80 36.65 16.80 32.00C16.80 27.35 7.47 19.28 8.10 18.20"
    "C8.72 17.12 20.37 21.16 24.40 18.84C28.43 16.51 30.75 4.40 32.00 4.40Z"
)


def vektor_new_star_svg(size: int = 44, uid: str = "hdr", tile: bool = True) -> str:
    rect_html = (
        '<rect x=".5" y=".5" width="63" height="63" rx="15.5" fill="#ffffff" stroke="#e4e6ec"/>'
        if tile
        else ""
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 64 64" fill="none">'
        "<defs>"
        f'<linearGradient id="v-{uid}-base" gradientUnits="userSpaceOnUse" x1="8" y1="12" x2="58" y2="52">'
        '<stop offset="0%" stop-color="#4285f4"/>'
        '<stop offset="56%" stop-color="#2b7fff"/>'
        '<stop offset="100%" stop-color="#669df6"/>'
        "</linearGradient>"
        f'<radialGradient id="v-{uid}-red" gradientUnits="userSpaceOnUse" cx="16" cy="15" r="30">'
        '<stop offset="0%" stop-color="#ff5252" stop-opacity="1"/>'
        '<stop offset="46%" stop-color="#ea4335" stop-opacity=".92"/>'
        '<stop offset="100%" stop-color="#ea4335" stop-opacity="0"/>'
        "</radialGradient>"
        f'<radialGradient id="v-{uid}-amber" gradientUnits="userSpaceOnUse" cx="13" cy="47" r="29">'
        '<stop offset="0%" stop-color="#fbbc04" stop-opacity="1"/>'
        '<stop offset="48%" stop-color="#f9ab00" stop-opacity=".88"/>'
        '<stop offset="100%" stop-color="#fbbc04" stop-opacity="0"/>'
        "</radialGradient>"
        f'<radialGradient id="v-{uid}-green" gradientUnits="userSpaceOnUse" cx="32" cy="59" r="26">'
        '<stop offset="0%" stop-color="#34a853" stop-opacity=".96"/>'
        '<stop offset="44%" stop-color="#22c55e" stop-opacity=".68"/>'
        '<stop offset="100%" stop-color="#34a853" stop-opacity="0"/>'
        "</radialGradient>"
        "</defs>"
        f"{rect_html}"
        f'<path d="{STAR6_PATH}" fill="url(#v-{uid}-base)"/>'
        f'<path d="{STAR6_PATH}" fill="url(#v-{uid}-red)"/>'
        f'<path d="{STAR6_PATH}" fill="url(#v-{uid}-amber)"/>'
        f'<path d="{STAR6_PATH}" fill="url(#v-{uid}-green)"/>'
        "</svg>"
    )


def brand_lockup_new_html() -> str:
    return (
        '<div class="brand-lockup">'
        f"{vektor_new_star_svg(44, 'hdr', tile=True)}"
        '<span class="brand-name">Вектор</span>'
        "</div>"
    )


CSS = """
@page {
  size: 16in 10in;
  margin: 0;
}
* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}
html, body {
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", "Segoe UI", sans-serif;
  background: #F7F8FA;
  color: #141517;
  -webkit-print-color-adjust: exact !important;
  print-color-adjust: exact !important;
  font-feature-settings: "cv02", "cv03", "cv04";
}
.slide {
  width: 16in;
  height: 10in;
  padding: 36px 56px 26px 56px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  overflow: hidden;
  page-break-after: always;
  background:
    radial-gradient(880px 640px at 84% 50%, rgba(0, 112, 255, 0.11), transparent 65%),
    radial-gradient(640px 520px at 78% 76%, rgba(52, 168, 83, 0.08), transparent 62%),
    radial-gradient(600px 420px at 14% 18%, rgba(22, 163, 74, 0.05), transparent 60%),
    #F7F8FA;
}
.slide:last-child {
  page-break-after: auto;
}
.top-bar {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  position: relative;
  z-index: 2;
}
.brand-lockup {
  display: flex;
  align-items: center;
  gap: 13px;
}
.brand-lockup svg {
  display: block;
  box-shadow: 0 6px 16px -6px rgba(20, 21, 23, 0.14);
  border-radius: 11px;
}
.brand-name {
  font-size: 27px;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
  line-height: 1;
}
.slide-ftr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 10px;
  border-top: 1px solid #E5E7EB;
  font-size: 13px;
  font-weight: 600;
  color: #6B7280;
}
.slide-ftr-num {
  font-variant-numeric: tabular-nums;
  font-weight: 700;
  color: #141517;
}

/* Slide 01 · Staffing Schedule Header & Table */
.st1-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  margin-top: 12px;
}
.st1-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 14px;
  border-radius: 999px;
  background: rgba(0, 112, 255, 0.08);
  border: 1px solid rgba(0, 112, 255, 0.22);
  color: #0058CC;
  font-size: 13px;
  font-weight: 700;
}
.st1-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #0070FF;
}
.st1-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.st1-h1-accent {
  color: #0070FF;
}
.st1-sub {
  font-size: 15.8px;
  line-height: 1.36;
  color: #4B5563;
  font-weight: 500;
}
.st1-sub strong {
  color: #141517;
  font-weight: 700;
}

.st1-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  min-height: 0;
  margin: 12px 0 10px 0;
  font-variant-numeric: tabular-nums;
}
.st1-table-card {
  flex: 1;
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: 0 8px 24px -10px rgba(15, 23, 42, 0.07);
}
.st1-tbl {
  width: 100%;
  height: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 12.6px;
}
.st1-tbl th {
  padding: 12px 11px;
  text-align: left;
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: #4B5563;
  background: #F9FAFB;
  border-bottom: 1px solid #E5E7EB;
  line-height: 1.25;
}
.st1-tbl th.num, .st1-tbl td.num {
  text-align: center;
}
.st1-tbl th.amt, .st1-tbl td.amt {
  text-align: right;
  padding-right: 16px;
}
.st1-tbl th.is-amt {
  background: #EFF6FF;
  color: #0058CC;
}
.st1-tbl td {
  padding: 11px 11px;
  vertical-align: middle;
  color: #374151;
  font-weight: 500;
  border-bottom: 1px solid #F1F5F9;
  line-height: 1.32;
}
.st1-tbl tr.is-lead td {
  background: linear-gradient(90deg, rgba(0, 112, 255, 0.055), rgba(0, 112, 255, 0.015));
}
.st1-idx {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 7px;
  background: #F3F4F6;
  color: #374151;
  font-size: 11.5px;
  font-weight: 800;
}
.st1-tbl tr.is-lead .st1-idx {
  background: #0070FF;
  color: #FFFFFF;
}
.st1-dept {
  font-size: 12.4px;
  font-weight: 700;
  color: #4B5563;
}
.st1-role {
  font-size: 13.2px;
  font-weight: 800;
  color: #141517;
  line-height: 1.24;
}
.st1-role-sub {
  display: block;
  margin-top: 2px;
  font-size: 11px;
  font-weight: 700;
  color: #0058CC;
}
.st1-role-sub.is-muted {
  color: #6B7280;
  font-weight: 600;
}
.st1-fte {
  font-size: 13.5px;
  font-weight: 800;
  color: #141517;
}
.st1-fte-sub {
  display: block;
  margin-top: 2px;
  font-size: 10.8px;
  font-weight: 600;
  color: #6B7280;
}
.st1-sched {
  font-size: 12.4px;
  font-weight: 800;
  color: #15803D;
}
.st1-sched-sub {
  display: block;
  margin-top: 2px;
  font-size: 11px;
  font-weight: 600;
  color: #4B5563;
}
.st1-amt-val {
  font-size: 13.8px;
  font-weight: 900;
  color: #141517;
  white-space: nowrap;
}
.st1-tbl tr.is-lead .st1-amt-val {
  color: #0058CC;
}
.st1-amt-sub {
  display: block;
  margin-top: 2px;
  font-size: 10.8px;
  font-weight: 600;
  color: #6B7280;
}
.st1-tbl td.is-pool {
  background: #F8FAFC;
  border-left: 1px solid #E5E7EB;
  vertical-align: middle;
  text-align: right;
  padding-right: 16px;
}
.st1-pool-pill {
  display: inline-block;
  margin-top: 6px;
  padding: 3px 8px;
  border-radius: 999px;
  background: #ECFDF5;
  color: #15803D;
  font-size: 10.5px;
  font-weight: 800;
}
.st1-tbl tr.is-tot td {
  background: #0B0E14;
  color: #F9FAFB;
  font-weight: 800;
  border-bottom: none;
  padding: 13px 11px;
}
.st1-tbl tr.is-tot td.amt {
  background: #0070FF;
  color: #FFFFFF;
  font-size: 15px;
  font-weight: 900;
}
.st1-tbl tr.is-tot td.is-green {
  color: #4ADE80;
}
.st1-note {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 14px;
  padding: 10px 16px;
  font-size: 12.4px;
  line-height: 1.38;
  color: #1E293B;
  font-weight: 500;
}
.st1-note strong {
  color: #0055CC;
  font-weight: 800;
}

/* Slide 02 · Hybrid Work Schedule (09:00-18:00), Lenina 1/514 & Requisites */
.st2-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
  min-height: 0;
  margin: 12px 0 10px 0;
  font-variant-numeric: tabular-nums;
}
.st2-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
}
.st2-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 14px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.09);
  border: 1px solid rgba(22, 163, 74, 0.24);
  color: #15803D;
  font-size: 13px;
  font-weight: 700;
}
.st2-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #16A34A;
}
.st2-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.st2-h1-accent {
  color: #0070FF;
}
.st2-sub {
  font-size: 15.8px;
  line-height: 1.36;
  color: #4B5563;
  font-weight: 500;
}
.st2-sub strong {
  color: #141517;
  font-weight: 700;
}
.st2-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.16fr 0.84fr;
  gap: 24px;
  align-items: stretch;
  min-height: 0;
}
.st2-left {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  min-height: 0;
}
.st2-week-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 13px;
  box-shadow: 0 6px 20px -10px rgba(15, 23, 42, 0.07);
}
.st2-week-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.st2-week-title {
  font-size: 14px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: #374151;
}
.st2-week-badge {
  padding: 4px 12px;
  border-radius: 999px;
  background: #EFF6FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  color: #0058CC;
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
}
.st2-modes {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.st2-mode-box {
  border-radius: 16px;
  padding: 14px 16px;
  border: 1.5px solid rgba(0, 112, 255, 0.30);
  background: linear-gradient(180deg, rgba(0, 112, 255, 0.065), #FFFFFF 70%);
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.st2-mode-box.is-remote {
  border-color: rgba(22, 163, 74, 0.28);
  background: linear-gradient(180deg, rgba(22, 163, 74, 0.055), #FFFFFF 70%);
}
.st2-mode-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.st2-mode-tag {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 800;
  background: #0070FF;
  color: #FFFFFF;
}
.st2-mode-box.is-remote .st2-mode-tag {
  background: #16A34A;
}
.st2-mode-time {
  font-size: 12.5px;
  font-weight: 800;
  color: #141517;
}
.st2-mode-title {
  font-size: 15.5px;
  font-weight: 900;
  color: #141517;
  line-height: 1.22;
}
.st2-mode-desc {
  font-size: 12.6px;
  line-height: 1.38;
  color: #4B5563;
  font-weight: 500;
}
.st2-week-strip {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 8px;
}
.st2-wday {
  background: #F9FAFB;
  border: 1px solid #E5E7EB;
  border-radius: 12px;
  padding: 9px 10px;
  text-align: center;
}
.st2-wday-name {
  font-size: 13.5px;
  font-weight: 900;
  color: #141517;
}
.st2-wday-hrs {
  margin-top: 2px;
  font-size: 11.5px;
  font-weight: 700;
  color: #0058CC;
}
.st2-wday-sub {
  margin-top: 2px;
  font-size: 10.5px;
  font-weight: 600;
  color: #6B7280;
}

.st2-cards {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  min-height: 0;
}
.st2-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 18px;
  padding: 15px 16px 13px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 9px;
  box-shadow: 0 5px 16px -10px rgba(15, 23, 42, 0.06);
}
.st2-card.is-accent {
  border-color: rgba(0, 112, 255, 0.30);
  background: linear-gradient(180deg, rgba(0, 112, 255, 0.045), #FFFFFF 55%);
}
.st2-card-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.st2-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.st2-num {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: #F4F5F7;
  color: #0070FF;
  font-size: 13px;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.st2-card.is-accent .st2-num {
  background: #0070FF;
  color: #FFFFFF;
}
.st2-chip {
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 800;
  background: #ECFDF5;
  color: #15803D;
}
.st2-chip.is-blue { background: #EFF6FF; color: #0058CC; }
.st2-chip.is-gold { background: rgba(197, 155, 95, 0.16); color: #8A6220; }
.st2-card-title {
  font-size: 16px;
  font-weight: 800;
  color: #141517;
  letter-spacing: -0.015em;
  line-height: 1.22;
}
.st2-card-text {
  font-size: 13px;
  line-height: 1.4;
  color: #4B5563;
  font-weight: 500;
}
.st2-card-text strong {
  color: #141517;
  font-weight: 700;
}
.st2-card-foot {
  padding-top: 8px;
  border-top: 1px solid #F1F5F9;
  font-size: 11.8px;
  font-weight: 800;
  color: #15803D;
}
.st2-card-foot.is-blue { color: #0058CC; }
.st2-card-foot.is-gold { color: #8A6220; }

/* Right Dark OLED Panel on Slide 02 */
.st2-right {
  background:
    radial-gradient(480px 320px at 88% 10%, rgba(0, 112, 255, 0.18), transparent 62%),
    radial-gradient(420px 300px at 14% 92%, rgba(22, 163, 74, 0.14), transparent 60%),
    #0B0E14;
  border-radius: 24px;
  padding: 20px 22px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
}
.st2-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.st2-panel-title {
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.st2-it-pill {
  padding: 4px 11px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(34, 197, 94, 0.42);
  color: #4ADE80;
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
}
.st2-office-box {
  background: rgba(0, 112, 255, 0.14);
  border: 1px solid rgba(96, 165, 250, 0.36);
  border-radius: 16px;
  padding: 13px 15px;
}
.st2-office-eye {
  font-size: 10.8px;
  font-weight: 800;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: #93C5FD;
}
.st2-office-addr {
  margin-top: 4px;
  font-size: 18px;
  font-weight: 900;
  color: #FFFFFF;
  line-height: 1.22;
}
.st2-office-sub {
  margin-top: 4px;
  font-size: 12px;
  font-weight: 600;
  color: #DBEAFE;
}
.st2-req-list {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  padding: 12px 15px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.st2-req-row {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-bottom: 7px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.st2-req-row:last-child {
  padding-bottom: 0;
  border-bottom: none;
}
.st2-req-lbl {
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #9CA3AF;
}
.st2-req-val {
  font-size: 12.6px;
  font-weight: 700;
  color: #F3F4F6;
  line-height: 1.3;
}
.st2-hybrid-note {
  background: rgba(22, 163, 74, 0.12);
  border: 1px solid rgba(34, 197, 94, 0.36);
  border-radius: 16px;
  padding: 13px 15px;
  font-size: 12.4px;
  line-height: 1.4;
  color: #E5E7EB;
  font-weight: 500;
}
.st2-hybrid-note strong {
  color: #4ADE80;
  font-weight: 800;
}
"""


def slide_01() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="st1-hdr">
    <div class="st1-pill">
      <span class="st1-pill-dot"></span>
      <span>Штатное расписание №&nbsp;1-В / 2026 · ООО «СмартОм» · ИНН&nbsp;1400005750</span>
    </div>
    <h1 class="st1-h1">
      Штатное расписание <span class="st1-h1-accent">проектной команды</span>
    </h1>
    <p class="st1-sub">
      <strong>6&nbsp;штатных позиций</strong> (1&nbsp;руководитель-разработчик + 5&nbsp;экспертов ООО «СмартОм»); <span style="white-space:nowrap;">гибрид 09:00–18:00</span> (любые <span style="white-space:nowrap;">1–2&nbsp;офисных дня</span>: г.&nbsp;Якутск, пр.&nbsp;Ленина, д.&nbsp;1, каб.&nbsp;514).
    </p>
  </div>

  <div class="st1-body">
    <section class="st1-table-card">
      <table class="st1-tbl">
        <thead>
          <tr>
            <th class="num" style="width:4.5%;">№</th>
            <th style="width:14.5%;">Подразделение</th>
            <th style="width:22.5%;">Должность</th>
            <th class="num" style="width:9.5%;">Участие</th>
            <th style="width:17.5%;">График и локация</th>
            <th style="width:18%;">Функции в проекте «Вектор»</th>
            <th class="amt is-amt" style="width:13.5%;">ФОТ (12&nbsp;мес.)</th>
          </tr>
        </thead>
        <tbody>
          <tr class="is-lead">
            <td class="num"><span class="st1-idx">1</span></td>
            <td><span class="st1-dept">Отдел ИИ и разработки</span></td>
            <td>
              <div class="st1-role">Руководитель проекта — ведущий Full-Stack и AI-разработчик</div>
              <span class="st1-role-sub">постоянная ставка в проекте</span>
            </td>
            <td class="num">
              <div class="st1-fte">1,0&nbsp;ст.</div>
              <span class="st1-fte-sub">постоянно</span>
            </td>
            <td>
              <div class="st1-sched">Гибрид · 09:00–18:00</div>
              <span class="st1-sched-sub">1–2&nbsp;дн. офис: Ленина,&nbsp;1, к.&nbsp;514</span>
            </td>
            <td>Архитектура, ядро FastAPI/SPA, Big Data-оркестратор, ИИ-тренажёр, релиз за 60&nbsp;дней</td>
            <td class="amt">
              <div class="st1-amt-val">900&nbsp;000&nbsp;₽</div>
              <span class="st1-amt-sub">75&nbsp;000&nbsp;₽/мес</span>
            </td>
          </tr>

          <tr>
            <td class="num"><span class="st1-idx">2</span></td>
            <td><span class="st1-dept">Лаборатория данных</span></td>
            <td>
              <div class="st1-role">Data Scientist (DS-эксперт)</div>
              <span class="st1-role-sub is-muted">штатный эксперт ООО «СмартОм»</span>
            </td>
            <td class="num">
              <div class="st1-fte">Эксперт</div>
              <span class="st1-fte-sub">по этапам</span>
            </td>
            <td>
              <div class="st1-sched">Гибрид · 09:00–18:00</div>
              <span class="st1-sched-sub">1–2&nbsp;дн. офис: Ленина,&nbsp;1, к.&nbsp;514</span>
            </td>
            <td>Аудит Medallion-датасета, валидация метрик F1/MAE/UCB1, научная статья</td>
            <td class="is-pool" rowspan="5">
              <div class="st1-amt-val">200&nbsp;000&nbsp;₽</div>
              <span class="st1-amt-sub">общий пул на 5&nbsp;экспертов</span>
              <span class="st1-pool-pill">аудит по этапам</span>
            </td>
          </tr>

          <tr>
            <td class="num"><span class="st1-idx">3</span></td>
            <td><span class="st1-dept">Лаборатория данных</span></td>
            <td>
              <div class="st1-role">ML / NLP-инженер</div>
              <span class="st1-role-sub is-muted">штатный эксперт ООО «СмартОм»</span>
            </td>
            <td class="num">
              <div class="st1-fte">Эксперт</div>
              <span class="st1-fte-sub">по этапам</span>
            </td>
            <td>
              <div class="st1-sched">Гибрид · 09:00–18:00</div>
              <span class="st1-sched-sub">1–2&nbsp;дн. офис: Ленина,&nbsp;1, к.&nbsp;514</span>
            </td>
            <td>Аудит ИИ-каскада, RAG&nbsp;pgvector, QLoRA-дообучение, контроль галлюцинаций</td>
          </tr>

          <tr>
            <td class="num"><span class="st1-idx">4</span></td>
            <td><span class="st1-dept">Инфраструктура и ИБ</span></td>
            <td>
              <div class="st1-role">DevOps / инженер по информационной безопасности</div>
              <span class="st1-role-sub is-muted">штатный эксперт ООО «СмартОм»</span>
            </td>
            <td class="num">
              <div class="st1-fte">Эксперт</div>
              <span class="st1-fte-sub">по этапам</span>
            </td>
            <td>
              <div class="st1-sched">Гибрид · 09:00–18:00</div>
              <span class="st1-sched-sub">1–2&nbsp;дн. офис: Ленина,&nbsp;1, к.&nbsp;514</span>
            </td>
            <td>Кластер Kafka/Redis/PG в ЦОД РФ, Docker-контейнеры, бэкапы, 152-ФЗ</td>
          </tr>

          <tr>
            <td class="num"><span class="st1-idx">5</span></td>
            <td><span class="st1-dept">Контроль качества</span></td>
            <td>
              <div class="st1-role">QA-инженер (обеспечение качества)</div>
              <span class="st1-role-sub is-muted">штатный эксперт ООО «СмартОм»</span>
            </td>
            <td class="num">
              <div class="st1-fte">Эксперт</div>
              <span class="st1-fte-sub">по этапам</span>
            </td>
            <td>
              <div class="st1-sched">Гибрид · 09:00–18:00</div>
              <span class="st1-sched-sub">1–2&nbsp;дн. офис: Ленина,&nbsp;1, к.&nbsp;514</span>
            </td>
            <td>Нагрузка 1&nbsp;млн+ событий/сутки, автотесты, проверка 3G и платежей СБП</td>
          </tr>

          <tr>
            <td class="num"><span class="st1-idx">6</span></td>
            <td><span class="st1-dept">Администрация</span></td>
            <td>
              <div class="st1-role">Куратор грантового сопровождения и РИД</div>
              <span class="st1-role-sub is-muted">штатный эксперт ООО «СмартОм»</span>
            </td>
            <td class="num">
              <div class="st1-fte">Эксперт</div>
              <span class="st1-fte-sub">по этапам</span>
            </td>
            <td>
              <div class="st1-sched">Гибрид · 09:00–18:00</div>
              <span class="st1-sched-sub">1–2&nbsp;дн. офис: Ленина,&nbsp;1, к.&nbsp;514</span>
            </td>
            <td>Раздельный грантовый учёт, пилоты со школами РС(Я), регистрация РИД</td>
          </tr>

          <tr class="is-tot">
            <td colspan="3">ИТОГО ПО ШТАТНОМУ РАСПИСАНИЮ (ПРОЕКТ «ВЕКТОР»)</td>
            <td class="num">1&nbsp;ст. + 5&nbsp;эксп.</td>
            <td class="is-green">5-дневка · 09:00–18:00<span style="display:block;font-size:11px;font-weight:700;color:#86EFAC;margin-top:2px;">40&nbsp;ч/нед · гибрид (к.&nbsp;514)</span></td>
            <td>100% соответствие смете гранта (12&nbsp;мес.)</td>
            <td class="amt">1&nbsp;100&nbsp;000&nbsp;₽</td>
          </tr>
        </tbody>
      </table>
    </section>

    <div class="st1-note">
      <strong>Примечание к смете:</strong> фонд оплаты труда по грантовому проекту на 12&nbsp;месяцев составляет <strong>1&nbsp;100&nbsp;000&nbsp;₽</strong> (900&nbsp;000&nbsp;₽ — руководитель и ведущий разработчик; 200&nbsp;000&nbsp;₽ — поэтапная экспертиза и ML/DS/DevOps/QA-аудит 5&nbsp;штатных специалистов ООО «СмартОм»), включая НДФЛ и страховые взносы по льготному тарифу аккредитованной ИТ-компании.
    </div>
  </div>

  <footer class="slide-ftr">
    <span>ООО «СмартОм» · Штатное расписание №&nbsp;1-В / 2026 (проект «Вектор»)</span>
    <span class="slide-ftr-num">Слайд 01</span>
  </footer>
</section>
"""


def slide_02() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="st2-body">
    <div class="st2-hdr">
      <div class="st2-pill">
        <span class="st2-pill-dot"></span>
        <span>Режим труда и рабочее пространство · IT-парк «Якутск»</span>
      </div>
      <h1 class="st2-h1">
        Гибридный график 09:00–18:00 и&nbsp;<span class="st2-h1-accent">офис команды</span>
      </h1>
      <p class="st2-sub">
        Пятидневная рабочая неделя по времени Якутска (<strong>МСК+6</strong>, 40&nbsp;ч/нед по ТК РФ) с <strong>1–2&nbsp;очными офисными днями</strong> в кабинете&nbsp;514 (пр.&nbsp;Ленина, д.&nbsp;1).
      </p>
    </div>

    <main class="st2-grid">
      <div class="st2-left">
        <section class="st2-week-card">
          <div class="st2-week-top">
            <span class="st2-week-title">Гибкий гибридный ритм · 09:00–18:00 (Пн–Пт)</span>
            <span class="st2-week-badge">Любые 1–2&nbsp;офисных дня в неделю · каб.&nbsp;514</span>
          </div>

          <div class="st2-modes">
            <article class="st2-mode-box">
              <div class="st2-mode-top">
                <span class="st2-mode-tag">1–2&nbsp;дня / нед · Офис</span>
                <span class="st2-mode-time">09:00–18:00</span>
              </div>
              <h2 class="st2-mode-title">пр.&nbsp;Ленина, д.&nbsp;1, каб.&nbsp;514</h2>
              <p class="st2-mode-desc">
                Любые 1–2&nbsp;рабочих дня по текущему спринту: очные сессии с DS/ML/DevOps/QA-экспертами ООО «СмартОм», ревью моделей и встречи с партнёрами.
              </p>
            </article>

            <article class="st2-mode-box is-remote">
              <div class="st2-mode-top">
                <span class="st2-mode-tag">3–4&nbsp;дня / нед · Удалённо</span>
                <span class="st2-mode-time">09:00–18:00</span>
              </div>
              <h2 class="st2-mode-title">Deep Work · разработка</h2>
              <p class="st2-mode-desc">
                Сфокусированная разработка ядра FastAPI/SPA, пайплайнов Kafka/Polars, ИИ-тренажёра и прогон автотестов pytest/Node в едином часовом поясе МСК+6.
              </p>
            </article>
          </div>

          <div class="st2-week-strip">
            <div class="st2-wday">
              <div class="st2-wday-name">Пн</div>
              <div class="st2-wday-hrs">09:00–18:00</div>
              <div class="st2-wday-sub">гибрид (офис / удал.)</div>
            </div>
            <div class="st2-wday">
              <div class="st2-wday-name">Вт</div>
              <div class="st2-wday-hrs">09:00–18:00</div>
              <div class="st2-wday-sub">гибрид (офис / удал.)</div>
            </div>
            <div class="st2-wday">
              <div class="st2-wday-name">Ср</div>
              <div class="st2-wday-hrs">09:00–18:00</div>
              <div class="st2-wday-sub">гибрид (офис / удал.)</div>
            </div>
            <div class="st2-wday">
              <div class="st2-wday-name">Чт</div>
              <div class="st2-wday-hrs">09:00–18:00</div>
              <div class="st2-wday-sub">гибрид (офис / удал.)</div>
            </div>
            <div class="st2-wday">
              <div class="st2-wday-name">Пт</div>
              <div class="st2-wday-hrs">09:00–18:00</div>
              <div class="st2-wday-sub">гибрид (офис / удал.)</div>
            </div>
          </div>
        </section>

        <div class="st2-cards">
          <article class="st2-card">
            <div class="st2-card-head">
              <div class="st2-card-top">
                <span class="st2-num">01</span>
                <span class="st2-chip">ТК РФ</span>
              </div>
              <div>
                <h2 class="st2-card-title">График 09:00–18:00</h2>
                <p class="st2-card-text" style="margin-top:6px;">
                  Пятидневная неделя <strong>Пн–Пт</strong>, обеденный перерыв 13:00–14:00, работа в едином часовом поясе Якутска (МСК+6).
                </p>
              </div>
            </div>
            <div class="st2-card-foot">40&nbsp;часов/нед · табельный учёт</div>
          </article>

          <article class="st2-card is-accent">
            <div class="st2-card-head">
              <div class="st2-card-top">
                <span class="st2-num">02</span>
                <span class="st2-chip is-blue">Гибкий гибрид</span>
              </div>
              <div>
                <h2 class="st2-card-title">1–2&nbsp;офисных дня в неделю</h2>
                <p class="st2-card-text" style="margin-top:6px;">
                  Любые <strong>1–2&nbsp;дня с Пн по Пт</strong> по задачам спринта руководитель и эксперты работают очно на <strong>пр.&nbsp;Ленина,&nbsp;1 (к.&nbsp;514)</strong>.
                </p>
              </div>
            </div>
            <div class="st2-card-foot is-blue">Без жёсткой привязки ко дню</div>
          </article>

          <article class="st2-card">
            <div class="st2-card-head">
              <div class="st2-card-top">
                <span class="st2-num">03</span>
                <span class="st2-chip is-gold">Инфраструктура</span>
              </div>
              <div>
                <h2 class="st2-card-title">Рабочие места в IT-парке</h2>
                <p class="st2-card-text" style="margin-top:6px;">
                  Оборудованный офис, высокоскоростной интернет, переговорная комната и защищённый VPN-доступ к серверам в ЦОД РФ.
                </p>
              </div>
            </div>
            <div class="st2-card-foot is-gold">Готово к запуску за 60&nbsp;дней</div>
          </article>
        </div>
      </div>

      <aside class="st2-right">
        <div class="st2-panel-hdr">
          <span class="st2-panel-title">Офис и реквизиты организации</span>
          <span class="st2-it-pill">IT-парк «Якутск»</span>
        </div>

        <div class="st2-office-box">
          <div class="st2-office-eye">Фактическое место работы проектной команды</div>
          <div class="st2-office-addr">г.&nbsp;Якутск, пр.&nbsp;Ленина, д.&nbsp;1, кабинет&nbsp;514</div>
          <div class="st2-office-sub">Гибридный режим · 09:00–18:00 · любые 1–2&nbsp;офисных дня в неделю</div>
        </div>

        <div class="st2-req-list">
          <div class="st2-req-row">
            <span class="st2-req-lbl">Полное наименование</span>
            <span class="st2-req-val">Общество с ограниченной ответственностью «СмартОм»</span>
          </div>
          <div class="st2-req-row">
            <span class="st2-req-lbl">ИНН / КПП / ОГРН</span>
            <span class="st2-req-val">1400005750 / 140001001 / 1221400002218</span>
          </div>
          <div class="st2-req-row">
            <span class="st2-req-lbl">Государственная ИТ-аккредитация</span>
            <span class="st2-req-val">Решение Минцифры РФ от 26.07.2022 №&nbsp;АО-20220726-6436596351-3 (реестр №&nbsp;30550)</span>
          </div>
          <div class="st2-req-row">
            <span class="st2-req-lbl">Юридический адрес</span>
            <span class="st2-req-val">678282, РС(Я), Сунтарский улус, с.&nbsp;Тойбохой, ул.&nbsp;Октябрьская, д.&nbsp;8а, каб.&nbsp;1</span>
          </div>
          <div class="st2-req-row">
            <span class="st2-req-lbl">Контакты</span>
            <span class="st2-req-val">+7&nbsp;914&nbsp;276-49-60 · willagegg@gmail.com · t.me/willagex</span>
          </div>
        </div>

        <div class="st2-hybrid-note">
          <strong>Гибкость формата:</strong> график <strong>09:00–18:00 (Пн–Пт)</strong> позволяет выбирать любые <strong>1–2&nbsp;очных дня</strong> в офисе (каб.&nbsp;514) для синхронизации и аудита, сохраняя глубокий фокус на разработке.
        </div>
      </aside>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>ООО «СмартОм» · Штатное расписание №&nbsp;1-В / 2026 (проект «Вектор»)</span>
    <span class="slide-ftr-num">Слайд 02</span>
  </footer>
</section>
"""


def main() -> None:
    slides = [slide_01(), slide_02()]
    assert len(slides) == TOTAL_SLIDES, f"Expected {TOTAL_SLIDES} slides, got {len(slides)}"
    html = (
        "<!DOCTYPE html>\n"
        '<html lang="ru">\n<head>\n'
        '<meta charset="utf-8">\n'
        "<title>ООО «СмартОм» · Штатное расписание (проект «Вектор»)</title>\n"
        f"<style>{CSS}</style>\n"
        "</head>\n<body>\n"
        + "\n".join(slides)
        + "\n</body>\n</html>\n"
    )
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"STAFFING_DECK_HTML_OK {OUT_HTML} slides={len(slides)}")


if __name__ == "__main__":
    main()
