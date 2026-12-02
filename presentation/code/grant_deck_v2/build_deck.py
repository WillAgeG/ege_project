"""Модульный генератор презентации для «Вектор» (Слайд 01)."""

from __future__ import annotations

from pathlib import Path

DIR = Path("/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/grant_deck_v2")
OUT_HTML = DIR / "deck.html"
MOB_LANDING = DIR / "assets" / "mob_landing_500.png"
MOB_TUTOR_BID = DIR / "assets" / "mob_tutor_bid.png"
QR_TELEGRAM = DIR / "assets" / "qr_telegram.png"

TOTAL_SLIDES = 11

STAR6_PATH = (
    "M32.00 4.40C33.25 4.40 35.57 16.51 39.60 18.84C43.63 21.16 55.28 17.12 55.90 18.20"
    "C56.53 19.28 47.20 27.35 47.20 32.00C47.20 36.65 56.53 44.72 55.90 45.80"
    "C55.28 46.88 43.63 42.84 39.60 45.16C35.57 47.49 33.25 59.60 32.00 59.60"
    "C30.75 59.60 28.43 47.49 24.40 45.16C20.37 42.84 8.72 46.88 8.10 45.80"
    "C7.47 44.72 16.80 36.65 16.80 32.00C16.80 27.35 7.47 19.28 8.10 18.20"
    "C8.72 17.12 20.37 21.16 24.40 18.84C28.43 16.51 30.75 4.40 32.00 4.40Z"
)


def vektor_new_star_svg(size: int = 44, uid: str = "hdr", tile: bool = True) -> str:
    rect_html = '<rect x=".5" y=".5" width="63" height="63" rx="15.5" fill="#ffffff" stroke="#e4e6ec"/>' if tile else ""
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


def halo_bg_svg() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="540" height="540" viewBox="0 0 64 64" fill="none">'
        '<circle cx="32" cy="32" r="29.5" stroke="#0070FF" stroke-width="0.35" stroke-dasharray="1.8 1.5" opacity="0.35"/>'
        '<circle cx="32" cy="32" r="24" stroke="#64748B" stroke-width="0.28" opacity="0.22"/>'
        f'<path d="{STAR6_PATH}" fill="#0070FF" opacity="0.06"/>'
        "</svg>"
    )


