#!/usr/bin/env python3
"""Генератор официального Штатного расписания в формате DOCX (1 лист А4)."""

from __future__ import annotations

from pathlib import Path
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor

OUT_DOCX = Path(
    "/Users/aleksej/Documents/vektor-super-app/vektor-main/docs/business/shtatnoe_raspisanie_smartom_vektor.docx"
)


def _docx_shade(cell, color_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _docx_cell_margins(cell, top: int = 75, bottom: int = 75, left: int = 80, right: int = 80) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _docx_table_borders(table, color: str = "000000", sz: str = "4", inside: bool = True) -> None:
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
    size: float = 10.0,
    bold: bool = False,
    italic: bool = False,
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
    r.italic = italic
    r.font.color.rgb = RGBColor(*color)
    return r


def _docx_p(
    cell_or_doc,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    space_before: float = 0,
    space_after: float = 0,
    line_spacing: float = 1.15,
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
    return p


def _docx_row_props(row, header: bool = False, cant_split: bool = True) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if header:
        tr_pr.append(OxmlElement("w:tblHeader"))
    if cant_split:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _add_bottom_border(p, color: str = "000000", sz: str = "4") -> None:
    p_pr = p._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{color}"/>'
        "</w:pBdr>"
    )
    p_pr.append(p_bdr)


def _verify_saved_docx(docx_path: Path) -> None:
    check_doc = Document(docx_path)
    parts: list[str] = [p.text for p in check_doc.paragraphs]
    for tbl in check_doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                parts.append(cell.text)
    full_text = "\n".join(parts)
    full_lower = full_text.lower()

    forbidden = (
        "75 000",
        "75000",
        "900 000",
        "200 000",
        "руб",
        "₽",
        "оплат",
        "оклад",
        "зарплат",
    )
    for bad in forbidden:
        assert bad not in full_lower, f"Обнаружена запрещённая подстрока: {bad!r}"

    required = (
        "УТВЕРЖДАЮ",
        "М.П. Михайлов",
        "09:00–18:00",
        "1,0\u00a0ставка",
        "каб.\u00a0514",
        "М.П.",
    )
    for req in required:
        assert req in full_text, f"Отсутствует обязательная подстрока: {req!r}"


def build_docx() -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(18)
    sec.bottom_margin = Mm(18)
    sec.left_margin = Mm(20)
    sec.right_margin = Mm(15)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor(0, 0, 0)

    # 1. Минималистичная шапка организации (по центру)
    p_org = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=0, space_after=2, line_spacing=1.1)
    _docx_run(p_org, "ОБЩЕСТВО С ОГРАНИЧЕННОЙ ОТВЕТСТВЕННОСТЬЮ «СМАРТОМ»", size=11.5, bold=True)

    p_req = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=0, space_after=4, line_spacing=1.12)
    _docx_run(p_req, "ИНН 1400005750 · КПП 140001001 · ОГРН 1221400002218", size=9.5)
    _add_bottom_border(p_req, color="000000", sz="4")

    # 2. Гриф утверждения (ГОСТ Р 7.0.97-2016)
    p_ap = doc.add_paragraph()
    p_ap.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_ap.paragraph_format.left_indent = Mm(108)
    p_ap.paragraph_format.space_before = Pt(10)
    p_ap.paragraph_format.space_after = Pt(0)
    p_ap.paragraph_format.line_spacing = 1.15
    _docx_run(p_ap, "УТВЕРЖДАЮ\n", size=11.0)
    _docx_run(p_ap, "Генеральный директор\nООО «СмартОм»\n\n", size=11.0)
    _docx_run(p_ap, "______________ М.П. Михайлов\n", size=11.0)
    _docx_run(p_ap, "«___» ____________ 2026 г.", size=10.5)

    # 3. Заголовок документа (по центру)
    p_title = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=14, space_after=2, line_spacing=1.1)
    _docx_run(p_title, "ШТАТНОЕ РАСПИСАНИЕ", size=14.0, bold=True)

    p_sub = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=0, space_after=12, line_spacing=1.15)
    _docx_run(p_sub, "проектной команды «Вектор» на 2026 год", size=11.0)

    # 4. Упрощённая 4-колоночная таблица (суммарная ширина 175 мм)
    widths_mm = [10.0, 65.0, 35.0, 65.0]
    table = doc.add_table(rows=1, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_table_borders(table, color="000000", sz="4", inside=True)

    headers = (
        ("№", WD_ALIGN_PARAGRAPH.CENTER),
        ("Должность", WD_ALIGN_PARAGRAPH.LEFT),
        ("Занятость / ставка", WD_ALIGN_PARAGRAPH.CENTER),
        ("Режим работы", WD_ALIGN_PARAGRAPH.LEFT),
    )
    hdr_row = table.rows[0]
    _docx_row_props(hdr_row, header=True)
    for cell, (txt, align) in zip(hdr_row.cells, headers):
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _docx_shade(cell, "F2F2F2")
        _docx_cell_margins(cell, top=70, bottom=70, left=80, right=80)
        _docx_run(_docx_p(cell, align=align, line_spacing=1.08), txt, size=10.0, bold=True)

    rows_data = (
        (
            "1",
            "Руководитель проекта, ведущий Full-Stack и AI-разработчик",
            "1,0\u00a0ставка",
            "Гибридный формат: Пн–Пт 09:00–18:00, 1–2\u00a0офисных дня в неделю (пр.\u00a0Ленина, д.\u00a01, каб.\u00a0514)",
        ),
        (
            "2",
            "Генеральный директор",
            "Штатный сотрудник",
            "Очное присутствие в офисе 1–2\u00a0раза в неделю (каб.\u00a0514)",
        ),
        (
            "3",
            "Data Scientist (DS-специалист)",
            "Штатный эксперт",
            "Очное присутствие в офисе 1–2\u00a0раза в неделю (каб.\u00a0514)",
        ),
        (
            "4",
            "ML / NLP-инженер",
            "Штатный эксперт",
            "Очное присутствие в офисе 1–2\u00a0раза в неделю (каб.\u00a0514)",
        ),
        (
            "5",
            "DevOps / инженер по информационной безопасности",
            "Штатный эксперт",
            "Очное присутствие в офисе 1–2\u00a0раза в неделю (каб.\u00a0514)",
        ),
        (
            "6",
            "QA-инженер",
            "Штатный эксперт",
            "Очное присутствие в офисе 1–2\u00a0раза в неделю (каб.\u00a0514)",
        ),
    )

    for num, role, fte, sched in rows_data:
        row = table.add_row()
        _docx_row_props(row)
        c_num, c_role, c_fte, c_sched = row.cells
        for c in row.cells:
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _docx_cell_margins(c, top=75, bottom=75, left=80, right=80)

        _docx_run(_docx_p(c_num, align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.12), num, size=10.0)
        _docx_run(_docx_p(c_role, align=WD_ALIGN_PARAGRAPH.LEFT, line_spacing=1.12), role, size=10.0)
        _docx_run(_docx_p(c_fte, align=WD_ALIGN_PARAGRAPH.CENTER, line_spacing=1.12), fte, size=10.0)
        _docx_run(_docx_p(c_sched, align=WD_ALIGN_PARAGRAPH.LEFT, line_spacing=1.12), sched, size=10.0)

    # Итоговая строка
    sum_row = table.add_row()
    _docx_row_props(sum_row)
    merged = sum_row.cells[0].merge(sum_row.cells[3])
    merged.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _docx_shade(merged, "F2F2F2")
    _docx_cell_margins(merged, top=70, bottom=70, left=80, right=80)
    _docx_run(
        _docx_p(merged, align=WD_ALIGN_PARAGRAPH.LEFT, line_spacing=1.12),
        "Итого: 6 должностей (1,0 выделенная ставка по проекту + 5 штатных сотрудников ООО «СмартОм»)",
        size=10.0,
        bold=True,
    )

    _docx_set_widths(table, widths_mm)

    # 5. Краткое примечание (2 строки)
    p_note = _docx_p(doc, align=WD_ALIGN_PARAGRAPH.LEFT, space_before=10, space_after=0, line_spacing=1.18)
    _docx_run(
        p_note,
        "Адрес офиса проектной команды: 677000, Республика Саха (Якутия), г. Якутск, "
        "пр.\u00a0Ленина, д.\u00a01, каб.\u00a0514 (IT-парк «Якутск»).\n"
        "Аккредитованная ИТ-компания: Решение Минцифры РФ от 26.07.2022 "
        "№ АО-20220726-6436596351-3 (реестр № 30550).",
        size=9.5,
    )

    # 6. Нижний блок подписи руководителя
    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_before = Pt(22)
    p_sp.paragraph_format.space_after = Pt(0)

    t_sig = doc.add_table(rows=2, cols=3)
    t_sig.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_table_borders(t_sig, color="FFFFFF", sz="0", inside=False)
    for row in t_sig.rows:
        _docx_row_props(row)

    c_role_s, c_line_s, c_fio_s = t_sig.rows[0].cells
    for c in (c_role_s, c_line_s, c_fio_s):
        _docx_cell_margins(c, top=30, bottom=30, left=0, right=0)
        c.vertical_alignment = WD_ALIGN_VERTICAL.BOTTOM
    _docx_run(_docx_p(c_role_s, align=WD_ALIGN_PARAGRAPH.LEFT, line_spacing=1.15), "Генеральный директор\nООО «СмартОм»", size=11.0)
    _docx_run(_docx_p(c_line_s, align=WD_ALIGN_PARAGRAPH.CENTER), "__________________", size=11.0)
    _docx_run(_docx_p(c_fio_s, align=WD_ALIGN_PARAGRAPH.RIGHT), "М.П. Михайлов", size=11.0)

    c_mp, c_empty, c_dt = t_sig.rows[1].cells
    for c in (c_mp, c_empty, c_dt):
        _docx_cell_margins(c, top=90, bottom=10, left=0, right=0)
    _docx_run(_docx_p(c_mp, align=WD_ALIGN_PARAGRAPH.LEFT), "М.П.", size=10.5)
    _docx_p(c_empty)
    _docx_run(_docx_p(c_dt, align=WD_ALIGN_PARAGRAPH.RIGHT), "«___» ____________ 2026 г.", size=10.5)
    _docx_set_widths(t_sig, [65.0, 60.0, 50.0])

    OUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT_DOCX)
    _verify_saved_docx(OUT_DOCX)
    print(f"STAFFING_DOCX_OK {OUT_DOCX}")


if __name__ == "__main__":
    build_docx()
