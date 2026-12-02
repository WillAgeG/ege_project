#!/usr/bin/env python3
"""Build the deep 3-slide Vektor SWOT Analysis presentation (swot_deck.html)."""

from pathlib import Path

DIR = Path(
    "/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/grant_deck_v2"
)
OUT_HTML = DIR / "swot_deck.html"
TOTAL_SLIDES = 3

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

/* Shared Header Pattern */
.sw-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
  min-height: 0;
  margin: 12px 0 10px 0;
  font-variant-numeric: tabular-nums;
}
.sw-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
}
.sw-pill {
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
.sw-pill.is-amber {
  background: rgba(217, 119, 6, 0.10);
  border-color: rgba(217, 119, 6, 0.28);
  color: #B45309;
}
.sw-pill.is-green {
  background: rgba(22, 163, 74, 0.09);
  border-color: rgba(22, 163, 74, 0.26);
  color: #15803D;
}
.sw-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}
.sw-h1 {
  font-size: 38px;
  font-weight: 900;
  line-height: 1.07;
  letter-spacing: -0.03em;
  color: #141517;
}
.sw-h1-accent {
  color: #0070FF;
}
.sw-sub {
  font-size: 15.8px;
  line-height: 1.36;
  color: #4B5563;
  font-weight: 500;
}
.sw-sub strong {
  color: #141517;
  font-weight: 700;
}