CSS = """
@page {
  size: 16in 10in;
  margin: 0;
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Arial, sans-serif;
  color: #141517;
  background: #F7F8FA;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.slide {
  width: 16in;
  height: 10in;
  padding: 36px 56px 26px 56px;
  position: relative;
  overflow: hidden;
  page-break-after: always;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  background:
    radial-gradient(880px 640px at 84% 50%, rgba(0, 112, 255, 0.11), transparent 65%),
    radial-gradient(640px 520px at 78% 76%, rgba(52, 168, 83, 0.08), transparent 62%),
    radial-gradient(600px 420px at 14% 18%, rgba(22, 163, 74, 0.05), transparent 60%),
    #F7F8FA;
}
.slide:last-child { page-break-after: auto; }

.top-bar {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  position: relative;
  z-index: 2;
}
.brand-lockup {
  display: inline-flex;
  align-items: center;
  gap: 12px;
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

.hero-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.24fr 0.76fr;
  gap: 44px;
  align-items: center;
  min-height: 0;
  position: relative;
  z-index: 2;
}

.left-col {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 22px;
  min-width: 0;
}

.social-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 7px 16px;
  border-radius: 999px;
  background: #ECFDF5;
  border: 1.5px solid rgba(22, 163, 74, 0.28);
  color: #15803D;
  font-size: 15.5px;
  font-weight: 800;
}
.social-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #16A34A;
}

.hero-h1 {
  margin: 0;
  font-size: 54px;
  line-height: 1.07;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.hero-accent {
  color: #0070FF;
}

.hero-lead {
  margin: 0;
  font-size: 22px;
  line-height: 1.44;
  color: #334155;
  font-weight: 500;
  max-width: 780px;
}
.hero-lead b {
  color: #141517;
  font-weight: 700;
}

.kpi-row {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-top: 4px;
}
.kpi-card {
  background: #FFFFFF;
  border: 1px solid rgba(20, 21, 23, 0.08);
  border-radius: 20px;
  padding: 20px 20px 18px 20px;
  box-shadow: 0 12px 28px -12px rgba(20, 21, 23, 0.08), 0 2px 6px rgba(20, 21, 23, 0.03);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.kpi-val {
  font-size: 36px;
  line-height: 1.08;
  font-weight: 900;
  letter-spacing: -0.025em;
  font-variant-numeric: tabular-nums;
}
.kpi-val.sm-val {
  font-size: 30px;
}
.kpi-val.blue { color: #0070FF; }
.kpi-val.green { color: #16A34A; }
.kpi-val.ink { color: #141517; }
.kpi-title {
  font-size: 18px;
  font-weight: 800;
  color: #141517;
  line-height: 1.22;
}
.kpi-desc {
  font-size: 14.5px;
  line-height: 1.35;
  color: #64748B;
  font-weight: 500;
}

.applicant-line {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 11px 16px;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.85);
  border: 1px solid rgba(20, 21, 23, 0.08);
  font-size: 15.5px;
  color: #334155;
  font-weight: 500;
}
.applicant-line b {
  color: #141517;
  font-weight: 800;
}

.right-col {
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  height: 100%;
}
.halo-bg {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
  z-index: 0;
}

.phone-shell {
  position: relative;
  z-index: 2;
  width: 356px;
  padding: 11px;
  border-radius: 50px;
  background: linear-gradient(145deg, #2D313B 0%, #16181E 45%, #0D0F14 100%);
  border: 1.5px solid rgba(255, 255, 255, 0.22);
  box-shadow:
    0 34px 68px -18px rgba(15, 23, 42, 0.34),
    0 16px 32px -12px rgba(0, 112, 255, 0.16),
    inset 0 0 0 1.5px rgba(0, 0, 0, 0.65);
}
.phone-screen {
  width: 100%;
  border-radius: 40px;
  overflow: hidden;
  background: #000000;
  display: flex;
  flex-direction: column;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.08);
}
.phone-status {
  height: 32px;
  background: #000000;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 24px 0 24px;
  position: relative;
  flex: none;
}
.phone-screen.is-light {
  background: #FFFFFF;
}
.phone-screen.is-light .phone-status {
  height: 38px;
  padding: 8px 24px 6px 24px;
  background: #FFFFFF;
}
.status-time {
  font-size: 11px;
  font-weight: 700;
  color: rgba(255, 255, 255, 0.92);
  font-variant-numeric: tabular-nums;
}
.phone-screen.is-light .status-time {
  color: #141517;
}
.dynamic-island {
  position: absolute;
  left: 50%;
  top: 8px;
  transform: translateX(-50%);
  width: 92px;
  height: 22px;
  border-radius: 999px;
  background: #0B0D12;
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.8);
}
.status-icons {
  font-size: 10px;
  font-weight: 700;
  color: rgba(255, 255, 255, 0.85);
  letter-spacing: 0.03em;
}
.phone-screen.is-light .status-icons {
  color: #141517;
}
.phone-screen img {
  width: 100%;
  height: 704px;
  object-fit: cover;
  object-position: top center;
  display: block;
}
.phone-screen.is-light img {
  height: 698px;
}

.slide-ftr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-top: 1px solid rgba(20, 21, 23, 0.09);
  padding-top: 10px;
  position: relative;
  z-index: 2;
}
.ftr-left {
  font-size: 14.5px;
  font-weight: 600;
  color: #64748B;
}
.ftr-right {
  font-size: 14.5px;
  font-weight: 800;
  color: #141517;
  background: #FFFFFF;
  border: 1px solid rgba(20, 21, 23, 0.10);
  padding: 5px 14px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}

/* Slide 2 components */
.how-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 7px 16px;
  border-radius: 999px;
  background: #EFF6FF;
  border: 1.5px solid rgba(0, 112, 255, 0.25);
  color: #0070FF;
  font-size: 15.5px;
  font-weight: 800;
}
.how-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #0070FF;
}
.s2-h1 {
  margin: 0;
  font-size: 48px;
  line-height: 1.07;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.s2-lead {
  margin: 0;
  font-size: 20px;
  line-height: 1.40;
  color: #334155;
  font-weight: 500;
  max-width: 780px;
}
.step-stack {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.step-card {
  width: 100%;
  background: #FFFFFF;
  border: 1px solid rgba(20, 21, 23, 0.08);
  border-radius: 18px;
  padding: 15px 18px;
  box-shadow: 0 10px 24px -12px rgba(20, 21, 23, 0.08), 0 2px 5px rgba(20, 21, 23, 0.03);
  display: flex;
  align-items: flex-start;
  gap: 14px;
}
.step-card.is-fee {
  background: linear-gradient(135deg, #FFFFFF 0%, #ECFDF5 100%);
  border: 1.5px solid rgba(22, 163, 74, 0.28);
}
.step-badge {
  flex: none;
  min-width: 46px;
  height: 36px;
  padding: 0 10px;
  border-radius: 11px;
  background: #EFF6FF;
  color: #0070FF;
  font-size: 16.5px;
  font-weight: 900;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-variant-numeric: tabular-nums;
}
.step-badge.green {
  background: #16A34A;
  color: #FFFFFF;
}
.step-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.step-title {
  font-size: 19px;
  font-weight: 800;
  color: #141517;
  line-height: 1.22;
}
.step-text {
  font-size: 16px;
  line-height: 1.38;
  color: #334155;
  font-weight: 500;
}
.step-text b {
  color: #141517;
  font-weight: 700;
}
.fee-split-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-top: 4px;
}
.fee-subpill {
  background: #FFFFFF;
  border: 1px solid rgba(22, 163, 74, 0.24);
  border-radius: 12px;
  padding: 9px 12px;
  display: flex;
  align-items: center;
  gap: 10px;
}
.fee-pct {
  font-size: 22px;
  font-weight: 900;
  color: #16A34A;
  font-variant-numeric: tabular-nums;
  flex: none;
}
.fee-subtxt {
  font-size: 14px;
  line-height: 1.28;
  color: #1E293B;
  font-weight: 600;
}
.fee-note {
  margin-top: 4px;
  font-size: 15px;
  font-weight: 700;
  color: #15803D;
}

/* Slide 3: Smart AI Parsing + WhatsApp Phone Pipeline */
.parse-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 7px 16px;
  border-radius: 999px;
  background: #F5F3FF;
  border: 1.5px solid rgba(124, 58, 237, 0.24);
  color: #6D28D9;
  font-size: 15.5px;
  font-weight: 800;
}
.parse-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #7C3AED;
}
.step-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.step-tag {
  font-size: 12.5px;
  font-weight: 800;
  padding: 3px 10px;
  border-radius: 999px;
  background: #F1F5F9;
  color: #475569;
  white-space: nowrap;
}
.step-tag.purple { background: #EDE9FE; color: #6D28D9; }
.step-tag.green { background: #DCFCE7; color: #15803D; }
.step-badge.purple { background: #7C3AED; color: #FFFFFF; }
.cascade-note {
  width: 100%;
  padding: 12px 16px;
  border-radius: 14px;
  background: #EFF6FF;
  border: 1px solid rgba(0, 112, 255, 0.20);
  font-size: 15.5px;
  line-height: 1.36;
  color: #1E293B;
  font-weight: 500;
}
.cascade-note b { color: #0070FF; font-weight: 800; }

.wa-phone-body {
  height: 698px;
  background: #EFEAE2;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  overflow: hidden;
}
.wa-hdr {
  background: #075E54;
  color: #FFFFFF;
  padding: 9px 14px;
  display: flex;
  align-items: center;
  gap: 10px;
  flex: none;
}
.wa-ava {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: #25D366;
  color: #FFFFFF;
  font-size: 13px;
  font-weight: 900;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.wa-grp-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.wa-grp-name {
  font-size: 13px;
  font-weight: 800;
  line-height: 1.15;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.wa-grp-sub {
  font-size: 10.5px;
  color: rgba(255, 255, 255, 0.80);
  font-weight: 500;
}
.wa-chat {
  padding: 10px 11px 6px 11px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
}
.wa-msg {
  background: #FFFFFF;
  border-radius: 12px;
  padding: 8px 10px;
  border: 1px solid rgba(20, 21, 23, 0.08);
  box-shadow: 0 2px 5px rgba(15, 23, 42, 0.06);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.wa-msg.is-muted {
  opacity: 0.78;
}
.wa-msg.is-warn {
  border-color: rgba(245, 158, 11, 0.45);
}
.wa-msg.is-ok {
  border: 1.5px solid rgba(22, 163, 74, 0.55);
  background: #FAFFFC;
}
.wa-sender {
  font-size: 10px;
  font-weight: 700;
  color: #64748B;
  font-variant-numeric: tabular-nums;
}
.wa-text {
  font-size: 12px;
  line-height: 1.32;
  color: #141517;
  font-weight: 500;
}
.wa-chip {
  align-self: flex-start;
  font-size: 10px;
  font-weight: 800;
  padding: 2.5px 8px;
  border-radius: 999px;
}
.wa-chip.bad { background: #F1F5F9; color: #64748B; }
.wa-chip.warn { background: #FEF3C7; color: #B45309; }
.wa-chip.ok { background: #DCFCE7; color: #15803D; }

.wa-arrow-bar {
  display: flex;
  justify-content: center;
  padding: 2px 11px;
  flex: none;
}
.wa-arrow-pill {
  background: #0070FF;
  color: #FFFFFF;
  font-size: 10.5px;
  font-weight: 800;
  padding: 4px 12px;
  border-radius: 999px;
  box-shadow: 0 4px 10px rgba(0, 112, 255, 0.25);
}
.wa-result-wrap {
  padding: 6px 11px 12px 11px;
  flex: none;
}
.wa-result-card {
  background: #FFFFFF;
  border: 1.5px solid rgba(0, 112, 255, 0.28);
  border-radius: 16px;
  padding: 11px 13px;
  box-shadow: 0 10px 22px -10px rgba(0, 112, 255, 0.22);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.wa-res-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.wa-res-subj {
  font-size: 14px;
  font-weight: 900;
  color: #141517;
}
.wa-res-badge {
  font-size: 10px;
  font-weight: 800;
  padding: 3px 8px;
  border-radius: 999px;
  background: #EFF6FF;
  color: #0070FF;
}
.wa-res-price {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.wa-res-old {
  font-size: 12px;
  color: #94A3B8;
  text-decoration: line-through;
  font-variant-numeric: tabular-nums;
}
.wa-res-now {
  font-size: 17px;
  font-weight: 900;
  color: #141517;
  font-variant-numeric: tabular-nums;
}
.wa-res-save {
  font-size: 10.5px;
  font-weight: 800;
  padding: 2px 7px;
  border-radius: 999px;
  background: #DCFCE7;
  color: #15803D;
}
.wa-res-meta {
  font-size: 11.5px;
  color: #475569;
  font-weight: 600;
  line-height: 1.3;
}
.wa-res-tags {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 2px;
}
.wa-res-tag {
  font-size: 10px;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 999px;
  background: #F1F5F9;
  color: #1E293B;
}

/* ── Slide 04: Smart Orchestrator ────────────────────────── */
.orch-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 13px;
  border-radius: 999px;
  background: rgba(197, 155, 95, 0.13);
  border: 1px solid rgba(197, 155, 95, 0.34);
  color: #8A6220;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.01em;
  width: fit-content;
  margin-bottom: 12px;
}
.orch-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: #C59B5F;
  box-shadow: 0 0 0 3px rgba(197, 155, 95, 0.22);
}
.step-badge.gold {
  background: linear-gradient(135deg, #D4AC6E 0%, #B4833E 100%);
  color: #FFFFFF;
}
.step-tag.gold {
  background: rgba(197, 155, 95, 0.14);
  color: #8A6220;
}
.step-badge.emerald {
  background: linear-gradient(135deg, #10B981 0%, #059669 100%);
  color: #FFFFFF;
}
.step-tag.emerald {
  background: rgba(16, 185, 129, 0.12);
  color: #047857;
}
.orch-phone-body {
  height: 704px;
  background: #0B0E14;
  color: #F8FAFC;
  padding: 12px 15px 15px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  box-sizing: border-box;
  font-variant-numeric: tabular-nums;
}
.orch-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.orch-eyebrow {
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.09em;
  text-transform: uppercase;
  color: #94A3B8;
  margin-bottom: 2px;
}
.orch-title {
  font-size: 16px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #FFFFFF;
}
.orch-live-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border-radius: 999px;
  background: rgba(16, 185, 129, 0.16);
  border: 1px solid rgba(52, 211, 153, 0.35);
  color: #34D399;
  font-size: 10px;
  font-weight: 800;
}
.orch-live-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: #34D399;
}
.orch-kpis {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 7px;
}
.orch-kpi {
  background: #131924;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  padding: 9px 8px;
  text-align: center;
}
.orch-kpi-val {
  font-size: 16px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #FFFFFF;
  line-height: 1.15;
}
.orch-kpi-val.is-green {
  color: #34D399;
}
.orch-kpi-lbl {
  font-size: 9.5px;
  font-weight: 600;
  color: #94A3B8;
  margin-top: 2px;
}
.orch-sources {
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.orch-sec-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #94A3B8;
  padding: 0 2px;
}
.orch-src-row {
  background: #131924;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  padding: 9px 11px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.orch-src-row.is-muted {
  background: #10141D;
  border-color: rgba(255, 255, 255, 0.05);
  opacity: 0.78;
}
.orch-src-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.orch-src-name {
  font-size: 11.5px;
  font-weight: 700;
  color: #F8FAFC;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.orch-src-status {
  font-size: 9.5px;
  font-weight: 800;
  padding: 2px 7px;
  border-radius: 999px;
  flex-shrink: 0;
}
.orch-src-status.is-read {
  background: rgba(16, 185, 129, 0.16);
  color: #34D399;
}
.orch-src-status.is-filter {
  background: rgba(59, 130, 246, 0.18);
  color: #60A5FA;
}
.orch-src-status.is-pause {
  background: rgba(148, 163, 184, 0.15);
  color: #94A3B8;
}
.orch-bar-line {
  display: flex;
  align-items: center;
  gap: 8px;
}
.orch-bar {
  flex: 1;
  height: 5px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.08);
  overflow: hidden;
}
.orch-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #0070FF 0%, #34D399 100%);
}
.orch-bar-fill.is-blue {
  background: linear-gradient(90deg, #0070FF 0%, #60A5FA 100%);
}
.orch-bar-fill.is-low {
  background: #64748B;
}
.orch-bar-pct {
  font-size: 10px;
  font-weight: 700;
  color: #CBD5E1;
  min-width: 72px;
  text-align: right;
}
.orch-src-sub {
  font-size: 9.5px;
  color: #94A3B8;
  line-height: 1.25;
}
.orch-auto-card {
  background: rgba(197, 155, 95, 0.1);
  border: 1px solid rgba(197, 155, 95, 0.34);
  border-radius: 12px;
  padding: 9px 11px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.orch-auto-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 9.5px;
  font-weight: 800;
  color: #E2BE82;
  letter-spacing: 0.03em;
}
.orch-auto-time {
  font-weight: 600;
  color: #94A3B8;
  letter-spacing: 0;
}
.orch-auto-title {
  font-size: 11.5px;
  font-weight: 700;
  color: #FFFFFF;
}
.orch-auto-sub {
  font-size: 9.5px;
  color: #CBD5E1;
  line-height: 1.3;
}
.orch-bottom-pill {
  background: linear-gradient(135deg, #0070FF 0%, #0055CC 100%);
  color: #FFFFFF;
  border-radius: 12px;
  padding: 10px 12px;
  text-align: center;
  font-size: 11px;
  font-weight: 800;
  letter-spacing: -0.01em;
  box-shadow: 0 6px 18px rgba(0, 112, 255, 0.35);
}

/* ── Slide 05: Инновационность (Full-Width Architecture) ─── */
.s5-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
  min-height: 0;
  position: relative;
  z-index: 2;
  padding: 16px 0 6px;
}
.s5-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 7px;
}
.s5-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px;
  border-radius: 999px;
  background: linear-gradient(135deg, rgba(0, 112, 255, 0.1) 0%, rgba(197, 155, 95, 0.14) 100%);
  border: 1px solid rgba(0, 112, 255, 0.25);
  color: #0055CC;
  font-size: 12.5px;
  font-weight: 800;
  letter-spacing: 0.01em;
}
.s5-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: #0070FF;
  box-shadow: 0 0 0 3px rgba(0, 112, 255, 0.2);
}
.s5-h1 {
  margin: 0;
  font-size: 38px;
  line-height: 1.08;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.s5-sub {
  margin: 0;
  font-size: 16.5px;
  line-height: 1.36;
  color: #4B5563;
  max-width: 1180px;
}
.s5-pipe {
  background: #0B0E14;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 20px;
  padding: 14px 16px 12px;
  color: #F8FAFC;
  box-shadow: 0 18px 40px -18px rgba(11, 14, 20, 0.45);
}
.s5-pipe-row {
  display: grid;
  grid-template-columns: 1fr 20px 1fr 20px 1fr 20px 1fr 20px 1fr;
  align-items: stretch;
  gap: 5px;
}
.s5-node {
  background: #131924;
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-top: 3px solid #60A5FA;
  border-radius: 13px;
  padding: 10px 11px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.s5-node.is-gold { border-top-color: #D4AC6E; }
.s5-node.is-blue { border-top-color: #0070FF; }
.s5-node.is-violet { border-top-color: #A78BFA; }
.s5-node.is-cyan { border-top-color: #38BDF8; }
.s5-node.is-green { border-top-color: #34D399; }
.s5-node-step {
  font-size: 9.5px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #94A3B8;
}
.s5-node.is-gold .s5-node-step { color: #E2BE82; }
.s5-node.is-blue .s5-node-step { color: #60A5FA; }
.s5-node.is-violet .s5-node-step { color: #C4B5FD; }
.s5-node.is-cyan .s5-node-step { color: #7DD3FC; }
.s5-node.is-green .s5-node-step { color: #6EE7B7; }
.s5-node-title {
  font-size: 13.5px;
  font-weight: 800;
  color: #FFFFFF;
  line-height: 1.15;
}
.s5-node-tech {
  display: inline-block;
  width: fit-content;
  font-size: 10px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.08);
  color: #E2E8F0;
}
.s5-node-desc {
  font-size: 11px;
  line-height: 1.32;
  color: #CBD5E1;
  margin-top: 1px;
}
.s5-arrow {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #60A5FA;
  font-size: 16px;
  font-weight: 900;
}
.s5-loop {
  margin-top: 10px;
  padding: 7px 12px;
  border-radius: 10px;
  background: rgba(0, 112, 255, 0.14);
  border: 1px solid rgba(96, 165, 250, 0.3);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 11.5px;
  color: #DBEAFE;
  font-weight: 600;
}
.s5-loop-badge {
  font-size: 10.5px;
  font-weight: 800;
  color: #34D399;
  background: rgba(16, 185, 129, 0.16);
  border: 1px solid rgba(52, 211, 153, 0.3);
  padding: 2px 9px;
  border-radius: 999px;
  white-space: nowrap;
}
.s5-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.s5-card {
  background: #FFFFFF;
  border: 1px solid #E6E8EE;
  border-radius: 17px;
  padding: 14px 18px;
  box-shadow: 0 8px 24px -14px rgba(20, 21, 23, 0.09);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
}
.s5-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.s5-card-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.s5-num {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12.5px;
  font-weight: 900;
  color: #FFFFFF;
  flex-shrink: 0;
}
.s5-num.is-blue { background: linear-gradient(135deg, #0070FF 0%, #0052CC 100%); }
.s5-num.is-violet { background: linear-gradient(135deg, #8B5CF6 0%, #6D28D9 100%); }
.s5-num.is-gold { background: linear-gradient(135deg, #D4AC6E 0%, #B4833E 100%); }
.s5-num.is-green { background: linear-gradient(135deg, #10B981 0%, #059669 100%); }
.s5-card-title {
  font-size: 17px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #141517;
}
.s5-tech-tag {
  font-size: 10.5px;
  font-weight: 800;
  padding: 4px 10px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
}
.s5-tech-tag.is-blue { background: rgba(0, 112, 255, 0.1); color: #0055CC; }
.s5-tech-tag.is-violet { background: rgba(139, 92, 246, 0.12); color: #6D28D9; }
.s5-tech-tag.is-gold { background: rgba(197, 155, 95, 0.15); color: #8A6220; }
.s5-tech-tag.is-green { background: rgba(16, 185, 129, 0.12); color: #047857; }
.s5-card-text {
  font-size: 13.5px;
  line-height: 1.4;
  color: #374151;
}
.s5-card-spec {
  font-size: 11.5px;
  line-height: 1.3;
  color: #64748B;
  font-weight: 600;
  padding-top: 7px;
  border-top: 1px solid #F1F5F9;
}
.s5-card-spec b {
  color: #1E293B;
}
.s5-impact {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 15px;
  padding: 10px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.s5-impact-text {
  font-size: 13px;
  line-height: 1.35;
  color: #1E293B;
  font-weight: 500;
}
.s5-impact-text b {
  color: #0055CC;
  font-weight: 800;
}
.s5-metrics {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}
.s5-metric-pill {
  background: #FFFFFF;
  border: 1px solid rgba(0, 112, 255, 0.2);
  border-radius: 10px;
  padding: 6px 11px;
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.s5-metric-val {
  font-size: 14px;
  font-weight: 900;
  color: #0070FF;
}
.s5-metric-lbl {
  font-size: 11px;
  font-weight: 700;
  color: #475569;
}

/* ── Slide 06: Big Data (Kafka + Redis + Polars + Medallion) ─ */
.s6-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  min-height: 0;
  position: relative;
  z-index: 2;
  padding: 14px 0 6px;
}
.s6-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.s6-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px;
  border-radius: 999px;
  background: rgba(139, 92, 246, 0.11);
  border: 1px solid rgba(139, 92, 246, 0.28);
  color: #6D28D9;
  font-size: 12.5px;
  font-weight: 800;
  letter-spacing: 0.01em;
}
.s6-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: #7C3AED;
  box-shadow: 0 0 0 3px rgba(124, 58, 237, 0.2);
}
.s6-h1 {
  margin: 0;
  font-size: 38px;
  line-height: 1.07;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.s6-sub {
  margin: 0;
  font-size: 16.5px;
  line-height: 1.35;
  color: #4B5563;
  max-width: 1160px;
}
.s6-main {
  flex: 1;
  display: grid;
  grid-template-columns: 1.18fr 0.82fr;
  gap: 18px;
  align-items: stretch;
  min-height: 0;
}
.s6-stack {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 9px;
}
.s6-card {
  flex: 1;
  background: #FFFFFF;
  border: 1px solid #E6E8EE;
  border-radius: 15px;
  padding: 11px 16px;
  box-shadow: 0 8px 22px -14px rgba(20, 21, 23, 0.08);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 5px;
}
.s6-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.s6-card-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.s6-num {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 900;
  color: #FFFFFF;
  flex-shrink: 0;
}
.s6-num.is-blue { background: linear-gradient(135deg, #0070FF 0%, #0052CC 100%); }
.s6-num.is-gold { background: linear-gradient(135deg, #D4AC6E 0%, #B4833E 100%); }
.s6-num.is-violet { background: linear-gradient(135deg, #8B5CF6 0%, #6D28D9 100%); }
.s6-num.is-green { background: linear-gradient(135deg, #10B981 0%, #059669 100%); }
.s6-card-title {
  font-size: 16.5px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #141517;
}
.s6-tag {
  font-size: 10.5px;
  font-weight: 800;
  padding: 3px 9px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
}
.s6-tag.is-blue { background: rgba(0, 112, 255, 0.1); color: #0055CC; }
.s6-tag.is-gold { background: rgba(197, 155, 95, 0.15); color: #8A6220; }
.s6-tag.is-violet { background: rgba(139, 92, 246, 0.12); color: #6D28D9; }
.s6-tag.is-green { background: rgba(16, 185, 129, 0.12); color: #047857; }
.s6-card-text {
  font-size: 12.8px;
  line-height: 1.36;
  color: #374151;
}
.s6-card-spec {
  font-size: 11px;
  line-height: 1.25;
  color: #64748B;
  font-weight: 600;
  padding-top: 5px;
  border-top: 1px solid #F1F5F9;
}
.s6-card-spec b {
  color: #1E293B;
}
.s6-funnel {
  background: #0B0E14;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 20px;
  padding: 15px 18px;
  color: #F8FAFC;
  box-shadow: 0 20px 44px -18px rgba(11, 14, 20, 0.5);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  font-variant-numeric: tabular-nums;
}
.s6-f-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 9px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.s6-f-eye {
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #94A3B8;
  margin-bottom: 2px;
}
.s6-f-title {
  font-size: 17px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #FFFFFF;
}
.s6-f-badge {
  font-size: 11px;
  font-weight: 800;
  color: #34D399;
  background: rgba(16, 185, 129, 0.16);
  border: 1px solid rgba(52, 211, 153, 0.35);
  padding: 4px 10px;
  border-radius: 999px;
  white-space: nowrap;
}
.s6-f-stages {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.s6-stage {
  background: #131924;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  padding: 9px 12px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.s6-stage.is-gold-out {
  background: rgba(16, 185, 129, 0.11);
  border-color: rgba(52, 211, 153, 0.35);
}
.s6-st-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.s6-st-name {
  font-size: 12px;
  font-weight: 700;
  color: #E2E8F0;
}
.s6-st-val {
  font-size: 15px;
  font-weight: 900;
  color: #FFFFFF;
  white-space: nowrap;
}
.s6-st-val.is-green {
  color: #34D399;
}
.s6-st-bar {
  height: 6px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.07);
  overflow: hidden;
}
.s6-st-fill {
  height: 100%;
  border-radius: 999px;
}
.s6-st-fill.c-blue { background: linear-gradient(90deg, #0070FF 0%, #60A5FA 100%); }
.s6-st-fill.c-gold { background: linear-gradient(90deg, #B4833E 0%, #E2BE82 100%); }
.s6-st-fill.c-violet { background: linear-gradient(90deg, #7C3AED 0%, #C4B5FD 100%); }
.s6-st-fill.c-green { background: linear-gradient(90deg, #10B981 0%, #34D399 100%); }
.s6-st-sub {
  font-size: 10px;
  color: #94A3B8;
  line-height: 1.25;
}
.s6-f-arrow {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 10.5px;
  font-weight: 700;
  color: #93C5FD;
  padding: 1px 0;
}
.s6-f-kpis {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding-top: 2px;
}
.s6-f-kpi {
  background: #131924;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  padding: 9px 11px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.s6-f-kpi-lbl {
  font-size: 10px;
  font-weight: 700;
  color: #94A3B8;
}
.s6-f-kpi-val {
  font-size: 16px;
  font-weight: 900;
  color: #FFFFFF;
}
.s6-f-kpi-sub {
  font-size: 10px;
  color: #64748B;
}
.s6-impact {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 15px;
  padding: 10px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.s6-impact-text {
  font-size: 13px;
  line-height: 1.35;
  color: #1E293B;
  font-weight: 500;
}
.s6-impact-text b {
  color: #0055CC;
  font-weight: 800;
}
.s6-metrics {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}
.s6-metric-pill {
  background: #FFFFFF;
  border: 1px solid rgba(0, 112, 255, 0.2);
  border-radius: 10px;
  padding: 6px 11px;
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.s6-metric-val {
  font-size: 14px;
  font-weight: 900;
  color: #0070FF;
}
.s6-metric-lbl {
  font-size: 11px;
  font-weight: 700;
  color: #475569;
}

/* ── Slide 07: ИИ-тренажёр ЕГЭ/ОГЭ + Phone UI ──────────── */
.s7-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 7px 16px;
  border-radius: 999px;
  background: #ECFDF5;
  border: 1.5px solid rgba(22, 163, 74, 0.28);
  color: #15803D;
  font-size: 15.5px;
  font-weight: 800;
}
.s7-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #16A34A;
}
.s7-phone-body {
  height: 698px;
  background: #F4F5F7;
  padding: 10px 13px 13px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  overflow: hidden;
  box-sizing: border-box;
  font-variant-numeric: tabular-nums;
}
.s7-app-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 13px;
  padding: 8px 10px;
}
.s7-app-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.s7-app-brand svg {
  display: block;
  border-radius: 6px;
  flex-shrink: 0;
}
.s7-app-title {
  font-size: 13px;
  font-weight: 900;
  color: #141517;
  line-height: 1.1;
}
.s7-app-sub {
  font-size: 9.5px;
  font-weight: 600;
  color: #6B7280;
}
.s7-score-pill {
  font-size: 10px;
  font-weight: 800;
  color: #15803D;
  background: #DCFCE7;
  border: 1px solid rgba(22, 163, 74, 0.25);
  padding: 4px 8px;
  border-radius: 999px;
  white-space: nowrap;
}
.s7-chips {
  display: flex;
  gap: 5px;
}
.s7-chip {
  font-size: 10px;
  font-weight: 700;
  padding: 5px 9px;
  border-radius: 999px;
  background: #FFFFFF;
  border: 1px solid #E2E8F0;
  color: #475569;
  white-space: nowrap;
}
.s7-chip.is-active {
  background: #141517;
  border-color: #141517;
  color: #FFFFFF;
}
.s7-q-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 14px;
  padding: 10px 11px;
  display: flex;
  flex-direction: column;
  gap: 7px;
  box-shadow: 0 4px 12px -6px rgba(20, 21, 23, 0.08);
}
.s7-q-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.s7-q-num {
  font-size: 10px;
  font-weight: 800;
  color: #0070FF;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.s7-q-tag {
  font-size: 9.5px;
  font-weight: 800;
  color: #B45309;
  background: #FEF3C7;
  padding: 2px 7px;
  border-radius: 999px;
}
.s7-q-text {
  font-size: 12px;
  font-weight: 800;
  color: #141517;
  line-height: 1.3;
}
.s7-opts {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.s7-opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 6px 9px;
  border-radius: 9px;
  font-size: 10.5px;
  font-weight: 700;
  border: 1px solid #E5E7EB;
  background: #F8FAFC;
  color: #334155;
}
.s7-opt.is-wrong {
  background: #FEF2F2;
  border-color: #FCA5A5;
  color: #B91C1C;
}
.s7-opt.is-right {
  background: #ECFDF5;
  border-color: #6EE7B7;
  color: #047857;
}
.s7-opt-meta {
  font-size: 9px;
  font-weight: 800;
  white-space: nowrap;
}
.s7-ai-card {
  background: #EFF6FF;
  border: 1.5px solid rgba(0, 112, 255, 0.24);
  border-radius: 14px;
  padding: 10px 11px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.s7-ai-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.s7-ai-title {
  font-size: 11px;
  font-weight: 900;
  color: #0055CC;
}
.s7-ai-time {
  font-size: 9.5px;
  font-weight: 700;
  color: #3B82F6;
  background: #FFFFFF;
  padding: 2px 7px;
  border-radius: 999px;
}
.s7-ai-text {
  font-size: 10.8px;
  line-height: 1.35;
  color: #1E293B;
}
.s7-ai-gen {
  background: #FFFFFF;
  border: 1px solid rgba(0, 112, 255, 0.25);
  color: #0070FF;
  border-radius: 9px;
  padding: 6px 9px;
  font-size: 10.5px;
  font-weight: 800;
  text-align: center;
}
.s7-prog-card {
  background: #FFFFFF;
  border: 1px solid #E5E7EB;
  border-radius: 13px;
  padding: 9px 11px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.s7-prog-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.s7-prog-lbl {
  font-size: 11px;
  font-weight: 800;
  color: #141517;
}
.s7-prog-pct {
  font-size: 12px;
  font-weight: 900;
  color: #0070FF;
}
.s7-prog-bar {
  height: 6px;
  border-radius: 999px;
  background: #E2E8F0;
  overflow: hidden;
}
.s7-prog-fill {
  width: 74%;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #0070FF 0%, #16A34A 100%);
}
.s7-prog-sub {
  font-size: 9.5px;
  color: #64748B;
  font-weight: 600;
}
.s7-cta-btn {
  background: linear-gradient(135deg, #0070FF 0%, #0055CC 100%);
  color: #FFFFFF;
  border-radius: 13px;
  padding: 9px 12px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  box-shadow: 0 6px 16px rgba(0, 112, 255, 0.28);
}
.s7-cta-micro {
  font-size: 9.5px;
  font-weight: 600;
  color: rgba(255, 255, 255, 0.85);
}
.s7-cta-main {
  font-size: 11.5px;
  font-weight: 900;
  color: #FFFFFF;
}

/* ── Slide 08: План расходования гранта (3 млн ₽) ───────── */
.s8-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 11px;
  min-height: 0;
  position: relative;
  z-index: 2;
  padding: 12px 0 6px;
  font-variant-numeric: tabular-nums;
}
.s8-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
}
.s8-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 14px;
  border-radius: 999px;
  background: #ECFDF5;
  border: 1.5px solid rgba(22, 163, 74, 0.28);
  color: #15803D;
  font-size: 12.5px;
  font-weight: 800;
  letter-spacing: 0.01em;
}
.s8-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #16A34A;
  box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.2);
}
.s8-h1 {
  margin: 0;
  font-size: 36px;
  line-height: 1.07;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.s8-sub {
  margin: 0;
  font-size: 16px;
  line-height: 1.35;
  color: #4B5563;
  max-width: 1180px;
}
.s8-summary {
  background: #0B0E14;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 18px;
  padding: 13px 18px;
  color: #F8FAFC;
  display: flex;
  flex-direction: column;
  gap: 9px;
  box-shadow: 0 18px 40px -18px rgba(11, 14, 20, 0.45);
}
.s8-sum-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.s8-sum-left {
  display: flex;
  align-items: baseline;
  gap: 12px;
}
.s8-sum-eye {
  font-size: 10.5px;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #94A3B8;
}
.s8-sum-total {
  font-size: 26px;
  font-weight: 900;
  letter-spacing: -0.02em;
  color: #FFFFFF;
}
.s8-sum-pills {
  display: flex;
  align-items: center;
  gap: 8px;
}
.s8-sum-pill {
  font-size: 12px;
  font-weight: 800;
  padding: 5px 12px;
  border-radius: 999px;
  white-space: nowrap;
}
.s8-sum-pill.is-grant {
  background: rgba(0, 112, 255, 0.22);
  border: 1px solid rgba(96, 165, 250, 0.4);
  color: #93C5FD;
}
.s8-sum-pill.is-own {
  background: rgba(16, 185, 129, 0.2);
  border: 1px solid rgba(52, 211, 153, 0.4);
  color: #6EE7B7;
}
.s8-stacked-bar {
  height: 15px;
  width: 100%;
  border-radius: 999px;
  overflow: hidden;
  display: flex;
  background: #1E293B;
  gap: 3px;
}
.s8-seg-grant {
  width: 66.7%;
  background: linear-gradient(90deg, #0070FF 0%, #3B82F6 100%);
  border-radius: 999px 0 0 999px;
  display: flex;
  align-items: center;
  padding-left: 12px;
  font-size: 9.5px;
  font-weight: 800;
  color: #FFFFFF;
}
.s8-seg-own {
  width: 33.3%;
  background: linear-gradient(90deg, #10B981 0%, #34D399 100%);
  border-radius: 0 999px 999px 0;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  padding-right: 12px;
  font-size: 9.5px;
  font-weight: 800;
  color: #064E3B;
}
.s8-sum-foot {
  font-size: 11px;
  font-weight: 600;
  color: #94A3B8;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.s8-cols {
  flex: 1;
  display: grid;
  grid-template-columns: 1.12fr 0.88fr;
  gap: 16px;
  align-items: stretch;
  min-height: 0;
}
.s8-col {
  background: #FFFFFF;
  border: 1px solid #E6E8EE;
  border-radius: 18px;
  padding: 13px 16px;
  box-shadow: 0 10px 26px -14px rgba(20, 21, 23, 0.08);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 9px;
}
.s8-col.is-grant { border-top: 4px solid #0070FF; }
.s8-col.is-own { border-top: 4px solid #10B981; }
.s8-col-hdr {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding-bottom: 7px;
  border-bottom: 1px solid #F1F5F9;
}
.s8-col-title {
  font-size: 16.5px;
  font-weight: 900;
  color: #141517;
  letter-spacing: -0.02em;
}
.s8-col-sum {
  font-size: 18px;
  font-weight: 900;
}
.s8-col-sum.is-blue { color: #0070FF; }
.s8-col-sum.is-green { color: #059669; }
.s8-rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
}
.s8-row {
  flex: 1;
  background: #F8FAFC;
  border: 1px solid #EDF0F5;
  border-radius: 12px;
  padding: 9px 12px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 5px;
}
.s8-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.s8-row-name {
  font-size: 13.5px;
  font-weight: 800;
  color: #141517;
}
.s8-row-amt-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.s8-row-amt {
  font-size: 14px;
  font-weight: 900;
  color: #141517;
}
.s8-pct-tag {
  font-size: 10px;
  font-weight: 800;
  padding: 2px 7px;
  border-radius: 999px;
}
.s8-pct-tag.is-blue { background: rgba(0, 112, 255, 0.11); color: #0055CC; }
.s8-pct-tag.is-violet { background: rgba(139, 92, 246, 0.12); color: #6D28D9; }
.s8-pct-tag.is-gold { background: rgba(197, 155, 95, 0.16); color: #8A6220; }
.s8-pct-tag.is-slate { background: #E2E8F0; color: #334155; }
.s8-pct-tag.is-green { background: rgba(16, 185, 129, 0.14); color: #047857; }
.s8-mini-bar {
  height: 4px;
  border-radius: 999px;
  background: #E2E8F0;
  overflow: hidden;
}
.s8-mini-fill {
  height: 100%;
  border-radius: 999px;
}
.s8-mini-fill.is-blue { background: #0070FF; }
.s8-mini-fill.is-violet { background: #7C3AED; }
.s8-mini-fill.is-gold { background: #C59B5F; }
.s8-mini-fill.is-slate { background: #64748B; }
.s8-mini-fill.is-green { background: #10B981; }
.s8-row-desc {
  font-size: 11.6px;
  line-height: 1.32;
  color: #475569;
}
.s8-own-badge {
  background: #ECFDF5;
  border: 1px solid rgba(22, 163, 74, 0.25);
  border-radius: 11px;
  padding: 8px 11px;
  font-size: 11.6px;
  line-height: 1.32;
  color: #166534;
  font-weight: 600;
}
.s8-own-badge b {
  font-weight: 800;
  color: #15803D;
}
.s8-impact {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 15px;
  padding: 10px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.s8-impact-text {
  font-size: 13px;
  line-height: 1.35;
  color: #1E293B;
  font-weight: 500;
}
.s8-impact-text b {
  color: #0055CC;
  font-weight: 800;
}
.s8-metrics {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.s8-metric-pill {
  background: #FFFFFF;
  border: 1px solid rgba(0, 112, 255, 0.2);
  border-radius: 10px;
  padding: 6px 11px;
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.s8-metric-val {
  font-size: 14px;
  font-weight: 900;
  color: #0070FF;
}
.s8-metric-lbl {
  font-size: 11px;
  font-weight: 700;
  color: #475569;
}

/* ── Slide 09: Дорожная карта (2 мес. разработка + 10 мес.) ─ */
.s9-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  min-height: 0;
  position: relative;
  z-index: 2;
  padding: 12px 0 6px;
  font-variant-numeric: tabular-nums;
}
.s9-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
}
.s9-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 14px;
  border-radius: 999px;
  background: rgba(0, 112, 255, 0.1);
  border: 1.5px solid rgba(0, 112, 255, 0.25);
  color: #0055CC;
  font-size: 12.5px;
  font-weight: 800;
  letter-spacing: 0.01em;
}
.s9-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #0070FF;
  box-shadow: 0 0 0 3px rgba(0, 112, 255, 0.2);
}
.s9-h1 {
  margin: 0;
  font-size: 36px;
  line-height: 1.07;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.s9-sub {
  margin: 0;
  font-size: 16px;
  line-height: 1.35;
  color: #4B5563;
  max-width: 1180px;
}
.s9-gantt {
  background: #0B0E14;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 18px;
  padding: 13px 18px 11px;
  color: #F8FAFC;
  display: flex;
  flex-direction: column;
  gap: 9px;
  box-shadow: 0 18px 40px -18px rgba(11, 14, 20, 0.45);
}
.s9-g-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.s9-g-eye {
  font-size: 10.5px;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #94A3B8;
}
.s9-g-pills {
  display: flex;
  align-items: center;
  gap: 8px;
}
.s9-g-pill {
  font-size: 11.5px;
  font-weight: 800;
  padding: 4px 11px;
  border-radius: 999px;
  white-space: nowrap;
}
.s9-g-pill.is-dev {
  background: rgba(0, 112, 255, 0.22);
  border: 1px solid rgba(96, 165, 250, 0.4);
  color: #93C5FD;
}
.s9-g-pill.is-run {
  background: rgba(16, 185, 129, 0.2);
  border: 1px solid rgba(52, 211, 153, 0.4);
  color: #6EE7B7;
}
.s9-g-bars {
  display: grid;
  grid-template-columns: 1.5fr 1.5fr 5fr;
  gap: 6px;
}
.s9-g-seg {
  border-radius: 11px;
  padding: 9px 12px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.s9-g-seg.m1 {
  background: linear-gradient(135deg, #0070FF 0%, #0052CC 100%);
  color: #FFFFFF;
}
.s9-g-seg.m2 {
  background: linear-gradient(135deg, #8B5CF6 0%, #6D28D9 100%);
  color: #FFFFFF;
}
.s9-g-seg.m3 {
  background: linear-gradient(135deg, #059669 0%, #10B981 100%);
  color: #FFFFFF;
}
.s9-g-seg-title {
  font-size: 12.5px;
  font-weight: 900;
  letter-spacing: -0.01em;
}
.s9-g-seg-sub {
  font-size: 10.5px;
  font-weight: 600;
  color: rgba(255, 255, 255, 0.88);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.s9-ruler {
  display: grid;
  grid-template-columns: 1.5fr 1.5fr repeat(10, 0.5fr);
  gap: 6px;
}
.s9-tick {
  text-align: center;
  font-size: 10px;
  font-weight: 700;
  color: #64748B;
  padding-top: 4px;
  border-top: 1px solid rgba(255, 255, 255, 0.12);
}
.s9-tick.is-m1 {
  color: #60A5FA;
  border-top-color: #3B82F6;
}
.s9-tick.is-m2 {
  color: #C4B5FD;
  border-top-color: #8B5CF6;
}
.s9-tick.is-m3 {
  color: #6EE7B7;
  border-top-color: rgba(52, 211, 153, 0.45);
}
.s9-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1fr 1.12fr;
  gap: 15px;
  align-items: stretch;
  min-height: 0;
}
.s9-col {
  background: #FFFFFF;
  border: 1px solid #E6E8EE;
  border-radius: 18px;
  padding: 13px 16px;
  box-shadow: 0 10px 26px -14px rgba(20, 21, 23, 0.08);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
}
.s9-col.is-m1 { border-top: 4px solid #0070FF; }
.s9-col.is-m2 { border-top: 4px solid #7C3AED; }
.s9-col.is-m3 { border-top: 4px solid #10B981; }
.s9-col-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 8px;
  border-bottom: 1px solid #F1F5F9;
}
.s9-col-title {
  font-size: 15.5px;
  font-weight: 900;
  color: #141517;
  letter-spacing: -0.02em;
}
.s9-col-tag {
  font-size: 10.5px;
  font-weight: 800;
  padding: 3px 9px;
  border-radius: 999px;
  white-space: nowrap;
}
.s9-col-tag.is-m1 { background: rgba(0, 112, 255, 0.11); color: #0055CC; }
.s9-col-tag.is-m2 { background: rgba(139, 92, 246, 0.12); color: #6D28D9; }
.s9-col-tag.is-m3 { background: rgba(16, 185, 129, 0.14); color: #047857; }
.s9-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
}
.s9-item {
  flex: 1;
  background: #F8FAFC;
  border: 1px solid #EDF0F5;
  border-radius: 11px;
  padding: 9px 11px;
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 12.2px;
  line-height: 1.34;
  color: #374151;
}
.s9-item b {
  color: #141517;
  font-weight: 800;
}
.s9-bullet {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.s9-bullet.is-m1 { background: #0070FF; }
.s9-bullet.is-m2 { background: #7C3AED; }
.s9-bullet.is-m3 { background: #10B981; }
.s9-res {
  border-radius: 10px;
  padding: 8px 11px;
  font-size: 11.5px;
  font-weight: 800;
  line-height: 1.25;
}
.s9-res.is-m1 {
  background: #EFF6FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  color: #0055CC;
}
.s9-res.is-m2 {
  background: #F5F3FF;
  border: 1px solid rgba(124, 58, 237, 0.22);
  color: #6D28D9;
}
.s9-res.is-m3 {
  background: #ECFDF5;
  border: 1px solid rgba(22, 163, 74, 0.24);
  color: #15803D;
}
.s9-impact {
  background: #EEF5FF;
  border: 1px solid rgba(0, 112, 255, 0.22);
  border-radius: 15px;
  padding: 10px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.s9-impact-text {
  font-size: 13px;
  line-height: 1.35;
  color: #1E293B;
  font-weight: 500;
}
.s9-impact-text b {
  color: #0055CC;
  font-weight: 800;
}
.s9-metrics {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.s9-metric-pill {
  background: #FFFFFF;
  border: 1px solid rgba(0, 112, 255, 0.2);
  border-radius: 10px;
  padding: 6px 11px;
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.s9-metric-val {
  font-size: 14px;
  font-weight: 900;
  color: #0070FF;
}
.s9-metric-lbl {
  font-size: 11px;
  font-weight: 700;
  color: #475569;
}

/* ── Slide 10: Ключевой социальный эффект для РС(Я) ─────── */
.s10-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 13px;
  min-height: 0;
  position: relative;
  z-index: 2;
  padding: 12px 0 6px;
  font-variant-numeric: tabular-nums;
}
.s10-hdr {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.s10-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 14px;
  border-radius: 999px;
  background: #ECFDF5;
  border: 1.5px solid rgba(22, 163, 74, 0.28);
  color: #15803D;
  font-size: 12.5px;
  font-weight: 800;
  letter-spacing: 0.01em;
}
.s10-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #16A34A;
  box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.2);
}
.s10-h1 {
  margin: 0;
  font-size: 38px;
  line-height: 1.07;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.s10-sub {
  margin: 0;
  font-size: 16.5px;
  line-height: 1.36;
  color: #4B5563;
  max-width: 1180px;
}
.s10-kpis {
  background: #0B0E14;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 18px;
  padding: 14px 16px;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  box-shadow: 0 18px 40px -18px rgba(11, 14, 20, 0.45);
}
.s10-kpi {
  background: #131924;
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-top: 3px solid #34D399;
  border-radius: 13px;
  padding: 11px 13px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.s10-kpi.is-green { border-top-color: #34D399; }
.s10-kpi.is-blue { border-top-color: #0070FF; }
.s10-kpi.is-gold { border-top-color: #D4AC6E; }
.s10-kpi.is-violet { border-top-color: #A78BFA; }
.s10-kpi-val {
  font-size: 24px;
  font-weight: 900;
  letter-spacing: -0.02em;
  line-height: 1.1;
}
.s10-kpi.is-green .s10-kpi-val { color: #34D399; }
.s10-kpi.is-blue .s10-kpi-val { color: #60A5FA; }
.s10-kpi.is-gold .s10-kpi-val { color: #E2BE82; }
.s10-kpi.is-violet .s10-kpi-val { color: #C4B5FD; }
.s10-kpi-title {
  font-size: 13px;
  font-weight: 800;
  color: #FFFFFF;
}
.s10-kpi-desc {
  font-size: 11px;
  line-height: 1.3;
  color: #CBD5E1;
}
.s10-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  min-height: 0;
}
.s10-card {
  background: #FFFFFF;
  border: 1px solid #E6E8EE;
  border-radius: 18px;
  padding: 15px 18px;
  box-shadow: 0 10px 26px -14px rgba(20, 21, 23, 0.08);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 9px;
}
.s10-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.s10-card-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.s10-num {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12.5px;
  font-weight: 900;
  color: #FFFFFF;
  flex-shrink: 0;
}
.s10-num.is-green { background: linear-gradient(135deg, #10B981 0%, #059669 100%); }
.s10-num.is-blue { background: linear-gradient(135deg, #0070FF 0%, #0052CC 100%); }
.s10-num.is-violet { background: linear-gradient(135deg, #8B5CF6 0%, #6D28D9 100%); }
.s10-num.is-gold { background: linear-gradient(135deg, #D4AC6E 0%, #B4833E 100%); }
.s10-card-title {
  font-size: 17px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #141517;
}
.s10-tag {
  font-size: 10.5px;
  font-weight: 800;
  padding: 4px 10px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
}
.s10-tag.is-green { background: rgba(16, 185, 129, 0.13); color: #047857; }
.s10-tag.is-blue { background: rgba(0, 112, 255, 0.11); color: #0055CC; }
.s10-tag.is-violet { background: rgba(139, 92, 246, 0.12); color: #6D28D9; }
.s10-tag.is-gold { background: rgba(197, 155, 95, 0.15); color: #8A6220; }
.s10-card-text {
  font-size: 13.8px;
  line-height: 1.42;
  color: #374151;
}
.s10-card-text b {
  color: #141517;
  font-weight: 800;
}
.s10-card-foot {
  font-size: 11.5px;
  line-height: 1.3;
  color: #64748B;
  font-weight: 700;
  padding-top: 8px;
  border-top: 1px solid #F1F5F9;
}
.s10-impact {
  background: #ECFDF5;
  border: 1px solid rgba(22, 163, 74, 0.25);
  border-radius: 15px;
  padding: 10px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.s10-impact-text {
  font-size: 13px;
  line-height: 1.35;
  color: #1E293B;
  font-weight: 500;
}
.s10-impact-text b {
  color: #15803D;
  font-weight: 800;
}
.s10-metrics {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.s10-metric-pill {
  background: #FFFFFF;
  border: 1px solid rgba(22, 163, 74, 0.24);
  border-radius: 10px;
  padding: 6px 11px;
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.s10-metric-val {
  font-size: 13.5px;
  font-weight: 900;
  color: #15803D;
}
.s10-metric-lbl {
  font-size: 11px;
  font-weight: 700;
  color: #475569;
}

/* ── Slide 11: Финал, контакты и QR в Telegram ─────────── */
.s11-grid {
  flex: 1;
  display: grid;
  grid-template-columns: 1.14fr 0.86fr;
  gap: 44px;
  align-items: center;
  min-height: 0;
  position: relative;
  z-index: 2;
}
.s11-left {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 17px;
  min-width: 0;
}
.s11-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 7px 16px;
  border-radius: 999px;
  background: rgba(0, 112, 255, 0.1);
  border: 1.5px solid rgba(0, 112, 255, 0.24);
  color: #0055CC;
  font-size: 15px;
  font-weight: 800;
}
.s11-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #0070FF;
}
.s11-h1 {
  margin: 0;
  font-size: 48px;
  line-height: 1.06;
  font-weight: 900;
  letter-spacing: -0.03em;
  color: #141517;
}
.s11-lead {
  margin: 0;
  font-size: 18.5px;
  line-height: 1.4;
  color: #4B5563;
  max-width: 680px;
}
.s11-contacts {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 11px;
}
.s11-contact {
  width: 100%;
  text-decoration: none;
  color: inherit;
  background: #FFFFFF;
  border: 1px solid #E6E8EE;
  border-radius: 17px;
  padding: 13px 16px;
  box-shadow: 0 10px 26px -14px rgba(20, 21, 23, 0.09);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.s11-c-left {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}
.s11-ico {
  width: 46px;
  height: 46px;
  border-radius: 13px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.s11-ico.is-tg {
  background: rgba(0, 112, 255, 0.11);
  color: #0070FF;
}
.s11-ico.is-wa {
  background: rgba(22, 163, 74, 0.12);
  color: #16A34A;
}
.s11-ico.is-mail {
  background: rgba(124, 58, 237, 0.11);
  color: #7C3AED;
}
.s11-c-lbl {
  font-size: 12.5px;
  font-weight: 700;
  color: #64748B;
  margin-bottom: 2px;
}
.s11-c-val {
  font-size: 20px;
  font-weight: 900;
  letter-spacing: -0.02em;
  color: #141517;
  font-variant-numeric: tabular-nums;
}
.s11-c-tag {
  font-size: 12px;
  font-weight: 800;
  padding: 5px 12px;
  border-radius: 999px;
  white-space: nowrap;
  flex-shrink: 0;
}
.s11-c-tag.is-tg { background: #EFF6FF; color: #0055CC; }
.s11-c-tag.is-wa { background: #ECFDF5; color: #15803D; }
.s11-c-tag.is-mail { background: #F5F3FF; color: #6D28D9; }
.s11-org {
  width: 100%;
  padding: 12px 16px;
  border-radius: 14px;
  background: #EFF6FF;
  border: 1px solid rgba(0, 112, 255, 0.2);
  font-size: 14.5px;
  line-height: 1.38;
  color: #1E293B;
  font-weight: 500;
}
.s11-org b {
  color: #0055CC;
  font-weight: 800;
}
.s11-right {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}
.s11-qr-card {
  position: relative;
  z-index: 1;
  width: 392px;
  background: #0B0E14;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 30px;
  padding: 24px 26px 22px;
  color: #FFFFFF;
  box-shadow: 0 32px 70px -22px rgba(11, 14, 20, 0.54);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 13px;
  text-align: center;
}
.s11-qr-eye {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 12px;
  border-radius: 999px;
  background: rgba(0, 112, 255, 0.18);
  border: 1px solid rgba(96, 165, 250, 0.35);
  color: #93C5FD;
  font-size: 10.5px;
  font-weight: 800;
  letter-spacing: 0.08em;
}
.s11-qr-eye-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #38BDF8;
}
.s11-qr-title {
  font-size: 22px;
  font-weight: 900;
  letter-spacing: -0.02em;
  color: #FFFFFF;
}
.s11-qr-frame {
  background: #FFFFFF;
  border-radius: 20px;
  padding: 14px;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.32);
}
.s11-qr-img {
  width: 248px;
  height: 248px;
  display: block;
  image-rendering: pixelated;
}
.s11-qr-btn {
  text-decoration: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  padding: 12px 16px;
  border-radius: 14px;
  background: linear-gradient(135deg, #0070FF 0%, #0055CC 100%);
  color: #FFFFFF;
  font-size: 17px;
  font-weight: 900;
  letter-spacing: -0.01em;
  box-shadow: 0 8px 22px rgba(0, 112, 255, 0.36);
}
.s11-qr-hint {
  font-size: 12px;
  font-weight: 600;
  color: #94A3B8;
  line-height: 1.3;
}
"""


