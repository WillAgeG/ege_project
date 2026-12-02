"""Генератор официальной Сметы расходов по проекту «Вектор» (PDF + Excel + Word)."""

from __future__ import annotations

from pathlib import Path
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

SCRATCH = Path("/Users/aleksej/.gemini/antigravity/brain/9722d318-d472-4492-b78e-45b1a2e9a4e4/scratch/grant_deck_v2")
OUT_HTML = SCRATCH / "smeta.html"
OUT_XLSX = Path("/Users/aleksej/Documents/vektor-super-app/vektor-main/docs/business/smeta_vektor_smartom_3m.xlsx")
OUT_DOCX = Path("/Users/aleksej/Documents/vektor-super-app/vektor-main/docs/business/smeta_vektor_smartom_3m.docx")

REQS = {
    "full_name": "Общество с ограниченной ответственностью «СмартОм»",
    "short_name": "ООО «СмартОм»",
    "ceo": "Михайлов Максим Павлович",
    "ceo_short": "М.П. Михайлов",
    "legal_addr": "678282, Республика Саха (Якутия), М. район Сунтарский, с. Тойбохой, Тойбохойский наслег, ул. Октябрьская, д. 8а, каб. 1",
    "fact_addr": "677000, Республика Саха (Якутия), г. Якутск, пр. Ленина, д. 1, офис 514 (IT-парк «Якутск»)",
    "inn": "1400005750",
    "kpp": "140001001",
    "ogrn": "1221400002218",
    "okved": "62.09 (осн.), 62.01, 62.02, 63.11.1",
    "accred": "Решение Минцифры РФ от 26.07.2022 № АО-20220726-6436596351-3 (реестр № 30550)",
    "bank": "АО «ТБанк»",
    "bik": "044525974",
    "ks": "30101810145250000974",
    "rs": "40702810810001022396",
    "site": "https://smartom.dev",
    "email": "willagegg@gmail.com",
    "phone": "+7 914 276-49-60",
}

GRANT_ITEMS = [
    {
        "num": "1.1",
        "name": "Разработка программного ядра, ИИ-оркестратора и тренажёра ЕГЭ/ОГЭ",
        "basis": (
            "Работа ведущего разработчика-основателя (12 мес., безналичные выплаты, включая НДФЛ и страховые взносы): "
            "самообучающийся UCB1-оркестратор на 1 000+ чатов, Big Data-конвейер Kafka/Redis/Polars, расширение ИИ-тренажёра ФИПИ, сборка датасетов и весов."
        ),
        "unit": "этап / 12 мес.",
        "amount": 900_000,
        "s1": 750_000,
        "s2": 150_000,
        "sec_pct": "45,0%",
        "tot_pct": "30,0%",
    },
    {
        "num": "1.2",
        "name": "ИИ-модели Qwen 4 Max, Gemini Decision 1 и серверы Big Data",
        "basis": (
            "Оплата API-токенов и облачного инференса моделей Qwen 4 Max и Gemini Decision 1 через рублевые шлюзы резидентов РФ "
            "(без покупки иностранной валюты по п. 4.3.3) + аренда серверов РФ под Apache Kafka, Redis, Polars (Rust) и PostgreSQL/pgvector."
        ),
        "unit": "токены + кластер",
        "amount": 700_000,
        "s1": 300_000,
        "s2": 400_000,
        "sec_pct": "35,0%",
        "tot_pct": "23,3%",
    },
    {
        "num": "1.3",
        "name": "Техническая экспертиза, ML/DS-аудит и грантовое сопровождение (ООО «СмартОм»)",
        "basis": (
            "Привлечение 5 штатных специалистов аккредитованной ИТ-компании (DS, ML, DevOps, QA): аудит архитектуры, "
            "тестирование качества моделей, проверка безопасности 152-ФЗ, раздельный аналитический бухучёт и отчётность (п. 4.3.6)."
        ),
        "unit": "5 спец. / аудит",
        "amount": 200_000,
        "s1": 150_000,
        "s2": 50_000,
        "sec_pct": "10,0%",
        "tot_pct": "6,7%",
    },
    {
        "num": "1.4",
        "name": "Научно-методическая валидация ФИПИ, научная статья и пилотное внедрение",
        "basis": (
            "Методическая проверка датасетов и заданий ОГЭ/ЕГЭ, выпуск совместной научной статьи с сотрудником Лаборатории ИИ РС(Я), "
            "доклад на федеральной конференции и пилотное внедрение платформы в РС(Я) (исполнение KPI Приложения № 1)."
        ),
        "unit": "KPI / пилот",
        "amount": 200_000,
        "s1": 150_000,
        "s2": 50_000,
        "sec_pct": "10,0%",
        "tot_pct": "6,7%",
    },
]

OWN_ITEMS = [
    {
        "num": "2.1",
        "name": "Реклама и привлечение школьников, родителей и репетиторов в РС(Я)",
        "basis": (
            "Таргетированная реклама и информационное продвижение в Якутске и улусах (ВК, Telegram, Доска Ykt, школьные и родительские сообщества). "
            "Финансируется на 100% из собственных средств без привлечения средств гранта."
        ),
        "unit": "кампании / 12 мес.",
        "amount": 550_000,
        "s1": 50_000,
        "s2": 500_000,
        "sec_pct": "55,0%",
        "tot_pct": "18,3%",
    },
    {
        "num": "2.2",
        "name": "Резерв на пиковые нагрузки ИИ и продуктовое развитие",
        "basis": (
            "Дополнительные лимиты токенов Qwen 4 Max и Gemini Decision 1 в весенне-летний экзаменационный пик ЕГЭ/ОГЭ, "
            "UX/UI-улучшения мобильной версии, нагрузочное масштабирование и техподдержка пользователей."
        ),
        "unit": "резерв / 10 мес.",
        "amount": 300_000,
        "s1": 0,
        "s2": 300_000,
        "sec_pct": "30,0%",
        "tot_pct": "10,0%",
    },
    {
        "num": "2.3",
        "name": "Платёжная инфраструктура СБП, юридическое сопровождение и 152-ФЗ",
        "basis": (
            "Интеграция безопасных расчётов и выплат по СБП, подготовка публичных оферт, пакет документов по защите ПДн (152-ФЗ), "
            "доменные имена, SSL-сертификаты и прочие операционные расходы."
        ),
        "unit": "инфраструктура",
        "amount": 150_000,
        "s1": 100_000,
        "s2": 50_000,
        "sec_pct": "15,0%",
        "tot_pct": "5,0%",
    },
]


def fmt_rub(val: int) -> str:
    return f"{val:,}".replace(",", "\u00a0") + ",00 ₽"


def verify_all() -> None:
    assert len(REQS["inn"]) == 10 and REQS["inn"].isdigit()
    assert len(REQS["kpp"]) == 9 and REQS["kpp"].isdigit()
    assert len(REQS["ogrn"]) == 13 and REQS["ogrn"].isdigit()
    assert len(REQS["bik"]) == 9 and REQS["bik"].isdigit()
    assert len(REQS["rs"]) == 20 and REQS["rs"].isdigit()
    assert len(REQS["ks"]) == 20 and REQS["ks"].isdigit()

    g_sum = sum(x["amount"] for x in GRANT_ITEMS)
    g_s1 = sum(x["s1"] for x in GRANT_ITEMS)
    g_s2 = sum(x["s2"] for x in GRANT_ITEMS)
    assert g_sum == 2_000_000
    assert g_s1 + g_s2 == g_sum

    o_sum = sum(x["amount"] for x in OWN_ITEMS)
    o_s1 = sum(x["s1"] for x in OWN_ITEMS)
    o_s2 = sum(x["s2"] for x in OWN_ITEMS)
    assert o_sum == 1_000_000
    assert o_s1 + o_s2 == o_sum

    for item in GRANT_ITEMS + OWN_ITEMS:
        assert item["s1"] + item["s2"] == item["amount"]

    assert g_sum + o_sum == 3_000_000
    assert g_s1 + o_s1 == 1_500_000
    assert g_s2 + o_s2 == 1_500_000