/* Slide 01 · Deep 2x2 SWOT Matrix */
.w1-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 15px;
  min-height: 0;
}
.w1-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  padding: 15px 19px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 9px;
  box-shadow: 0 6px 20px -10px rgba(15, 23, 42, 0.07);
}
.w1-card.is-s { border-top: 4px solid #16A34A; }
.w1-card.is-w { border-top: 4px solid #D97706; }
.w1-card.is-o { border-top: 4px solid #0070FF; }
.w1-card.is-t { border-top: 4px solid #DC2626; }
.w1-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 7px;
  border-bottom: 1px solid #F1F5F9;
}
.w1-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
}
.w1-letter {
  width: 31px;
  height: 31px;
  border-radius: 9px;
  font-size: 15.5px;
  font-weight: 900;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #FFFFFF;
  flex-shrink: 0;
}
.w1-letter.is-s { background: #16A34A; }
.w1-letter.is-w { background: #D97706; }
.w1-letter.is-o { background: #0070FF; }
.w1-letter.is-t { background: #DC2626; }
.w1-card-title {
  font-size: 17.5px;
  font-weight: 900;
  color: #141517;
  letter-spacing: -0.02em;
}
.w1-badge {
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 11.2px;
  font-weight: 800;
  white-space: nowrap;
}
.w1-badge.is-s { background: #ECFDF5; color: #15803D; }
.w1-badge.is-w { background: #FEF3C7; color: #B45309; }
.w1-badge.is-o { background: #EFF6FF; color: #0058CC; }
.w1-badge.is-t { background: #FEF2F2; color: #B91C1C; }
.w1-list {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 7px;
}
.w1-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  line-height: 1.35;
  color: #374151;
  font-weight: 500;
}
.w1-item strong {
  color: #141517;
  font-weight: 700;
}
.w1-code {
  flex-shrink: 0;
  min-width: 24px;
  padding: 1px 5px;
  border-radius: 5px;
  font-size: 10.5px;
  font-weight: 800;
  text-align: center;
  margin-top: 2px;
}
.w1-code.is-s { background: #ECFDF5; color: #15803D; }
.w1-code.is-w { background: #FEF3C7; color: #B45309; }
.w1-code.is-o { background: #EFF6FF; color: #0058CC; }
.w1-code.is-t { background: #FEF2F2; color: #B91C1C; }

/* Slide 02 · Budget Ceiling Stress-Test & Critical Risk Matrix */
.w2-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.18fr 0.82fr;
  gap: 24px;
  align-items: stretch;
  min-height: 0;
}
.w2-left {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  min-height: 0;
}
.w2-table-card {
  flex: 1;
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 20px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: 0 6px 20px -8px rgba(15, 23, 42, 0.06);
}
.w2-tbl {
  width: 100%;
  height: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  font-size: 12.6px;
}
.w2-tbl th {
  padding: 11px 12px;
  text-align: left;
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: #4B5563;
  background: #F9FAFB;
  border-bottom: 1px solid #E5E7EB;
}
.w2-tbl th.is-our {
  background: #EFF6FF;
  color: #0058CC;
}
.w2-tbl td {
  padding: 10px 12px;
  vertical-align: middle;
  color: #374151;
  font-weight: 500;
  border-bottom: 1px solid #F1F5F9;
  line-height: 1.34;
}
.w2-tbl td strong {
  color: #141517;
  font-weight: 700;
}
.w2-item-name {
  font-size: 13px;
  font-weight: 800;
  color: #141517;
  line-height: 1.24;
}
.w2-mkt-val {
  font-weight: 700;
  color: #6B7280;
  white-space: nowrap;
}
.w2-mkt-sub {
  display: block;
  margin-top: 2px;
  font-size: 10.8px;
  font-weight: 600;
  color: #9CA3AF;
  line-height: 1.2;
}
.w2-tbl td.is-our-col {
  background: #F8FBFF;
  font-weight: 800;
  color: #0058CC;
  border-left: 1px solid rgba(0, 112, 255, 0.12);
  border-right: 1px solid rgba(0, 112, 255, 0.12);
}
.w2-our-sub {
  display: block;
  margin-top: 2px;
  font-size: 10.8px;
  font-weight: 600;
  color: #4B5563;
}
.w2-tbl tr.is-tot td {
  background: #0B0E14;
  color: #F9FAFB;
  font-weight: 800;
  border-bottom: none;
  padding: 12px;
}
.w2-tbl tr.is-tot td.is-our-tot {
  background: #0070FF;
  color: #FFFFFF;
  font-size: 14px;
  font-weight: 900;
}
.w2-tbl tr.is-tot td.is-green-tot {
  color: #4ADE80;
  font-weight: 700;
}

.w2-social-note {
  background: #FFFBEB;
  border: 1px solid rgba(217, 119, 6, 0.30);
  border-radius: 15px;
  padding: 11px 16px;
  font-size: 12.8px;
  line-height: 1.38;
  color: #78350F;
  font-weight: 500;
}
.w2-social-note strong {
  color: #92400E;
  font-weight: 800;
}

/* Right Dark OLED Stress-Test Panel on Slide 02 */
.w2-right {
  background:
    radial-gradient(480px 320px at 88% 10%, rgba(220, 38, 38, 0.14), transparent 62%),
    radial-gradient(420px 300px at 14% 92%, rgba(0, 112, 255, 0.14), transparent 60%),
    #0B0E14;
  border-radius: 24px;
  padding: 18px 20px;
  color: #F9FAFB;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
}
.w2-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.w2-panel-title {
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.w2-stress-pill {
  padding: 4px 11px;
  border-radius: 999px;
  background: rgba(239, 68, 68, 0.18);
  border: 1px solid rgba(248, 113, 113, 0.42);
  color: #FCA5A5;
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
}
.w2-risks {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 9px;
}
.w2-risk {
  flex: 1;
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 14px;
  padding: 10px 13px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
}
.w2-risk-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.w2-risk-h {
  font-size: 13.2px;
  font-weight: 800;
  color: #FFFFFF;
  line-height: 1.22;
}
.w2-sev {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 800;
  white-space: nowrap;
}
.w2-sev.is-crit {
  background: rgba(239, 68, 68, 0.22);
  color: #FCA5A5;
  border: 1px solid rgba(248, 113, 113, 0.36);
}
.w2-sev.is-high {
  background: rgba(245, 158, 11, 0.20);
  color: #FCD34D;
  border: 1px solid rgba(251, 191, 36, 0.36);
}
.w2-sev.is-med {
  background: rgba(96, 165, 250, 0.20);
  color: #93C5FD;
  border: 1px solid rgba(96, 165, 250, 0.36);
}
.w2-risk-p {
  font-size: 11.8px;
  line-height: 1.34;
  color: #9CA3AF;
  font-weight: 500;
}
.w2-risk-p strong {
  color: #E5E7EB;
  font-weight: 700;
}
.w2-risk-p span.is-b {
  color: #4ADE80;
  font-weight: 700;
}

/* Slide 03 · Mitigation Actions & Resource Ladder */
.w3-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.14fr 0.86fr;
  gap: 24px;
  align-items: stretch;
  min-height: 0;
}
.w3-left {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  min-height: 0;
}
.w3-actions {
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 13px;
  min-height: 0;
}
.w3-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 19px;
  padding: 15px 17px 13px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 9px;
  box-shadow: 0 6px 18px -10px rgba(15, 23, 42, 0.06);
}
.w3-card.is-accent {
  border-color: rgba(0, 112, 255, 0.28);
  background: linear-gradient(180deg, rgba(0, 112, 255, 0.045), #FFFFFF 55%);
}
.w3-card-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.w3-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.w3-num {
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
.w3-card.is-accent .w3-num {
  background: #0070FF;
  color: #FFFFFF;
}
.w3-tag {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 800;
  background: #EFF6FF;
  color: #0058CC;
  white-space: nowrap;
}
.w3-tag.is-amber { background: #FEF3C7; color: #B45309; }
.w3-tag.is-green { background: #ECFDF5; color: #15803D; }
.w3-tag.is-violet { background: rgba(124, 58, 237, 0.11); color: #6D28D9; }
.w3-card-title {
  font-size: 16.5px;
  font-weight: 800;
  color: #141517;
  letter-spacing: -0.015em;
  line-height: 1.24;
}
.w3-card-text {
  font-size: 13.6px;
  line-height: 1.42;
  color: #4B5563;
  font-weight: 500;
}
.w3-card-text strong {
  color: #141517;
  font-weight: 700;
}
.w3-card-foot {
  padding-top: 8px;
  border-top: 1px solid #F1F5F9;
  font-size: 11.8px;
  font-weight: 800;
  color: #0058CC;
}
.w3-card-foot.is-amber { color: #B45309; }
.w3-card-foot.is-green { color: #15803D; }
.w3-card-foot.is-violet { color: #6D28D9; }
.w3-bottom-note {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 15px;
  padding: 11px 16px;
  font-size: 12.8px;
  line-height: 1.38;
  color: #1E293B;
  font-weight: 500;
}
.w3-bottom-note strong {
  color: #0055CC;
  font-weight: 800;
}

/* Right Dark OLED Resource Ladder on Slide 03 */
.w3-right {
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
  gap: 11px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 22px 48px -18px rgba(11, 14, 20, 0.42);
}
.w3-panel-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.w3-panel-title {
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #D1D5DB;
  text-transform: uppercase;
}
.w3-ladder-pill {
  padding: 4px 11px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.18);
  border: 1px solid rgba(34, 197, 94, 0.42);
  color: #4ADE80;
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
}
.w3-ladder {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
}
.w3-stage {
  flex: 1;
  background: rgba(255, 255, 255, 0.045);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-left: 3px solid #0070FF;
  border-radius: 14px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 5px;
}
.w3-stage.is-s2 { border-left-color: #8B5CF6; }
.w3-stage.is-s3 { border-left-color: #4ADE80; }
.w3-stage-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.w3-stage-title {
  font-size: 14px;
  font-weight: 800;
  color: #FFFFFF;
}
.w3-stage-val {
  font-size: 12.2px;
  font-weight: 800;
  color: #93C5FD;
  white-space: nowrap;
}
.w3-stage.is-s2 .w3-stage-val { color: #DDD6FE; }
.w3-stage.is-s3 .w3-stage-val { color: #4ADE80; }
.w3-stage-desc {
  font-size: 12.2px;
  line-height: 1.36;
  color: #9CA3AF;
  font-weight: 500;
}
.w3-stage-desc strong {
  color: #E5E7EB;
  font-weight: 700;
}
.w3-ask {
  background: rgba(197, 155, 95, 0.12);
  border: 1px solid rgba(197, 155, 95, 0.36);
  border-radius: 14px;
  padding: 11px 14px;
  font-size: 12.2px;
  line-height: 1.38;
  color: #E5E7EB;
  font-weight: 500;
}
.w3-ask strong {
  color: #E3BE83;
  font-weight: 800;
}
"""


def slide_01() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="sw-body">
    <div class="sw-hdr">
      <div class="sw-pill">
        <span class="sw-pill-dot"></span>
        <span>Углублённый SWOT-анализ · Социальный ИИ-проект · ООО «СмартОм»</span>
      </div>
      <h1 class="sw-h1">
        SWOT-анализ <span class="sw-h1-accent">проекта «Вектор»</span>
      </h1>
      <p class="sw-sub">
        Честная оценка технологических преимуществ, жёсткого бюджетного потолка (<strong>3,0&nbsp;млн&nbsp;₽</strong>), внешнего потенциала и критических рисков.
      </p>
    </div>

    <main class="w1-grid">
      <article class="w1-card is-s">
        <div class="w1-card-top">
          <div class="w1-title-wrap">
            <span class="w1-letter is-s">S</span>
            <h2 class="w1-card-title">Сильные стороны</h2>
          </div>
          <span class="w1-badge is-s">Технологические и социальные преимущества</span>
        </div>
        <div class="w1-list">
          <div class="w1-item">
            <span class="w1-code is-s">S1</span>
            <span><strong>Экстремальная капиталоэффективность (MVP + Open-Source):</strong> стек Rust/Polars (<strong>×30 быстрее Pandas</strong>), Kafka, Redis и pgvector собирает за 3&nbsp;млн&nbsp;₽ систему рыночной ценой 22–30&nbsp;млн&nbsp;₽ без закупки GPU.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-s">S2</span>
            <span><strong>Каскад ИИ с 4–6× экономией токенов:</strong> связка Keywords → MinHash/LSH (&lt;&nbsp;3&nbsp;мс) → Gemini Decision&nbsp;1 → Qwen&nbsp;4&nbsp;Max + кэш разборов ФИПИ удерживают бесплатный тренажёр в микрогрантовом бюджете.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-s">S3</span>
            <span><strong>Крайне социальная миссия (6% СБП + ИИ 0&nbsp;₽):</strong> экономия семей <strong>25–35%</strong> против наценки онлайн-школ 25–40% даёт органический виральный рост в улусах без дорогих рекламных аукционов.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-s">S4</span>
            <span><strong>Локальный Big Data-оркестратор (1&nbsp;000+ чатов РС(Я)):</strong> строит живой индекс цен и переводит 70% теневого спроса из WhatsApp/Ykt/Авито, куда федеральные агрегаторы не доходят.</span>
          </div>
        </div>
      </article>

      <article class="w1-card is-w">
        <div class="w1-card-top">
          <div class="w1-title-wrap">
            <span class="w1-letter is-w">W</span>
            <h2 class="w1-card-title">Слабые стороны</h2>
          </div>
          <span class="w1-badge is-w">Внутренние ограничения и дефицит ресурсов</span>
        </div>
        <div class="w1-list">
          <div class="w1-item">
            <span class="w1-code is-w">W1</span>
            <span><strong>Острый бюджетный потолок (3,0&nbsp;млн&nbsp;₽ &lt; годовой ФОТ одного Senior 3,6+&nbsp;млн&nbsp;₽):</strong> бюджет не покрывает найм фулл-тайм команды ML/BE/FE (12–16&nbsp;млн&nbsp;₽/г.), покупку своих GPU (5–8&nbsp;млн&nbsp;₽) и длинный R&amp;D.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-w">W2</span>
            <span><strong>Высокий Bus-factor и социальная ставка:</strong> ядро создаётся силами основателя в <strong>3–4× ниже рынка</strong> (рыночный чек разработчика — от 300&nbsp;тыс.&nbsp;₽/мес), что создаёт риск перегрузки и нехватки рук.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-w">W3</span>
            <span><strong>Зависимость от облачных LLM API без своего GPU fine-tuning:</strong> лимит 700+300&nbsp;тыс.&nbsp;₽ не позволяет обучать тяжёлые веса локально — есть чувствительность к квотам и ценам токенов в пик ЕГЭ.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-w">W4</span>
            <span><strong>Дефицит размеченных данных и низкая маржа под платный трафик:</strong> корпус цен и ошибок ФИПИ копится на пилоте; при 6% комиссии (+63,6&nbsp;₽/урок) и бюджете 550&nbsp;тыс.&nbsp;₽ нельзя покупать дорогой таргет.</span>
          </div>
        </div>
      </article>

      <article class="w1-card is-o">
        <div class="w1-card-top">
          <div class="w1-title-wrap">
            <span class="w1-letter is-o">O</span>
            <h2 class="w1-card-title">Возможности</h2>
          </div>
          <span class="w1-badge is-o">Внешний потенциал · Opportunities</span>
        </div>
        <div class="w1-list">
          <div class="w1-item">
            <span class="w1-code is-o">O1</span>
            <span><strong>Каскад госпрограмм 2-го эшелона после пилота:</strong> запуск с Лабораторией ИИ открывает путь в <strong>ФСИ («Старт-ИИ» 4–8&nbsp;млн&nbsp;₽, «Развитие-ИИ» до 20&nbsp;млн&nbsp;₽)</strong>, Сколково и социальные гранты для вывода ФОТ в рынок.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-o">O2</span>
            <span><strong>Нефинансовые ресурсы партнёров без CAPEX:</strong> АНО «ЯНФ», СВФУ и российские облачные гранты дают доступ к GPU-квотам, научному рецензированию и стажёрам-разработчикам без затрат из сметы.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-o">O3</span>
            <span><strong>Школьный и улусный канал (CAC → 0):</strong> крайне социальный характер проекта (Стратегия РС(Я)-2032, равный доступ 34&nbsp;улусов) открывает бесплатный доступ через школы, ЦОПП и родительские чаты.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-o">O4</span>
            <span><strong>Бум сегмента ЕГЭ/ОГЭ (+50% г/г) и масштаб на ДФО (SAM 9,6&nbsp;млрд&nbsp;₽):</strong> после отладки ядра в Якутии тиражирование на 11&nbsp;регионов ДФО и РФ идёт на готовом коде без кратного роста команды.</span>
          </div>
        </div>
      </article>

      <article class="w1-card is-t">
        <div class="w1-card-top">
          <div class="w1-title-wrap">
            <span class="w1-letter is-t">T</span>
            <h2 class="w1-card-title">Угрозы</h2>
          </div>
          <span class="w1-badge is-t">Критические внешние риски</span>
        </div>
        <div class="w1-list">
          <div class="w1-item">
            <span class="w1-code is-t">T1</span>
            <span><strong>Санкции и скачок тарифов на LLM API / облака:</strong> блокировка зарубежных моделей или рост цен на инференс в ×2 в апреле–июне может быстро исчерпать заложенный лимит 1,0&nbsp;млн&nbsp;₽.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-t">T2</span>
            <span><strong>Асимметричная конкуренция корпораций:</strong> у Умскула, Фоксфорда, Яндекса и Авито маркетинговые и R&amp;D-бюджеты в 50–100× выше — угроза запуска ими аналогичных бесплатных ИИ-модулей.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-t">T3</span>
            <span><strong>Дорогостоящий комплаенс (152-ФЗ, ПДн детей, 115-ФЗ):</strong> строгие требования к защите данных несовершеннолетних и финмониторингу СБП создают высокую цену юридической ошибки при малом бюджете.</span>
          </div>
          <div class="w1-item">
            <span class="w1-code is-t">T4</span>
            <span><strong>Кассовый риск после Года&nbsp;1, обход и слабый 3G:</strong> без 2-го гранта или масштаба комиссия 6% не покроет рыночный ФОТ команды; риск увода учеников на прямые карты и плохой связи в Арктике.</span>
          </div>
        </div>
      </article>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · Углублённый SWOT-анализ</span>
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

  <div class="sw-body">
    <div class="sw-hdr">
      <div class="sw-pill is-amber">
        <span class="sw-pill-dot"></span>
        <span>Стресс-тест ресурсного потолка · Почему 3&nbsp;млн&nbsp;₽ — это предельно социальный бюджет</span>
      </div>
      <h1 class="sw-h1">
        Честная экономика ограничений и&nbsp;<span class="sw-h1-accent">матрица рисков</span>
      </h1>
      <p class="sw-sub">
        Сопоставляем реальную рыночную стоимость создания ИИ-платформы (<strong>22–33&nbsp;млн&nbsp;₽/год</strong>) с нашим бюджетом <strong>3,0&nbsp;млн&nbsp;₽</strong> и фиксируем план «Б» по каждому риску.
      </p>
    </div>

    <main class="w2-grid">
      <div class="w2-left">
        <section class="w2-table-card">
          <table class="w2-tbl">
            <thead>
              <tr>
                <th style="width:24%;">Статья / ресурс</th>
                <th style="width:17%;">Рынок / год</th>
                <th class="is-our" style="width:17%;">Наш бюджет</th>
                <th style="width:42%;">Как укладываемся (инженерный обход)</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><div class="w2-item-name">Команда ML / BE / FE / QA</div></td>
                <td>
                  <span class="w2-mkt-val">12–16&nbsp;млн&nbsp;₽</span>
                  <span class="w2-mkt-sub">3–4 Senior (300к/м)</span>
                </td>
                <td class="is-our-col">
                  1,10&nbsp;млн&nbsp;₽
                  <span class="w2-our-sub">900к ядро + 200к аудит</span>
                </td>
                <td>
                  Готовый MVP + <strong>крайне социальная ставка основателя</strong> (в 3–4× ниже рынка) + аудит 5&nbsp;инженеров ООО «СмартОм».
                </td>
              </tr>
              <tr>
                <td><div class="w2-item-name">Свои GPU и fine-tuning</div></td>
                <td>
                  <span class="w2-mkt-val">5–8&nbsp;млн&nbsp;₽</span>
                  <span class="w2-mkt-sub">кластер A100/H100</span>
                </td>
                <td class="is-our-col">
                  0&nbsp;₽ CAPEX
                  <span class="w2-our-sub">без покупки железа</span>
                </td>
                <td>
                  Полный отказ от CAPEX: облачный инференс РФ, Rust/Polars на CPU и <strong>партнёрские GPU-квоты</strong> Лаборатории ИИ / СВФУ.
                </td>
              </tr>
              <tr>
                <td><div class="w2-item-name">LLM-токены и облако РФ</div></td>
                <td>
                  <span class="w2-mkt-val">2–3&nbsp;млн&nbsp;₽</span>
                  <span class="w2-mkt-sub">прямой вызов API</span>
                </td>
                <td class="is-our-col">
                  1,00&nbsp;млн&nbsp;₽
                  <span class="w2-our-sub">700к грант + 300к свои</span>
                </td>
                <td>
                  Каскад <strong>Keywords → LSH → Gemini Decision&nbsp;1 → Qwen&nbsp;4&nbsp;Max</strong> и кэш разборов ФИПИ режут расход токенов в 4–6×.
                </td>
              </tr>
              <tr>
                <td><div class="w2-item-name">Маркетинг (900 платящих)</div></td>
                <td>
                  <span class="w2-mkt-val">3–5&nbsp;млн&nbsp;₽</span>
                  <span class="w2-mkt-sub">CAC 3&nbsp;000–5&nbsp;000&nbsp;₽</span>
                </td>
                <td class="is-our-col">
                  0,55&nbsp;млн&nbsp;₽
                  <span class="w2-our-sub">100% свои средства</span>
                </td>
                <td>
                  Бесплатный ИИ-тренажёр (0&nbsp;₽), пилоты со школами улусов и Big Data-поток чатов снижают <strong>blended CAC до 610&nbsp;₽</strong>.
                </td>
              </tr>
              <tr>
                <td><div class="w2-item-name">152-ФЗ, СБП и валидация</div></td>
                <td>
                  <span class="w2-mkt-val">0,6–1,0&nbsp;млн&nbsp;₽</span>
                  <span class="w2-mkt-sub">юрконтур + тесты</span>
                </td>
                <td class="is-our-col">
                  0,35&nbsp;млн&nbsp;₽
                  <span class="w2-our-sub">150к свои + 200к грант</span>
                </td>
                <td>
                  Готовая юрбаза аккредитованной ИТ-компании ООО «СмартОм», серверы в РФ, агентский сплит СБП и проверка ФИПИ.
                </td>
              </tr>
              <tr class="is-tot">
                <td>ИТОГО ЗАПУСК (12 МЕС.)</td>
                <td>22,6–33&nbsp;млн&nbsp;₽</td>
                <td class="is-our-tot">3,00&nbsp;млн&nbsp;₽</td>
                <td class="is-green-tot">Экономия 7–10× за счёт готового MVP, Open-Source и социального вклада</td>
              </tr>
            </tbody>
          </table>
        </section>

        <div class="w2-social-note">
          <strong>Почему это предельно социальный проект:</strong> бюджет <strong>3,0&nbsp;млн&nbsp;₽</strong> на год (с учётом серверов, ИИ и рекламы) меньше рыночной годовой зарплаты одного Senior-инженера (<strong>3,6+&nbsp;млн&nbsp;₽</strong> при ставке 300&nbsp;тыс.&nbsp;₽/мес). Проект запускается не ради быстрой прибыли, а ради равного доступа к ЕГЭ в 34&nbsp;улусах РС(Я).
        </div>
      </div>

      <aside class="w2-right">
        <div class="w2-panel-hdr">
          <span class="w2-panel-title">Критические риски · План «Б»</span>
          <span class="w2-stress-pill">Стресс-тест</span>
        </div>

        <div class="w2-risks">
          <div class="w2-risk">
            <div class="w2-risk-top">
              <span class="w2-risk-h">R1 · Перегрузка основателя и дефицит ФОТ</span>
              <span class="w2-sev is-crit">Критичный</span>
            </div>
            <p class="w2-risk-p">
              <strong>Триггер:</strong> рост поддержки после М2 при социальной ставке.<br/>
              <span class="is-b">План Б:</span> автоподдержка ИИ-ботом, 2–3 стажёра СВФУ и заявка в <strong>ФСИ «Старт-ИИ» (4–8&nbsp;млн&nbsp;₽)</strong> в М6.
            </p>
          </div>

          <div class="w2-risk">
            <div class="w2-risk-top">
              <span class="w2-risk-h">R2 · Блокировка LLM или рост цены ×2</span>
              <span class="w2-sev is-high">Высокий</span>
            </div>
            <p class="w2-risk-p">
              <strong>Триггер:</strong> сбой API или скачок токенов в пик мая.<br/>
              <span class="is-b">План Б:</span> мгновенный роутинг на <strong>Qwen / YandexGPT / GigaChat</strong> в РФ + готовый кэш ФИПИ (&gt;80% задач).
            </p>
          </div>

          <div class="w2-risk">
            <div class="w2-risk-top">
              <span class="w2-risk-h">R3 · Недобор платящих учеников в Год&nbsp;1</span>
              <span class="w2-sev is-high">Высокий</span>
            </div>
            <p class="w2-risk-p">
              <strong>Триггер:</strong> конверсия тренажёра &lt;&nbsp;10% к М6.<br/>
              <span class="is-b">План Б:</span> упор на бесплатные школьные пилоты ЦОПП и мини-группы (550&nbsp;₽/урок), контроль OPEX в рамках буфера.
            </p>
          </div>

          <div class="w2-risk">
            <div class="w2-risk-top">
              <span class="w2-risk-h">R4 · Увод в прямой расчёт и слабый 3G</span>
              <span class="w2-sev is-med">Средний</span>
            </div>
            <p class="w2-risk-p">
              <strong>Триггер:</strong> отток постоянных учеников мимо платформы.<br/>
              <span class="is-b">План Б:</span> комиссия 6% дешевле поиска новых лидов, отчёты родителю с ИИ и лёгкий кэш под 3G в улусах.
            </p>
          </div>
        </div>
      </aside>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · Углублённый SWOT-анализ</span>
    <span class="slide-ftr-num">Слайд 02</span>
  </footer>
</section>
"""


def slide_03() -> str:
    return f"""
<section class="slide">
  <header class="top-bar">
    {brand_lockup_new_html()}
  </header>

  <div class="sw-body">
    <div class="sw-hdr">
      <div class="sw-pill is-green">
        <span class="sw-pill-dot"></span>
        <span>Ответ на ключевой вопрос · Необходимые меры, партнёры и ресурсы</span>
      </div>
      <h1 class="sw-h1">
        Меры преодоления ограничений и&nbsp;<span class="sw-h1-accent">ресурсная стратегия</span>
      </h1>
      <p class="sw-sub">
        Чтобы компенсировать потолок <strong>3,0&nbsp;млн&nbsp;₽</strong>, объединяем инженерную оптимизацию, нефинансовые ресурсы партнёров РС(Я) и выход на 2-й этап грантов.
      </p>
    </div>

    <main class="w3-grid">
      <div class="w3-left">
        <div class="w3-actions">
          <article class="w3-card is-accent">
            <div class="w3-card-head">
              <div class="w3-card-top">
                <span class="w3-num">01</span>
                <span class="w3-tag">Закрытие W3 · T1</span>
              </div>
              <div>
                <h2 class="w3-card-title">Импортозамещение ИИ и защита от санкций</h2>
                <p class="w3-card-text" style="margin-top:6px;">
                  Мультивендорный ИИ-роутер переключает каскад на российские и open-weights модели (<strong>Qwen, YandexGPT, GigaChat, vLLM</strong> в РФ) с рублевыми шлюзами и кэшем 80% типовых разборов ФИПИ.
                </p>
              </div>
            </div>
            <div class="w3-card-foot">Ресурс: 1,0&nbsp;млн&nbsp;₽ (грант + резерв) + облачные гранты РФ</div>
          </article>

          <article class="w3-card">
            <div class="w3-card-head">
              <div class="w3-card-top">
                <span class="w3-num">02</span>
                <span class="w3-tag is-amber">Закрытие W1 · W2</span>
              </div>
              <div>
                <h2 class="w3-card-title">Снятие кадрового риска и Bus-factor</h2>
                <p class="w3-card-text" style="margin-top:6px;">
                  Полная документация архитектуры, аудит <strong>5&nbsp;инженеров ООО «СмартОм»</strong> (DS, ML, DevOps, QA), практика студентов ИМИ СВФУ на поддержке и переход команды к рыночному ФОТ в Год&nbsp;2.
                </p>
              </div>
            </div>
            <div class="w3-card-foot is-amber">Ресурс: 1,1&nbsp;млн&nbsp;₽ + стажёры СВФУ + ФСИ в М6</div>
          </article>

          <article class="w3-card">
            <div class="w3-card-head">
              <div class="w3-card-top">
                <span class="w3-num">03</span>
                <span class="w3-tag is-violet">Закрытие W4 · T3</span>
              </div>
              <div>
                <h2 class="w3-card-title">Собственные данные и 152-ФЗ / 115-ФЗ</h2>
                <p class="w3-card-text" style="margin-top:6px;">
                  Конвейер <strong>Medallion (Bronze→Silver→Gold)</strong> и валидация ФИПИ строят собственный датасет за 60&nbsp;дней; ПДн детей 100% в РФ, расчёты — через официальный сплит СБП.
                </p>
              </div>
            </div>
            <div class="w3-card-foot is-violet">Ресурс: 350&nbsp;тыс.&nbsp;₽ (валидация + юрконтур) + СмартОм</div>
          </article>

          <article class="w3-card">
            <div class="w3-card-head">
              <div class="w3-card-top">
                <span class="w3-num">04</span>
                <span class="w3-tag is-green">Закрытие W4 · T2 · T4</span>
              </div>
              <div>
                <h2 class="w3-card-title">Нулевой CAC через социальный статус</h2>
                <p class="w3-card-text" style="margin-top:6px;">
                  Пилоты через Минобрнауки РС(Я), ЦОПП и школы 34&nbsp;улусов заменяют дорогую рекламу; лёгкий интерфейс под 3G/4G и бесплатный тренажёр защищают от демпинга федеральных школ.
                </p>
              </div>
            </div>
            <div class="w3-card-foot is-green">Ресурс: 550&nbsp;тыс.&nbsp;₽ свои + админподдержка РС(Я)</div>
          </article>
        </div>

        <div class="w3-bottom-note">
          <strong>Итог стратегии:</strong> грант <strong>2,0&nbsp;млн&nbsp;₽</strong> + свои <strong>1,0&nbsp;млн&nbsp;₽</strong> + нефинансовая поддержка партнёров РС(Я) позволяют запустить продукт за <strong>60&nbsp;дней</strong>, закрыть 7/7&nbsp;KPI и выйти на этап ФСИ «Старт-ИИ».
        </div>
      </div>

      <aside class="w3-right">
        <div class="w3-panel-hdr">
          <span class="w3-panel-title">Ресурсная лестница · 3&nbsp;года</span>
          <span class="w3-ladder-pill">Соцпроект → Самоокупаемость</span>
        </div>

        <div class="w3-ladder">
          <div class="w3-stage">
            <div class="w3-stage-top">
              <span class="w3-stage-title">Этап&nbsp;1 · Старт и доказательство (Год&nbsp;1)</span>
              <span class="w3-stage-val">3,0&nbsp;млн&nbsp;₽</span>
            </div>
            <p class="w3-stage-desc">
              <strong>2,0&nbsp;млн&nbsp;₽ грант</strong> + <strong>1,0&nbsp;млн&nbsp;₽ свои</strong> + социальный вклад основателя → промышленный релиз за <strong>60&nbsp;дней</strong>, датасет, 7/7&nbsp;KPI, плюс в М10 и кэш-буфер <strong>+1,65&nbsp;млн&nbsp;₽</strong>.
            </p>
          </div>

          <div class="w3-stage is-s2">
            <div class="w3-stage-top">
              <span class="w3-stage-title">Этап&nbsp;2 · Рыночный ФОТ и ДФО (Год&nbsp;2)</span>
              <span class="w3-stage-val">+4–8&nbsp;млн ФСИ</span>
            </div>
            <p class="w3-stage-desc">
              <strong>2-й эшелон ресурсов:</strong> заявка в <strong>ФСИ «Старт-ИИ»</strong>, GPU-гранты Yandex/Cloud.ru, стажёры СВФУ и выручка <strong>9,5&nbsp;млн&nbsp;₽</strong> → найм 2–3 инженеров по рынку и fine-tuning своей модели.
            </p>
          </div>

          <div class="w3-stage is-s3">
            <div class="w3-stage-top">
              <span class="w3-stage-title">Этап&nbsp;3 · Полная самоокупаемость (Год&nbsp;3)</span>
              <span class="w3-stage-val">24,5&nbsp;млн выр.</span>
            </div>
            <p class="w3-stage-desc">
              Прибыль <strong>+9,0&nbsp;млн&nbsp;₽</strong>, B2B2C-подключение школ 10+ регионов РФ и 9&nbsp;000 платящих учеников → полная независимость от грантов при сохранении социальной комиссии <strong>6%</strong>.
            </p>
          </div>
        </div>

        <div class="w3-ask">
          <strong>Ключевой нефинансовый запрос к партнёрам РС(Я):</strong> содействие в школьных пилотах в 34&nbsp;улусах, доступ к GPU/экспертизе Лаборатории ИИ и рекомендация в ФСИ — это кратно умножает отдачу гранта <strong>2&nbsp;млн&nbsp;₽</strong>.
        </div>
      </aside>
    </main>
  </div>

  <footer class="slide-ftr">
    <span>Вектор × ООО «СмартОм» · t.me/willagex · +7 914 276-49-60 · willagegg@gmail.com</span>
    <span class="slide-ftr-num">Слайд 03</span>
  </footer>
</section>
"""


def main() -> None:
    slides = [slide_01(), slide_02(), slide_03()]
    assert len(slides) == TOTAL_SLIDES, f"Expected {TOTAL_SLIDES} slides, got {len(slides)}"
    html = (
        "<!DOCTYPE html>\n"
        '<html lang="ru">\n<head>\n'
        '<meta charset="utf-8">\n'
        "<title>Вектор · Углублённый SWOT-анализ проекта</title>\n"
        f"<style>{CSS}</style>\n"
        "</head>\n<body>\n"
        + "\n".join(slides)
        + "\n</body>\n</html>\n"
    )
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"SWOT_DECK_HTML_OK {OUT_HTML} slides={len(slides)}")


if __name__ == "__main__":
    main()