def slide_01() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="hero-grid">
        <div class="left-col">
          <div class="social-pill">
            <span class="social-dot"></span>
            <span>Социальный ИИ-проект · г. Якутск</span>
          </div>

          <h1 class="hero-h1">
            Назначайте цену урока сами —<br/>
            репетиторы <span class="hero-accent">дешевле рынка</span>
          </h1>

          <p class="hero-lead">
            «Вектор» делает репетиторов доступнее для каждой семьи: ученик сам предлагает комфортную цену за занятие, а все преподаватели с <b>Доски Ykt</b> и других источников уже собраны в одной базе.
          </p>

          <div class="kpi-row">
            <div class="kpi-card">
              <div class="kpi-val green">6%</div>
              <div class="kpi-title">комиссия сервиса</div>
              <div class="kpi-desc">Вместо 30–50% на других площадках — без лишних накруток</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-val blue sm-val">ИИ-тренажёр</div>
              <div class="kpi-title">тренировка на сайте</div>
              <div class="kpi-desc">Проверка заданий, поиск пробелов и разбор ошибок с ИИ</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-val ink sm-val">ИИ везде</div>
              <div class="kpi-title">на каждом этапе</div>
              <div class="kpi-desc">Умный поиск, подбор по вашей цене и низкая комиссия</div>
            </div>
          </div>

          <div class="applicant-line">
            <span>Заявитель: <b>ООО «СмартОм»</b> (аккредитованная ИТ-компания, г. Якутск) · Республика Саха (Якутия)</span>
          </div>
        </div>

        <div class="right-col">
          <div class="halo-bg">{halo_bg_svg()}</div>
          <div class="phone-shell">
            <div class="phone-screen">
              <div class="phone-status">
                <span class="status-time">15:20</span>
                <span class="dynamic-island"></span>
                <span class="status-icons">5G</span>
              </div>
              <img src="file://{MOB_LANDING}" alt="Мобильный лендинг Вектор"/>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 01</div>
      </div>
    </section>
    """


def slide_02() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="hero-grid">
        <div class="left-col" style="gap:16px;">
          <div class="how-pill">
            <span class="how-dot"></span>
            <span>Как работает «Вектор»</span>
          </div>

          <h1 class="s2-h1">
            Вы сами ставите цену —<br/>
            и видите <span class="hero-accent">реальный рынок</span>
          </h1>

          <p class="s2-lead">
            Не нужно гадать, дорого это или дёшево: сервис сразу показывает реальную рыночную цену урока и даёт напрямую предложить преподавателю комфортную ставку.
          </p>

          <div class="step-stack">
            <div class="step-card">
              <div class="step-badge">01</div>
              <div class="step-body">
                <div class="step-title">Видна реальная рыночная цена</div>
                <div class="step-text">На карточке каждого репетитора показана средняя цена по рынку и ваша экономия в рублях и процентах — <b>никаких скрытых накруток</b>.</div>
              </div>
            </div>

            <div class="step-card">
              <div class="step-badge">02</div>
              <div class="step-body">
                <div class="step-title">Сами предлагаете цену преподавателю</div>
                <div class="step-text">Выбираете удобный час и двигаете цену шагом <b>−50 ₽ / +50 ₽</b>. Репетитор видит заявку и принимает её — без лишних переписок.</div>
              </div>
            </div>

            <div class="step-card is-fee">
              <div class="step-badge green">6%</div>
              <div class="step-body">
                <div class="step-title">Что такое комиссия 6% — прозрачно и по-честному</div>
                <div class="fee-split-row">
                  <div class="fee-subpill">
                    <span class="fee-pct">5%</span>
                    <span class="fee-subtxt">Работа платформы, ИИ-тренажёра и защита оплаты</span>
                  </div>
                  <div class="fee-subpill">
                    <span class="fee-pct">1%</span>
                    <span class="fee-subtxt">Перевод через СБП без дорогих комиссий карт</span>
                  </div>
                </div>
                <div class="fee-note">Вместо 30–50% у других платформ — репетитору не нужно завышать цену, а семья реально экономит.</div>
              </div>
            </div>
          </div>
        </div>

        <div class="right-col">
          <div class="halo-bg">{halo_bg_svg()}</div>
          <div class="phone-shell">
            <div class="phone-screen is-light">
              <div class="phone-status">
                <span class="status-time">15:20</span>
                <span class="dynamic-island"></span>
                <span class="status-icons">5G</span>
              </div>
              <img src="file://{MOB_TUTOR_BID}" alt="Карточка репетитора с реальной рыночной ценой и выбором ставки в Вектор"/>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 02</div>
      </div>
    </section>
    """