CSS = """
@page {
  size: A4 portrait;
  margin: 0;
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Arial, sans-serif;
  color: #0F172A;
  background: #FFFFFF;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
  font-variant-numeric: tabular-nums;
}
.page {
  width: 210mm;
  height: 297mm;
  padding: 9.5mm 13mm 9mm 13mm;
  position: relative;
  overflow: hidden;
  page-break-after: always;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  background: #FFFFFF;
}
.page:last-child { page-break-after: auto; }

.doc-top {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.letterhead {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 6px;
  border-bottom: 1.5px solid #0F172A;
}
.lh-left {
  flex: 1;
}
.lh-org {
  font-size: 10.2pt;
  font-weight: 900;
  color: #0F172A;
  letter-spacing: -0.01em;
  margin-bottom: 2px;
}
.lh-meta {
  font-size: 7pt;
  line-height: 1.28;
  color: #475569;
}
.lh-meta b {
  color: #0F172A;
  font-weight: 700;
}
.lh-badge {
  display: inline-block;
  margin-top: 2px;
  padding: 1.5px 6px;
  border-radius: 4px;
  background: #EFF6FF;
  border: 1px solid #BFDBFE;
  color: #1D4ED8;
  font-size: 6.7pt;
  font-weight: 800;
}
.approve-box {
  width: 58mm;
  flex-shrink: 0;
  border: 1px solid #CBD5E1;
  border-radius: 6px;
  padding: 5.5px 8px;
  background: #F8FAFC;
  font-size: 7.2pt;
  line-height: 1.25;
}
.approve-hdr {
  font-size: 7.6pt;
  font-weight: 900;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #0F172A;
  margin-bottom: 2px;
}
.sig-line-mini {
  margin-top: 9px;
  border-bottom: 1px solid #334155;
  display: flex;
  justify-content: space-between;
  font-size: 7pt;
  padding-bottom: 1px;
}
.sig-cap {
  font-size: 6.2pt;
  color: #64748B;
  text-align: center;
  margin-top: 1px;
}
.date-mp {
  margin-top: 4px;
  display: flex;
  justify-content: space-between;
  font-size: 7pt;
  color: #334155;
  font-weight: 700;
}

.doc-title-block {
  text-align: center;
  padding: 1px 0 0;
}
.doc-title {
  margin: 0;
  font-size: 12pt;
  font-weight: 900;
  letter-spacing: -0.01em;
  color: #0F172A;
  text-transform: uppercase;
}
.doc-sub {
  margin: 2px 0 0;
  font-size: 7.7pt;
  line-height: 1.25;
  color: #334155;
  font-weight: 600;
}
.doc-context {
  margin: 1.5px 0 0;
  font-size: 7pt;
  color: #64748B;
}

.kpi-strip {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
}
.kpi-card {
  border: 1px solid #CBD5E1;
  border-radius: 6px;
  padding: 5px 8px;
  background: #F8FAFC;
}
.kpi-card.is-dark {
  background: #0F172A;
  border-color: #0F172A;
  color: #FFFFFF;
}
.kpi-card.is-blue {
  background: #EFF6FF;
  border-color: #93C5FD;
}
.kpi-card.is-green {
  background: #ECFDF5;
  border-color: #86EFAC;
}
.kpi-lbl {
  font-size: 6.5pt;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  opacity: 0.78;
}
.kpi-val {
  font-size: 10.8pt;
  font-weight: 900;
  margin-top: 1px;
}
.kpi-card.is-blue .kpi-val { color: #1D4ED8; }
.kpi-card.is-green .kpi-val { color: #15803D; }
.kpi-note {
  font-size: 6.6pt;
  margin-top: 1px;
  opacity: 0.82;
}

.sec-hdr {
  font-size: 8.4pt;
  font-weight: 900;
  color: #0F172A;
  margin: 1px 0 0;
  padding-left: 7px;
  border-left: 3px solid #0070FF;
}
table.smeta {
  width: 100%;
  border-collapse: collapse;
  font-size: 7.2pt;
  line-height: 1.22;
}
table.smeta th {
  background: #0F172A;
  color: #FFFFFF;
  font-weight: 800;
  text-align: left;
  padding: 4px 5.5px;
  border: 1px solid #0F172A;
  font-size: 6.9pt;
}
table.smeta th.num, table.smeta td.num {
  text-align: right;
  white-space: nowrap;
}
table.smeta th.ctr, table.smeta td.ctr {
  text-align: center;
  white-space: nowrap;
}
table.smeta td {
  padding: 3.4px 5.5px;
  border: 1px solid #CBD5E1;
  vertical-align: top;
}
tr.sec-row td {
  background: #EFF6FF;
  color: #1E3A8A;
  font-weight: 900;
  font-size: 7.3pt;
  padding: 3.5px 5.5px;
}
tr.sec-row.is-own td {
  background: #ECFDF5;
  color: #14532D;
}
tr.sub-row td {
  background: #F1F5F9;
  font-weight: 800;
  color: #0F172A;
  padding: 3.5px 5.5px;
}
tr.grand-row td {
  background: #0F172A;
  color: #FFFFFF;
  font-weight: 900;
  font-size: 7.7pt;
  padding: 4.5px 5.5px;
  border-color: #0F172A;
}
.item-title {
  font-weight: 800;
  color: #0F172A;
  margin-bottom: 1px;
}
.item-basis {
  color: #475569;
  font-size: 6.65pt;
  line-height: 1.2;
}
.amt-bold {
  font-weight: 800;
  color: #0F172A;
}

.p2-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.rules-box {
  border: 1px solid #CBD5E1;
  border-radius: 7px;
  padding: 8px 10px;
  background: #F8FAFC;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 7.7pt;
  line-height: 1.34;
  color: #1E293B;
}
.rules-box b {
  color: #0F172A;
}
table.reqs {
  width: 100%;
  border-collapse: collapse;
  font-size: 7.6pt;
  line-height: 1.3;
}
table.reqs td {
  border: 1px solid #CBD5E1;
  padding: 4.5px 7px;
  vertical-align: top;
}
table.reqs td.lbl {
  width: 24%;
  background: #F8FAFC;
  font-weight: 800;
  color: #334155;
}
table.reqs td.val {
  width: 26%;
  color: #0F172A;
}

.sign-panel {
  border: 1.5px solid #0F172A;
  border-radius: 8px;
  padding: 10px 14px 12px;
  background: #FFFFFF;
}
.sign-grid {
  display: grid;
  grid-template-columns: 1.25fr 0.75fr;
  gap: 18px;
  align-items: end;
}
.sign-title {
  font-size: 8.5pt;
  font-weight: 900;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  margin-bottom: 6px;
}
.sign-role {
  font-size: 8.2pt;
  font-weight: 700;
  color: #1E293B;
  margin-bottom: 18px;
}
.sign-line-row {
  display: flex;
  align-items: flex-end;
  gap: 14px;
}
.sign-slot {
  flex: 1;
  border-bottom: 1px solid #0F172A;
  text-align: center;
  font-size: 8pt;
  font-weight: 700;
  padding-bottom: 2px;
}
.sign-sub {
  font-size: 6.8pt;
  color: #64748B;
  text-align: center;
  margin-top: 2px;
}
.mp-box {
  border: 1px dashed #64748B;
  border-radius: 8px;
  height: 22mm;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #475569;
  font-size: 8pt;
  font-weight: 800;
  background: #F8FAFC;
}
.mp-date {
  font-size: 7.4pt;
  font-weight: 600;
  margin-top: 4px;
}

.doc-ftr {
  border-top: 1px solid #E2E8F0;
  padding-top: 5px;
  display: flex;
  justify-content: space-between;
  font-size: 7pt;
  color: #64748B;
}
"""


