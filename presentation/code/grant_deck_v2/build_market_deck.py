#!/usr/bin/env python3
"""Build the Vektor Market & Strategy presentation (market_deck.html)."""

from pathlib import Path

DIR = Path(
    "/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/grant_deck_v2"
)
OUT_HTML = DIR / "market_deck.html"
TOTAL_SLIDES = 6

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

/* Slide 01 · Market Overview */
.m1-grid {
  display: grid;
  grid-template-columns: 1.16fr 0.84fr;
  gap: 36px;
  align-items: stretch;
  flex: 1;
  margin: 20px 0 16px 0;
  min-height: 0;
}
.m1-left {
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  gap: 24px;
  min-height: 0;
}
.m1-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  align-self: flex-start;
  padding: 6px 14px;
  border-radius: 999px;
  background: rgba(0, 112, 255, 0.08);
  border: 1px solid rgba(0, 112, 255, 0.20);
  color: #0058CC;
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 0.01em;
}
.m1-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #0070FF;
}
.m1-h1 {
  margin-top: 14px;
  font-size: 50px;
  font-weight: 900;
  line-height: 1.06;
  letter-spacing: -0.035em;
  color: #141517;
}
.m1-h1-accent {
  color: #0070FF;
}
.m1-lead {
  margin-top: 14px;
  font-size: 18px;
  line-height: 1.46;
  color: #4B5563;
  font-weight: 500;
  max-width: 96%;
}
.m1-lead strong {
  color: #141517;
  font-weight: 700;
}
.m1-cards {
  display: flex;
  flex-direction: column;
  gap: 16px;
  flex: 1;
  min-height: 0;
}
.m1-card {
  flex: 1;
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  padding: 20px 22px;
  display: flex;
  gap: 16px;
  align-items: center;
  box-shadow: 0 4px 16px -6px rgba(15, 23, 42, 0.06);
}
.m1-card-accent {
  border-color: rgba(0, 112, 255, 0.30);
  background: linear-gradient(135deg, rgba(0, 112, 255, 0.05), #FFFFFF 58%);
}
.m1-badge {
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: #F4F5F7;
  color: #0070FF;
  font-size: 15px;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
  font-variant-numeric: tabular-nums;
}
.m1-card-accent .m1-badge {
  background: #0070FF;
  color: #FFFFFF;
}
.m1-card-title {
  font-size: 18px;
  font-weight: 800;
  color: #141517;
  letter-spacing: -0.015em;
  line-height: 1.24;
}
.m1-card-body {
  margin-top: 6px;
  font-size: 15px;
  line-height: 1.44;
  color: #4B5563;
  font-weight: 500;
}
.m1-card-body strong {
  color: #141517;
  font-weight: 700;
}

/* Right dark OLED panel */
.m1-right {
  background:
    radial-gradient(480px 320px at 88% 10%, rgba(0, 112, 255, 0.18), transparent 62%),
    radial-gradient(420px 300px at 14% 92%, rgba(22, 163, 74, 0.14), transparent 60%),
    #0B0E14;
  border-radius: 24px;
  padding: 24px 26px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
}
.m1-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.m1-panel-title {
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.m1-growth-pill {
  padding: 5px 12px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(34, 197, 94, 0.40);
  color: #4ADE80;
  font-size: 13px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.m1-kpis {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 14px;
}
.m1-kpi {
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 16px;
  padding: 15px 16px;
}
.m1-kpi-val {
  font-size: 30px;
  font-weight: 900;
  letter-spacing: -0.03em;
  line-height: 1.08;
  color: #FFFFFF;
  font-variant-numeric: tabular-nums;
}
.m1-kpi-val-blue {
  color: #60A5FA;
}
.m1-kpi-val-green {
  color: #4ADE80;
}
.m1-kpi-val-gold {
  color: #E3BE83;
}
.m1-kpi-lbl {
  margin-top: 5px;
  font-size: 12.8px;
  line-height: 1.32;
  color: #9CA3AF;
  font-weight: 600;
}
.m1-dyn {
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  padding: 14px 16px;
}
.m1-dyn-title {
  font-size: 12.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #9CA3AF;
  margin-bottom: 10px;
}
.m1-bar-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.m1-bar-row + .m1-bar-row {
  margin-top: 10px;
}
.m1-bar-meta {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  font-weight: 600;
  color: #D1D5DB;
  font-variant-numeric: tabular-nums;
}
.m1-bar-meta strong {
  color: #4ADE80;
  font-weight: 800;
}
.m1-bar-track {
  height: 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.09);
  overflow: hidden;
}
.m1-bar-fill-green {
  width: 88%;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #16A34A, #4ADE80);
}
.m1-bar-fill-muted {
  width: 24%;
  height: 100%;
  border-radius: 999px;
  background: #6B7280;
}
.m1-geo {
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.10);
}
.m1-geo-title {
  font-size: 13px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #9CA3AF;
  margin-bottom: 10px;
}
.m1-ladder {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.m1-step {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.07);
}
.m1-step-tag {
  flex-shrink: 0;
  min-width: 54px;
  text-align: center;
  padding: 4px 8px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 800;
  background: rgba(0, 112, 255, 0.22);
  color: #93C5FD;
  font-variant-numeric: tabular-nums;
}
.m1-step-tag-2 {
  background: rgba(22, 163, 74, 0.20);
  color: #86EFAC;
}
.m1-step-tag-3 {
  background: rgba(197, 155, 95, 0.22);
  color: #E3BE83;
}
.m1-step-title {
  font-size: 14px;
  font-weight: 700;
  color: #F9FAFB;
  line-height: 1.25;
}
.m1-step-sub {
  margin-top: 2px;
  font-size: 12.2px;
  line-height: 1.32;
  color: #9CA3AF;
}
.m1-sources {
  margin-top: 12px;
  font-size: 11.5px;
  color: #6B7280;
  font-weight: 500;
}

/* Slide 02 · TAM / SAM / SOM & Target Market Share */
.m2-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  min-height: 0;
  margin: 14px 0 12px 0;
}
.m2-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.m2-pill {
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
.m2-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #0070FF;
}
.m2-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.m2-h1-accent {
  color: #0070FF;
}
.m2-sub {
  font-size: 16px;
  line-height: 1.38;
  color: #4B5563;
  font-weight: 500;
}
.m2-sub strong {
  color: #141517;
  font-weight: 700;
}
.m2-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.06fr 0.94fr;
  gap: 28px;
  align-items: stretch;
  min-height: 0;
}
.m2-left {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}
.m2-diagram-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  padding: 14px 18px;
  display: grid;
  grid-template-columns: 200px 1fr;
  gap: 16px;
  align-items: center;
  box-shadow: 0 6px 18px -8px rgba(15, 23, 42, 0.06);
}
.m2-svg-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
}
.m2-legend {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 9px;
}
.m2-leg-item {
  background: #F7F8FA;
  border: 1px solid #E5E7EB;
  border-radius: 13px;
  padding: 9px 11px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-variant-numeric: tabular-nums;
}
.m2-leg-item.is-som {
  background: rgba(22, 163, 74, 0.08);
  border-color: rgba(22, 163, 74, 0.28);
}
.m2-leg-top {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: #4B5563;
}
.m2-leg-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.m2-leg-dot.tam { background: #93C5FD; }
.m2-leg-dot.sam { background: #0070FF; }
.m2-leg-dot.yak { background: #C59B5F; }
.m2-leg-dot.som { background: #16A34A; }
.m2-leg-val {
  font-size: 19px;
  font-weight: 900;
  color: #141517;
  letter-spacing: -0.02em;
  line-height: 1.12;
}
.m2-leg-item.is-som .m2-leg-val {
  color: #15803D;
}
.m2-leg-sub {
  font-size: 11px;
  color: #6B7280;
  font-weight: 600;
  line-height: 1.25;
}
.m2-cards {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
}
.m2-card {
  flex: 1;
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 17px;
  padding: 13px 18px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 5px;
  box-shadow: 0 4px 14px -8px rgba(15, 23, 42, 0.05);
}
.m2-card-accent {
  border-color: rgba(0, 112, 255, 0.30);
  background: linear-gradient(135deg, rgba(0, 112, 255, 0.05), #FFFFFF 60%);
}
.m2-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-variant-numeric: tabular-nums;
}
.m2-card-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
}
.m2-tag {
  padding: 3px 9px;
  border-radius: 8px;
  font-size: 11.5px;
  font-weight: 900;
  letter-spacing: 0.02em;
}
.m2-tag.tam { background: #EFF6FF; color: #1D4ED8; }
.m2-tag.sam { background: rgba(0, 112, 255, 0.12); color: #0058CC; }
.m2-tag.som { background: #0070FF; color: #FFFFFF; }
.m2-card-title {
  font-size: 16.5px;
  font-weight: 800;
  color: #141517;
  letter-spacing: -0.015em;
}
.m2-card-num {
  font-size: 17px;
  font-weight: 900;
  color: #141517;
  white-space: nowrap;
}
.m2-card-num.is-blue { color: #0070FF; }
.m2-card-num.is-green { color: #15803D; }
.m2-card-text {
  font-size: 13.6px;
  line-height: 1.38;
  color: #4B5563;
  font-weight: 500;
}
.m2-card-text strong {
  color: #141517;
  font-weight: 700;
}

/* Right Dark OLED Panel on Slide 02 */
.m2-right {
  background:
    radial-gradient(480px 320px at 88% 10%, rgba(0, 112, 255, 0.18), transparent 62%),
    radial-gradient(420px 300px at 14% 92%, rgba(22, 163, 74, 0.14), transparent 60%),
    #0B0E14;
  border-radius: 24px;
  padding: 20px 24px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
  font-variant-numeric: tabular-nums;
}
.m2-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.m2-panel-title {
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.m2-target-pill {
  padding: 5px 12px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(34, 197, 94, 0.42);
  color: #4ADE80;
  font-size: 13px;
  font-weight: 800;
}
.m2-chart-box {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  padding: 14px 16px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.m2-chart-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 700;
  color: #9CA3AF;
}
.m2-chart-leg {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 11.5px;
  color: #CBD5E1;
}
.m2-c-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  margin-right: 4px;
}
.m2-bars {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 14px;
  align-items: end;
  height: 164px;
  padding-top: 8px;
}
.m2-bar-col {
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  align-items: center;
  gap: 6px;
}
.m2-bar-vals {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}
.m2-bar-gmv {
  font-size: 14.5px;
  font-weight: 900;
  color: #FFFFFF;
}
.m2-bar-rev {
  font-size: 11px;
  font-weight: 800;
  color: #4ADE80;
  background: rgba(22, 163, 74, 0.16);
  border: 1px solid rgba(74, 222, 128, 0.30);
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}
.m2-bar-pair {
  width: 100%;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  gap: 6px;
  padding: 0 12px;
}
.m2-bar-gmv-fill {
  width: 34px;
  border-radius: 8px 8px 4px 4px;
  background: linear-gradient(180deg, #60A5FA 0%, #0070FF 100%);
  box-shadow: 0 6px 16px rgba(0, 112, 255, 0.32);
}
.m2-bar-rev-fill {
  width: 20px;
  border-radius: 6px 6px 4px 4px;
  background: linear-gradient(180deg, #4ADE80 0%, #16A34A 100%);
}
.m2-bar-lbl {
  font-size: 12px;
  font-weight: 700;
  color: #D1D5DB;
  text-align: center;
}
.m2-table-wrap {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  overflow: hidden;
}
.m2-tbl {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.8px;
}
.m2-tbl th {
  text-align: left;
  padding: 9px 12px;
  font-size: 10.5px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #9CA3AF;
  background: rgba(255, 255, 255, 0.04);
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.m2-tbl th.num, .m2-tbl td.num {
  text-align: right;
}
.m2-tbl td {
  padding: 10px 12px;
  color: #E5E7EB;
  font-weight: 600;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.m2-tbl tr:last-child td {
  border-bottom: none;
  background: rgba(0, 112, 255, 0.11);
  color: #FFFFFF;
  font-weight: 800;
}
.m2-tbl td.is-green,
.m2-tbl tr:last-child td.is-green {
  color: #4ADE80;
  font-weight: 800;
}
.m2-tbl td.is-gold,
.m2-tbl tr:last-child td.is-gold {
  color: #E3BE83;
  font-weight: 800;
}
.m2-units {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.m2-unit {
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 14px;
  padding: 11px 14px;
}
.m2-unit-val {
  font-size: 18px;
  font-weight: 900;
  color: #60A5FA;
  letter-spacing: -0.02em;
}
.m2-unit-val.is-gold {
  color: #E3BE83;
}
.m2-unit-desc {
  margin-top: 4px;
  font-size: 11.8px;
  line-height: 1.34;
  color: #9CA3AF;
  font-weight: 500;
}
.m2-sources {
  font-size: 11.5px;
  color: #6B7280;
  font-weight: 500;
}

/* Slide 03 · Competitive Analysis & Product Positioning */
.m3-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  min-height: 0;
  margin: 14px 0 12px 0;
}
.m3-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.m3-pill {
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
.m3-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #0070FF;
}
.m3-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.m3-h1-accent {
  color: #0070FF;
}
.m3-sub {
  font-size: 16px;
  line-height: 1.38;
  color: #4B5563;
  font-weight: 500;
}
.m3-sub strong {
  color: #141517;
  font-weight: 700;
}
.m3-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.14fr 0.86fr;
  gap: 26px;
  align-items: stretch;
  min-height: 0;
}
.m3-left {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  min-height: 0;
}
.m3-matrix-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  overflow: hidden;
  box-shadow: 0 6px 20px -8px rgba(15, 23, 42, 0.06);
}
.m3-tbl {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 12.6px;
  font-variant-numeric: tabular-nums;
}
.m3-tbl th {
  padding: 15px 10px;
  text-align: center;
  font-size: 12.2px;
  font-weight: 800;
  color: #4B5563;
  background: #F9FAFB;
  border-bottom: 1px solid #E5E7EB;
  line-height: 1.25;
}
.m3-tbl th:first-child {
  text-align: left;
  padding-left: 16px;
  width: 24%;
}
.m3-tbl th.is-vektor {
  background: #0070FF;
  color: #FFFFFF;
  font-size: 12.8px;
  letter-spacing: 0.01em;
}
.m3-tbl td {
  padding: 15px 10px;
  text-align: center;
  color: #374151;
  font-size: 13px;
  font-weight: 600;
  border-bottom: 1px solid #F1F5F9;
  line-height: 1.28;
}
.m3-tbl tr:last-child td {
  border-bottom: none;
}
.m3-tbl td:first-child {
  text-align: left;
  padding-left: 16px;
  font-weight: 700;
  color: #141517;
}
.m3-tbl td.is-muted {
  color: #6B7280;
}
.m3-tbl td.is-bad {
  color: #DC2626;
  font-weight: 700;
}
.m3-tbl td.is-warn {
  color: #B45309;
  font-weight: 700;
}
.m3-tbl td.is-ok {
  color: #15803D;
  font-weight: 700;
}
.m3-tbl td.is-vektor {
  background: #EFF6FF;
  color: #0058CC;
  font-weight: 800;
  border-left: 1px solid rgba(0, 112, 255, 0.16);
  border-right: 1px solid rgba(0, 112, 255, 0.16);
}
.m3-tbl td.is-vektor-green {
  background: #ECFDF5;
  color: #15803D;
  font-weight: 800;
  border-left: 1px solid rgba(22, 163, 74, 0.18);
  border-right: 1px solid rgba(22, 163, 74, 0.18);
}
.m3-triad {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  min-height: 0;
}
.m3-mod {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 17px;
  padding: 16px 16px 14px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  box-shadow: 0 4px 14px -8px rgba(15, 23, 42, 0.05);
}
.m3-mod.is-accent {
  border-color: rgba(0, 112, 255, 0.30);
  background: linear-gradient(180deg, rgba(0, 112, 255, 0.05), #FFFFFF 55%);
}
.m3-mod-head {
  display: flex;
  flex-direction: column;
  gap: 11px;
}
.m3-mod-foot {
  padding-top: 9px;
  border-top: 1px solid #F1F5F9;
  font-size: 11.8px;
  font-weight: 700;
  color: #15803D;
  font-variant-numeric: tabular-nums;
}
.m3-mod-foot.is-gold {
  color: #8A6220;
}
.m3-mod-foot.is-blue {
  color: #0058CC;
}
.m3-mod-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.m3-mod-num {
  padding: 3px 8px;
  border-radius: 7px;
  font-size: 11px;
  font-weight: 800;
  background: #F4F5F7;
  color: #0070FF;
  font-variant-numeric: tabular-nums;
}
.m3-mod.is-accent .m3-mod-num {
  background: #0070FF;
  color: #FFFFFF;
}
.m3-mod-badge {
  font-size: 11px;
  font-weight: 800;
  color: #15803D;
  background: #ECFDF5;
  border: 1px solid rgba(22, 163, 74, 0.24);
  padding: 2px 8px;
  border-radius: 999px;
}
.m3-mod-badge.is-gold {
  color: #8A6220;
  background: rgba(197, 155, 95, 0.14);
  border-color: rgba(197, 155, 95, 0.32);
}
.m3-mod-badge.is-blue {
  color: #0058CC;
  background: rgba(0, 112, 255, 0.10);
  border-color: rgba(0, 112, 255, 0.24);
}
.m3-mod-title {
  font-size: 15.5px;
  font-weight: 800;
  color: #141517;
  letter-spacing: -0.015em;
  line-height: 1.22;
}
.m3-mod-text {
  font-size: 13px;
  line-height: 1.38;
  color: #4B5563;
  font-weight: 500;
}
.m3-mod-text strong {
  color: #141517;
  font-weight: 700;
}

/* Right Dark OLED Panel on Slide 03 */
.m3-right {
  background:
    radial-gradient(480px 320px at 88% 10%, rgba(0, 112, 255, 0.18), transparent 62%),
    radial-gradient(420px 300px at 14% 92%, rgba(22, 163, 74, 0.14), transparent 60%),
    #0B0E14;
  border-radius: 24px;
  padding: 20px 24px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
  font-variant-numeric: tabular-nums;
}
.m3-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.m3-panel-title {
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.m3-niche-pill {
  padding: 5px 12px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(34, 197, 94, 0.42);
  color: #4ADE80;
  font-size: 13px;
  font-weight: 800;
}
.m3-map-box {
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 18px;
  padding: 10px 10px 8px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.m3-map-box svg {
  display: block;
  width: 100%;
  height: auto;
}
.m3-moats {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.m3-moat {
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 14px;
  padding: 11px 14px;
}
.m3-moat-title {
  font-size: 13.8px;
  font-weight: 800;
  color: #FFFFFF;
  display: flex;
  align-items: center;
  gap: 8px;
}
.m3-moat-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #4ADE80;
  flex-shrink: 0;
}
.m3-moat-dot.is-blue {
  background: #60A5FA;
}
.m3-moat-text {
  margin-top: 4px;
  font-size: 12.2px;
  line-height: 1.36;
  color: #9CA3AF;
  font-weight: 500;
}
.m3-moat-text strong {
  color: #E5E7EB;
  font-weight: 700;
}
.m3-sources {
  font-size: 11.5px;
  color: #6B7280;
  font-weight: 500;
}

/* Slide 04 · Marketing Plan & Acquisition Funnel */
.m4-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  min-height: 0;
  margin: 14px 0 12px 0;
}
.m4-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.m4-pill {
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
.m4-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #16A34A;
}
.m4-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.m4-h1-accent {
  color: #0070FF;
}
.m4-sub {
  font-size: 16px;
  line-height: 1.38;
  color: #4B5563;
  font-weight: 500;
}
.m4-sub strong {
  color: #141517;
  font-weight: 700;
}
.m4-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.12fr 0.88fr;
  gap: 26px;
  align-items: stretch;
  min-height: 0;
}
.m4-left {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
  min-height: 0;
}
.m4-channels {
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 13px;
  min-height: 0;
}
.m4-ch-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 18px;
  padding: 16px 18px 14px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  box-shadow: 0 5px 16px -8px rgba(15, 23, 42, 0.06);
  font-variant-numeric: tabular-nums;
}
.m4-ch-card.is-accent {
  border-color: rgba(0, 112, 255, 0.28);
  background: linear-gradient(180deg, rgba(0, 112, 255, 0.045), #FFFFFF 55%);
}
.m4-ch-head {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.m4-ch-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.m4-ch-num {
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
  flex-shrink: 0;
}
.m4-ch-card.is-accent .m4-ch-num {
  background: #0070FF;
  color: #FFFFFF;
}
.m4-ch-budget {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 800;
  background: #EFF6FF;
  color: #0058CC;
  border: 1px solid rgba(0, 112, 255, 0.18);
  white-space: nowrap;
}
.m4-ch-budget.is-green {
  background: #ECFDF5;
  color: #15803D;
  border-color: rgba(22, 163, 74, 0.24);
}
.m4-ch-budget.is-gold {
  background: rgba(197, 155, 95, 0.14);
  color: #8A6220;
  border-color: rgba(197, 155, 95, 0.30);
}
.m4-ch-budget.is-violet {
  background: rgba(124, 58, 237, 0.10);
  color: #6D28D9;
  border-color: rgba(124, 58, 237, 0.22);
}
.m4-ch-title {
  font-size: 16.5px;
  font-weight: 800;
  color: #141517;
  letter-spacing: -0.015em;
  line-height: 1.22;
}
.m4-ch-text {
  font-size: 13.4px;
  line-height: 1.4;
  color: #4B5563;
  font-weight: 500;
}
.m4-ch-text strong {
  color: #141517;
  font-weight: 700;
}
.m4-ch-foot {
  padding-top: 9px;
  border-top: 1px solid #F1F5F9;
  font-size: 12.2px;
  font-weight: 800;
  color: #0058CC;
}
.m4-ch-foot.is-green { color: #15803D; }
.m4-ch-foot.is-gold { color: #8A6220; }
.m4-ch-foot.is-violet { color: #6D28D9; }

.m4-seasons {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 18px;
  padding: 13px 16px;
  display: flex;
  flex-direction: column;
  gap: 9px;
  font-variant-numeric: tabular-nums;
}
.m4-seasons-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #0058CC;
}
.m4-seasons-sub {
  font-size: 11.5px;
  font-weight: 700;
  color: #4B5563;
  text-transform: none;
  letter-spacing: 0;
}
.m4-season-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.m4-season-box {
  background: #FFFFFF;
  border: 1px solid rgba(0, 112, 255, 0.16);
  border-radius: 12px;
  padding: 9px 11px;
}
.m4-season-tag {
  font-size: 11.5px;
  font-weight: 900;
  color: #0070FF;
}
.m4-season-tag.is-gold { color: #8A6220; }
.m4-season-tag.is-green { color: #15803D; }
.m4-season-desc {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.32;
  color: #374151;
  font-weight: 600;
}

/* Right Dark OLED Panel on Slide 04 */
.m4-right {
  background:
    radial-gradient(480px 320px at 88% 10%, rgba(0, 112, 255, 0.18), transparent 62%),
    radial-gradient(420px 300px at 14% 92%, rgba(22, 163, 74, 0.14), transparent 60%),
    #0B0E14;
  border-radius: 24px;
  padding: 20px 24px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
  font-variant-numeric: tabular-nums;
}
.m4-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.m4-panel-title {
  font-size: 13.8px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.m4-ltv-pill {
  padding: 5px 12px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(34, 197, 94, 0.42);
  color: #4ADE80;
  font-size: 13px;
  font-weight: 800;
  white-space: nowrap;
}
.m4-funnel {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 17px;
  padding: 13px 15px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.m4-f-step {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.m4-f-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.m4-f-name {
  font-size: 12.6px;
  font-weight: 700;
  color: #E5E7EB;
}
.m4-f-meta {
  display: flex;
  align-items: baseline;
  gap: 7px;
  white-space: nowrap;
}
.m4-f-cr {
  font-size: 11px;
  font-weight: 700;
  color: #9CA3AF;
}
.m4-f-val {
  font-size: 15px;
  font-weight: 900;
  color: #FFFFFF;
}
.m4-f-val.is-green { color: #4ADE80; }
.m4-f-val.is-gold { color: #E3BE83; }
.m4-f-val.is-blue { color: #60A5FA; }
.m4-f-track {
  height: 9px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.08);
  overflow: hidden;
}
.m4-f-fill {
  height: 100%;
  border-radius: 999px;
}
.m4-f-fill.c-blue { background: linear-gradient(90deg, #2563EB, #60A5FA); }
.m4-f-fill.c-sky { background: linear-gradient(90deg, #0284C7, #38BDF8); }
.m4-f-fill.c-gold { background: linear-gradient(90deg, #B4833E, #E3BE83); }
.m4-f-fill.c-green { background: linear-gradient(90deg, #16A34A, #4ADE80); }
.m4-kpis {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.m4-kpi {
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 14px;
  padding: 12px 14px;
}
.m4-kpi-val {
  font-size: 24px;
  font-weight: 900;
  letter-spacing: -0.025em;
  color: #FFFFFF;
  line-height: 1.1;
}
.m4-kpi-val.is-blue { color: #60A5FA; }
.m4-kpi-val.is-green { color: #4ADE80; }
.m4-kpi-val.is-gold { color: #E3BE83; }
.m4-kpi-lbl {
  margin-top: 4px;
  font-size: 11.8px;
  line-height: 1.3;
  color: #9CA3AF;
  font-weight: 600;
}
.m4-retention {
  background: rgba(197, 155, 95, 0.11);
  border: 1px solid rgba(197, 155, 95, 0.34);
  border-radius: 14px;
  padding: 11px 14px;
  font-size: 12.2px;
  line-height: 1.38;
  color: #E5E7EB;
  font-weight: 500;
}
.m4-retention strong {
  color: #E3BE83;
  font-weight: 800;
}

/* Slide 05 · Financial Plan & 3-Year P&L */
.m5-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
  min-height: 0;
  margin: 14px 0 12px 0;
}
.m5-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.m5-pill {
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
.m5-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #0070FF;
}
.m5-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.m5-h1-accent {
  color: #0070FF;
}
.m5-sub {
  font-size: 16px;
  line-height: 1.38;
  color: #4B5563;
  font-weight: 500;
}
.m5-sub strong {
  color: #141517;
  font-weight: 700;
}
.m5-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.16fr 0.84fr;
  gap: 26px;
  align-items: stretch;
  min-height: 0;
}
.m5-left {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
  min-height: 0;
}
.m5-pnl-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  overflow: hidden;
  box-shadow: 0 6px 20px -8px rgba(15, 23, 42, 0.06);
}
.m5-tbl {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 12.6px;
  font-variant-numeric: tabular-nums;
}
.m5-tbl th {
  padding: 10px 12px;
  font-size: 11.4px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: #4B5563;
  background: #F9FAFB;
  border-bottom: 1px solid #E5E7EB;
  text-align: right;
}
.m5-tbl th:first-child {
  text-align: left;
  padding-left: 16px;
  width: 39%;
}
.m5-tbl th.is-tot {
  background: #EFF6FF;
  color: #0058CC;
}
.m5-tbl td {
  padding: 8.5px 12px;
  text-align: right;
  color: #374151;
  font-weight: 600;
  border-bottom: 1px solid #F1F5F9;
  line-height: 1.24;
}
.m5-tbl td:first-child {
  text-align: left;
  padding-left: 16px;
  color: #141517;
}
.m5-tbl tr.is-rev td {
  background: #EFF6FF;
  color: #0058CC;
  font-weight: 800;
  border-bottom-color: rgba(0, 112, 255, 0.14);
}
.m5-tbl tr.is-exp td {
  background: #F8FAFC;
  color: #1F2937;
  font-weight: 800;
  border-bottom-color: #E5E7EB;
}
.m5-tbl tr.is-sub td {
  font-size: 12px;
  color: #6B7280;
  font-weight: 500;
}
.m5-tbl tr.is-sub td:first-child {
  padding-left: 26px;
  color: #4B5563;
}
.m5-tbl tr.is-ebitda td {
  background: #ECFDF5;
  color: #15803D;
  font-weight: 900;
  font-size: 13.2px;
  border-top: 1px solid rgba(22, 163, 74, 0.25);
  border-bottom-color: rgba(22, 163, 74, 0.18);
}
.m5-tbl tr.is-ebitda td.is-neg {
  color: #B45309;
}
.m5-tbl tr.is-margin td {
  border-bottom: none;
  font-size: 12px;
  font-weight: 700;
  color: #15803D;
  background: #F9FAFB;
}
.m5-tbl tr.is-margin td:first-child {
  color: #4B5563;
}
.m5-tbl tr.is-margin td.is-inv {
  color: #6B7280;
}

.m5-units {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  min-height: 0;
}
.m5-u-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 17px;
  padding: 14px 15px 12px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  box-shadow: 0 4px 14px -8px rgba(15, 23, 42, 0.05);
  font-variant-numeric: tabular-nums;
}
.m5-u-card.is-accent {
  border-color: rgba(0, 112, 255, 0.30);
  background: linear-gradient(180deg, rgba(0, 112, 255, 0.045), #FFFFFF 55%);
}
.m5-u-head {
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.m5-u-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.m5-u-num {
  padding: 2px 8px;
  border-radius: 7px;
  font-size: 11px;
  font-weight: 800;
  background: #F4F5F7;
  color: #0070FF;
}
.m5-u-card.is-accent .m5-u-num {
  background: #0070FF;
  color: #FFFFFF;
}
.m5-u-badge {
  font-size: 10.8px;
  font-weight: 800;
  color: #15803D;
  background: #ECFDF5;
  border: 1px solid rgba(22, 163, 74, 0.24);
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
}
.m5-u-badge.is-gold {
  color: #8A6220;
  background: rgba(197, 155, 95, 0.14);
  border-color: rgba(197, 155, 95, 0.30);
}
.m5-u-badge.is-blue {
  color: #0058CC;
  background: rgba(0, 112, 255, 0.10);
  border-color: rgba(0, 112, 255, 0.24);
}
.m5-u-title {
  font-size: 15px;
  font-weight: 800;
  color: #141517;
  letter-spacing: -0.015em;
  line-height: 1.22;
}
.m5-u-text {
  font-size: 12.6px;
  line-height: 1.36;
  color: #4B5563;
  font-weight: 500;
}
.m5-u-text strong {
  color: #141517;
  font-weight: 700;
}
.m5-u-foot {
  padding-top: 8px;
  border-top: 1px solid #F1F5F9;
  font-size: 11.6px;
  font-weight: 800;
  color: #15803D;
}
.m5-u-foot.is-gold { color: #8A6220; }
.m5-u-foot.is-blue { color: #0058CC; }

/* Right Dark OLED Panel on Slide 05 */
.m5-right {
  background:
    radial-gradient(480px 320px at 88% 10%, rgba(0, 112, 255, 0.18), transparent 62%),
    radial-gradient(420px 300px at 14% 92%, rgba(22, 163, 74, 0.14), transparent 60%),
    #0B0E14;
  border-radius: 24px;
  padding: 20px 24px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
  font-variant-numeric: tabular-nums;
}
.m5-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.m5-panel-title {
  font-size: 13.8px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.m5-margin-pill {
  padding: 5px 12px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(34, 197, 94, 0.42);
  color: #4ADE80;
  font-size: 13px;
  font-weight: 800;
  white-space: nowrap;
}
.m5-chart-box {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 17px;
  padding: 13px 16px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.m5-chart-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 700;
  color: #9CA3AF;
}
.m5-chart-leg {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 11.5px;
  color: #CBD5E1;
}
.m5-c-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  margin-right: 4px;
}
.m5-bars {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  align-items: end;
  height: 186px;
}
.m5-bar-col {
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  align-items: center;
  gap: 7px;
}
.m5-prof-pill {
  font-size: 11px;
  font-weight: 800;
  padding: 3px 8px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(74, 222, 128, 0.34);
  color: #4ADE80;
  white-space: nowrap;
}
.m5-prof-pill.is-neg {
  background: rgba(245, 158, 11, 0.16);
  border-color: rgba(251, 191, 36, 0.34);
  color: #FCD34D;
}
.m5-pair {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  gap: 7px;
}
.m5-bar-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}
.m5-bar-num {
  font-size: 11px;
  font-weight: 800;
  color: #E5E7EB;
  white-space: nowrap;
}
.m5-bar-num.is-opex {
  color: #9CA3AF;
  font-weight: 700;
}
.m5-bar-rev {
  width: 30px;
  border-radius: 7px 7px 3px 3px;
  background: linear-gradient(180deg, #60A5FA 0%, #0070FF 100%);
  box-shadow: 0 5px 14px rgba(0, 112, 255, 0.30);
}
.m5-bar-opex {
  width: 30px;
  border-radius: 7px 7px 3px 3px;
  background: linear-gradient(180deg, #64748B 0%, #475569 100%);
}
.m5-bar-lbl {
  font-size: 12px;
  font-weight: 700;
  color: #D1D5DB;
  text-align: center;
}
.m5-kpis {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.m5-kpi {
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 14px;
  padding: 12px 14px;
}
.m5-kpi-val {
  font-size: 23px;
  font-weight: 900;
  letter-spacing: -0.025em;
  color: #FFFFFF;
  line-height: 1.1;
}
.m5-kpi-val.is-blue { color: #60A5FA; }
.m5-kpi-val.is-green { color: #4ADE80; }
.m5-kpi-val.is-gold { color: #E3BE83; }
.m5-kpi-lbl {
  margin-top: 4px;
  font-size: 11.8px;
  line-height: 1.3;
  color: #9CA3AF;
  font-weight: 600;
}
.m5-safety {
  background: rgba(22, 163, 74, 0.11);
  border: 1px solid rgba(34, 197, 94, 0.34);
  border-radius: 14px;
  padding: 11px 14px;
  font-size: 12.2px;
  line-height: 1.38;
  color: #E5E7EB;
  font-weight: 500;
}
.m5-safety strong {
  color: #4ADE80;
  font-weight: 800;
}

/* Slide 06 · 36-Month Roadmap (60-Day Launch + 3-Year Scale) */
.m6-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  min-height: 0;
  margin: 12px 0 10px 0;
  font-variant-numeric: tabular-nums;
}
.m6-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
}
.m6-pill {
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
.m6-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #0070FF;
}
.m6-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.m6-h1-accent {
  color: #0070FF;
}
.m6-sub {
  font-size: 15.8px;
  line-height: 1.36;
  color: #4B5563;
  font-weight: 500;
}
.m6-sub strong {
  color: #141517;
  font-weight: 700;
}
.m6-gantt {
  background:
    radial-gradient(520px 260px at 90% 15%, rgba(197, 155, 95, 0.14), transparent 60%),
    radial-gradient(520px 260px at 10% 85%, rgba(0, 112, 255, 0.16), transparent 60%),
    #0B0E14;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 20px;
  padding: 14px 18px 12px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  gap: 10px;
  box-shadow: 0 18px 40px -18px rgba(11, 14, 20, 0.44);
}
.m6-g-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.m6-g-eye {
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #CBD5E1;
}
.m6-g-pills {
  display: flex;
  align-items: center;
  gap: 8px;
}
.m6-g-pill {
  font-size: 12px;
  font-weight: 800;
  padding: 4px 12px;
  border-radius: 999px;
  white-space: nowrap;
}
.m6-g-pill.is-blue {
  background: rgba(0, 112, 255, 0.22);
  border: 1px solid rgba(96, 165, 250, 0.42);
  color: #93C5FD;
}
.m6-g-pill.is-green {
  background: rgba(22, 163, 74, 0.20);
  border: 1px solid rgba(74, 222, 128, 0.42);
  color: #6EE7B7;
}
.m6-g-bars {
  display: grid;
  grid-template-columns: 1.05fr 1.15fr 1fr 1fr;
  gap: 8px;
}
.m6-g-seg {
  border-radius: 12px;
  padding: 10px 13px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.m6-g-seg.is-s1 { background: linear-gradient(135deg, #0070FF 0%, #0052CC 100%); }
.m6-g-seg.is-s2 { background: linear-gradient(135deg, #16A34A 0%, #047857 100%); }
.m6-g-seg.is-s3 { background: linear-gradient(135deg, #8B5CF6 0%, #6D28D9 100%); }
.m6-g-seg.is-s4 { background: linear-gradient(135deg, #C59B5F 0%, #9E7338 100%); }
.m6-g-seg-title {
  font-size: 13.5px;
  font-weight: 900;
  color: #FFFFFF;
  letter-spacing: -0.01em;
}
.m6-g-seg-sub {
  font-size: 11.4px;
  font-weight: 600;
  color: rgba(255, 255, 255, 0.90);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.m6-ruler {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 8px;
}
.m6-tick {
  text-align: center;
  font-size: 11px;
  font-weight: 700;
  color: #9CA3AF;
  padding-top: 5px;
  border-top: 2px solid rgba(255, 255, 255, 0.14);
}
.m6-tick.is-blue { color: #93C5FD; border-top-color: #3B82F6; }
.m6-tick.is-green { color: #6EE7B7; border-top-color: #22C55E; }
.m6-tick.is-violet { color: #DDD6FE; border-top-color: #8B5CF6; }
.m6-tick.is-gold { color: #FDE68A; border-top-color: #C59B5F; }

.m6-stages {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 13px;
  min-height: 0;
}
.m6-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 18px;
  padding: 15px 15px 13px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  box-shadow: 0 6px 18px -10px rgba(15, 23, 42, 0.07);
}
.m6-card.is-s1 { border-top: 4px solid #0070FF; }
.m6-card.is-s2 { border-top: 4px solid #16A34A; }
.m6-card.is-s3 { border-top: 4px solid #7C3AED; }
.m6-card.is-s4 { border-top: 4px solid #C59B5F; }
.m6-card-head {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.m6-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.m6-card-eyebrow {
  font-size: 11.5px;
  font-weight: 800;
  color: #6B7280;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.m6-badge {
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 800;
  white-space: nowrap;
}
.m6-badge.is-blue { background: #EFF6FF; color: #0058CC; }
.m6-badge.is-green { background: #ECFDF5; color: #15803D; }
.m6-badge.is-violet { background: rgba(124, 58, 237, 0.11); color: #6D28D9; }
.m6-badge.is-gold { background: rgba(197, 155, 95, 0.15); color: #8A6220; }
.m6-card-title {
  font-size: 16.5px;
  font-weight: 900;
  color: #141517;
  letter-spacing: -0.02em;
  line-height: 1.2;
}
.m6-list {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.m6-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 12.6px;
  line-height: 1.36;
  color: #4B5563;
  font-weight: 500;
}
.m6-item strong {
  color: #141517;
  font-weight: 700;
}
.m6-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-top: 5px;
  flex-shrink: 0;
}
.m6-dot.is-blue { background: #0070FF; }
.m6-dot.is-green { background: #16A34A; }
.m6-dot.is-violet { background: #7C3AED; }
.m6-dot.is-gold { background: #C59B5F; }
.m6-res {
  padding: 8px 10px;
  border-radius: 10px;
  font-size: 11.8px;
  font-weight: 800;
  line-height: 1.25;
}
.m6-res.is-blue { background: #EFF6FF; color: #0058CC; }
.m6-res.is-green { background: #ECFDF5; color: #15803D; }
.m6-res.is-violet { background: rgba(124, 58, 237, 0.10); color: #6D28D9; }
.m6-res.is-gold { background: rgba(197, 155, 95, 0.15); color: #8A6220; }

.m6-bottom {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 16px;
  padding: 11px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.m6-b-text {
  font-size: 13px;
  line-height: 1.35;
  color: #1E293B;
  font-weight: 500;
}
.m6-b-text strong {
  color: #0055CC;
  font-weight: 800;
}
.m6-metrics {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.m6-m-pill {
  background: #FFFFFF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 11px;
  padding: 6px 12px;
  display: flex;
  align-items: baseline;
  gap: 6px;
  white-space: nowrap;
}
.m6-m-val {
  font-size: 14px;
  font-weight: 900;
  color: #0070FF;
}
.m6-m-val.is-green { color: #15803D; }
.m6-m-lbl {
  font-size: 11.5px;
  font-weight: 700;
  color: #475569;
}
"""


def slide_01() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <main class="m1-grid">
    <div class="m1-left">
      <div>
        <div class="m1-pill">
          <span class="m1-pill-dot"></span>
          <span>Описание рынка и стратегия развития · ООО «СмартОм»</span>
        </div>
        <h1 class="m1-h1">
          Рынок репетиторства и&nbsp;подготовки к&nbsp;<span class="m1-h1-accent">ЕГЭ и&nbsp;ОГЭ</span>
        </h1>
        <p class="m1-lead">
          Сегмент онлайн-подготовки к экзаменам растёт на <strong>+50% в год</strong> (Smart Ranking), но в Якутии около <strong>70% рынка</strong> всё ещё разбросано по чатам WhatsApp и доскам объявлений без гарантий, расписания и контроля прогресса.
        </p>
      </div>

      <div class="m1-cards">
        <article class="m1-card">
          <div class="m1-badge">01</div>
          <div>
            <h2 class="m1-card-title">Стабильный ежегодный поток (2,4 млн учеников/год)</h2>
            <p class="m1-card-body">
              Каждый год экзамены сдают <strong>~750 тыс.</strong> выпускников 11 классов (ЕГЭ) и <strong>~1,65 млн</strong> 9-классников (ОГЭ) в РФ. В РС(Я) это <strong>23 400+ выпускников</strong> ежегодно в Якутске и 34 улусах.
            </p>
          </div>
        </article>

        <article class="m1-card">
          <div class="m1-badge">02</div>
          <div>
            <h2 class="m1-card-title">Взрывной рост спроса на физмат, ИТ и химию</h2>
            <p class="m1-card-body">
              Количество сдающих физику по РФ выросло на <strong>+20–24%</strong>, спрос на физмат и химию в РС(Я) — на <strong>+10%</strong>. В улусах не хватает профильных педагогов, поэтому семьи массово переходят в онлайн.
            </p>
          </div>
        </article>

        <article class="m1-card m1-card-accent">
          <div class="m1-badge">03</div>
          <div>
            <h2 class="m1-card-title">Свободная ниша между чатами и дорогими школами</h2>
            <p class="m1-card-body">
              Онлайн-школы забирают <strong>25–40%</strong> стоимости урока, а частные объявления не дают прозрачности. <strong>Вектор</strong> сочетает комиссию <strong>6%</strong>, безопасный эскроу и бесплатный ИИ-тренажёр с учётом региональной специфики.
            </p>
          </div>
        </article>
      </div>
    </div>

    <aside class="m1-right">
      <div>
        <div class="m1-panel-hdr">
          <span class="m1-panel-title">Пульс рынка · 2025–2026</span>
          <span class="m1-growth-pill">+50% г/г</span>
        </div>

        <div class="m1-kpis">
          <div class="m1-kpi">
            <div class="m1-kpi-val">2,4 млн</div>
            <div class="m1-kpi-lbl">выпускников РФ в год (ЕГЭ + ОГЭ)</div>
          </div>
          <div class="m1-kpi">
            <div class="m1-kpi-val m1-kpi-val-blue">23 400+</div>
            <div class="m1-kpi-lbl">выпускников в год в РС(Я) (11 и 9 кл.)</div>
          </div>
          <div class="m1-kpi">
            <div class="m1-kpi-val m1-kpi-val-green">19+ млрд ₽</div>
            <div class="m1-kpi-lbl">объём онлайн-подготовки к ЕГЭ/ОГЭ в РФ</div>
          </div>
          <div class="m1-kpi">
            <div class="m1-kpi-val m1-kpi-val-gold">~45 тыс.</div>
            <div class="m1-kpi-lbl">целевых учеников 8–11 кл. в РС(Я)</div>
          </div>
        </div>
      </div>

      <div class="m1-dyn">
        <div class="m1-dyn-title">Динамика рынка EdTech в РФ · Smart Ranking</div>
        <div class="m1-bar-row">
          <div class="m1-bar-meta">
            <span>Подготовка к ЕГЭ и ОГЭ (19+ млрд ₽)</span>
            <strong>+50% г/г</strong>
          </div>
          <div class="m1-bar-track"><div class="m1-bar-fill-green"></div></div>
        </div>
        <div class="m1-bar-row">
          <div class="m1-bar-meta">
            <span>Весь рынок EdTech РФ (154 млрд ₽)</span>
            <span style="color:#9CA3AF;font-weight:700;">+12% г/г</span>
          </div>
          <div class="m1-bar-track"><div class="m1-bar-fill-muted"></div></div>
        </div>
      </div>

      <div class="m1-geo">
        <div class="m1-geo-title">География масштабирования</div>
        <div class="m1-ladder">
          <div class="m1-step">
            <span class="m1-step-tag">Год 1</span>
            <div>
              <div class="m1-step-title">Якутск и 34 улуса РС(Я)</div>
              <div class="m1-step-sub">Базовый кластер: 45 тыс. школьников, пилоты в арктических и центральных улусах</div>
            </div>
          </div>
          <div class="m1-step">
            <span class="m1-step-tag m1-step-tag-2">Год 2</span>
            <div>
              <div class="m1-step-title">Дальний Восток (ДФО)</div>
              <div class="m1-step-sub">Единые часовые пояса, дефицит педагогов-предметников, 350+ тыс. учеников 8–11 кл.</div>
            </div>
          </div>
          <div class="m1-step">
            <span class="m1-step-tag m1-step-tag-3">Год 3</span>
            <div>
              <div class="m1-step-title">10+ регионов РФ</div>
              <div class="m1-step-sub">Федеральный рост за счёт комиссии 6%, B2B2C-подключений и ИИ-тренажёра</div>
            </div>
          </div>
        </div>
        <div class="m1-sources">
          Источники: Рособрнадзор, Минобрнауки РС(Я), Smart Ranking (2025–2026)
        </div>
      </div>
    </aside>
  </main>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · Описание рынка и стратегия развития</span>
    <span class="slide-ftr-num">Слайд 01</span>
  </footer>
</section>
"""


def tam_sam_som_svg() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="184" height="166" viewBox="0 0 184 166" fill="none">'
        '<circle cx="92" cy="83" r="77" fill="rgba(0, 112, 255, 0.07)" stroke="#93C5FD" stroke-width="2"/>'
        '<circle cx="92" cy="103" r="57" fill="rgba(0, 112, 255, 0.14)" stroke="#0070FF" stroke-width="2"/>'
        '<circle cx="92" cy="122" r="38" fill="rgba(197, 155, 95, 0.22)" stroke="#C59B5F" stroke-width="2"/>'
        '<circle cx="92" cy="139" r="21" fill="#16A34A" stroke="#FFFFFF" stroke-width="2"/>'
        '<text x="92" y="29" text-anchor="middle" fill="#1D4ED8" font-size="13" font-weight="800" font-family="-apple-system, Inter, sans-serif">TAM</text>'
        '<text x="92" y="68" text-anchor="middle" fill="#0058CC" font-size="13" font-weight="800" font-family="-apple-system, Inter, sans-serif">SAM</text>'
        '<text x="92" y="103" text-anchor="middle" fill="#785319" font-size="12" font-weight="800" font-family="-apple-system, Inter, sans-serif">РС(Я)</text>'
        '<text x="92" y="143" text-anchor="middle" fill="#FFFFFF" font-size="11.5" font-weight="900" font-family="-apple-system, Inter, sans-serif">SOM</text>'
        "</svg>"
    )


def slide_02() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="m2-body">
    <div class="m2-hdr">
      <div class="m2-pill">
        <span class="m2-pill-dot"></span>
        <span>Методика TAM / SAM / SOM · Расчёт «снизу вверх»</span>
      </div>
      <h1 class="m2-h1">
        Оценка объёма рынка и&nbsp;<span class="m2-h1-accent">целевая доля «Вектора»</span>
      </h1>
      <p class="m2-sub">
        Разделяем оборот рынка (<strong>GMV</strong> — бюджеты семей на занятия) и собственную выручку платформы (<strong>6% СБП + PRO-подписки</strong>) на горизонте 3 года.
      </p>
    </div>

    <main class="m2-grid">
      <div class="m2-left">
        <section class="m2-diagram-card">
          <div class="m2-svg-wrap">{tam_sam_som_svg()}</div>
          <div class="m2-legend">
            <div class="m2-leg-item">
              <div class="m2-leg-top"><span class="m2-leg-dot tam"></span>TAM · РФ</div>
              <div class="m2-leg-val">250 млрд ₽</div>
              <div class="m2-leg-sub">школьное репетиторство РФ</div>
            </div>
            <div class="m2-leg-item">
              <div class="m2-leg-top"><span class="m2-leg-dot sam"></span>SAM · ДФО</div>
              <div class="m2-leg-val">9,6 млрд ₽</div>
              <div class="m2-leg-sub">~350 тыс. уч. 8–11 кл.</div>
            </div>
            <div class="m2-leg-item">
              <div class="m2-leg-top"><span class="m2-leg-dot yak"></span>Кластер РС(Я)</div>
              <div class="m2-leg-val">1,24 млрд ₽</div>
              <div class="m2-leg-sub">45 тыс. уч. (база Года 1)</div>
            </div>
            <div class="m2-leg-item is-som">
              <div class="m2-leg-top"><span class="m2-leg-dot som"></span>SOM · Год 3</div>
              <div class="m2-leg-val">288 млн ₽</div>
              <div class="m2-leg-sub">3,0% SAM · 24,5 млн выр.</div>
            </div>
          </div>
        </section>

        <div class="m2-cards">
          <article class="m2-card">
            <div class="m2-card-head">
              <div class="m2-card-title-wrap">
                <span class="m2-tag tam">TAM</span>
                <h2 class="m2-card-title">Весь рынок школьного репетиторства РФ</h2>
              </div>
              <span class="m2-card-num">250 млрд ₽/год</span>
            </div>
            <p class="m2-card-text">
              Подтверждено оценкой ИСИЭЗ НИУ ВШЭ (<strong>248,8 млрд ₽</strong>). Около <strong>5 млн</strong> школьников 8–11 классов по России, из них <strong>55%</strong> пользуются репетиторами (SuperJob); онлайн-сегмент ЕГЭ/ОГЭ уже превышает <strong>19 млрд ₽</strong> (+50% г/г).
            </p>
          </article>

          <article class="m2-card">
            <div class="m2-card-head">
              <div class="m2-card-title-wrap">
                <span class="m2-tag sam">SAM</span>
                <h2 class="m2-card-title">Целевой онлайн-рынок ДФО (вкл. РС(Я) 1,24 млрд ₽)</h2>
              </div>
              <span class="m2-card-num is-blue">9,6 млрд ₽/год</span>
            </div>
            <p class="m2-card-text">
              Считаем снизу вверх: <strong>350 тыс.</strong> учеников 8–11 кл. в ДФО × <strong>50%</strong> спрос на подготовку × <strong>55 000 ₽/год</strong> (средний годовой бюджет на 1 предмет). В домашней РС(Я) — <strong>45 тыс.</strong> учеников и ёмкость <strong>1,24 млрд ₽/год</strong>.
            </p>
          </article>

          <article class="m2-card m2-card-accent">
            <div class="m2-card-head">
              <div class="m2-card-title-wrap">
                <span class="m2-tag som">SOM</span>
                <h2 class="m2-card-title">Достижимая доля «Вектора» к Году 3</h2>
              </div>
              <span class="m2-card-num is-green">288 млн ₽ GMV</span>
            </div>
            <p class="m2-card-text">
              Это <strong>3,0% от SAM ДФО</strong> (при доле до <strong>10%</strong> в Якутии и выходе в 10+ регионов РФ). Формула: <strong>9 000</strong> платящих учеников × <strong>32 000 ₽/год</strong> (~27 уроков через платформу), выручка — <strong>24,5 млн ₽</strong> при take-rate <strong>8,5%</strong>.
            </p>
          </article>
        </div>
      </div>

      <aside class="m2-right">
        <div class="m2-panel-hdr">
          <span class="m2-panel-title">Доля и выручка «Вектора» · 3 года</span>
          <span class="m2-target-pill">Цель: 3,0% SAM</span>
        </div>

        <div class="m2-chart-box">
          <div class="m2-chart-top">
            <span>Траектория оборота (GMV) и выручки платформы</span>
            <div class="m2-chart-leg">
              <span><i class="m2-c-dot" style="background:#0070FF;"></i>GMV</span>
              <span><i class="m2-c-dot" style="background:#4ADE80;"></i>Выручка</span>
            </div>
          </div>

          <div class="m2-bars">
            <div class="m2-bar-col">
              <div class="m2-bar-vals">
                <span class="m2-bar-gmv">28,8 млн ₽</span>
                <span class="m2-bar-rev">Выручка: 2,85 млн ₽</span>
              </div>
              <div class="m2-bar-pair">
                <div class="m2-bar-gmv-fill" style="height:18px;width:52px;"></div>
              </div>
              <div class="m2-bar-lbl">Год 1 · РС(Я)</div>
            </div>

            <div class="m2-bar-col">
              <div class="m2-bar-vals">
                <span class="m2-bar-gmv">112 млн ₽</span>
                <span class="m2-bar-rev">Выручка: 9,5 млн ₽</span>
              </div>
              <div class="m2-bar-pair">
                <div class="m2-bar-gmv-fill" style="height:46px;width:52px;"></div>
              </div>
              <div class="m2-bar-lbl">Год 2 · ДФО</div>
            </div>

            <div class="m2-bar-col">
              <div class="m2-bar-vals">
                <span class="m2-bar-gmv">288 млн ₽</span>
                <span class="m2-bar-rev">Выручка: 24,5 млн ₽</span>
              </div>
              <div class="m2-bar-pair">
                <div class="m2-bar-gmv-fill" style="height:98px;width:52px;"></div>
              </div>
              <div class="m2-bar-lbl">Год 3 · 10+ рег.</div>
            </div>
          </div>
        </div>

        <div class="m2-table-wrap">
          <table class="m2-tbl">
            <thead>
              <tr>
                <th>Этап</th>
                <th class="num">Платящие</th>
                <th class="num">GMV</th>
                <th class="num">Выручка</th>
                <th class="num">Доля</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Год 1 · РС(Я)</td>
                <td class="num">900</td>
                <td class="num">28,8 млн ₽</td>
                <td class="num is-green">2,85 млн ₽</td>
                <td class="num">2,3% РС(Я)</td>
              </tr>
              <tr>
                <td>Год 2 · ДФО</td>
                <td class="num">3 500</td>
                <td class="num">112 млн ₽</td>
                <td class="num is-green">9,5 млн ₽</td>
                <td class="num">1,2% ДФО</td>
              </tr>
              <tr>
                <td>Год 3 · 10+ рег.</td>
                <td class="num">9 000</td>
                <td class="num">288 млн ₽</td>
                <td class="num is-green">24,5 млн ₽</td>
                <td class="num is-gold">3,0% SAM</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="m2-units">
          <div class="m2-unit">
            <div class="m2-unit-val">32 000 ₽ / год</div>
            <div class="m2-unit-desc">
              средний GMV на 1 платящего ученика (~27 уроков и мини-группы; верх воронки — бесплатный ИИ-тренажёр)
            </div>
          </div>
          <div class="m2-unit">
            <div class="m2-unit-val is-gold">6% + PRO = 8,5%</div>
            <div class="m2-unit-desc">
              комиссия 6% по СБП («5% сервис + 1% СБП») + PRO-подписки репетиторов 1 490 ₽/мес и сбор за лида
            </div>
          </div>
        </div>

        <div class="m2-sources">
          Источники: ИСИЭЗ НИУ ВШЭ, SuperJob, Smart Ranking, Минобрнауки РС(Я) (2025–2026)
        </div>
      </aside>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · Описание рынка и стратегия развития</span>
    <span class="slide-ftr-num">Слайд 02</span>
  </footer>
</section>
"""


def positioning_map_svg() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 470 305" fill="none">'
        "<defs>"
        '<marker id="m3-arr" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">'
        '<path d="M0 0.8L6 3.5L0 6.2Z" fill="#4ADE80"/>'
        "</marker>"
        '<marker id="m3-ax" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
        '<path d="M0 0.5L5.5 3L0 5.5Z" fill="#64748B"/>'
        "</marker>"
        '<radialGradient id="m3-glow" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="#16A34A" stop-opacity="0.45"/>'
        '<stop offset="65%" stop-color="#0070FF" stop-opacity="0.20"/>'
        '<stop offset="100%" stop-color="#16A34A" stop-opacity="0"/>'
        "</radialGradient>"
        "</defs>"
        # Target top-right quadrant highlight
        '<rect x="235" y="28" width="219" height="120" rx="12" fill="rgba(22, 163, 74, 0.11)" stroke="rgba(74, 222, 128, 0.34)" stroke-dasharray="4 4"/>'
        '<text x="444" y="45" text-anchor="end" fill="#4ADE80" font-size="10.5" font-weight="800" letter-spacing="0.04em" font-family="-apple-system, Inter, sans-serif">СВОБОДНАЯ НИША</text>'
        # Quadrant crosshairs
        '<line x1="235" y1="28" x2="235" y2="270" stroke="rgba(255,255,255,0.12)" stroke-dasharray="4 4"/>'
        '<line x1="36" y1="148" x2="454" y2="148" stroke="rgba(255,255,255,0.12)" stroke-dasharray="4 4"/>'
        # Axes
        '<line x1="36" y1="270" x2="36" y2="24" stroke="#64748B" stroke-width="1.5" marker-end="url(#m3-ax)"/>'
        '<line x1="36" y1="270" x2="454" y2="270" stroke="#64748B" stroke-width="1.5" marker-end="url(#m3-ax)"/>'
        # Axis labels
        '<text x="44" y="16" fill="#CBD5E1" font-size="11.5" font-weight="700" font-family="-apple-system, Inter, sans-serif">↑ Доступность цены для семьи</text>'
        '<text x="46" y="42" fill="#94A3B8" font-size="10" font-weight="600" font-family="-apple-system, Inter, sans-serif">Комиссия 0–6%</text>'
        '<text x="46" y="261" fill="#94A3B8" font-size="10" font-weight="600" font-family="-apple-system, Inter, sans-serif">Наценка 25–40%</text>'
        '<text x="38" y="292" text-anchor="start" fill="#64748B" font-size="10.5" font-weight="600" font-family="-apple-system, Inter, sans-serif">Низкая</text>'
        '<text x="246" y="292" text-anchor="middle" fill="#CBD5E1" font-size="11.5" font-weight="700" font-family="-apple-system, Inter, sans-serif">Технологичность, ИИ и безопасность →</text>'
        '<text x="454" y="292" text-anchor="end" fill="#64748B" font-size="10.5" font-weight="600" font-family="-apple-system, Inter, sans-serif">Высокая</text>'
        # Migration arrow from Chats -> Vektor
        '<path d="M126 76 Q238 42 346 78" stroke="#4ADE80" stroke-width="1.7" stroke-dasharray="4 3" marker-end="url(#m3-arr)"/>'
        '<text x="236" y="50" text-anchor="middle" fill="#86EFAC" font-size="9.5" font-weight="700" font-family="-apple-system, Inter, sans-serif">миграция спроса</text>'
        # Point 1: Chats WA / Ykt / Avito (top-left)
        '<circle cx="108" cy="86" r="8" fill="#F59E0B" stroke="#FEF3C7" stroke-width="1.5"/>'
        '<text x="108" y="112" text-anchor="middle" fill="#FDE68A" font-size="11.5" font-weight="800" font-family="-apple-system, Inter, sans-serif">Чаты WA / Ykt / Авито</text>'
        '<text x="108" y="127" text-anchor="middle" fill="#94A3B8" font-size="10" font-weight="600" font-family="-apple-system, Inter, sans-serif">~70% РС(Я) · нет гарантий</text>'
        # Point 2: Profi / Repetit (bottom-left-center)
        '<circle cx="146" cy="204" r="7.5" fill="#64748B" stroke="#CBD5E1" stroke-width="1.5"/>'
        '<text x="146" y="227" text-anchor="middle" fill="#E2E8F0" font-size="11.5" font-weight="700" font-family="-apple-system, Inter, sans-serif">Профи.ру / Репетит</text>'
        '<text x="146" y="241" text-anchor="middle" fill="#94A3B8" font-size="10" font-weight="600" font-family="-apple-system, Inter, sans-serif">дорогие отклики 15–25%</text>'
        # Point 3: Online schools (bottom-right)
        '<circle cx="356" cy="204" r="8" fill="#8B5CF6" stroke="#DDD6FE" stroke-width="1.5"/>'
        '<text x="356" y="227" text-anchor="middle" fill="#DDD6FE" font-size="11.5" font-weight="800" font-family="-apple-system, Inter, sans-serif">Онлайн-школы</text>'
        '<text x="356" y="241" text-anchor="middle" fill="#94A3B8" font-size="10" font-weight="600" font-family="-apple-system, Inter, sans-serif">Умскул, Фоксфорд · 25–40%</text>'
        # Point 4: VEKTOR (top-right target)
        '<circle cx="366" cy="86" r="24" fill="url(#m3-glow)"/>'
        '<circle cx="366" cy="86" r="14" fill="rgba(22, 163, 74, 0.24)" stroke="#4ADE80" stroke-width="1.5"/>'
        '<circle cx="366" cy="86" r="8" fill="#16A34A" stroke="#FFFFFF" stroke-width="2"/>'
        '<text x="366" y="118" text-anchor="middle" fill="#FFFFFF" font-size="13.5" font-weight="900" letter-spacing="0.03em" font-family="-apple-system, Inter, sans-serif">ВЕКТОР</text>'
        '<text x="366" y="134" text-anchor="middle" fill="#60A5FA" font-size="10.5" font-weight="800" font-family="-apple-system, Inter, sans-serif">6% СБП + ИИ 0 ₽</text>'
        "</svg>"
    )


def slide_03() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="m3-body">
    <div class="m3-hdr">
      <div class="m3-pill">
        <span class="m3-pill-dot"></span>
        <span>Конкурентный анализ · Продуктовое позиционирование</span>
      </div>
      <h1 class="m3-h1">
        Место продуктов «Вектора» <span class="m3-h1-accent">на конкурентной карте</span>
      </h1>
      <p class="m3-sub">
        Объединяем ценовую доступность локальных чатов с безопасностью оплаты, индексом реальных цен и ИИ-тренажёром федерального уровня.
      </p>
    </div>

    <main class="m3-grid">
      <div class="m3-left">
        <section class="m3-matrix-card">
          <table class="m3-tbl">
            <thead>
              <tr>
                <th>Критерий</th>
                <th>Чаты WA / Ykt</th>
                <th>Профи / Репетит</th>
                <th>Онлайн-школы</th>
                <th class="is-vektor">Вектор</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Комиссия / наценка</td>
                <td class="is-warn">0% (хаос)</td>
                <td class="is-muted">15–25% отклики</td>
                <td class="is-bad">25–40%</td>
                <td class="is-vektor-green">6% (СБП)</td>
              </tr>
              <tr>
                <td>Ценообразование</td>
                <td class="is-muted">Вручную</td>
                <td class="is-muted">Фикс / торг</td>
                <td class="is-bad">Пакеты, дорого</td>
                <td class="is-vektor">Своя цена + ИИ</td>
              </tr>
              <tr>
                <td>Безопасная оплата</td>
                <td class="is-bad">✕ Переводы</td>
                <td class="is-bad">✕ Вне сервиса</td>
                <td class="is-ok">✓ Предоплата</td>
                <td class="is-vektor-green">✓ Эскроу СБП</td>
              </tr>
              <tr>
                <td>ИИ-тренажёр ФИПИ</td>
                <td class="is-bad">✕ Нет</td>
                <td class="is-bad">✕ Нет</td>
                <td class="is-warn">◐ В пакете</td>
                <td class="is-vektor-green">✓ Бесплатно 24/7</td>
              </tr>
              <tr>
                <td>Фокус РС(Я) / МСК+6</td>
                <td class="is-ok">✓ Местные</td>
                <td class="is-warn">◐ Мало в сёлах</td>
                <td class="is-bad">✕ Фокус на МСК</td>
                <td class="is-vektor">✓ РС(Я) и ДФО</td>
              </tr>
              <tr>
                <td>Привлечение лидов</td>
                <td class="is-muted">✕ Ручной поиск</td>
                <td class="is-warn">✕ Платн. отклик</td>
                <td class="is-muted">✕ Дорогой таргет</td>
                <td class="is-vektor">✓ Big Data-поток</td>
              </tr>
            </tbody>
          </table>
        </section>

        <div class="m3-triad">
          <article class="m3-mod">
            <div class="m3-mod-head">
              <div class="m3-mod-top">
                <span class="m3-mod-num">01</span>
                <span class="m3-mod-badge">Точка входа · 0 ₽</span>
              </div>
              <div>
                <h2 class="m3-mod-title">ИИ-тренажёр ЕГЭ/ОГЭ</h2>
                <p class="m3-mod-text" style="margin-top:6px;">
                  Бесплатные тесты <strong>ФИПИ</strong>, разбор ошибок и сочинений 24/7. Снижает CAC и экономит семье <strong>25–35%</strong> на часах репетитора.
                </p>
              </div>
            </div>
            <div class="m3-mod-foot">Рост виральности · 0 ₽ за вход</div>
          </article>

          <article class="m3-mod">
            <div class="m3-mod-head">
              <div class="m3-mod-top">
                <span class="m3-mod-num">02</span>
                <span class="m3-mod-badge is-gold">Аналитика спроса</span>
              </div>
              <div>
                <h2 class="m3-mod-title">Big Data-оркестратор</h2>
                <p class="m3-mod-text" style="margin-top:6px;">
                  Сканирует <strong>1 000+ чатов</strong> WA, Доску Ykt и Авито: строит индекс реальных цен и переводит спрос в платформу.
                </p>
              </div>
            </div>
            <div class="m3-mod-foot is-gold">1 000+ чатов · живой индекс цен</div>
          </article>

          <article class="m3-mod is-accent">
            <div class="m3-mod-head">
              <div class="m3-mod-top">
                <span class="m3-mod-num">03</span>
                <span class="m3-mod-badge is-blue">Монетизация · 6%</span>
              </div>
              <div>
                <h2 class="m3-mod-title">Биржа + Эскроу СБП</h2>
                <p class="m3-mod-text" style="margin-top:6px;">
                  Подбор проверенного педагога по <strong>своей цене</strong>, расписание и безопасный сплит СБП вместо серых переводов на карту.
                </p>
              </div>
            </div>
            <div class="m3-mod-foot is-blue">94% педагогу · эскроу СБП</div>
          </article>
        </div>
      </div>

      <aside class="m3-right">
        <div class="m3-panel-hdr">
          <span class="m3-panel-title">Карта позиционирования</span>
          <span class="m3-niche-pill">Свободная ниша</span>
        </div>

        <div class="m3-map-box">
          {positioning_map_svg()}
        </div>

        <div class="m3-moats">
          <div class="m3-moat">
            <div class="m3-moat-title">
              <span class="m3-moat-dot"></span>
              Защитный ров 1 · В 4–6× выгоднее аналогов
            </div>
            <p class="m3-moat-text">
              Комиссия <strong>6% (СБП)</strong> против <strong>25–40%</strong> наценки онлайн-школ и платных откликов <strong>15–25%</strong> делает обход платформы экономически невыгодным для репетитора.
            </p>
          </div>

          <div class="m3-moat">
            <div class="m3-moat-title">
              <span class="m3-moat-dot is-blue"></span>
              Защитный ров 2 · Локальные данные + бесплатный ИИ
            </div>
            <p class="m3-moat-text">
              Собственный <strong>Big Data-оркестратор</strong> по чатам РС(Я)/ДФО и бесплатный <strong>ИИ-тренажёр ФИПИ</strong> формируют устойчивый органический поток без перегрева рекламного бюджета.
            </p>
          </div>
        </div>

        <div class="m3-sources">
          Анализ публичных тарифов и условий площадок РФ и РС(Я), 2025–2026
        </div>
      </aside>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · Описание рынка и стратегия развития</span>
    <span class="slide-ftr-num">Слайд 03</span>
  </footer>
</section>
"""


def slide_04() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="m4-body">
    <div class="m4-hdr">
      <div class="m4-pill">
        <span class="m4-pill-dot"></span>
        <span>Маркетинговый план · Go-to-Market в РС(Я) и ДФО</span>
      </div>
      <h1 class="m4-h1">
        Стратегия привлечения и&nbsp;<span class="m4-h1-accent">воронка роста «Вектора»</span>
      </h1>
      <p class="m4-sub">
        <strong>100% маркетинга Года 1 (550 000 ₽)</strong> финансируется из собственных средств ООО «СмартОм»; бесплатный ИИ-тренажёр снижает CAC до <strong>610 ₽</strong>.
      </p>
    </div>

    <main class="m4-grid">
      <div class="m4-left">
        <div class="m4-channels">
          <article class="m4-ch-card is-accent">
            <div class="m4-ch-head">
              <div class="m4-ch-top">
                <span class="m4-ch-num">01</span>
                <span class="m4-ch-budget">280 тыс. ₽ · 51%</span>
              </div>
              <div>
                <h2 class="m4-ch-title">Таргет ВК, Telegram и Доска Ykt</h2>
                <p class="m4-ch-text" style="margin-top:6px;">
                  Гео-реклама по Якутску и 34 улусам на родителей и 8–11 классы. Главный вход: <strong>«Бесплатная ИИ-диагностика ЕГЭ/ОГЭ за 15 мин»</strong>.
                </p>
              </div>
            </div>
            <div class="m4-ch-foot">~2 500 регистраций · CPL ~112–220 ₽</div>
          </article>

          <article class="m4-ch-card">
            <div class="m4-ch-head">
              <div class="m4-ch-top">
                <span class="m4-ch-num">02</span>
                <span class="m4-ch-budget is-green">120 тыс. ₽ · 22%</span>
              </div>
              <div>
                <h2 class="m4-ch-title">Школы, улусы и виральность</h2>
                <p class="m4-ch-text" style="margin-top:6px;">
                  Пилоты со школами и ЦОПП, рассылки в родительские чаты и рефералка: <strong>«пригласи одноклассника → +50 проверок ИИ»</strong>.
                </p>
              </div>
            </div>
            <div class="m4-ch-foot is-green">~1 400 органических учеников</div>
          </article>

          <article class="m4-ch-card">
            <div class="m4-ch-head">
              <div class="m4-ch-top">
                <span class="m4-ch-num">03</span>
                <span class="m4-ch-budget is-gold">90 тыс. ₽ · 16%</span>
              </div>
              <div>
                <h2 class="m4-ch-title">Big Data-онбординг педагогов</h2>
                <p class="m4-ch-text" style="margin-top:6px;">
                  Оркестратор находит репетиторов в чатах WA, Ykt и Авито и переводит на площадку без платы за отклик (<strong>94% по СБП</strong>).
                </p>
              </div>
            </div>
            <div class="m4-ch-foot is-gold">150+ активных педагогов в Год 1</div>
          </article>

          <article class="m4-ch-card">
            <div class="m4-ch-head">
              <div class="m4-ch-top">
                <span class="m4-ch-num">04</span>
                <span class="m4-ch-budget is-violet">60 тыс. ₽ · 11%</span>
              </div>
              <div>
                <h2 class="m4-ch-title">Марафоны ЕГЭ/ОГЭ и PR</h2>
                <p class="m4-ch-text" style="margin-top:6px;">
                  Открытые пробники ФИПИ, разборы ловушек экзамена в Telegram и публикации в медиа Якутии перед весенним пиком.
                </p>
              </div>
            </div>
            <div class="m4-ch-foot is-violet">~600 учеников · пик CR в М8–М11</div>
          </article>
        </div>

        <section class="m4-seasons">
          <div class="m4-seasons-hdr">
            <span>Сезонный календарь маркетинга (М3–М12)</span>
            <span class="m4-seasons-sub">Запуск сразу после 2-месячной разработки</span>
          </div>
          <div class="m4-season-grid">
            <div class="m4-season-box">
              <div class="m4-season-tag">М3–М5 · Старт в РС(Я)</div>
              <div class="m4-season-desc">Набор первых 150 педагогов, запуск ИИ-диагностики и таргета в Якутске и улусах.</div>
            </div>
            <div class="m4-season-box">
              <div class="m4-season-tag is-gold">М6–М8 · Зимние пробники</div>
              <div class="m4-season-desc">Школьные челленджи, перевод пользователей ИИ-тренажёра в платные уроки.</div>
            </div>
            <div class="m4-season-box">
              <div class="m4-season-tag is-green">М9–М12 · Пик ЕГЭ и ДФО</div>
              <div class="m4-season-desc">Интенсивные мини-группы перед экзаменами и выход рекламы на города ДФО.</div>
            </div>
          </div>
        </section>
      </div>

      <aside class="m4-right">
        <div class="m4-panel-hdr">
          <span class="m4-panel-title">Воронка привлечения · Год 1 (РС(Я))</span>
          <span class="m4-ltv-pill">LTV / CAC = 5,2×</span>
        </div>

        <div class="m4-funnel">
          <div class="m4-f-step">
            <div class="m4-f-top">
              <span class="m4-f-name">1. Охват в РС(Я) (ВК, TG, Ykt, школы)</span>
              <div class="m4-f-meta">
                <span class="m4-f-val">35 000+</span>
              </div>
            </div>
            <div class="m4-f-track"><div class="m4-f-fill c-blue" style="width:100%;"></div></div>
          </div>

          <div class="m4-f-step">
            <div class="m4-f-top">
              <span class="m4-f-name">2. Регистрация в ИИ-тренажёре (0 ₽)</span>
              <div class="m4-f-meta">
                <span class="m4-f-cr">CR 13% · 122 ₽</span>
                <span class="m4-f-val is-blue">4 500 уч.</span>
              </div>
            </div>
            <div class="m4-f-track"><div class="m4-f-fill c-sky" style="width:72%;"></div></div>
          </div>

          <div class="m4-f-step">
            <div class="m4-f-top">
              <span class="m4-f-name">3. Пробный урок и подбор педагога</span>
              <div class="m4-f-meta">
                <span class="m4-f-cr">CR 30%</span>
                <span class="m4-f-val is-gold">1 350 уч.</span>
              </div>
            </div>
            <div class="m4-f-track"><div class="m4-f-fill c-gold" style="width:48%;"></div></div>
          </div>

          <div class="m4-f-step">
            <div class="m4-f-top">
              <span class="m4-f-name">4. Активные платящие ученики</span>
              <div class="m4-f-meta">
                <span class="m4-f-cr">CR 67%</span>
                <span class="m4-f-val is-green">900 уч.</span>
              </div>
            </div>
            <div class="m4-f-track"><div class="m4-f-fill c-green" style="width:32%;"></div></div>
          </div>
        </div>

        <div class="m4-kpis">
          <div class="m4-kpi">
            <div class="m4-kpi-val">550 тыс. ₽</div>
            <div class="m4-kpi-lbl">бюджет рекламы Года 1 (100% свои средства)</div>
          </div>
          <div class="m4-kpi">
            <div class="m4-kpi-val is-blue">610 ₽</div>
            <div class="m4-kpi-lbl">blended CAC на 1 платящего ученика</div>
          </div>
          <div class="m4-kpi">
            <div class="m4-kpi-val is-green">3 160 ₽</div>
            <div class="m4-kpi-lbl">LTV выручки платформы с ученика за год</div>
          </div>
          <div class="m4-kpi">
            <div class="m4-kpi-val is-gold">1-й месяц</div>
            <div class="m4-kpi-lbl">окупаемость CAC с 1-го депозита 5&nbsp;000&nbsp;₽</div>
          </div>
        </div>

        <div class="m4-retention">
          <strong>Механика удержания (Retention):</strong> ежедневные повторы слабых тем в ИИ-тренажёре и еженедельные отчёты родителю по прогрессу удерживают семью <strong>6–9 месяцев</strong> (900 уч. → <strong>28,8 млн ₽ GMV</strong> в Год 1).
        </div>
      </aside>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · Описание рынка и стратегия развития</span>
    <span class="slide-ftr-num">Слайд 04</span>
  </footer>
</section>
"""


def slide_05() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="m5-body">
    <div class="m5-hdr">
      <div class="m5-pill">
        <span class="m5-pill-dot"></span>
        <span>Финансовый план · P&amp;L и юнит-экономика (3 года)</span>
      </div>
      <h1 class="m5-h1">
        Финансовая модель и&nbsp;<span class="m5-h1-accent">выход на прибыль «Вектора»</span>
      </h1>
      <p class="m5-sub">
        Грант <strong>2&nbsp;млн&nbsp;₽</strong> + собственные <strong>1&nbsp;млн&nbsp;₽</strong> закрывают разработку и запуск в РС(Я); проект выходит в операционный плюс на <strong>10-м месяце</strong>.
      </p>
    </div>

    <main class="m5-grid">
      <div class="m5-left">
        <section class="m5-pnl-card">
          <table class="m5-tbl">
            <thead>
              <tr>
                <th>Показатель, млн&nbsp;₽</th>
                <th>Год&nbsp;1 · РС(Я)</th>
                <th>Год&nbsp;2 · ДФО</th>
                <th>Год&nbsp;3 · РФ</th>
                <th class="is-tot">Итого 3&nbsp;г.</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Оборот уроков (GMV)</td>
                <td>28,80</td>
                <td>112,00</td>
                <td>288,00</td>
                <td>428,80</td>
              </tr>
              <tr class="is-rev">
                <td>Выручка платформы (итого)</td>
                <td>2,85</td>
                <td>9,50</td>
                <td>24,50</td>
                <td>36,85</td>
              </tr>
              <tr class="is-sub">
                <td>· Комиссия 6% (СБП-сплит)</td>
                <td>1,73</td>
                <td>6,72</td>
                <td>17,28</td>
                <td>25,73</td>
              </tr>
              <tr class="is-sub">
                <td>· PRO-подписки и лид-сбор</td>
                <td>1,12</td>
                <td>2,78</td>
                <td>7,22</td>
                <td>11,12</td>
              </tr>
              <tr class="is-exp">
                <td>Расходы (OPEX + разработка)</td>
                <td>3,20</td>
                <td>7,10</td>
                <td>15,50</td>
                <td>25,80</td>
              </tr>
              <tr class="is-sub">
                <td>· Команда, разработка и аудит</td>
                <td>1,30</td>
                <td>2,40</td>
                <td>4,80</td>
                <td>8,50</td>
              </tr>
              <tr class="is-sub">
                <td>· ИИ-модели, облако РФ и СБП</td>
                <td>1,35</td>
                <td>2,60</td>
                <td>5,90</td>
                <td>9,85</td>
              </tr>
              <tr class="is-sub">
                <td>· Маркетинг и привлечение</td>
                <td>0,55</td>
                <td>2,10</td>
                <td>4,80</td>
                <td>7,45</td>
              </tr>
              <tr class="is-ebitda">
                <td>Операционная прибыль</td>
                <td class="is-neg">−0,35</td>
                <td>+2,40</td>
                <td>+9,00</td>
                <td>+11,05</td>
              </tr>
              <tr class="is-margin">
                <td>Рентабельность по прибыли</td>
                <td class="is-inv">инвест.</td>
                <td>25,3%</td>
                <td>36,7%</td>
                <td>30,0%</td>
              </tr>
            </tbody>
          </table>
        </section>

        <div class="m5-units">
          <article class="m5-u-card is-accent">
            <div class="m5-u-head">
              <div class="m5-u-top">
                <span class="m5-u-num">01</span>
                <span class="m5-u-badge">Урок 1&nbsp;200&nbsp;₽</span>
              </div>
              <div>
                <h2 class="m5-u-title">Юнит-экономика СБП</h2>
                <p class="m5-u-text" style="margin-top:5px;">
                  <strong>94% (1&nbsp;128&nbsp;₽)</strong> педагогу, <strong>6% (72&nbsp;₽)</strong> платформе, шлюз СБП <strong>−8,4&nbsp;₽</strong> → чистая маржа <strong>+63,6&nbsp;₽</strong> с урока.
                </p>
              </div>
            </div>
            <div class="m5-u-foot">88% валовая маржа комиссии</div>
          </article>

          <article class="m5-u-card">
            <div class="m5-u-head">
              <div class="m5-u-top">
                <span class="m5-u-num">02</span>
                <span class="m5-u-badge is-gold">Агент 152-ФЗ</span>
              </div>
              <div>
                <h2 class="m5-u-title">Налоги (ООО «СмартОм»)</h2>
                <p class="m5-u-text" style="margin-top:5px;">
                  Агентский сплит СБП: налоговая база — только <strong>комиссия 6% и PRO</strong>, без транзита средств репетиторов.
                </p>
              </div>
            </div>
            <div class="m5-u-foot is-gold">Аккредитованная ИТ-компания</div>
          </article>

          <article class="m5-u-card">
            <div class="m5-u-head">
              <div class="m5-u-top">
                <span class="m5-u-num">03</span>
                <span class="m5-u-badge is-blue">Старт · 3,0&nbsp;млн&nbsp;₽</span>
              </div>
              <div>
                <h2 class="m5-u-title">Структура запуска</h2>
                <p class="m5-u-text" style="margin-top:5px;">
                  <strong>2,0&nbsp;млн&nbsp;₽</strong> грант (код, ИИ, аудит) + <strong>1,0&nbsp;млн&nbsp;₽</strong> свои (550&nbsp;тыс. реклама, резерв ИИ, СБП).
                </p>
              </div>
            </div>
            <div class="m5-u-foot is-blue">Софинансирование 50% к гранту</div>
          </article>
        </div>
      </div>

      <aside class="m5-right">
        <div class="m5-panel-hdr">
          <span class="m5-panel-title">Выручка vs расходы · 3 года</span>
          <span class="m5-margin-pill">Маржа 36,7%</span>
        </div>

        <div class="m5-chart-box">
          <div class="m5-chart-top">
            <span>Динамика выручки и затрат (млн&nbsp;₽)</span>
            <div class="m5-chart-leg">
              <span><i class="m5-c-dot" style="background:#0070FF;"></i>Выручка</span>
              <span><i class="m5-c-dot" style="background:#64748B;"></i>Расходы</span>
            </div>
          </div>

          <div class="m5-bars">
            <div class="m5-bar-col">
              <span class="m5-prof-pill is-neg">−0,35&nbsp;млн&nbsp;₽</span>
              <div class="m5-pair">
                <div class="m5-bar-wrap">
                  <span class="m5-bar-num">2,85</span>
                  <div class="m5-bar-rev" style="height:16px;"></div>
                </div>
                <div class="m5-bar-wrap">
                  <span class="m5-bar-num is-opex">3,20</span>
                  <div class="m5-bar-opex" style="height:18px;"></div>
                </div>
              </div>
              <div class="m5-bar-lbl">Год&nbsp;1 · РС(Я)</div>
            </div>

            <div class="m5-bar-col">
              <span class="m5-prof-pill">+2,40&nbsp;млн&nbsp;₽</span>
              <div class="m5-pair">
                <div class="m5-bar-wrap">
                  <span class="m5-bar-num">9,50</span>
                  <div class="m5-bar-rev" style="height:46px;"></div>
                </div>
                <div class="m5-bar-wrap">
                  <span class="m5-bar-num is-opex">7,10</span>
                  <div class="m5-bar-opex" style="height:34px;"></div>
                </div>
              </div>
              <div class="m5-bar-lbl">Год&nbsp;2 · ДФО</div>
            </div>

            <div class="m5-bar-col">
              <span class="m5-prof-pill">+9,00&nbsp;млн&nbsp;₽</span>
              <div class="m5-pair">
                <div class="m5-bar-wrap">
                  <span class="m5-bar-num">24,50</span>
                  <div class="m5-bar-rev" style="height:112px;"></div>
                </div>
                <div class="m5-bar-wrap">
                  <span class="m5-bar-num is-opex">15,50</span>
                  <div class="m5-bar-opex" style="height:71px;"></div>
                </div>
              </div>
              <div class="m5-bar-lbl">Год&nbsp;3 · 10+&nbsp;рег.</div>
            </div>
          </div>
        </div>

        <div class="m5-kpis">
          <div class="m5-kpi">
            <div class="m5-kpi-val is-blue">10-й мес.</div>
            <div class="m5-kpi-lbl">точка операционной безубыточности (мес. плюс)</div>
          </div>
          <div class="m5-kpi">
            <div class="m5-kpi-val is-gold">18-й мес.</div>
            <div class="m5-kpi-lbl">полная окупаемость бюджета запуска 3,0&nbsp;млн&nbsp;₽</div>
          </div>
          <div class="m5-kpi">
            <div class="m5-kpi-val is-green">88%</div>
            <div class="m5-kpi-lbl">маржа комиссии СБП (вместо эквайринга 3,4%)</div>
          </div>
          <div class="m5-kpi">
            <div class="m5-kpi-val is-green">+11,05&nbsp;млн&nbsp;₽</div>
            <div class="m5-kpi-lbl">накопленная операционная прибыль за 3 года</div>
          </div>
        </div>

        <div class="m5-safety">
          <strong>Финансовая устойчивость:</strong> с учётом гранта <strong>2&nbsp;млн&nbsp;₽</strong> чистый резерв кэша к концу Года&nbsp;1 составляет <strong>+1,65&nbsp;млн&nbsp;₽</strong> — масштабирование на ДФО идёт без кредитов и кассовых разрывов.
        </div>
      </aside>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · Описание рынка и стратегия развития</span>
    <span class="slide-ftr-num">Слайд 05</span>
  </footer>
</section>
"""


def slide_06() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="m6-body">
    <div class="m6-hdr">
      <div class="m6-pill">
        <span class="m6-pill-dot"></span>
        <span>Дорожная карта проекта · От запуска за 60&nbsp;дней до масштаба РФ</span>
      </div>
      <h1 class="m6-h1">
        Запуск за&nbsp;<span class="m6-h1-accent">2&nbsp;месяца</span> — и план роста на&nbsp;3&nbsp;года
      </h1>
      <p class="m6-sub">
        Рабочий MVP уже собран: грант ускоряет <strong>60-дневный</strong> инженерный спринт и пилот в РС(Я), а далее проект масштабируется на ДФО и РФ за счёт собственной прибыли.
      </p>
    </div>

    <div class="m6-gantt">
      <div class="m6-g-top">
        <span class="m6-g-eye">Таймлайн реализации · 36&nbsp;месяцев (Год&nbsp;1 грант + Годы&nbsp;2–3 масштаб)</span>
        <div class="m6-g-pills">
          <span class="m6-g-pill is-blue">60&nbsp;дней · Промышленный релиз</span>
          <span class="m6-g-pill is-green">7 / 7&nbsp;KPI · Закрытие за Год&nbsp;1</span>
        </div>
      </div>

      <div class="m6-g-bars">
        <div class="m6-g-seg is-s1">
          <span class="m6-g-seg-title">М1–М2 · 60&nbsp;дней</span>
          <span class="m6-g-seg-sub">Big Data-спринт, ИИ, аудит и релиз</span>
        </div>
        <div class="m6-g-seg is-s2">
          <span class="m6-g-seg-title">М3–М12 · 10&nbsp;мес.</span>
          <span class="m6-g-seg-sub">Рост в РС(Я) · М10 плюс · 7/7 KPI</span>
        </div>
        <div class="m6-g-seg is-s3">
          <span class="m6-g-seg-title">Год&nbsp;2 · М13–М24</span>
          <span class="m6-g-seg-sub">Экспансия ДФО · Окупаемость М18</span>
        </div>
        <div class="m6-g-seg is-s4">
          <span class="m6-g-seg-title">Год&nbsp;3 · М25–М36</span>
          <span class="m6-g-seg-sub">10+ рег. РФ · 3,0% SAM · 24,5&nbsp;млн&nbsp;₽</span>
        </div>
      </div>

      <div class="m6-ruler">
        <span class="m6-tick is-blue">М1 · Старт гранта</span>
        <span class="m6-tick is-blue">М2 · Релиз Д60</span>
        <span class="m6-tick is-green">М10 · Мес. плюс</span>
        <span class="m6-tick is-green">М12 · 7/7 KPI</span>
        <span class="m6-tick is-violet">М18 · Окупаемость</span>
        <span class="m6-tick is-gold">М36 · 288&nbsp;млн GMV</span>
      </div>
    </div>

    <div class="m6-stages">
      <article class="m6-card is-s1">
        <div class="m6-card-head">
          <div class="m6-card-top">
            <span class="m6-card-eyebrow">М1–М2 · Спринт</span>
            <span class="m6-badge is-blue">60&nbsp;дней</span>
          </div>
          <h2 class="m6-card-title">Запуск за 2&nbsp;месяца</h2>
          <div class="m6-list">
            <div class="m6-item">
              <span class="m6-dot is-blue"></span>
              <span>Кластер <strong>Big Data РФ</strong> (Kafka, Redis, Polars, pgvector) и UCB1-оркестратор по 1&nbsp;000+ чатов WA/Ykt.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-blue"></span>
              <span><strong>ИИ-тренажёр ФИПИ</strong> (2-я часть, сочинения) и безопасный эскроу <strong>СБП (6%)</strong>.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-blue"></span>
              <span>Аудит 5&nbsp;специалистов <strong>ООО «СмартОм»</strong> (DS, ML, DevOps, QA, 152-ФЗ) и старт.</span>
            </div>
          </div>
        </div>
        <div class="m6-res is-blue">✓ Д60: промышленный релиз в РС(Я)</div>
      </article>

      <article class="m6-card is-s2">
        <div class="m6-card-head">
          <div class="m6-card-top">
            <span class="m6-card-eyebrow">М3–М12 · Пилот</span>
            <span class="m6-badge is-green">Год&nbsp;1</span>
          </div>
          <h2 class="m6-card-title">Рост в Якутии и KPI</h2>
          <div class="m6-list">
            <div class="m6-item">
              <span class="m6-dot is-green"></span>
              <span>Реклама в Якутске и 34&nbsp;улусах на свои <strong>550&nbsp;тыс.&nbsp;₽</strong> + пилоты со школами и ЦОПП.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-green"></span>
              <span><strong>4&nbsp;500</strong> уч. в ИИ → <strong>900</strong> платящих → <strong>150+</strong> педагогов; выход в мес. плюс на <strong>М10</strong>.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-green"></span>
              <span>Статья с Лабораторией ИИ, конференция, передача датасетов и весов моделей.</span>
            </div>
          </div>
        </div>
        <div class="m6-res is-green">✓ М12: 2,85&nbsp;млн выр. · 7/7 KPI</div>
      </article>

      <article class="m6-card is-s3">
        <div class="m6-card-head">
          <div class="m6-card-top">
            <span class="m6-card-eyebrow">М13–М24 · ДФО</span>
            <span class="m6-badge is-violet">Год&nbsp;2</span>
          </div>
          <h2 class="m6-card-title">Выход на ДФО</h2>
          <div class="m6-list">
            <div class="m6-item">
              <span class="m6-dot is-violet"></span>
              <span>Тиражирование <strong>Big Data-оркестратора</strong> на Владивосток, Хабаровск, Читу и Улан-Удэ.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-violet"></span>
              <span>Рост без кредитов на кэш-буфере <strong>+1,65&nbsp;млн&nbsp;₽</strong>, запуск мини-групп и PRO <strong>1&nbsp;490&nbsp;₽/мес</strong>.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-violet"></span>
              <span>Полная окупаемость стартового бюджета <strong>3,0&nbsp;млн&nbsp;₽</strong> на <strong>18-м месяце</strong>.</span>
            </div>
          </div>
        </div>
        <div class="m6-res is-violet">✓ М24: 112&nbsp;млн GMV · +2,40&nbsp;млн приб.</div>
      </article>

      <article class="m6-card is-s4">
        <div class="m6-card-head">
          <div class="m6-card-top">
            <span class="m6-card-eyebrow">М25–М36 · РФ</span>
            <span class="m6-badge is-gold">Год&nbsp;3</span>
          </div>
          <h2 class="m6-card-title">10+ регионов РФ</h2>
          <div class="m6-list">
            <div class="m6-item">
              <span class="m6-dot is-gold"></span>
              <span>Выход в <strong>10+ регионов РФ</strong> с локальным сбором спроса и низкой комиссией <strong>6%</strong>.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-gold"></span>
              <span>Подключение школ (B2B2C-кабинеты), модули подготовки к олимпиадам и выбору вуза.</span>
            </div>
            <div class="m6-item">
              <span class="m6-dot is-gold"></span>
              <span><strong>45&nbsp;000+</strong> уч. в ИИ, <strong>9&nbsp;000</strong> платящих — доля <strong>3,0% SAM ДФО</strong> (до 10% в РС(Я)).</span>
            </div>
          </div>
        </div>
        <div class="m6-res is-gold">✓ М36: 24,5&nbsp;млн выр. · +9,00&nbsp;млн приб.</div>
      </article>
    </div>

    <div class="m6-bottom">
      <div class="m6-b-text">
        <strong>Готовы к запуску сразу после решения по гранту:</strong> рабочий MVP, аккредитованная команда ООО «СмартОм» и 1&nbsp;млн&nbsp;₽ софинансирования уже готовы — 60-дневный запуск защищён от технологических и кассовых рисков.
      </div>
      <div class="m6-metrics">
        <div class="m6-m-pill">
          <span class="m6-m-val">60&nbsp;дней</span>
          <span class="m6-m-lbl">до релиза</span>
        </div>
        <div class="m6-m-pill">
          <span class="m6-m-val is-green">7 / 7</span>
          <span class="m6-m-lbl">KPI гранта</span>
        </div>
        <div class="m6-m-pill">
          <span class="m6-m-val is-green">+11,05&nbsp;млн&nbsp;₽</span>
          <span class="m6-m-lbl">прибыль за 3&nbsp;г.</span>
        </div>
      </div>
    </div>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · t.me/willagex · +7 914 276-49-60 · willagegg@gmail.com</span>
    <span class="slide-ftr-num">Слайд 06</span>
  </footer>
</section>
"""


def main() -> None:
    slides = [slide_01(), slide_02(), slide_03(), slide_04(), slide_05(), slide_06()]
    assert len(slides) == TOTAL_SLIDES, f"Expected {TOTAL_SLIDES} slide, got {len(slides)}"
    html = (
        "<!DOCTYPE html>\n"
        '<html lang="ru">\n<head>\n'
        '<meta charset="utf-8">\n'
        "<title>Вектор · Описание рынка и стратегия развития</title>\n"
        f"<style>{CSS}</style>\n"
        "</head>\n<body>\n"
        + "\n".join(slides)
        + "\n</body>\n</html>\n"
    )
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"MARKET_DECK_HTML_OK {OUT_HTML} slides={len(slides)}")


if __name__ == "__main__":
    main()