def slide_03() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="hero-grid">
        <div class="left-col" style="gap:15px;">
          <div class="parse-pill">
            <span class="parse-dot"></span>
            <span>Умный ИИ-парсинг · 3 ступени</span>
          </div>

          <h1 class="s2-h1">
            ИИ сам читает чаты —<br/>
            и собирает <span class="hero-accent">живую базу</span>
          </h1>

          <p class="s2-lead" style="font-size:19.5px;">
            Система круглосуточно читает переписки в группах WhatsApp, объявления на Доске Ykt и других площадках. Чтобы ИИ не тратил ресурсы впустую, отбор идёт в три шага:
          </p>

          <div class="step-stack" style="gap:11px;">
            <div class="step-card">
              <div class="step-badge">01</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Поиск по ключевым словам</div>
                  <span class="step-tag">Мгновенно · 0 ₽</span>
                </div>
                <div class="step-text">Сначала ищем сообщения со словами <b>«репетитор»</b>, <b>«реп»</b>, <b>«ЕГЭ»</b>, <b>«подготовка»</b>, <b>«уроки»</b> — сразу отсеиваем ~90% лишнего шума.</div>
              </div>
            </div>

            <div class="step-card">
              <div class="step-badge purple">02</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Модель Gemini Decision 1</div>
                  <span class="step-tag purple">Быстрый фильтр</span>
                </div>
                <div class="step-text">Читает каждую подходящую переписку в WhatsApp и понимает смысл: отличает реальное объявление репетитора от спама или вопроса ученика.</div>
              </div>
            </div>

            <div class="step-card">
              <div class="step-badge green">03</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Мощная модель Qwen 4 Max</div>
                  <span class="step-tag green">Точный разбор</span>
                </div>
                <div class="step-text">Достаёт предмет, цену за час, опыт, город и контакты, убирает дубли и автоматически создаёт готовую карточку в базе <b>«Вектор»</b>.</div>
              </div>
            </div>
          </div>

          <div class="cascade-note">
            <b>Зачем 3 шага:</b> тяжёлая модель Qwen 4 Max включается только на настоящих анкетах — поэтому база обновляется быстро, точно и в разы дешевле.
          </div>
        </div>

        <div class="right-col">
          <div class="halo-bg">{halo_bg_svg()}</div>
          <div class="phone-shell">
            <div class="phone-screen is-light">
              <div class="phone-status">
                <span class="status-time">15:20</span>
                <span class="dynamic-island"></span>
                <span class="status-icons">5G</span>
              </div>
              <div class="wa-phone-body">
                <div>
                  <div class="wa-hdr">
                    <span class="wa-ava">Я</span>
                    <div class="wa-grp-meta">
                      <div class="wa-grp-name">Якутск · Объявления и учёба</div>
                      <div class="wa-grp-sub">WhatsApp группа · 1 240 участников</div>
                    </div>
                  </div>

                  <div class="wa-chat">
                    <div class="wa-msg is-muted">
                      <div class="wa-sender">+7 (914) 231-••-10 · 14:12</div>
                      <div class="wa-text">Продам зимнюю резину R16, состояние отличное, недорого</div>
                      <span class="wa-chip bad">✕ Этап 1: нет ключевых слов</span>
                    </div>

                    <div class="wa-msg is-warn">
                      <div class="wa-sender">+7 (924) 865-••-42 · 14:18</div>
                      <div class="wa-text">Подскажите, пожалуйста, хорошего реп по физике на ЕГЭ?</div>
                      <span class="wa-chip warn">✕ Gemini Decision 1: вопрос ученика</span>
                    </div>

                    <div class="wa-msg is-ok">
                      <div class="wa-sender">+7 (914) 210-••-99 · 14:24</div>
                      <div class="wa-text">Репетитор по биологии и химии, стаж 6 лет, подготовка к ЕГЭ и ОГЭ, 1 200 ₽/ч, онлайн и Якутск</div>
                      <span class="wa-chip ok">✓ Gemini Decision 1 → Qwen 4 Max</span>
                    </div>
                  </div>
                </div>

                <div>
                  <div class="wa-arrow-bar">
                    <span class="wa-arrow-pill">↓ Автоматически в карточку «Вектор»</span>
                  </div>
                  <div class="wa-result-wrap">
                    <div class="wa-result-card">
                      <div class="wa-res-top">
                        <span class="wa-res-subj">Биология и Химия</span>
                        <span class="wa-res-badge">В базе «Вектор»</span>
                      </div>
                      <div class="wa-res-price">
                        <span class="wa-res-old">1 500 ₽</span>
                        <span class="wa-res-now">1 200 ₽/ч</span>
                        <span class="wa-res-save">на 300 ₽ ниже рынка</span>
                      </div>
                      <div class="wa-res-meta">Анна Соколова · Стаж 6 лет · ЕГЭ и ОГЭ · Якутск и онлайн</div>
                      <div class="wa-res-tags">
                        <span class="wa-res-tag">✓ Дубли убраны</span>
                        <span class="wa-res-tag">✓ Контакт проверен</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 03</div>
      </div>
    </section>
    """


def slide_04() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="hero-grid">
        <div class="left-col" style="gap:15px;">
          <div class="orch-pill">
            <span class="orch-dot"></span>
            <span>Собственная разработка · Умный оркестратор</span>
          </div>

          <h1 class="s2-h1">
            Оркестратор сам находит<br/>
            <span class="hero-accent">и решает, что читать</span>
          </h1>

          <p class="s2-lead" style="font-size:19.5px;">
            У «Вектора» своя система сбора: она следит за <b>1&nbsp;000+ групп WhatsApp</b>, <b>Доской Ykt</b>, <b>Авито</b> и другими площадками — и сама отсекает лишний шум.
          </p>

          <div class="step-stack" style="gap:11px;">
            <div class="step-card">
              <div class="step-badge gold">01</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Автоподписка и 1 000+ источников</div>
                  <span class="step-tag gold">WhatsApp · Ykt · Авито</span>
                </div>
                <div class="step-text">Оркестратор сам находит ссылки на новые школьные, родительские и районные чаты Якутии, подключается к ним и опрашивает доски объявлений без ручного труда.</div>
              </div>
            </div>

            <div class="step-card">
              <div class="step-badge">02</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Как понимает, что читать, а что нет</div>
                  <span class="step-tag">Рейтинг группы</span>
                </div>
                <div class="step-text">Каждому чату и разделу присваивается оценка пользы по реальному отклику: где публикуют анкеты репетиторов — приоритет высокий, а болталки, спам и барахолки ставятся на паузу.</div>
              </div>
            </div>

            <div class="step-card">
              <div class="step-badge emerald">03</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Защита от дублей и умная очередь</div>
                  <span class="step-tag emerald">Экономия ИИ</span>
                </div>
                <div class="step-text">Повторные пересылки и старые объявления отсеиваются по отпечатку текста ещё до запуска нейросетей — в ИИ-парсер попадают только свежие посты.</div>
              </div>
            </div>
          </div>

          <div class="cascade-note">
            <b>Своя разработка:</b> один оркестратор 24/7 заменяет целый отдел модераторов — база растёт сама, а ИИ не тратится на пустые сообщения.
          </div>
        </div>

        <div class="right-col">
          <div class="halo-bg">{halo_bg_svg()}</div>
          <div class="phone-shell">
            <div class="phone-screen">
              <div class="phone-status">
                <span class="status-time">15:20</span>
                <span class="dynamic-island"></span>
                <span class="status-icons">5G</span>
              </div>
              <div class="orch-phone-body">
                <div class="orch-top">
                  <div>
                    <div class="orch-eyebrow">ОРКЕСТРАТОР ПОТОКОВ · LIVE</div>
                    <div class="orch-title">Монитор источников</div>
                  </div>
                  <span class="orch-live-badge"><span class="orch-live-dot"></span>24/7</span>
                </div>

                <div class="orch-kpis">
                  <div class="orch-kpi">
                    <div class="orch-kpi-val">1 000+</div>
                    <div class="orch-kpi-lbl">WA-групп</div>
                  </div>
                  <div class="orch-kpi">
                    <div class="orch-kpi-val">4+</div>
                    <div class="orch-kpi-lbl">площадки</div>
                  </div>
                  <div class="orch-kpi">
                    <div class="orch-kpi-val is-green">−84%</div>
                    <div class="orch-kpi-lbl">пустого шума</div>
                  </div>
                </div>

                <div class="orch-sources">
                  <div class="orch-sec-hdr">
                    <span>Оценка полезности · Что читать</span>
                    <span>Скор</span>
                  </div>

                  <div class="orch-src-row">
                    <div class="orch-src-top">
                      <span class="orch-src-name">WA · Якутск Учёба и ЕГЭ</span>
                      <span class="orch-src-status is-read">Читаем</span>
                    </div>
                    <div class="orch-bar-line">
                      <div class="orch-bar"><div class="orch-bar-fill" style="width:94%;"></div></div>
                      <span class="orch-bar-pct">94% пользы</span>
                    </div>
                    <div class="orch-src-sub">~38 свежих анкет/день · опрос каждые 2 мин</div>
                  </div>

                  <div class="orch-src-row">
                    <div class="orch-src-top">
                      <span class="orch-src-name">Доска Ykt · Репетиторы</span>
                      <span class="orch-src-status is-read">Читаем</span>
                    </div>
                    <div class="orch-bar-line">
                      <div class="orch-bar"><div class="orch-bar-fill" style="width:91%;"></div></div>
                      <span class="orch-bar-pct">91% пользы</span>
                    </div>
                    <div class="orch-src-sub">Прямые контакты · опрос каждые 5 мин</div>
                  </div>

                  <div class="orch-src-row">
                    <div class="orch-src-top">
                      <span class="orch-src-name">Авито · Услуги обучения</span>
                      <span class="orch-src-status is-filter">Фильтр</span>
                    </div>
                    <div class="orch-bar-line">
                      <div class="orch-bar"><div class="orch-bar-fill is-blue" style="width:82%;"></div></div>
                      <span class="orch-bar-pct">82% пользы</span>
                    </div>
                    <div class="orch-src-sub">Отсекает онлайн-школы и дубли по отпечатку</div>
                  </div>

                  <div class="orch-src-row is-muted">
                    <div class="orch-src-top">
                      <span class="orch-src-name">WA · Барахолка / Флуд</span>
                      <span class="orch-src-status is-pause">На паузе</span>
                    </div>
                    <div class="orch-bar-line">
                      <div class="orch-bar"><div class="orch-bar-fill is-low" style="width:4%;"></div></div>
                      <span class="orch-bar-pct">4% пользы</span>
                    </div>
                    <div class="orch-src-sub">Шум &gt; 96% — ИИ не тратится на этот чат</div>
                  </div>
                </div>

                <div class="orch-auto-card">
                  <div class="orch-auto-top">
                    <span>⚡ АВТОПОДПИСКА</span>
                    <span class="orch-auto-time">только что</span>
                  </div>
                  <div class="orch-auto-title">Найден новый чат: WA «Репетиторы Якутия»</div>
                  <div class="orch-auto-sub">Инвайт из открытого каталога → 312 участников → добавлен в очередь</div>
                </div>

                <div class="orch-bottom-pill">
                  Свежие посты → 3-ступенчатый ИИ-парсинг
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 04</div>
      </div>
    </section>
    """