def render_item_rows(items: list[dict], source_label: str) -> str:
    rows = []
    for it in items:
        rows.append(
            "<tr>"
            f'<td class="ctr"><b>{it["num"]}</b></td>'
            "<td>"
            f'<div class="item-title">{it["name"]}</div>'
            f'<div class="item-basis">{it["basis"]}</div>'
            "</td>"
            f'<td class="ctr">{source_label}<br/><span style="color:#64748B;font-size:6.8pt;">{it["unit"]}</span></td>'
            f'<td class="num amt-bold">{fmt_rub(it["amount"])}</td>'
            f'<td class="num">{it["sec_pct"]}</td>'
            f'<td class="num">{it["tot_pct"]}</td>'
            "</tr>"
        )
    return "\n".join(rows)


def render_html() -> str:
    g_rows = render_item_rows(GRANT_ITEMS, "Грант")
    o_rows = render_item_rows(OWN_ITEMS, "Собств.")

    sched_rows = []
    for it in GRANT_ITEMS + OWN_ITEMS:
        src = "Грант" if it["num"].startswith("1.") else "Свои средства"
        sched_rows.append(
            "<tr>"
            f'<td class="ctr"><b>{it["num"]}</b></td>'
            f'<td>{it["name"]}</td>'
            f'<td class="ctr">{src}</td>'
            f'<td class="num">{fmt_rub(it["s1"])}</td>'
            f'<td class="num">{fmt_rub(it["s2"])}</td>'
            f'<td class="num amt-bold">{fmt_rub(it["amount"])}</td>'
            "</tr>"
        )

    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8"/>
<title>Смета расходов по проекту «Вектор» — ООО «СмартОм»</title>
<style>{CSS}</style>
</head>
<body>
  <section class="page">
    <div class="doc-top">
      <div class="letterhead">
        <div class="lh-left">
          <div class="lh-org">{REQS["full_name"]} ({REQS["short_name"]})</div>
          <div class="lh-meta">
            <b>ИНН</b> {REQS["inn"]} · <b>КПП</b> {REQS["kpp"]} · <b>ОГРН</b> {REQS["ogrn"]}<br/>
            <b>Юр. адрес:</b> {REQS["legal_addr"]}<br/>
            <b>Офис:</b> {REQS["fact_addr"]}<br/>
            <b>Банк:</b> {REQS["bank"]} · <b>БИК</b> {REQS["bik"]} · <b>Р/с</b> {REQS["rs"]} · <b>К/с</b> {REQS["ks"]}<br/>
            <b>Сайт:</b> {REQS["site"]} · <b>E-mail:</b> {REQS["email"]} · <b>Тел.:</b> {REQS["phone"]}
          </div>
          <span class="lh-badge">{REQS["accred"]}</span>
        </div>

        <div class="approve-box">
          <div class="approve-hdr">УТВЕРЖДАЮ</div>
          <div>Генеральный директор<br/>{REQS["short_name"]}</div>
          <div class="sig-line-mini">
            <span></span>
            <span>{REQS["ceo_short"]}</span>
          </div>
          <div class="sig-cap">подпись &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; расшифровка</div>
          <div class="date-mp">
            <span>«____» ___________ 2026 г.</span>
            <span>М.П.</span>
          </div>
        </div>
      </div>

      <div class="doc-title-block">
        <h1 class="doc-title">Смета расходов по проекту «Вектор»</h1>
        <div class="doc-sub">
          Социальная образовательная ИИ-платформа, самообучающийся Big Data-оркестратор и ИИ-тренажёр ЕГЭ/ОГЭ для Республики Саха (Якутия)
        </div>
        <div class="doc-context">
          К заявке на грант Лаборатории искусственного интеллекта РС(Я) (АНО «Якутский научный фонд», Приказ № 8) · Срок реализации: 12 месяцев
        </div>
      </div>

      <div class="kpi-strip">
        <div class="kpi-card is-dark">
          <div class="kpi-lbl">Общий бюджет проекта</div>
          <div class="kpi-val">3 000 000,00 ₽</div>
          <div class="kpi-note">100,0% плановых затрат за 12 месяцев</div>
        </div>
        <div class="kpi-card is-blue">
          <div class="kpi-lbl">Средства гранта (66,7%)</div>
          <div class="kpi-val">2 000 000,00 ₽</div>
          <div class="kpi-note">Строго целевой R&amp;D, ИИ-модели, Big Data и KPI</div>
        </div>
        <div class="kpi-card is-green">
          <div class="kpi-lbl">Софинансирование (33,3%)</div>
          <div class="kpi-val">1 000 000,00 ₽</div>
          <div class="kpi-note">= 50,0% к сумме гранта (порог ≥ 30% выполнен)</div>
        </div>
      </div>

      <div class="sec-hdr">Детализация сметы расходов по источникам финансирования</div>

      <table class="smeta">
        <thead>
          <tr>
            <th class="ctr" style="width:6%;">№</th>
            <th style="width:52%;">Статья расходов и обоснование затрат</th>
            <th class="ctr" style="width:12%;">Источник / Ед.</th>
            <th class="num" style="width:14%;">Сумма, ₽</th>
            <th class="num" style="width:8%;">Доля в разд.</th>
            <th class="num" style="width:8%;">Доля в бюдж.</th>
          </tr>
        </thead>
        <tbody>
          <tr class="sec-row">
            <td colspan="6">Раздел I. Расходы за счёт средств гранта Лаборатории ИИ РС(Я) — 2 000 000,00 ₽ (66,67%)</td>
          </tr>
          {g_rows}
          <tr class="sub-row">
            <td colspan="3">Итого по Разделу I (Средства гранта Лаборатории ИИ РС(Я))</td>
            <td class="num">2 000 000,00 ₽</td>
            <td class="num">100,0%</td>
            <td class="num">66,7%</td>
          </tr>

          <tr class="sec-row is-own">
            <td colspan="6">Раздел II. Расходы за счёт собственных средств Заявителя (софинансирование) — 1 000 000,00 ₽ (33,33%)</td>
          </tr>
          {o_rows}
          <tr class="sub-row">
            <td colspan="3">Итого по Разделу II (Собственные средства Заявителя, 50% к сумме гранта)</td>
            <td class="num">1 000 000,00 ₽</td>
            <td class="num">100,0%</td>
            <td class="num">33,3%</td>
          </tr>

          <tr class="grand-row">
            <td colspan="3">ВСЕГО РАСХОДОВ ПО ПРОЕКТУ «ВЕКТОР» (ГРАНТ + СОФИНАНСИРОВАНИЕ)</td>
            <td class="num">3 000 000,00 ₽</td>
            <td class="num">—</td>
            <td class="num">100,0%</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="doc-ftr">
      <span>{REQS["short_name"]} · ИНН {REQS["inn"]} · ОГРН {REQS["ogrn"]}</span>
      <span>Смета расходов проекта «Вектор» · Стр. 1 из 2</span>
    </div>
  </section>

  <section class="page">
    <div class="p2-grid">
      <div class="sec-hdr">Раздел III. Календарный план расходования средств (2 мес. разработка + 10 мес. развитие и KPI)</div>

      <table class="smeta">
        <thead>
          <tr>
            <th class="ctr" style="width:6%;">№</th>
            <th style="width:39%;">Статья расходов</th>
            <th class="ctr" style="width:13%;">Источник</th>
            <th class="num" style="width:14%;">Этап 1 (Мес. 1–2)</th>
            <th class="num" style="width:14%;">Этап 2 (Мес. 3–12)</th>
            <th class="num" style="width:14%;">Всего (12 мес.)</th>
          </tr>
        </thead>
        <tbody>
          {"".join(sched_rows)}
          <tr class="sub-row">
            <td colspan="3">в том числе по средствам гранта (Раздел I)</td>
            <td class="num">1 350 000,00 ₽</td>
            <td class="num">650 000,00 ₽</td>
            <td class="num">2 000 000,00 ₽</td>
          </tr>
          <tr class="sub-row">
            <td colspan="3">в том числе по собственным средствам (Раздел II)</td>
            <td class="num">150 000,00 ₽</td>
            <td class="num">850 000,00 ₽</td>
            <td class="num">1 000 000,00 ₽</td>
          </tr>
          <tr class="grand-row">
            <td colspan="3">ИТОГО ПО КАЛЕНДАРНОМУ ПЛАНУ</td>
            <td class="num">1 500 000,00 ₽</td>
            <td class="num">1 500 000,00 ₽</td>
            <td class="num">3 000 000,00 ₽</td>
          </tr>
        </tbody>
      </table>

      <div class="sec-hdr">Раздел IV. Подтверждение соответствия требованиям Порядка выдачи грантов (Приказ № 8)</div>
      <div class="rules-box">
        <div><b>1. Софинансирование 50% к сумме гранта (п. 2.2.6):</b> собственные средства в объёме <b>1 000 000,00 ₽</b> при запрашиваемом гранте <b>2 000 000,00 ₽</b> составляют <b>50,0%</b> (33,3% от общего бюджета 3 000 000,00 ₽), что превышает минимальный порог 30%.</div>
        <div><b>2. Раздельный аналитический учёт и безналичные расчёты (п. 4.3.4, 4.3.6):</b> {REQS["short_name"]} ведёт обособленный учёт средств гранта и собственных вложений; все платежи по гранту осуществляются строго в безналичной форме в валюте РФ резидентам РФ.</div>
        <div><b>3. Отсутствие нецелевых расходов (п. 4.3.3):</b> средства гранта не расходуются на коммерческую рекламу, валютные операции, недвижимость, автотранспорт и погашение задолженности — маркетинг на 100% покрывается собственными средствами (ст. 2.1).</div>
        <div><b>4. Достижение 7/7 KPI соглашения за 12 месяцев (Приложение № 1):</b> направление 100% средств гранта на проект, MVP/релиз, публикация в соавторстве с Лабораторией ИИ, доклад на конференции, передача датасетов и весов моделей, пилотное внедрение в РС(Я).</div>
      </div>

      <div class="sec-hdr">Раздел V. Реквизиты Организации-Заявителя</div>
      <table class="reqs">
        <tbody>
          <tr>
            <td class="lbl">Полное наименование</td>
            <td class="val"><b>{REQS["full_name"]}</b></td>
            <td class="lbl">Наименование банка</td>
            <td class="val"><b>{REQS["bank"]}</b></td>
          </tr>
          <tr>
            <td class="lbl">Краткое наименование</td>
            <td class="val">{REQS["short_name"]}</td>
            <td class="lbl">Расчётный счёт (р/с)</td>
            <td class="val"><b>{REQS["rs"]}</b></td>
          </tr>
          <tr>
            <td class="lbl">ИНН / КПП</td>
            <td class="val"><b>{REQS["inn"]}</b> / {REQS["kpp"]}</td>
            <td class="lbl">Корр. счёт (к/с)</td>
            <td class="val">{REQS["ks"]}</td>
          </tr>
          <tr>
            <td class="lbl">ОГРН</td>
            <td class="val"><b>{REQS["ogrn"]}</b></td>
            <td class="lbl">БИК</td>
            <td class="val"><b>{REQS["bik"]}</b></td>
          </tr>
          <tr>
            <td class="lbl">Юридический адрес</td>
            <td class="val">{REQS["legal_addr"]}</td>
            <td class="lbl">Фактический адрес</td>
            <td class="val">{REQS["fact_addr"]}</td>
          </tr>
          <tr>
            <td class="lbl">Коды ОКВЭД</td>
            <td class="val">{REQS["okved"]}</td>
            <td class="lbl">Контакты и сайт</td>
            <td class="val">{REQS["site"]} · {REQS["email"]} · {REQS["phone"]}</td>
          </tr>
          <tr>
            <td class="lbl">ИТ-аккредитация</td>
            <td class="val" colspan="3">{REQS["accred"]}</td>
          </tr>
        </tbody>
      </table>

      <div class="sign-panel">
        <div class="sign-title">Подпись руководителя организации-заявителя</div>
        <div class="sign-grid">
          <div>
            <div class="sign-role">Генеральный директор Общества с ограниченной ответственностью «СмартОм»</div>
            <div class="sign-line-row">
              <div style="width:48%;">
                <div class="sign-slot">&nbsp;</div>
                <div class="sign-sub">подпись</div>
              </div>
              <div style="width:52%;">
                <div class="sign-slot">{REQS["ceo"]}</div>
                <div class="sign-sub">ФИО</div>
              </div>
            </div>
          </div>
          <div class="mp-box">
            <span>М.П.</span>
            <span class="mp-date">«____» ______________ 2026 г.</span>
          </div>
        </div>
      </div>
    </div>

    <div class="doc-ftr">
      <span>{REQS["short_name"]} · ИНН {REQS["inn"]} · Р/с {REQS["rs"]} в {REQS["bank"]}</span>
      <span>Смета расходов проекта «Вектор» · Стр. 2 из 2</span>
    </div>
  </section>
</body>
</html>
"""


def build_xlsx() -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Смета (3 млн ₽)"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_PORTRAIT
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1

    thin = Side(style="thin", color="CBD5E1")
    dark = Side(style="medium", color="0F172A")
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_hdr = PatternFill("solid", fgColor="0F172A")
    fill_blue = PatternFill("solid", fgColor="EFF6FF")
    fill_green = PatternFill("solid", fgColor="ECFDF5")
    fill_sub = PatternFill("solid", fgColor="F1F5F9")

    ws.merge_cells("A1:G1")
    ws["A1"] = f"{REQS['full_name']} ({REQS['short_name']}) · ИНН {REQS['inn']} · ОГРН {REQS['ogrn']} · Р/с {REQS['rs']} ({REQS['bank']})"
    ws["A1"].font = Font(name="Arial", size=9, bold=True, color="334155")

    ws.merge_cells("A2:G2")
    ws["A2"] = "СМЕТА РАСХОДОВ ПО ПРОЕКТУ «ВЕКТОР» (ГРАНТ 2 000 000 ₽ + СОФИНАНСИРОВАНИЕ 1 000 000 ₽)"
    ws["A2"].font = Font(name="Arial", size=12, bold=True, color="0F172A")

    headers = ["№", "Статья расходов", "Обоснование затрат", "Источник", "Этап 1 (М1–М2), ₽", "Этап 2 (М3–М12), ₽", "Итого (12 мес.), ₽"]
    ws.append(headers)  # row 3
    for col_idx in range(1, 8):
        c = ws.cell(row=3, column=col_idx)
        c.fill = fill_hdr
        c.font = Font(name="Arial", size=9.5, bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center" if col_idx in (1, 4) else ("right" if col_idx >= 5 else "left"), vertical="center", wrap_text=True)
        c.border = Border(left=thin, right=thin, top=dark, bottom=dark)

    ws.append(["Раздел I. Средства гранта Лаборатории ИИ РС(Я)"])  # row 4
    ws.merge_cells("A4:G4")
    for col_idx in range(1, 8):
        ws.cell(row=4, column=col_idx).fill = fill_blue
        ws.cell(row=4, column=col_idx).border = border_cell
    ws["A4"].font = Font(name="Arial", size=10, bold=True, color="1E3A8A")

    r = 5
    g_start = r
    for it in GRANT_ITEMS:
        ws.append([it["num"], it["name"], it["basis"], "Грант", it["s1"], it["s2"], f"=SUM(E{r}:F{r})"])
        for c_i in range(1, 8):
            cell = ws.cell(row=r, column=c_i)
            cell.font = Font(name="Arial", size=9, bold=(c_i in (1, 2, 7)))
            cell.border = border_cell
            cell.alignment = Alignment(horizontal="center" if c_i in (1, 4) else ("right" if c_i >= 5 else "left"), vertical="top", wrap_text=True)
            if c_i >= 5:
                cell.number_format = "#,##0.00"
        r += 1
    g_end = r - 1

    g_tot_row = r
    ws.append(["", "Итого по Разделу I (Средства гранта)", "", "", f"=SUM(E{g_start}:E{g_end})", f"=SUM(F{g_start}:F{g_end})", f"=SUM(G{g_start}:G{g_end})"])
    ws.merge_cells(f"A{r}:D{r}")
    for c_i in range(1, 8):
        cell = ws.cell(row=r, column=c_i)
        cell.fill = fill_sub
        cell.font = Font(name="Arial", size=9.5, bold=True)
        cell.border = border_cell
        if c_i >= 5:
            cell.number_format = "#,##0.00"
            cell.alignment = Alignment(horizontal="right", vertical="center")
    r += 1

    ws.append(["Раздел II. Собственные средства Заявителя (софинансирование 50% к сумме гранта)"])
    ws.merge_cells(f"A{r}:G{r}")
    for c_i in range(1, 8):
        ws.cell(row=r, column=c_i).fill = fill_green
        ws.cell(row=r, column=c_i).border = border_cell
    ws.cell(row=r, column=1).font = Font(name="Arial", size=10, bold=True, color="14532D")
    r += 1

    o_start = r
    for it in OWN_ITEMS:
        ws.append([it["num"], it["name"], it["basis"], "Собственные", it["s1"], it["s2"], f"=SUM(E{r}:F{r})"])
        for c_i in range(1, 8):
            cell = ws.cell(row=r, column=c_i)
            cell.font = Font(name="Arial", size=9, bold=(c_i in (1, 2, 7)))
            cell.border = border_cell
            cell.alignment = Alignment(horizontal="center" if c_i in (1, 4) else ("right" if c_i >= 5 else "left"), vertical="top", wrap_text=True)
            if c_i >= 5:
                cell.number_format = "#,##0.00"
        r += 1
    o_end = r - 1

    o_tot_row = r
    ws.append(["", "Итого по Разделу II (Собственные средства)", "", "", f"=SUM(E{o_start}:E{o_end})", f"=SUM(F{o_start}:F{o_end})", f"=SUM(G{o_start}:G{o_end})"])
    ws.merge_cells(f"A{r}:D{r}")
    for c_i in range(1, 8):
        cell = ws.cell(row=r, column=c_i)
        cell.fill = fill_sub
        cell.font = Font(name="Arial", size=9.5, bold=True)
        cell.border = border_cell
        if c_i >= 5:
            cell.number_format = "#,##0.00"
            cell.alignment = Alignment(horizontal="right", vertical="center")
    r += 1

    ws.append(["", "ВСЕГО РАСХОДОВ ПО ПРОЕКТУ «ВЕКТОР»", "", "", f"=E{g_tot_row}+E{o_tot_row}", f"=F{g_tot_row}+F{o_tot_row}", f"=G{g_tot_row}+G{o_tot_row}"])
    ws.merge_cells(f"A{r}:D{r}")
    for c_i in range(1, 8):
        cell = ws.cell(row=r, column=c_i)
        cell.fill = fill_hdr
        cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        cell.border = border_cell
        if c_i >= 5:
            cell.number_format = "#,##0.00"
            cell.alignment = Alignment(horizontal="right", vertical="center")
    r += 2

    ws.cell(row=r, column=1, value=f"Генеральный директор {REQS['short_name']} ______________________ / {REQS['ceo']} /        М.П.")
    ws.cell(row=r, column=1).font = Font(name="Arial", size=10, bold=True)

    widths = [7, 32, 48, 14, 18, 18, 19]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws2 = wb.create_sheet("Реквизиты")
    req_rows = [
        ("Полное наименование", REQS["full_name"]),
        ("Краткое наименование", REQS["short_name"]),
        ("Генеральный директор", REQS["ceo"]),
        ("ИНН / КПП / ОГРН", f"{REQS['inn']} / {REQS['kpp']} / {REQS['ogrn']}"),
        ("Юридический адрес", REQS["legal_addr"]),
        ("Фактический адрес", REQS["fact_addr"]),
        ("ОКВЭД", REQS["okved"]),
        ("ИТ-аккредитация Минцифры РФ", REQS["accred"]),
        ("Банк", REQS["bank"]),
        ("БИК", REQS["bik"]),
        ("Расчётный счёт", REQS["rs"]),
        ("Корреспондентский счёт", REQS["ks"]),
        ("Сайт / Email / Телефон", f"{REQS['site']} | {REQS['email']} | {REQS['phone']}"),
    ]
    for k, v in req_rows:
        ws2.append([k, v])
    ws2.column_dimensions["A"].width = 30
    ws2.column_dimensions["B"].width = 85

    wb.save(OUT_XLSX)


def _docx_shade(cell, color_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _docx_cell_margins(cell, top: int = 55, bottom: int = 55, left: int = 95, right: int = 95) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _docx_table_borders(table, color: str = "CBD5E1", sz: str = "4", inside: bool = True) -> None:
    tbl_pr = table._tbl.tblPr
    val = "none" if sz == "0" else "single"
    inside_xml = (
        f'<w:insideH w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        if inside
        else ""
    )
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f"{inside_xml}"
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)


def _docx_set_widths(table, widths_mm: list[float]) -> None:
    mm_to_twips = 56.6929
    col_twips = [int(round(w * mm_to_twips)) for w in widths_mm]
    total_twips = sum(col_twips)

    table.autofit = False
    tbl = table._tbl
    tbl_pr = tbl.tblPr

    for existing in tbl_pr.findall(qn("w:tblW")):
        tbl_pr.remove(existing)
    tbl_w = OxmlElement("w:tblW")
    tbl_w.set(qn("w:w"), str(total_twips))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_w)

    for existing in tbl_pr.findall(qn("w:tblLayout")):
        tbl_pr.remove(existing)
    tbl_layout = OxmlElement("w:tblLayout")
    tbl_layout.set(qn("w:type"), "fixed")
    tbl_pr.append(tbl_layout)

    old_grid = tbl.tblGrid
    if old_grid is not None:
        tbl.remove(old_grid)
    new_grid = OxmlElement("w:tblGrid")
    for w_tw in col_twips:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w_tw))
        new_grid.append(gc)
    tbl.insert(1, new_grid)

    for tr in tbl.findall(qn("w:tr")):
        col_idx = 0
        for tc in tr.findall(qn("w:tc")):
            tc_pr = tc.get_or_add_tcPr()
            gs_el = tc_pr.find(qn("w:gridSpan"))
            span = int(gs_el.get(qn("w:val"))) if gs_el is not None else 1
            w_tw = sum(col_twips[col_idx : col_idx + span])
            for existing in tc_pr.findall(qn("w:tcW")):
                tc_pr.remove(existing)
            tc_w = OxmlElement("w:tcW")
            tc_w.set(qn("w:w"), str(w_tw))
            tc_w.set(qn("w:type"), "dxa")
            tc_pr.append(tc_w)
            col_idx += span


def _docx_run(
    p,
    text: str,
    size: float = 9.0,
    bold: bool = False,
    color: tuple[int, int, int] = (0, 0, 0),
    font_name: str = "Times New Roman",
):
    r = p.add_run(text)
    r.font.name = font_name
    rPr = r._r.get_or_add_rPr()
    rFonts = OxmlElement("w:rFonts")
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rFonts.set(qn(f"w:{attr}"), font_name)
    rPr.insert(0, rFonts)
    r.font.size = Pt(size)
    r.bold = bold
    r.font.color.rgb = RGBColor(*color)
    return r


def _docx_p(
    cell_or_doc,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    space_before: float = 0,
    space_after: float = 0,
    line_spacing: float = 1.15,
    first_indent_mm: float = 0,
):
    if (
        hasattr(cell_or_doc, "paragraphs")
        and len(cell_or_doc.paragraphs) == 1
        and not cell_or_doc.paragraphs[0].text
        and not cell_or_doc.paragraphs[0].runs
    ):
        p = cell_or_doc.paragraphs[0]
    else:
        p = cell_or_doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = line_spacing
    if first_indent_mm:
        pf.first_line_indent = Mm(first_indent_mm)
    return p


def _docx_row_props(row, header: bool = False, cant_split: bool = True) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if header:
        tr_pr.append(OxmlElement("w:tblHeader"))
    if cant_split:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _docx_add_page_numbers(section) -> None:
    section.different_first_page_header_footer = True
    hdr = section.header
    p = hdr.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)

    def _add_fld_part(tag_xml: str) -> None:
        r = p.add_run()
        r.font.name = "Times New Roman"
        r.font.size = Pt(12)
        r.font.color.rgb = RGBColor(0, 0, 0)
        r._r.append(parse_xml(tag_xml))

    _add_fld_part(f'<w:fldChar {nsdecls("w")} w:fldCharType="begin"/>')
    _add_fld_part(f'<w:instrText {nsdecls("w")} xml:space="preserve"> PAGE </w:instrText>')
    _add_fld_part(f'<w:fldChar {nsdecls("w")} w:fldCharType="separate"/>')
    r_num = _docx_run(p, "2", size=12, bold=False, color=(0, 0, 0))
    _ = r_num
    _add_fld_part(f'<w:fldChar {nsdecls("w")} w:fldCharType="end"/>')


def _fmt_gost(val: int) -> str:
    return f"{val:,}".replace(",", "\u00a0") + ",00"


def build_docx() -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(20)
    sec.bottom_margin = Mm(20)
    sec.left_margin = Mm(20)
    sec.right_margin = Mm(15)
    sec.header_distance = Mm(10)
    _docx_add_page_numbers(sec)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.font.color.rgb = RGBColor(0, 0, 0)

    # ═══════════════════════════════════════════════════════════
    # ЛИСТ 1 — ТИТУЛЬНЫЙ ЛИСТ (строго по ГОСТ Р 7.0.97-2016)
    # ═══════════════════════════════════════════════════════════
    p_org = doc.add_paragraph()
    p_org.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_org.paragraph_format.space_before = Pt(0)
    p_org.paragraph_format.space_after = Pt(0)
    _docx_run(p_org, "ОБЩЕСТВО С ОГРАНИЧЕННОЙ ОТВЕТСТВЕННОСТЬЮ «СМАРТОМ»", size=12.0, bold=True)

    p_ap = doc.add_paragraph()
    p_ap.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_ap.paragraph_format.left_indent = Mm(105)
    p_ap.paragraph_format.space_before = Pt(28)
    p_ap.paragraph_format.space_after = Pt(0)
    p_ap.paragraph_format.line_spacing = 1.18
    _docx_run(p_ap, "УТВЕРЖДАЮ\n", size=12.0, bold=False)
    _docx_run(p_ap, "Генеральный директор\nООО «СмартОм»\n\n", size=12.0)
    _docx_run(p_ap, f"______________ {REQS['ceo_short']}\n", size=12.0)
    _docx_run(p_ap, "«___» ____________ 2026 г.\n", size=11.0)
    _docx_run(p_ap, "М.П.", size=11.0)

    pt = doc.add_paragraph()
    pt.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pt.paragraph_format.space_before = Pt(125)
    pt.paragraph_format.space_after = Pt(0)
    _docx_run(pt, "СМЕТА РАСХОДОВ", size=18.0, bold=True)

    ps1 = doc.add_paragraph()
    ps1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ps1.paragraph_format.space_before = Pt(10)
    ps1.paragraph_format.space_after = Pt(0)
    _docx_run(ps1, "на реализацию проекта «Вектор»", size=14.0, bold=False)

    ps2 = doc.add_paragraph()
    ps2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ps2.paragraph_format.space_before = Pt(8)
    ps2.paragraph_format.space_after = Pt(0)
    _docx_run(ps2, "к заявке на грант Лаборатории искусственного интеллекта РС(Я)", size=12.0)

    ps3 = doc.add_paragraph()
    ps3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ps3.paragraph_format.space_before = Pt(4)
    ps3.paragraph_format.space_after = Pt(0)
    _docx_run(ps3, "Срок реализации: 12 месяцев", size=12.0)

    p_city = doc.add_paragraph()
    p_city.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_city.paragraph_format.space_before = Pt(205)
    p_city.paragraph_format.space_after = Pt(0)
    p_city.paragraph_format.line_spacing = 1.2
    _docx_run(p_city, "Якутск\n2026", size=12.0)

    # ═══════════════════════════════════════════════════════════
    # ЛИСТ 2 — СТРУКТУРА ФИНАНСИРОВАНИЯ ПРОЕКТА
    # ═══════════════════════════════════════════════════════════
    p_l2_title = doc.add_paragraph()
    p_l2_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_l2_title.paragraph_format.page_break_before = True
    p_l2_title.paragraph_format.space_before = Pt(0)
    p_l2_title.paragraph_format.space_after = Pt(12)
    _docx_run(p_l2_title, "1. СТРУКТУРА ФИНАНСИРОВАНИЯ ПРОЕКТА", size=14.0, bold=True)

    t1 = doc.add_table(rows=1, cols=4)
    t1.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_table_borders(t1, color="000000", sz="4", inside=True)
    w_t1 = [12.0, 102.0, 27.0, 34.0]  # sum = 175 mm
    _docx_row_props(t1.rows[0], header=True)
    for c, txt, al in zip(
        t1.rows[0].cells,
        ("№ п/п", "Источник финансирования", "Сумма, руб.", "Доля в бюджете, %"),
        (WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT),
    ):
        _docx_shade(c, "F2F2F2")
        _docx_cell_margins(c, top=48, bottom=48, left=70, right=70)
        _docx_run(_docx_p(c, align=al, line_spacing=1.05), txt, size=10.5, bold=True)

    r_num = t1.add_row()
    _docx_row_props(r_num, header=True)
    for idx, c in enumerate(r_num.cells, 1):
        _docx_shade(c, "F2F2F2")
        _docx_cell_margins(c, top=25, bottom=25, left=70, right=70)
        _docx_run(_docx_p(c, align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.0), str(idx), size=9.0, bold=True)

    for num, name, amt, pct, is_bold in (
        ("1", "Средства гранта Лаборатории ИИ РС(Я)", "2 000 000,00", "66,67", False),
        ("2", "Собственные средства Заявителя (софинансирование 50,00\u00a0% к гранту)", "1 000 000,00", "33,33", False),
        ("", "Итого общий бюджет проекта (12 месяцев)", "3 000 000,00", "100,00", True),
    ):
        row = t1.add_row()
        _docx_row_props(row)
        for c, txt, al in zip(
            row.cells,
            (num, name, amt, pct),
            (WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT),
        ):
            if is_bold:
                _docx_shade(c, "F2F2F2")
            _docx_cell_margins(c, top=48, bottom=48, left=70, right=70)
            _docx_run(_docx_p(c, align=al, line_spacing=1.12), txt, size=10.5, bold=is_bold)
    _docx_set_widths(t1, w_t1)

    p_sum1 = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_before=12, space_after=8, line_spacing=1.2, first_indent_mm=12.5)
    _docx_run(p_sum1, "Всего по смете: 3 000 000,00 руб. (Три миллиона рублей 00 копеек), ", size=12.0, bold=True)
    _docx_run(
        p_sum1,
        "в том числе средства гранта — 2 000 000,00 руб. (Два миллиона рублей 00 копеек), "
        "собственные средства Заявителя (софинансирование) — 1 000 000,00 руб. (Один миллион рублей 00 копеек), "
        "что составляет 50,00\u00a0% от суммы гранта.",
        size=12.0,
    )

    p_n_cap = doc.add_paragraph()
    p_n_cap.paragraph_format.space_before = Pt(12)
    p_n_cap.paragraph_format.space_after = Pt(6)
    _docx_run(p_n_cap, "Условия целевого использования средств (Приказ № 8):", size=12.0, bold=True)

    for note in (
        "1) Софинансирование проекта составляет 1 000 000,00 руб. (50,00\u00a0% от суммы гранта), что превышает минимальный порог не менее 30\u00a0%, установленный пунктом 2.2.6 Порядка.",
        "2) Все расходы за счёт средств гранта производятся в безналичной форме в валюте Российской Федерации с ведением обособленного аналитического учёта (пункты 4.3.4, 4.3.6 Приложения № 1.1 к Положению).",
        "3) Расходы на рекламу и маркетинг на 100\u00a0% финансируются за счёт собственных средств Заявителя; запрещённые пунктом 4.3.3 направления расходования гранта отсутствуют.",
        "4) Обеспечивается стопроцентное достижение 7 показателей результативности (KPI) в течение 12 месяцев с момента получения гранта.",
    ):
        pn = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_after=4, line_spacing=1.2, first_indent_mm=12.5)
        _docx_run(pn, note, size=11.5)

    # ═══════════════════════════════════════════════════════════
    # ЛИСТ 3 — ДЕТАЛИЗИРОВАННАЯ СМЕТА РАСХОДОВ
    # ═══════════════════════════════════════════════════════════
    p_l3_sm = doc.add_paragraph()
    p_l3_sm.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_l3_sm.paragraph_format.page_break_before = True
    p_l3_sm.paragraph_format.space_before = Pt(0)
    p_l3_sm.paragraph_format.space_after = Pt(12)
    _docx_run(p_l3_sm, "2. ДЕТАЛИЗИРОВАННАЯ СМЕТА РАСХОДОВ", size=14.0, bold=True)

    p_smeta_items = [
        ("1.1", "Оплата труда ведущего разработчика", "разработка ядра платформы, ИИ-оркестратора, Big Data-конвейера и тренажёра ЕГЭ/ОГЭ, сборка датасетов и весов (вкл. НДФЛ и взносы)", True, 900_000),
        ("1.2", "ИИ-модели и серверы Big Data", "API-токены Qwen 4 Max и Gemini Decision 1 (расчёты в РФ в рублях) и аренда серверов Kafka, Redis, Polars, pgvector", True, 700_000),
        ("1.3", "Техническая экспертиза и ML/DS-аудит", "привлечение 5 штатных специалистов ООО «СмартОм» (DS, ML, DevOps, QA), раздельный грантовый бухучёт", True, 200_000),
        ("1.4", "Валидация ФИПИ, статья и пилот", "проверка базы заданий, научная статья с Лабораторией ИИ, доклад на конференции, пилот в РС(Я)", True, 200_000),
    ]
    p_smeta_own = [
        ("2.1", "Реклама и привлечение в РС(Я)", "таргетинг в ВК, Telegram, на Доске Ykt и в школьных чатах — 100\u00a0% за счёт собственных средств", False, 550_000),
        ("2.2", "Резерв на пиковые нагрузки и продукт", "дополнительные лимиты ИИ-моделей в сезон ОГЭ/ЕГЭ, доработки UX и техподдержка", False, 300_000),
        ("2.3", "Платёжная система СБП и 152-ФЗ", "интеграция СБП, оферты, защита ПДн (152-ФЗ), домен, SSL и операционные расходы", False, 150_000),
    ]

    t_sm = doc.add_table(rows=1, cols=5)
    t_sm.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_table_borders(t_sm, color="000000", sz="4", inside=True)
    w_sm = [10.0, 96.0, 23.0, 23.0, 23.0]  # sum = 175 mm
    _docx_row_props(t_sm.rows[0], header=True)

    for c, txt, al in zip(
        t_sm.rows[0].cells,
        ("№\nп/п", "Наименование статьи расходов и назначение затрат", "Средства\nгранта, руб.", "Собственные\nсредства, руб.", "Всего,\nруб."),
        (WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT),
    ):
        _docx_shade(c, "F2F2F2")
        _docx_cell_margins(c, top=42, bottom=42, left=55, right=55)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _docx_run(_docx_p(c, align=al, line_spacing=1.05), txt, size=9.5, bold=True)

    r_num_sm = t_sm.add_row()
    _docx_row_props(r_num_sm, header=True)
    for idx, c in enumerate(r_num_sm.cells, 1):
        _docx_shade(c, "F2F2F2")
        _docx_cell_margins(c, top=22, bottom=22, left=55, right=55)
        _docx_run(_docx_p(c, align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.0), str(idx), size=8.5, bold=True)

    def _add_sm_banner(title: str) -> None:
        row = t_sm.add_row()
        _docx_row_props(row)
        merged = row.cells[0].merge(row.cells[4])
        _docx_shade(merged, "F2F2F2")
        _docx_cell_margins(merged, top=42, bottom=42, left=60, right=60)
        _docx_run(_docx_p(merged, line_spacing=1.05), title, size=10.0, bold=True)

    def _add_sm_rows(rows_data) -> None:
        for num, name, basis, is_g, amt in rows_data:
            row = t_sm.add_row()
            _docx_row_props(row)
            rc = row.cells
            for c in rc:
                _docx_cell_margins(c, top=42, bottom=42, left=55, right=55)
            _docx_run(_docx_p(rc[0], align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.05), num, size=9.5, bold=True)
            p_desc = _docx_p(rc[1], line_spacing=1.1)
            _docx_run(p_desc, f"{name} ", size=9.5, bold=True)
            _docx_run(p_desc, f"({basis})", size=9.0, bold=False)
            g_str = _fmt_gost(amt) if is_g else "0,00"
            o_str = "0,00" if is_g else _fmt_gost(amt)
            _docx_run(_docx_p(rc[2], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), g_str, size=9.5, bold=is_g)
            _docx_run(_docx_p(rc[3], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), o_str, size=9.5, bold=not is_g)
            _docx_run(_docx_p(rc[4], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), _fmt_gost(amt), size=9.5, bold=True)

    def _add_sm_total(label: str, g_str: str, o_str: str, tot_str: str) -> None:
        row = t_sm.add_row()
        _docx_row_props(row)
        merged = row.cells[0].merge(row.cells[1])
        for c in (merged, row.cells[2], row.cells[3], row.cells[4]):
            _docx_shade(c, "F2F2F2")
            _docx_cell_margins(c, top=42, bottom=42, left=55, right=55)
        _docx_run(_docx_p(merged, line_spacing=1.05), label, size=9.5, bold=True)
        for idx, val in ((2, g_str), (3, o_str), (4, tot_str)):
            _docx_run(_docx_p(row.cells[idx], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), val, size=9.5, bold=True)

    _add_sm_banner("Раздел 1. Расходы за счёт средств гранта Лаборатории ИИ РС(Я)")
    _add_sm_rows(p_smeta_items)
    _add_sm_total("Итого по Разделу 1", "2 000 000,00", "0,00", "2 000 000,00")

    _add_sm_banner("Раздел 2. Расходы за счёт собственных средств Заявителя (софинансирование)")
    _add_sm_rows(p_smeta_own)
    _add_sm_total("Итого по Разделу 2", "0,00", "1 000 000,00", "1 000 000,00")

    _add_sm_total("ВСЕГО ПО СМЕТЕ ПРОЕКТА", "2 000 000,00", "1 000 000,00", "3 000 000,00")
    _docx_set_widths(t_sm, w_sm)

    p_sum_sm = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_before=10, space_after=8, line_spacing=1.18, first_indent_mm=12.5)
    _docx_run(
        p_sum_sm,
        "Всего по смете: 3 000 000,00 руб. (Три миллиона рублей 00 копеек), в том числе средства гранта — "
        "2 000 000,00 руб. (Два миллиона рублей 00 копеек), собственные средства Заявителя — "
        "1 000 000,00 руб. (Один миллион рублей 00 копеек).",
        size=11.0,
    )

    # ═══════════════════════════════════════════════════════════
    # ЛИСТ 4 — КАЛЕНДАРНЫЙ ПЛАН РАСХОДОВАНИЯ СРЕДСТВ
    # ═══════════════════════════════════════════════════════════
    p_l4_title = doc.add_paragraph()
    p_l4_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_l4_title.paragraph_format.page_break_before = True
    p_l4_title.paragraph_format.space_before = Pt(0)
    p_l4_title.paragraph_format.space_after = Pt(12)
    _docx_run(p_l4_title, "3. КАЛЕНДАРНЫЙ ПЛАН РАСХОДОВАНИЯ СРЕДСТВ", size=14.0, bold=True)

    t3 = doc.add_table(rows=1, cols=6)
    t3.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_table_borders(t3, color="000000", sz="4", inside=True)
    w_t3 = [11.0, 74.0, 24.0, 22.0, 22.0, 22.0]  # sum = 175 mm
    _docx_row_props(t3.rows[0], header=True)

    for c, txt, al in zip(
        t3.rows[0].cells,
        ("№ п/п", "Наименование статьи расходов", "Источник", "Этап 1\n(1–2 мес.), руб.", "Этап 2\n(3–12 мес.), руб.", "Всего\n(12 мес.), руб."),
        (WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT),
    ):
        _docx_shade(c, "F2F2F2")
        _docx_cell_margins(c, top=45, bottom=45, left=55, right=55)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _docx_run(_docx_p(c, align=al, line_spacing=1.05), txt, size=9.5, bold=True)

    r_num3 = t3.add_row()
    _docx_row_props(r_num3, header=True)
    for idx, c in enumerate(r_num3.cells, 1):
        _docx_shade(c, "F2F2F2")
        _docx_cell_margins(c, top=22, bottom=22, left=55, right=55)
        _docx_run(_docx_p(c, align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.0), str(idx), size=8.5, bold=True)

    for it in GRANT_ITEMS + OWN_ITEMS:
        src = "Грант" if it["num"].startswith("1.") else "Собств. средства"
        row = t3.add_row()
        _docx_row_props(row)
        rc = row.cells
        for c in rc:
            _docx_cell_margins(c, top=44, bottom=44, left=55, right=55)
        _docx_run(_docx_p(rc[0], align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.05), it["num"], size=9.5, bold=True)
        _docx_run(_docx_p(rc[1], line_spacing=1.1), it["name"], size=9.5)
        _docx_run(_docx_p(rc[2], align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.05), src, size=9.0)
        _docx_run(_docx_p(rc[3], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), _fmt_gost(it["s1"]), size=9.5)
        _docx_run(_docx_p(rc[4], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), _fmt_gost(it["s2"]), size=9.5)
        _docx_run(_docx_p(rc[5], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), _fmt_gost(it["amount"]), size=9.5, bold=True)

    for label, s1_v, s2_v, tot_v in (
        ("в том числе за счёт средств гранта (Раздел 1)", "1 350 000,00", "650 000,00", "2 000 000,00"),
        ("в том числе за счёт собственных средств (Раздел 2)", "150 000,00", "850 000,00", "1 000 000,00"),
        ("ИТОГО ПО КАЛЕНДАРНОМУ ПЛАНУ", "1 500 000,00", "1 500 000,00", "3 000 000,00"),
    ):
        row = t3.add_row()
        _docx_row_props(row)
        merged = row.cells[0].merge(row.cells[2])
        for c in (merged, row.cells[3], row.cells[4], row.cells[5]):
            _docx_shade(c, "F2F2F2")
            _docx_cell_margins(c, top=44, bottom=44, left=55, right=55)
        _docx_run(_docx_p(merged, line_spacing=1.05), label, size=9.5, bold=True)
        for idx, v in ((3, s1_v), (4, s2_v), (5, tot_v)):
            _docx_run(_docx_p(row.cells[idx], align=WD_ALIGN_PARAGRAPH.RIGHT, line_spacing=1.05), v, size=9.5, bold=True)
    _docx_set_widths(t3, w_t3)

    # ═══════════════════════════════════════════════════════════
    # ЛИСТ 5 — РЕКВИЗИТЫ ОРГАНИЗАЦИИ-ЗАЯВИТЕЛЯ
    # ═══════════════════════════════════════════════════════════
    p_l5_title = doc.add_paragraph()
    p_l5_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_l5_title.paragraph_format.page_break_before = True
    p_l5_title.paragraph_format.space_before = Pt(0)
    p_l5_title.paragraph_format.space_after = Pt(16)
    _docx_run(p_l5_title, "4. РЕКВИЗИТЫ ОРГАНИЗАЦИИ-ЗАЯВИТЕЛЯ", size=14.0, bold=True)

    req_lines = [
        ("Полное наименование: ", REQS["full_name"]),
        ("Сокращённое наименование: ", REQS["short_name"]),
        ("Юридический адрес: ", REQS["legal_addr"]),
        ("Почтовый (фактический) адрес: ", REQS["fact_addr"]),
        ("ИНН: ", REQS["inn"]),
        ("КПП: ", REQS["kpp"]),
        ("ОГРН: ", REQS["ogrn"]),
        ("Коды ОКВЭД: ", REQS["okved"]),
        ("Государственная ИТ-аккредитация: ", REQS["accred"]),
    ]
    for lbl, val in req_lines:
        p_rq = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=4, line_spacing=1.22)
        _docx_run(p_rq, lbl, size=11.5, bold=True)
        _docx_run(p_rq, val, size=11.5)

    p_bh = doc.add_paragraph()
    p_bh.paragraph_format.space_before = Pt(12)
    p_bh.paragraph_format.space_after = Pt(6)
    _docx_run(p_bh, "Банковские реквизиты:", size=12.0, bold=True)

    bank_lines = [
        ("Наименование банка: ", REQS["bank"]),
        ("Расчётный счёт (р/с): ", REQS["rs"]),
        ("Корреспондентский счёт (к/с): ", REQS["ks"]),
        ("БИК: ", REQS["bik"]),
    ]
    for lbl, val in bank_lines:
        p_bk = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=4, line_spacing=1.22)
        _docx_run(p_bk, lbl, size=11.5, bold=True)
        _docx_run(p_bk, val, size=11.5)

    p_ch = doc.add_paragraph()
    p_ch.paragraph_format.space_before = Pt(12)
    p_ch.paragraph_format.space_after = Pt(6)
    _docx_run(p_ch, "Руководитель и контактные данные:", size=12.0, bold=True)

    contact_lines = [
        ("Генеральный директор: ", f"{REQS['ceo']} (действует на основании Устава)"),
        ("Контактный телефон: ", REQS["phone"]),
        ("Электронная почта: ", REQS["email"]),
        ("Официальный сайт: ", REQS["site"]),
    ]
    for lbl, val in contact_lines:
        p_ct = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=4, line_spacing=1.22)
        _docx_run(p_ct, lbl, size=11.5, bold=True)
        _docx_run(p_ct, val, size=11.5)

    # Подпись руководителя на Листе 3 (п. 5.22 ГОСТ Р 7.0.97-2016)
    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_before = Pt(22)
    p_sp.paragraph_format.space_after = Pt(0)

    t_sig = doc.add_table(rows=2, cols=3)
    t_sig.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_table_borders(t_sig, color="FFFFFF", sz="0", inside=False)
    for row in t_sig.rows:
        _docx_row_props(row)
    c_role, c_line, c_fio = t_sig.rows[0].cells
    for c in (c_role, c_line, c_fio):
        _docx_cell_margins(c, top=40, bottom=40, left=0, right=0)
        c.vertical_alignment = WD_ALIGN_VERTICAL.BOTTOM
    _docx_run(_docx_p(c_role, align=WD_ALIGN_PARAGRAPH.LEFT, line_spacing=1.15), "Генеральный директор\nООО «СмартОм»", size=12.0)
    _docx_run(_docx_p(c_line, align=WD_ALIGN_PARAGRAPH.CENTER), "________________", size=12.0)
    _docx_run(_docx_p(c_fio, align=WD_ALIGN_PARAGRAPH.RIGHT), REQS["ceo_short"], size=12.0)

    c_mp, c_empty, c_dt = t_sig.rows[1].cells
    for c in (c_mp, c_empty, c_dt):
        _docx_cell_margins(c, top=120, bottom=20, left=0, right=0)
    _docx_run(_docx_p(c_mp, align=WD_ALIGN_PARAGRAPH.LEFT), "М.П.", size=11.0)
    _docx_p(c_empty)
    _docx_run(_docx_p(c_dt, align=WD_ALIGN_PARAGRAPH.RIGHT), "«___» ____________ 2026 г.", size=11.0)
    _docx_set_widths(t_sig, [65.0, 60.0, 50.0])

    doc.save(OUT_DOCX)


def main() -> None:
    verify_all()
    OUT_HTML.write_text(render_html(), encoding="utf-8")
    build_xlsx()
    build_docx()
    print(
        "SMETA_OK",
        OUT_HTML,
        OUT_HTML.stat().st_size,
        OUT_XLSX,
        OUT_XLSX.stat().st_size,
        OUT_DOCX,
        OUT_DOCX.stat().st_size,
    )


if __name__ == "__main__":
    main()