def slide_05() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="s5-body">
        <div class="s5-hdr">
          <div class="s5-pill">
            <span class="s5-dot"></span>
            <span>Инновационность</span>
          </div>
          <h1 class="s5-h1">
            Как устроен умный оркестратор <span class="hero-accent">«Вектор»</span>
          </h1>
          <p class="s5-sub">
            Вместо обычного робота по расписанию мы разработали самообучающуюся систему: она сама ищет группы, оценивает их пользу и отсекает повторы ещё до запуска дорогих нейросетей.
          </p>
        </div>

        <div class="s5-pipe">
          <div class="s5-pipe-row">
            <div class="s5-node is-gold">
              <div class="s5-node-step">01 · Поиск сети</div>
              <div class="s5-node-title">Граф источников</div>
              <div class="s5-node-tech">Invite Discovery</div>
              <div class="s5-node-desc">1 000+ WA · Доска Ykt · Авито · автопоиск новых чатов</div>
            </div>
            <div class="s5-arrow">→</div>
            <div class="s5-node is-blue">
              <div class="s5-node-step">02 · Приоритет</div>
              <div class="s5-node-title">UCB1-Планировщик</div>
              <div class="s5-node-tech">Signal Score 0–100%</div>
              <div class="s5-node-desc">Решает, кого читать раз в 2 мин, а кого усыпить</div>
            </div>
            <div class="s5-arrow">→</div>
            <div class="s5-node is-violet">
              <div class="s5-node-step">03 · До ИИ</div>
              <div class="s5-node-title">Смысловой антидубль</div>
              <div class="s5-node-tech">MinHash / LSH &lt; 3 мс</div>
              <div class="s5-node-desc">Отсекает копии и пересылки по отпечатку текста</div>
            </div>
            <div class="s5-arrow">→</div>
            <div class="s5-node is-cyan">
              <div class="s5-node-step">04 · Разбор</div>
              <div class="s5-node-title">Каскад моделей ИИ</div>
              <div class="s5-node-tech">Keys → Gemini → Qwen</div>
              <div class="s5-node-desc">В нейросети идут только свежие и уникальные посты</div>
            </div>
            <div class="s5-arrow">→</div>
            <div class="s5-node is-green">
              <div class="s5-node-step">05 · Платформа</div>
              <div class="s5-node-title">Живая база Вектор</div>
              <div class="s5-node-tech">Closed-Loop ML</div>
              <div class="s5-node-desc">Карточки репетиторов и проверка реальных цен</div>
            </div>
          </div>

          <div class="s5-loop">
            <span><b>↺ Замкнутый контур самообучения:</b> когда ученик открывает анкету и договаривается об уроке, система автоматически повышает приоритет источника, откуда пришёл этот репетитор.</span>
            <span class="s5-loop-badge">Обратная связь 24/7</span>
          </div>
        </div>

        <div class="s5-grid">
          <div class="s5-card">
            <div>
              <div class="s5-card-top">
                <div class="s5-card-left">
                  <span class="s5-num is-blue">01</span>
                  <div class="s5-card-title">Самообучающийся выбор чатов</div>
                </div>
                <span class="s5-tech-tag is-blue">Bandit · UCB1</span>
              </div>
              <div class="s5-card-text" style="margin-top:7px;">
                <b>Простыми словами:</b> как умный редактор. Если в группе Якутска регулярно появляются анкеты — система читает её каждые 2 минуты. Если чат превратился во флуд — усыпляет его и лишь раз в неделю «проверяет пульс».
              </div>
            </div>
            <div class="s5-card-spec">
              <b>Технически:</b> динамический рейтинг 0–100% на алгоритме Multi-Armed Bandit (UCB1) и очереди Redis (интервал от 2 мин до 7 дней).
            </div>
          </div>

          <div class="s5-card">
            <div>
              <div class="s5-card-top">
                <div class="s5-card-left">
                  <span class="s5-num is-violet">02</span>
                  <div class="s5-card-title">Смысловой антидубль до нейросетей</div>
                </div>
                <span class="s5-tech-tag is-violet">MinHash + LSH</span>
              </div>
              <div class="s5-card-text" style="margin-top:7px;">
                <b>Простыми словами:</b> один репетитор часто кидает объявление в 15–20 групп сразу и меняет пару слов. Оркестратор за доли секунды понимает, что это одна и та же анкета, и не платит ИИ за повторное чтение.
              </div>
            </div>
            <div class="s5-card-spec">
              <b>Технически:</b> быстрый отпечаток текста MinHash/LSH + векторное сходство в pgvector за &lt; 3 мс отсекает более 60% повторов до LLM.
            </div>
          </div>

          <div class="s5-card">
            <div>
              <div class="s5-card-top">
                <div class="s5-card-left">
                  <span class="s5-num is-gold">03</span>
                  <div class="s5-card-title">Авторасширение и карантин спама</div>
                </div>
                <span class="s5-tech-tag is-gold">Invite Graph</span>
              </div>
              <div class="s5-card-text" style="margin-top:7px;">
                <b>Простыми словами:</b> оркестратор сам находит ссылки-приглашения на новые школьные и улусные группы Якутии, тихо заходит туда и по первым 50 сообщениям решает, стоит ли вообще тратить внимание на этот чат.
              </div>
            </div>
            <div class="s5-card-spec">
              <b>Технически:</b> графовый обход инвайтов с адаптивным rate-limit, изолированными воркерами и авто-карантином рекламных источников.
            </div>
          </div>

          <div class="s5-card">
            <div>
              <div class="s5-card-top">
                <div class="s5-card-left">
                  <span class="s5-num is-green">04</span>
                  <div class="s5-card-title">Связь с откликами и сезонностью</div>
                </div>
                <span class="s5-tech-tag is-green">Closed-Loop ML</span>
              </div>
              <div class="s5-card-text" style="margin-top:7px;">
                <b>Простыми словами:</b> система видит, каких репетиторов реально выбирают ученики, и перераспределяет ресурсы в их сторону. А перед ОГЭ/ЕГЭ и 1 сентября сама «будит» спящие школьные и родительские чаты.
              </div>
            </div>
            <div class="s5-card-spec">
              <b>Технически:</b> замкнутый контур обратной связи (конверсия карточки → вес источника) и календарный детектор сезонных пиков.
            </div>
          </div>
        </div>

        <div class="s5-impact">
          <div class="s5-impact-text">
            <b>Отличие от обычного парсера:</b> вместо жёсткого скрипта по таймеру — самообучающийся ИИ-диспетчер, который сам растит сеть источников, убирает дубли и кратно снижает затраты на вычисления.
          </div>
          <div class="s5-metrics">
            <div class="s5-metric-pill">
              <span class="s5-metric-val">−84%</span>
              <span class="s5-metric-lbl">расходов на ИИ</span>
            </div>
            <div class="s5-metric-pill">
              <span class="s5-metric-val">&lt; 3 мс</span>
              <span class="s5-metric-lbl">антидубль до LLM</span>
            </div>
            <div class="s5-metric-pill">
              <span class="s5-metric-val">0 чел.</span>
              <span class="s5-metric-lbl">ручного отбора</span>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 05</div>
      </div>
    </section>
    """


def slide_06() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="s6-body">
        <div class="s6-hdr">
          <div class="s6-pill">
            <span class="s6-dot"></span>
            <span>Big Data · Высоконагруженный конвейер</span>
          </div>
          <h1 class="s6-h1">
            Big Data с первого дня: <span class="hero-accent">1 млн+ событий чатов в день</span>
          </h1>
          <p class="s6-sub">
            Обычные скрипты и базы данных падают на таком потоке. Мы построили потоковый конвейер на Kafka, Redis и Polars, который за секунды отсекает 99% шума ещё до запуска ИИ.
          </p>
        </div>

        <div class="s6-main">
          <div class="s6-stack">
            <div class="s6-card">
              <div>
                <div class="s6-card-top">
                  <div class="s6-card-left">
                    <span class="s6-num is-blue">01</span>
                    <div class="s6-card-title">Apache Kafka</div>
                  </div>
                  <span class="s6-tag is-blue">Очередь потоков</span>
                </div>
                <div class="s6-card-text" style="margin-top:5px;">
                  Принимает лавину из 1 млн+ сообщений и проверок чатов в сутки. Разбивает поток на независимые очереди, чтобы в часы пик ничего не зависло и ни один пост не потерялся.
                </div>
              </div>
              <div class="s6-card-spec">
                <b>Технически:</b> партиционированные топики · гарантия доставки · буфер от пиковых нагрузок
              </div>
            </div>

            <div class="s6-card">
              <div>
                <div class="s6-card-top">
                  <div class="s6-card-left">
                    <span class="s6-num is-gold">02</span>
                    <div class="s6-card-title">Redis</div>
                  </div>
                  <span class="s6-tag is-gold">Память &lt; 1 мс</span>
                </div>
                <div class="s6-card-text" style="margin-top:5px;">
                  Сверхбыстрая оперативная память оркестратора: мгновенно проверяет, видели ли мы этот текст раньше, держит приоритеты чатов и лимиты, отбрасывая дубли до тяжёлой обработки.
                </div>
              </div>
              <div class="s6-card-spec">
                <b>Технически:</b> in-memory хэши антидубля · очереди приоритетов UCB1 · rate-limit &lt; 1 мс
              </div>
            </div>

            <div class="s6-card">
              <div>
                <div class="s6-card-top">
                  <div class="s6-card-left">
                    <span class="s6-num is-violet">03</span>
                    <div class="s6-card-title">Polars (движок Rust)</div>
                  </div>
                  <span class="s6-tag is-violet">Массовый отсев</span>
                </div>
                <div class="s6-card-text" style="margin-top:5px;">
                  Главный «фильтр грубой очистки»: перемалывает миллионы строк параллельно на всех ядрах процессора, вырезает 93% мусора и собирает чистые пакеты в 10–50 раз быстрее обычного Python.
                </div>
              </div>
              <div class="s6-card-spec">
                <b>Технически:</b> колоночный Rust-движок · zero-copy батчи в Parquet · &lt; 4 сек на 1 млн строк
              </div>
            </div>

            <div class="s6-card">
              <div>
                <div class="s6-card-top">
                  <div class="s6-card-left">
                    <span class="s6-num is-green">04</span>
                    <div class="s6-card-title">PostgreSQL + pgvector и Parquet</div>
                  </div>
                  <span class="s6-tag is-green">Bronze → Silver → Gold</span>
                </div>
                <div class="s6-card-text" style="margin-top:5px;">
                  Данные разделены по слоям: сырой поток архивируется для дообучения ИИ (Bronze), очищенный идёт в нейросети (Silver), а готовые анкеты и рыночные цены (Gold) мгновенно отдаются ученикам.
                </div>
              </div>
              <div class="s6-card-spec">
                <b>Технически:</b> Medallion-архитектура · векторный поиск pgvector · полная история рыночных цен
              </div>
            </div>
          </div>

          <div class="s6-funnel">
            <div class="s6-f-top">
              <div>
                <div class="s6-f-eye">ПОТОК ДАННЫХ · 24 ЧАСА</div>
                <div class="s6-f-title">Воронка отсева Big Data</div>
              </div>
              <span class="s6-f-badge">−99,8% шума</span>
            </div>

            <div class="s6-f-stages">
              <div class="s6-stage">
                <div class="s6-st-row">
                  <span class="s6-st-name">Вход в Apache Kafka (Bronze)</span>
                  <span class="s6-st-val">1 000 000+</span>
                </div>
                <div class="s6-st-bar"><div class="s6-st-fill c-blue" style="width:100%;"></div></div>
                <div class="s6-st-sub">сообщений и событий чатов / день (1 000+ WA · Ykt · Авито)</div>
              </div>

              <div class="s6-f-arrow">↓ Redis: отсев дублей и пересылок (&lt; 1 мс)</div>

              <div class="s6-stage">
                <div class="s6-st-row">
                  <span class="s6-st-name">После Redis (Уникальные посты)</span>
                  <span class="s6-st-val">~380 000</span>
                </div>
                <div class="s6-st-bar"><div class="s6-st-fill c-gold" style="width:52%;"></div></div>
                <div class="s6-st-sub">свежих записей (−62% повторов и спам-пересылок)</div>
              </div>

              <div class="s6-f-arrow">↓ Polars (Rust): чистка шума и ключевые слова</div>

              <div class="s6-stage">
                <div class="s6-st-row">
                  <span class="s6-st-name">После Polars (Silver)</span>
                  <span class="s6-st-val">~28 000</span>
                </div>
                <div class="s6-st-bar"><div class="s6-st-fill c-violet" style="width:26%;"></div></div>
                <div class="s6-st-sub">кандидатов (−93% флуда без запуска тяжёлого ИИ)</div>
              </div>

              <div class="s6-f-arrow">↓ Каскад ИИ: Gemini Decision 1 → Qwen 4 Max</div>

              <div class="s6-stage is-gold-out">
                <div class="s6-st-row">
                  <span class="s6-st-name">Выход в «Вектор» (Gold)</span>
                  <span class="s6-st-val is-green">~1 800</span>
                </div>
                <div class="s6-st-bar"><div class="s6-st-fill c-green" style="width:14%;"></div></div>
                <div class="s6-st-sub">проверенных анкет и рыночных цен в день (100% точность)</div>
              </div>
            </div>

            <div class="s6-f-kpis">
              <div class="s6-f-kpi">
                <div class="s6-f-kpi-lbl">Скорость Polars</div>
                <div class="s6-f-kpi-val">&lt; 4 сек</div>
                <div class="s6-f-kpi-sub">на фильтрацию 1 млн строк</div>
              </div>
              <div class="s6-f-kpi">
                <div class="s6-f-kpi-lbl">Надёжность Kafka</div>
                <div class="s6-f-kpi-val">99,9%</div>
                <div class="s6-f-kpi-sub">буфер без потери постов</div>
              </div>
            </div>
          </div>
        </div>

        <div class="s6-impact">
          <div class="s6-impact-text">
            <b>Масштабирование без переписывания:</b> эта Big Data-связка легко растёт с Якутии на весь Дальний Восток и РФ — достаточно добавить воркеры обработки.
          </div>
          <div class="s6-metrics">
            <div class="s6-metric-pill">
              <span class="s6-metric-val">1 млн+</span>
              <span class="s6-metric-lbl">событий / день</span>
            </div>
            <div class="s6-metric-pill">
              <span class="s6-metric-val">×30</span>
              <span class="s6-metric-lbl">быстрее Pandas</span>
            </div>
            <div class="s6-metric-pill">
              <span class="s6-metric-val">100%</span>
              <span class="s6-metric-lbl">Open-Source стек</span>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 06</div>
      </div>
    </section>
    """


def slide_07() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="hero-grid">
        <div class="left-col" style="gap:15px;">
          <div class="s7-pill">
            <span class="s7-dot"></span>
            <span>Бесплатный модуль · ИИ-тренажёр ЕГЭ и ОГЭ</span>
          </div>

          <h1 class="s2-h1">
            Помимо биржи —<br/>
            <span class="hero-accent">умный ИИ-тренажёр</span> ЕГЭ и ОГЭ
          </h1>

          <p class="s2-lead" style="font-size:19.5px;">
            В «Вектор» уже встроен полноценный тренажёр с заданиями <b>ФИПИ и КИМ</b>. Ученик бесплатно тренируется каждый день, а репетитора подключает только на сложные темы.
          </p>

          <div class="step-stack" style="gap:11px;">
            <div class="step-card">
              <div class="step-badge">01</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Умное повторение слабых мест</div>
                  <span class="step-tag">ФИПИ · КИМ</span>
                </div>
                <div class="step-text">Тренажёр запоминает каждую ошибку и считает тему освоенной только после <b>двух верных ответов подряд</b> — пробелы не забываются перед экзаменом.</div>
              </div>
            </div>

            <div class="step-card">
              <div class="step-badge purple">02</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">Мгновенный разбор и генерация задач</div>
                  <span class="step-tag purple">ИИ-наставник</span>
                </div>
                <div class="step-text">Если ученик ошибся, ИИ простым языком объясняет решение, проверяет 2-ю часть и сочинения, а по кнопке создаёт <b>+5 новых похожих заданий</b>.</div>
              </div>
            </div>

            <div class="step-card">
              <div class="step-badge green">03</div>
              <div class="step-body">
                <div class="step-head">
                  <div class="step-title">В разы меньше платных часов с репетитором</div>
                  <span class="step-tag green">Экономия семьи</span>
                </div>
                <div class="step-text">Базу и тесты школьник закрывает в тренажёре 24/7 бесплатно. Если тема всё равно не даётся — в один клик переходит к репетитору по своей цене.</div>
              </div>
            </div>
          </div>

          <div class="cascade-note">
            <b>Социальный эффект для Якутии:</b> качественная подготовка к ЕГЭ и ОГЭ доступна бесплатно с обычного смартфона даже школьникам из отдалённых улусов.
          </div>
        </div>

        <div class="right-col">
          <div class="halo-bg">{halo_bg_svg()}</div>
          <div class="phone-shell">
            <div class="phone-screen is-light">
              <div class="phone-status">
                <span class="status-time">15:20</span>
                <span class="dynamic-island"></span>
                <span class="status-icons">5G</span>
              </div>
              <div class="s7-phone-body">
                <div class="s7-app-hdr">
                  <div class="s7-app-brand">
                    {vektor_new_star_svg(26, 's7tr', tile=True)}
                    <div>
                      <div class="s7-app-title">ИИ-тренажёр</div>
                      <div class="s7-app-sub">ЕГЭ и ОГЭ · ФИПИ</div>
                    </div>
                  </div>
                  <span class="s7-score-pill">Прогноз: 84 б.</span>
                </div>

                <div class="s7-chips">
                  <span class="s7-chip is-active">Биология</span>
                  <span class="s7-chip">Химия</span>
                  <span class="s7-chip">Русский</span>
                  <span class="s7-chip">Математика</span>
                </div>

                <div class="s7-q-card">
                  <div class="s7-q-top">
                    <span class="s7-q-num">Задание № 12 · ФИПИ</span>
                    <span class="s7-q-tag">Повтор ошибки</span>
                  </div>
                  <div class="s7-q-text">Какие органоиды клетки имеют двойную мембрану?</div>
                  <div class="s7-opts">
                    <div class="s7-opt is-wrong">
                      <span>✕ Рибосомы и лизосомы</span>
                      <span class="s7-opt-meta">Ваш ответ</span>
                    </div>
                    <div class="s7-opt is-right">
                      <span>✓ Митохондрии и пластиды</span>
                      <span class="s7-opt-meta">Верно</span>
                    </div>
                    <div class="s7-opt">
                      <span>○ Аппарат Гольджи и ЭПС</span>
                      <span class="s7-opt-meta"></span>
                    </div>
                  </div>
                </div>

                <div class="s7-ai-card">
                  <div class="s7-ai-top">
                    <span class="s7-ai-title">✦ Разбор от ИИ-наставника</span>
                    <span class="s7-ai-time">За 2 сек</span>
                  </div>
                  <div class="s7-ai-text">
                    Рибосомы — немембранные органоиды (синтезируют белок). Двойная мембрана есть только у <b>митохондрий, пластид и ядра</b>.
                  </div>
                  <div class="s7-ai-gen">✨ Ещё 5 похожих заданий от ИИ</div>
                </div>

                <div class="s7-prog-card">
                  <div class="s7-prog-row">
                    <span class="s7-prog-lbl">Готовность · Биология</span>
                    <span class="s7-prog-pct">74%</span>
                  </div>
                  <div class="s7-prog-bar"><div class="s7-prog-fill"></div></div>
                  <div class="s7-prog-sub">Освоено 148 из 200 · Слабая тема: «Клетка»</div>
                </div>

                <div class="s7-cta-btn">
                  <span class="s7-cta-micro">Тема всё равно не даётся?</span>
                  <span class="s7-cta-main">Подобрать репетитора от 900 ₽/ч →</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 07</div>
      </div>
    </section>
    """


def slide_08() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="s8-body">
        <div class="s8-hdr">
          <div class="s8-pill">
            <span class="s8-dot"></span>
            <span>План расходования · Софинансирование 33%</span>
          </div>
          <h1 class="s8-h1">
            Бюджет проекта: <span class="hero-accent">3 млн ₽</span> на запуск в Якутии
          </h1>
          <p class="s8-sub">
            Грант 2 млн ₽ направляется строго на ИИ-модели, Big Data-инфраструктуру и разработку. Рекламу и масштабирование берём на себя из личных средств (+1 млн ₽).
          </p>
        </div>

        <div class="s8-summary">
          <div class="s8-sum-top">
            <div class="s8-sum-left">
              <span class="s8-sum-eye">ОБЩИЙ БЮДЖЕТ (12 МЕС.)</span>
              <span class="s8-sum-total">3 000 000 ₽</span>
            </div>
            <div class="s8-sum-pills">
              <span class="s8-sum-pill is-grant">Грант: 2 000 000 ₽ · 67%</span>
              <span class="s8-sum-pill is-own">Свои средства: 1 000 000 ₽ · 33%</span>
            </div>
          </div>

          <div class="s8-stacked-bar">
            <div class="s8-seg-grant">Грант · 2,0 млн ₽ (67%)</div>
            <div class="s8-seg-own">Свои · 1,0 млн ₽ (33%)</div>
          </div>

          <div class="s8-sum-foot">
            <span>Раздельный бухучёт · 100% безналичные расчёты в РФ · Закрытие всех 7 KPI гранта за 12 месяцев</span>
            <span>Софинансирование = 50% к сумме гранта (порог ≥ 30%)</span>
          </div>
        </div>

        <div class="s8-cols">
          <div class="s8-col is-grant">
            <div class="s8-col-hdr">
              <span class="s8-col-title">Грант Лаборатории ИИ (67%)</span>
              <span class="s8-col-sum is-blue">2 000 000 ₽</span>
            </div>

            <div class="s8-rows">
              <div class="s8-row">
                <div class="s8-row-top">
                  <span class="s8-row-name">Разработка ядра и ИИ-оркестратора</span>
                  <div class="s8-row-amt-wrap">
                    <span class="s8-row-amt">900 000 ₽</span>
                    <span class="s8-pct-tag is-blue">45%</span>
                  </div>
                </div>
                <div class="s8-mini-bar"><div class="s8-mini-fill is-blue" style="width:45%;"></div></div>
                <div class="s8-row-desc">Работа ведущего разработчика-основателя: самообучающийся оркестратор, конвейер Kafka/Polars, ИИ-тренажёр, сборка датасетов и весов моделей.</div>
              </div>

              <div class="s8-row">
                <div class="s8-row-top">
                  <span class="s8-row-name">ИИ-модели Qwen 4 Max, Gemini Decision 1 и серверы</span>
                  <div class="s8-row-amt-wrap">
                    <span class="s8-row-amt">700 000 ₽</span>
                    <span class="s8-pct-tag is-violet">35%</span>
                  </div>
                </div>
                <div class="s8-mini-bar"><div class="s8-mini-fill is-violet" style="width:35%;"></div></div>
                <div class="s8-row-desc">Оплата API-токенов и облачного инференса в РФ (без валютных нарушений) + серверы под Apache Kafka, Redis, Polars и базу pgvector.</div>
              </div>

              <div class="s8-row">
                <div class="s8-row-top">
                  <span class="s8-row-name">Экспертиза и ML/DS-аудит (ООО «СмартОм»)</span>
                  <div class="s8-row-amt-wrap">
                    <span class="s8-row-amt">200 000 ₽</span>
                    <span class="s8-pct-tag is-gold">10%</span>
                  </div>
                </div>
                <div class="s8-mini-bar"><div class="s8-mini-fill is-gold" style="width:10%;"></div></div>
                <div class="s8-row-desc">Привлечение 5 штатных специалистов (DS, ML, DevOps, QA): аудит архитектуры, проверка качества моделей и раздельный грантовый учёт.</div>
              </div>

              <div class="s8-row">
                <div class="s8-row-top">
                  <span class="s8-row-name">Валидация ФИПИ, научная статья и пилот</span>
                  <div class="s8-row-amt-wrap">
                    <span class="s8-row-amt">200 000 ₽</span>
                    <span class="s8-pct-tag is-slate">10%</span>
                  </div>
                </div>
                <div class="s8-mini-bar"><div class="s8-mini-fill is-slate" style="width:10%;"></div></div>
                <div class="s8-row-desc">Проверка датасетов, совместная статья с сотрудником Лаборатории ИИ, доклад на конференции и пилотное внедрение в РС(Я).</div>
              </div>
            </div>
          </div>

          <div class="s8-col is-own">
            <div class="s8-col-hdr">
              <span class="s8-col-title">Собственные средства (33%)</span>
              <span class="s8-col-sum is-green">1 000 000 ₽</span>
            </div>

            <div class="s8-rows">
              <div class="s8-row">
                <div class="s8-row-top">
                  <span class="s8-row-name">Реклама и привлечение в Якутии</span>
                  <div class="s8-row-amt-wrap">
                    <span class="s8-row-amt">550 000 ₽</span>
                    <span class="s8-pct-tag is-green">55%</span>
                  </div>
                </div>
                <div class="s8-mini-bar"><div class="s8-mini-fill is-green" style="width:55%;"></div></div>
                <div class="s8-row-desc">Таргетинг и продвижение среди школьников, родителей и репетиторов РС(Я) (ВК, Telegram, Ykt, школьные чаты) — 100% за свой счёт.</div>
              </div>

              <div class="s8-row">
                <div class="s8-row-top">
                  <span class="s8-row-name">Резерв на пиковые нагрузки ИИ и продукт</span>
                  <div class="s8-row-amt-wrap">
                    <span class="s8-row-amt">300 000 ₽</span>
                    <span class="s8-pct-tag is-blue">30%</span>
                  </div>
                </div>
                <div class="s8-mini-bar"><div class="s8-mini-fill is-blue" style="width:30%;"></div></div>
                <div class="s8-row-desc">Дополнительные лимиты Qwen 4 Max и Gemini Decision 1 на весенне-летний пик ЕГЭ/ОГЭ, дизайн-доработки и техподдержка.</div>
              </div>

              <div class="s8-row">
                <div class="s8-row-top">
                  <span class="s8-row-name">Платежи СБП, юрсопровождение и 152-ФЗ</span>
                  <div class="s8-row-amt-wrap">
                    <span class="s8-row-amt">150 000 ₽</span>
                    <span class="s8-pct-tag is-slate">15%</span>
                  </div>
                </div>
                <div class="s8-mini-bar"><div class="s8-mini-fill is-slate" style="width:15%;"></div></div>
                <div class="s8-row-desc">Подключение безопасных выплат по СБП, оферты, защита персональных данных, домен и операционные расходы проекта.</div>
              </div>
            </div>

            <div class="s8-own-badge">
              <b>Максимум баллов по смете:</b> собственные вложения 1 млн ₽ при гранте 2 млн ₽ — это <b>50% софинансирования</b> к гранту (выше минимума 30%).
            </div>
          </div>
        </div>

        <div class="s8-impact">
          <div class="s8-impact-text">
            <b>Финансовая прозрачность:</b> ООО «СмартОм» ведёт раздельный учёт гранта и личных средств; каждый рубль гранта работает на код, ИИ-модели, датасеты и пилот в РС(Я).
          </div>
          <div class="s8-metrics">
            <div class="s8-metric-pill">
              <span class="s8-metric-val">67% / 33%</span>
              <span class="s8-metric-lbl">грант / свои</span>
            </div>
            <div class="s8-metric-pill">
              <span class="s8-metric-val">50%</span>
              <span class="s8-metric-lbl">к сумме гранта</span>
            </div>
            <div class="s8-metric-pill">
              <span class="s8-metric-val">5 спец.</span>
              <span class="s8-metric-lbl">аудит DS / ML</span>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 08</div>
      </div>
    </section>
    """


def slide_09() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="s9-body">
        <div class="s9-hdr">
          <div class="s9-pill">
            <span class="s9-dot"></span>
            <span>Дорожная карта · Быстрый запуск за 60 дней</span>
          </div>
          <h1 class="s9-h1">
            Разработка за <span class="hero-accent">2 месяца</span> — и 10 месяцев роста
          </h1>
          <p class="s9-sub">
            Базовый MVP «Вектора» уже собран: за 60 дней доводим до промышленного запуска Big Data-оркестратор и ИИ-тренажёр, а остальные 10 месяцев растим аудиторию в Якутии и закрываем все KPI гранта.
          </p>
        </div>

        <div class="s9-gantt">
          <div class="s9-g-top">
            <span class="s9-g-eye">ТАЙМЛАЙН РЕАЛИЗАЦИИ · 12 МЕСЯЦЕВ</span>
            <div class="s9-g-pills">
              <span class="s9-g-pill is-dev">2 мес. — Инженерный спринт</span>
              <span class="s9-g-pill is-run">10 мес. — Реклама, поддержка и KPI</span>
            </div>
          </div>

          <div class="s9-g-bars">
            <div class="s9-g-seg m1">
              <span class="s9-g-seg-title">Месяц 1</span>
              <span class="s9-g-seg-sub">Big Data + Оркестратор</span>
            </div>
            <div class="s9-g-seg m2">
              <span class="s9-g-seg-title">Месяц 2</span>
              <span class="s9-g-seg-sub">Релиз + Аудит + Пилот</span>
            </div>
            <div class="s9-g-seg m3">
              <span class="s9-g-seg-title">Месяцы 3–12 (10 мес.)</span>
              <span class="s9-g-seg-sub">Реклама в РС(Я) · Поддержка 24/7 · Сезон ОГЭ/ЕГЭ · Закрытие 7 KPI гранта</span>
            </div>
          </div>

          <div class="s9-ruler">
            <span class="s9-tick is-m1">М1</span>
            <span class="s9-tick is-m2">М2</span>
            <span class="s9-tick is-m3">М3</span>
            <span class="s9-tick is-m3">М4</span>
            <span class="s9-tick is-m3">М5</span>
            <span class="s9-tick is-m3">М6</span>
            <span class="s9-tick is-m3">М7</span>
            <span class="s9-tick is-m3">М8</span>
            <span class="s9-tick is-m3">М9</span>
            <span class="s9-tick is-m3">М10</span>
            <span class="s9-tick is-m3">М11</span>
            <span class="s9-tick is-m3">М12</span>
          </div>
        </div>

        <div class="s9-grid">
          <div class="s9-col is-m1">
            <div class="s9-col-hdr">
              <span class="s9-col-title">Месяц 1 · Инфраструктура и ИИ</span>
              <span class="s9-col-tag is-m1">Недели 1–4</span>
            </div>
            <div class="s9-list">
              <div class="s9-item">
                <span class="s9-bullet is-m1"></span>
                <span><b>Кластер Big Data:</b> разворачиваем Apache Kafka, Redis, Polars (Rust) и PostgreSQL/pgvector в РФ.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m1"></span>
                <span><b>Умный оркестратор:</b> запускаем UCB1-планировщик и автоподписку на 1 000+ чатов WA, Доску Ykt и Авито.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m1"></span>
                <span><b>Антидубль и каскад ИИ:</b> подключаем MinHash/LSH (&lt; 3 мс) и связку Keywords → Gemini Decision 1 → Qwen 4 Max.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m1"></span>
                <span><b>Хранилище слоёв:</b> настраиваем конвейер Bronze → Silver → Gold и сбор живой базы цен.</span>
              </div>
            </div>
            <div class="s9-res is-m1">✓ Итог: поток 1 млн+ событий/день работает 24/7</div>
          </div>

          <div class="s9-col is-m2">
            <div class="s9-col-hdr">
              <span class="s9-col-title">Месяц 2 · Продукт, аудит и запуск</span>
              <span class="s9-col-tag is-m2">Недели 5–8</span>
            </div>
            <div class="s9-list">
              <div class="s9-item">
                <span class="s9-bullet is-m2"></span>
                <span><b>ИИ-тренажёр ЕГЭ/ОГЭ:</b> расширяем базу ФИПИ, проверку 2-й части, сочинений и генерацию +5 задач от ИИ.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m2"></span>
                <span><b>Оплата и цены:</b> запускаем безопасные расчёты СБП (6% комиссия) и подсказку реальной рыночной цены.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m2"></span>
                <span><b>Аудит ООО «СмартОм»:</b> 5 специалистов (DS, ML, DevOps, QA) проводят ревью моделей, кода и 152-ФЗ.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m2"></span>
                <span><b>Публичный старт:</b> открываем платформу для школьников и репетиторов Якутска и улусов РС(Я).</span>
              </div>
            </div>
            <div class="s9-res is-m2">✓ Итог: промышленный релиз готов за 60 дней</div>
          </div>

          <div class="s9-col is-m3">
            <div class="s9-col-hdr">
              <span class="s9-col-title">Месяцы 3–12 · Рост, поддержка и KPI</span>
              <span class="s9-col-tag is-m3">10 месяцев</span>
            </div>
            <div class="s9-list">
              <div class="s9-item">
                <span class="s9-bullet is-m3"></span>
                <span><b>Реклама в Якутии (свои средства):</b> таргетинг в ВК, Telegram, на Доске Ykt и в родительских чатах улусов.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m3"></span>
                <span><b>Поддержка 24/7 и сезонность:</b> стабильная работа серверов, дообучение оркестратора и усиление перед ЕГЭ/ОГЭ.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m3"></span>
                <span><b>Наука и конференции:</b> выпуск статьи в соавторстве с Лабораторией ИИ и выступление на конференции.</span>
              </div>
              <div class="s9-item">
                <span class="s9-bullet is-m3"></span>
                <span><b>Итоговые KPI гранта:</b> передача датасетов, архитектуры и весов моделей, пилотное внедрение и отчётность.</span>
              </div>
            </div>
            <div class="s9-res is-m3">✓ Итог: 100% выполнение всех 7 KPI соглашения</div>
          </div>
        </div>

        <div class="s9-impact">
          <div class="s9-impact-text">
            <b>Почему 2 месяца — это реально:</b> рабочий прототип сайта, мобильного интерфейса и базового тренажёра уже создан — грант ускоряет именно промышленный ИИ-оркестратор, Big Data и запуск по всей Якутии.
          </div>
          <div class="s9-metrics">
            <div class="s9-metric-pill">
              <span class="s9-metric-val">60 дней</span>
              <span class="s9-metric-lbl">до релиза</span>
            </div>
            <div class="s9-metric-pill">
              <span class="s9-metric-val">10 мес.</span>
              <span class="s9-metric-lbl">рост и поддержка</span>
            </div>
            <div class="s9-metric-pill">
              <span class="s9-metric-val">7 / 7</span>
              <span class="s9-metric-lbl">KPI гранта</span>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 09</div>
      </div>
    </section>
    """


def slide_10() -> str:
    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="s10-body">
        <div class="s10-hdr">
          <div class="s10-pill">
            <span class="s10-dot"></span>
            <span>Социальная миссия · Стратегия РС(Я) до 2032 / 2050</span>
          </div>
          <h1 class="s10-h1">
            Ключевой социальный эффект <span class="hero-accent">для Якутии</span>
          </h1>
          <p class="s10-sub">
            «Вектор» — не коммерческая наценка, а доступная социальная помощь семьям: мы снижаем стоимость подготовки к экзаменам и стираем образовательный разрыв между Якутском и отдалёнными улусами.
          </p>
        </div>

        <div class="s10-kpis">
          <div class="s10-kpi is-green">
            <div class="s10-kpi-val">−25–35%</div>
            <div class="s10-kpi-title">Экономия для семьи</div>
            <div class="s10-kpi-desc">ниже средних цен за счёт своей ставки, комиссии 6% и ИИ-тренажёра</div>
          </div>
          <div class="s10-kpi is-blue">
            <div class="s10-kpi-val">34 улуса</div>
            <div class="s10-kpi-title">Равный доступ везде</div>
            <div class="s10-kpi-desc">школьники из сёл и Арктики готовятся наравне с Якутском с телефона</div>
          </div>
          <div class="s10-kpi is-gold">
            <div class="s10-kpi-val">0 ₽</div>
            <div class="s10-kpi-title">ИИ-тренажёр 24/7</div>
            <div class="s10-kpi-desc">бесплатные тесты ФИПИ, разбор ошибок и сочинений для каждого ученика</div>
          </div>
          <div class="s10-kpi is-violet">
            <div class="s10-kpi-val">10+ регионов</div>
            <div class="s10-kpi-title">Масштаб на ДФО и РФ</div>
            <div class="s10-kpi-desc">готовый социальный стандарт тиражируется без переписывания системы</div>
          </div>
        </div>

        <div class="s10-grid">
          <div class="s10-card">
            <div>
              <div class="s10-card-top">
                <div class="s10-card-left">
                  <span class="s10-num is-green">01</span>
                  <div class="s10-card-title">Реальная экономия для семей Якутии</div>
                </div>
                <span class="s10-tag is-green">Семьи и родители</span>
              </div>
              <div class="s10-card-text" style="margin-top:8px;">
                Вместо переплаты 25–40% федеральным онлайн-школам и посредникам родители видят честную рыночную цену и сами назначают ставку. Семья экономит <b>15 000–35 000 ₽ в год</b> на подготовке одного школьника.
              </div>
            </div>
            <div class="s10-card-foot">Комиссия платформы 6% — только на поддержку ИИ и платежи СБП</div>
          </div>

          <div class="s10-card">
            <div>
              <div class="s10-card-top">
                <div class="s10-card-left">
                  <span class="s10-num is-blue">02</span>
                  <div class="s10-card-title">Равные шансы для сёл и арктических улусов</div>
                </div>
                <span class="s10-tag is-blue">34 улуса и Арктика</span>
              </div>
              <div class="s10-card-text" style="margin-top:8px;">
                В отдалённых наслегах не хватает профильных предметников по физике, химии, биологии и информатике. «Вектор» даёт школьнику из любого села бесплатный ИИ-тренажёр и прямой доступ к сильным репетиторам онлайн.
              </div>
            </div>
            <div class="s10-card-foot">Сокращение цифрового и образовательного разрыва город / село</div>
          </div>

          <div class="s10-card">
            <div>
              <div class="s10-card-top">
                <div class="s10-card-left">
                  <span class="s10-num is-violet">03</span>
                  <div class="s10-card-title">Рост баллов ЕГЭ/ОГЭ и кадры для РС(Я)</div>
                </div>
                <span class="s10-tag is-violet">Будущие специалисты</span>
              </div>
              <div class="s10-card-text" style="margin-top:8px;">
                Ежедневная тренировка слабых мест помогает выпускникам набирать высокие баллы и поступать на бюджет в СВФУ и ведущие вузы страны по ИТ, инженерным, медицинским и педагогическим направлениям.
              </div>
            </div>
            <div class="s10-card-foot">Прямой вклад в человеческий капитал по Стратегии РС(Я) до 2032 / 2050</div>
          </div>

          <div class="s10-card">
            <div>
              <div class="s10-card-top">
                <div class="s10-card-left">
                  <span class="s10-num is-gold">04</span>
                  <div class="s10-card-title">Прозрачный доход местных преподавателей</div>
                </div>
                <span class="s10-tag is-gold">Педагоги Якутии</span>
              </div>
              <div class="s10-card-text" style="margin-top:8px;">
                Местные учителя и студенты старших курсов получают стабильный поток учеников без затрат на рекламу, с безопасной оплатой по СБП — деньги и налоги остаются в экономике Республики Саха (Якутия).
              </div>
            </div>
            <div class="s10-card-foot">Поддержка легальной занятости и доходов учителей внутри региона</div>
          </div>
        </div>

        <div class="s10-impact">
          <div class="s10-impact-text">
            <b>Соответствие Закону РС(Я) № 45-VI (Стратегия-2032/2050):</b> укрепление человеческого капитала, равный доступ к качественному образованию и внедрение отечественного ИИ в Якутии.
          </div>
          <div class="s10-metrics">
            <div class="s10-metric-pill">
              <span class="s10-metric-val">Соцпомощь</span>
              <span class="s10-metric-lbl">а не наценка</span>
            </div>
            <div class="s10-metric-pill">
              <span class="s10-metric-val">Сделано в Якутске</span>
              <span class="s10-metric-lbl">ООО «СмартОм»</span>
            </div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 10</div>
      </div>
    </section>
    """


def slide_11() -> str:
    tg_svg = (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none">'
        '<path d="M21.2 4.4L2.9 11.5C1.7 12 1.7 12.7 2.7 13L7.4 14.5L18.3 7.6C18.8 7.3 19.3 7.5 18.9 7.8L10.1 15.8L9.8 20.4C10.3 20.4 10.5 20.2 10.8 19.9L13.1 17.7L17.9 21.2C18.8 21.7 19.4 21.4 19.6 20.4L22.7 5.7C23 4.4 22.2 3.9 21.2 4.4Z" fill="currentColor"/>'
        "</svg>"
    )
    wa_svg = (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none">'
        '<path d="M12 2.5C6.8 2.5 2.5 6.6 2.5 11.7C2.5 13.5 3 15.2 4 16.6L2.7 21.2L7.5 20C8.9 20.7 10.4 21.1 12 21.1C17.2 21.1 21.5 17 21.5 11.8C21.5 6.6 17.2 2.5 12 2.5ZM16.8 15.4C16.6 16 15.6 16.5 15.1 16.6C14.6 16.7 14 16.7 13.3 16.5C12.9 16.4 12.3 16.2 11.6 15.9C8.7 14.7 6.8 11.8 6.7 11.6C6.5 11.4 5.5 10 5.5 8.6C5.5 7.2 6.2 6.5 6.5 6.2C6.8 5.9 7.1 5.8 7.3 5.8H7.9C8.1 5.8 8.3 5.8 8.6 6.4C8.9 7.1 9.5 8.6 9.6 8.8C9.7 9 9.7 9.2 9.6 9.4C9.5 9.6 9.4 9.8 9.2 10C9 10.2 8.8 10.4 8.7 10.6C8.5 10.8 8.3 11 8.5 11.3C8.7 11.7 9.5 12.9 10.6 13.9C12 15.1 13.1 15.5 13.5 15.7C13.9 15.9 14.1 15.8 14.3 15.6C14.5 15.3 15.3 14.4 15.5 14C15.8 13.6 16.1 13.7 16.4 13.8C16.7 13.9 18.2 14.7 18.5 14.8C18.8 15 19 15.1 19.1 15.2C19.1 15.4 19 16 16.8 15.4Z" fill="currentColor"/>'
        "</svg>"
    )
    mail_svg = (
        '<svg width="24" height="24" viewBox="0 0 24 24" fill="none">'
        '<rect x="2.5" y="4.5" width="19" height="15" rx="3" stroke="currentColor" stroke-width="2.1"/>'
        '<path d="M4 7L12 13L20 7" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
        "</svg>"
    )

    return f"""
    <section class="slide">
      <div class="top-bar">
        {brand_lockup_new_html()}
      </div>

      <div class="s11-grid">
        <div class="s11-left">
          <div class="s11-pill">
            <span class="s11-dot"></span>
            <span>Финал · Готовы к запуску в Якутии</span>
          </div>

          <h1 class="s11-h1">
            Спасибо за внимание!<br/>
            <span class="hero-accent">Готовы к вопросам</span>
          </h1>

          <p class="s11-lead">
            «Вектор» — социальная ИИ-платформа от команды из Якутска (<b>ООО «СмартОм»</b>). Ответим на любые вопросы по архитектуре, смете и запуску пилота.
          </p>

          <div class="s11-contacts">
            <a class="s11-contact" href="https://t.me/willagex">
              <div class="s11-c-left">
                <span class="s11-ico is-tg">{tg_svg}</span>
                <div>
                  <div class="s11-c-lbl">Написать мне в Telegram</div>
                  <div class="s11-c-val">t.me/willagex</div>
                </div>
              </div>
              <span class="s11-c-tag is-tg">Быстрый ответ</span>
            </a>

            <a class="s11-contact" href="https://wa.me/79142764960">
              <div class="s11-c-left">
                <span class="s11-ico is-wa">{wa_svg}</span>
                <div>
                  <div class="s11-c-lbl">WhatsApp / Телефон</div>
                  <div class="s11-c-val">+7 914 276-49-60</div>
                </div>
              </div>
              <span class="s11-c-tag is-wa">Чат и звонки</span>
            </a>

            <a class="s11-contact" href="mailto:willagegg@gmail.com">
              <div class="s11-c-left">
                <span class="s11-ico is-mail">{mail_svg}</span>
                <div>
                  <div class="s11-c-lbl">Электронная почта</div>
                  <div class="s11-c-val">willagegg@gmail.com</div>
                </div>
              </div>
              <span class="s11-c-tag is-mail">Документы и смета</span>
            </a>
          </div>

          <div class="s11-org">
            <b>Заявитель:</b> ООО «СмартОм» (аккредитованная ИТ-компания, г. Якутск) · <b>Запуск:</b> 60 дней · <b>Софинансирование:</b> 33% (1 млн ₽)
          </div>
        </div>

        <div class="s11-right">
          <div class="halo-bg">{halo_bg_svg()}</div>
          <div class="s11-qr-card">
            <div class="s11-qr-eye">
              <span class="s11-qr-eye-dot"></span>
              <span>TELEGRAM · ПРЯМАЯ СВЯЗЬ</span>
            </div>
            <div class="s11-qr-title">Написать мне в Telegram</div>
            <div class="s11-qr-frame">
              <img class="s11-qr-img" src="assets/qr_telegram.png" alt="QR t.me/willagex" />
            </div>
            <a class="s11-qr-btn" href="https://t.me/willagex">t.me/willagex</a>
            <div class="s11-qr-hint">Наведите камеру смартфона, чтобы открыть чат</div>
          </div>
        </div>
      </div>

      <div class="slide-ftr">
        <div class="ftr-left">Вектор × ООО «СмартОм» · г. Якутск</div>
        <div class="ftr-right">Слайд 11</div>
      </div>
    </section>
    """


def main() -> None:
    assert MOB_LANDING.exists(), f"Missing mobile landing screenshot: {MOB_LANDING}"
    assert MOB_TUTOR_BID.exists(), f"Missing mobile tutor card screenshot: {MOB_TUTOR_BID}"
    assert QR_TELEGRAM.exists(), f"Missing Telegram QR code image: {QR_TELEGRAM}"
    body = slide_01() + slide_02() + slide_03() + slide_04() + slide_05() + slide_06() + slide_07() + slide_08() + slide_09() + slide_10() + slide_11()
    count = len(body.split('class="slide"')) - 1
    assert count == TOTAL_SLIDES, f"Expected {TOTAL_SLIDES} slides, got {count}"
    html = (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8"/>'
        '<title>Вектор — Презентация (Слайды 01–11)</title>'
        f'<style>{CSS}</style></head><body>'
        + body
        + "</body></html>"
    )
    OUT_HTML.write_text(html, encoding="utf-8")
    print("DECK_V2_OK", OUT_HTML, OUT_HTML.stat().st_size, "slides=", count)


if __name__ == "__main__":
    main()
