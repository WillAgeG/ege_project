"""Ультрабыстрый генератор PDF-конспектов, шпаргалок и вариантов ЕГЭ на Rust-движке Typst."""

from __future__ import annotations

import base64
from pathlib import Path
import re
import shutil
import tempfile
import time
from typing import Any
import uuid

import typst

from ..html_sanitize import strip_html_to_text
from .pptx_export import (
    _ANY_IMG_RE,
    _FILE_LINK_RE,
    _MD_LINK_RE,
    _MD_TABLE_SEP_RE,
    _MEDIA_IMG_RE,
    _MOD_PREFIX_RE,
    _STEP_KIND_LABELS,
    _format_deadline_ru,
    _logical_step_kind,
    _safe_pptx_slug,
)

PDF_ENGINE_NAME = "typst-rust"

_TONE_HEX: dict[str, tuple[str, str, str]] = {
    "blue": ("#0070FF", "#F0F6FF", "#BFDBFE"),
    "emerald": ("#059669", "#ECFDF5", "#A7F3D0"),
    "amber": ("#D97706", "#FFFBEB", "#FDE68A"),
    "violet": ("#7C3AED", "#F5F3FF", "#DDD6FE"),
    "rose": ("#E11D48", "#FFF1F2", "#FECDD3"),
    "slate": ("#334155", "#F8FAFC", "#CBD5E1"),
}

_SAFE_LANG_RE = re.compile(r"^[a-zA-Z0-9_+-]{1,24}$")
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page\b")

_LATEX_CMD_MAP: dict[str, str] = {
    "cdot": "dot.c",
    "times": "times",
    "div": "div",
    "pm": "plus.minus",
    "mp": "minus.plus",
    "le": "<=",
    "leq": "<=",
    "ge": ">=",
    "geq": ">=",
    "ne": "!=",
    "neq": "!=",
    "approx": "approx",
    "equiv": "equiv",
    "propto": "prop",
    "infty": "infinity",
    "to": "->",
    "rightarrow": "->",
    "leftarrow": "<-",
    "leftrightarrow": "<->",
    "Rightarrow": "=>",
    "Leftarrow": "<=",
    "Leftrightarrow": "<=>",
    "in": "in",
    "notin": "in.not",
    "subset": "subset",
    "subseteq": "subset.eq",
    "supset": "supset",
    "cup": "union",
    "cap": "sect",
    "emptyset": "nothing",
    "forall": "forall",
    "exists": "exists",
    "neg": "not",
    "land": "and",
    "lor": "or",
    "sum": "sum",
    "prod": "product",
    "int": "integral",
    "partial": "diff",
    "nabla": "nabla",
    "lim": "lim",
    "log": "log",
    "ln": "ln",
    "lg": "lg",
    "sin": "sin",
    "cos": "cos",
    "tan": "tan",
    "cot": "cot",
    "max": "max",
    "min": "min",
    "mod": "mod",
    "dots": "dots.h",
    "ldots": "dots.h",
    "cdots": "dots.c",
    "alpha": "alpha",
    "beta": "beta",
    "gamma": "gamma",
    "delta": "delta",
    "epsilon": "epsilon",
    "varepsilon": "epsilon.alt",
    "zeta": "zeta",
    "eta": "eta",
    "theta": "theta",
    "iota": "iota",
    "kappa": "kappa",
    "lambda": "lambda",
    "mu": "mu",
    "nu": "nu",
    "xi": "xi",
    "pi": "pi",
    "rho": "rho",
    "sigma": "sigma",
    "tau": "tau",
    "phi": "phi",
    "varphi": "phi.alt",
    "chi": "chi",
    "psi": "psi",
    "omega": "omega",
    "Gamma": "Gamma",
    "Delta": "Delta",
    "Theta": "Theta",
    "Lambda": "Lambda",
    "Pi": "Pi",
    "Sigma": "Sigma",
    "Phi": "Phi",
    "Psi": "Psi",
    "Omega": "Omega",
    "mathbb": "",
}

_INLINE_TOKEN_RE = re.compile(
    r"(`[^`\n]+`)"
    r"|(\*\*[^*\n]+?\*\*)"
    r"|(\*[^*\n]+?\*)"
    r"|(\+\+[^+\n]+?\+\+)"
    r"|(~~[^~\n]+?~~)"
    r"|(\{c:[a-z]+\}[\s\S]+?\{/c\})"
    r"|(\{bg:[a-z]+\}[\s\S]+?\{/bg\})"
    r"|(\[file:[^|\]]+(?:\|[^\]]+)?\]\([^)]+\))"
    r"|(\[[^\]]+\]\([^)]+\))"
    r"|(\$\$[\s\S]+?\$\$)"
    r"|(\$[^\s$\n][^$\n]*?\$)"
)


def _escape_typst(text: str) -> str:
    """Экранирует все служебные символы разметки Typst — исключает #read/#import инъекции."""
    s = str(text or "")
    out: list[str] = []
    for ch in s:
        if ch in "\\#$*_`<>@[]~=/":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def _escape_typst_string(text: str) -> str:
    """Экранирует строку для строкового литерала Typst \"...\"."""
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def _read_braced_group(src: str, pos: int) -> tuple[str, int] | None:
    if pos >= len(src) or src[pos] != "{":
        return None
    depth = 0
    start = pos + 1
    i = pos
    while i < len(src):
        ch = src[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start:i], i + 1
        i += 1
    return None


def _latex_to_typst_math(raw: str) -> str:
    """Переводит безопасное подмножество LaTeX-формул в синтаксис Typst math."""
    s = str(raw or "").strip().replace("#", "").replace("$", "")
    if not s:
        return ""

    def _convert(expr: str, depth: int = 0) -> str:
        if depth > 6:
            return expr
        out: list[str] = []
        i = 0
        n = len(expr)
        while i < n:
            ch = expr[i]
            if ch == "\\":
                j = i + 1
                if j < n and not expr[j].isalpha():
                    sym = expr[j]
                    if sym in {"{", "}"}:
                        out.append(sym)
                    elif sym in {",", ";", ":"}:
                        out.append(" ")
                    else:
                        out.append(sym)
                    i = j + 1
                    continue
                while j < n and expr[j].isalpha():
                    j += 1
                cmd = expr[i + 1 : j]
                pos = j
                while pos < n and expr[pos] == " ":
                    pos += 1
                if cmd in {"frac", "dfrac", "tfrac"}:
                    g1 = _read_braced_group(expr, pos)
                    if g1 is not None:
                        num, p2 = g1
                        while p2 < n and expr[p2] == " ":
                            p2 += 1
                        g2 = _read_braced_group(expr, p2)
                        if g2 is not None:
                            den, p3 = g2
                            out.append(f"frac({_convert(num, depth + 1)}, {_convert(den, depth + 1)})")
                            i = p3
                            continue
                if cmd == "sqrt":
                    g1 = _read_braced_group(expr, pos)
                    if g1 is not None:
                        inner, p2 = g1
                        out.append(f"sqrt({_convert(inner, depth + 1)})")
                        i = p2
                        continue
                if cmd in {"text", "mathrm"}:
                    g1 = _read_braced_group(expr, pos)
                    if g1 is not None:
                        inner, p2 = g1
                        out.append(f'"{_escape_typst_string(inner)}"')
                        i = p2
                        continue
                if cmd in {"mathbf", "boldsymbol", "vec"}:
                    g1 = _read_braced_group(expr, pos)
                    if g1 is not None:
                        inner, p2 = g1
                        fn = "arrow" if cmd == "vec" else "bold"
                        out.append(f"{fn}({_convert(inner, depth + 1)})")
                        i = p2
                        continue
                if cmd == "left" or cmd == "right":
                    i = j
                    continue
                mapped = _LATEX_CMD_MAP.get(cmd, cmd)
                if mapped:
                    out.append(f" {mapped} ")
                i = j
                continue
            if ch in {"^", "_"}:
                if i + 1 < n and expr[i + 1] == "{":
                    g = _read_braced_group(expr, i + 1)
                    if g is not None:
                        inner, p2 = g
                        out.append(f"{ch}({_convert(inner, depth + 1)})")
                        i = p2
                        continue
                out.append(ch)
                i += 1
                continue
            if ch == "{":
                g = _read_braced_group(expr, i)
                if g is not None:
                    inner, p2 = g
                    out.append(f"({_convert(inner, depth + 1)})")
                    i = p2
                    continue
            out.append(ch)
            i += 1
        return re.sub(r"\s{2,}", " ", "".join(out)).strip()

    return _convert(s)


def _format_inline_typst(text: str, *, enable_math: bool = True) -> str:
    """Форматирует встроенный Markdown + безопасный HTML/формулы в Typst-разметку."""
    s = strip_html_to_text(str(text or ""))
    if not s:
        return ""
    s = _ANY_IMG_RE.sub("", s)
    if not s.strip():
        return ""

    out: list[str] = []
    last = 0
    for m in _INLINE_TOKEN_RE.finditer(s):
        if m.start() > last:
            out.append(_escape_typst(s[last : m.start()]))
        tok = m.group(0)
        if m.group(1):  # `code`
            inner = tok[1:-1]
            out.append(f'#raw("{_escape_typst_string(inner)}", block: false)')
        elif m.group(2):  # **bold**
            out.append(f"#strong[{_format_inline_typst(tok[2:-2], enable_math=enable_math)}]")
        elif m.group(3):  # *italic*
            out.append(f"#emph[{_format_inline_typst(tok[1:-1], enable_math=enable_math)}]")
        elif m.group(4):  # ++underline++
            out.append(f"#underline[{_format_inline_typst(tok[2:-2], enable_math=enable_math)}]")
        elif m.group(5):  # ~~strike~~
            out.append(f"#strike[{_format_inline_typst(tok[2:-2], enable_math=enable_math)}]")
        elif m.group(6) or m.group(7):  # {c:tone}...{/c} or {bg:tone}...{/bg}
            inner_m = re.match(r"^\{(?:c|bg):([a-z]+)\}([\s\S]+?)\{/(?:c|bg)\}$", tok)
            if inner_m:
                tone = inner_m.group(1)
                body_t = _format_inline_typst(inner_m.group(2), enable_math=enable_math)
                hx, soft, _ = _TONE_HEX.get(tone, _TONE_HEX["blue"])
                if tok.startswith("{bg:"):
                    out.append(
                        f'#box(fill: rgb("{soft}"), inset: (x: 3pt, y: 1pt), radius: 2pt)[{body_t}]'
                    )
                else:
                    out.append(f'#text(fill: rgb("{hx}"), weight: "semibold")[{body_t}]')
            else:
                out.append(_escape_typst(tok))
        elif m.group(8):  # [file:name|size](url)
            fm = _FILE_LINK_RE.match(tok)
            fname = fm.group(1).strip() if fm else tok
            out.append(f'#strong[Файл: {_escape_typst(fname)}]')
        elif m.group(9):  # [label](url)
            lm = _MD_LINK_RE.match(tok)
            lbl = lm.group(1).strip() if lm else tok
            out.append(_escape_typst(lbl))
        elif m.group(10):  # $$display$$
            raw_math = tok[2:-2].strip()
            if enable_math and raw_math:
                conv = _latex_to_typst_math(raw_math)
                out.append(f"$ {conv} $" if conv else _escape_typst(tok))
            else:
                out.append(f'#raw("{_escape_typst_string(raw_math)}", block: false)')
        elif m.group(11):  # $inline$
            raw_math = tok[1:-1].strip()
            # Валюты вида $100 не считаем формулой.
            is_currency = bool(re.match(r"^\d[\d\s,.]*$", raw_math))
            if enable_math and raw_math and not is_currency:
                conv = _latex_to_typst_math(raw_math)
                out.append(f"${conv}$" if conv else _escape_typst(tok))
            else:
                out.append(f'#raw("{_escape_typst_string(raw_math)}", block: false)' if raw_math else _escape_typst(tok))
        last = m.end()
    if last < len(s):
        out.append(_escape_typst(s[last:]))
    return "".join(out)


def _code_card_typst(code: str, lang: str = "") -> str:
    clean_code = strip_html_to_text(code) if "<script" in code.lower() else str(code or "")
    clean_code = clean_code.strip("\n")
    if not clean_code:
        return ""
    lang_s = lang.strip().lower()
    lang_arg = f', lang: "{_escape_typst_string(lang_s)}"' if _SAFE_LANG_RE.match(lang_s) else ""
    header = (
        f'#text(size: 7.5pt, weight: "bold", fill: rgb("#93C5FD"))[{_escape_typst(lang_s.upper())}] #v(2pt)\n'
        if lang_s
        else ""
    )
    return (
        '#block(width: 100%, fill: rgb("#0F172A"), inset: 9pt, radius: 5pt, breakable: true)[\n'
        f"  {header}"
        '  #set text(fill: rgb("#E2E8F0"), size: 8.4pt)\n'
        f'  #raw("{_escape_typst_string(clean_code)}", block: true{lang_arg})\n'
        "]\n"
    )


def _table_typst(headers: list[str], rows: list[list[str]], *, accent_soft: str, enable_math: bool) -> str:
    cols = max(1, len(headers) if headers else (max((len(r) for r in rows), default=1)))
    col_spec = ", ".join(["1fr"] * cols)
    if cols == 1:
        col_spec = "1fr,"
    lines: list[str] = [
        "#block(width: 100%, breakable: true)[",
        "  #table(",
        f"    columns: ({col_spec}),",
        '    inset: (x: 6pt, y: 5pt),',
        '    stroke: 0.5pt + rgb("#CBD5E1"),',
        f'    fill: (x, y) => if y == 0 {{ rgb("{accent_soft}") }} else if calc.odd(y) {{ white }} else {{ rgb("#F8FAFC") }},',
    ]
    if headers:
        hdr_cells = ", ".join(
            f"[#strong[{_format_inline_typst(h, enable_math=enable_math)}]]"
            for h in headers[:cols]
        )
        lines.append(f"    table.header({hdr_cells}),")
    for r in rows:
        padded = list(r[:cols]) + [""] * max(0, cols - len(r))
        row_cells = ", ".join(
            f"[{_format_inline_typst(c, enable_math=enable_math)}]" for c in padded
        )
        lines.append(f"    {row_cells},")
    lines.append("  )")
    lines.append("]")
    return "\n".join(lines) + "\n"


def _callout_typst(title: str, text: str, tone: str, *, enable_math: bool) -> str:
    hx, soft, brd = _TONE_HEX.get(tone, _TONE_HEX["blue"])
    title_line = (
        f'#text(size: 9pt, weight: "bold", fill: rgb("{hx}"))[{_escape_typst(strip_html_to_text(title))}] \\ \n'
        if title
        else ""
    )
    body = _format_inline_typst(text, enable_math=enable_math)
    return (
        f'#block(width: 100%, fill: rgb("{soft}"), stroke: (left: 3pt + rgb("{hx}"), rest: 0.5pt + rgb("{brd}")), '
        'inset: 8pt, radius: 4pt, breakable: true)[\n'
        f"  {title_line}{body}\n"
        "]\n"
    )


def _split_md_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _stage_media_image(
    fname: str,
    media_dir: Path | None,
    assets_dir: Path,
    staged_map: dict[str, str],
) -> str | None:
    if fname in staged_map:
        return staged_map[fname]
    if media_dir is None:
        return None
    base = Path(media_dir).resolve()
    cand = (base / fname).resolve()
    if not str(cand).startswith(str(base)) or not cand.is_file():
        return None
    assets_dir.mkdir(parents=True, exist_ok=True)
    dst = assets_dir / fname
    shutil.copy2(cand, dst)
    rel = f"assets/{fname}"
    staged_map[fname] = rel
    return rel


def _render_markdown_typst(
    md: str,
    *,
    accent_soft: str,
    media_dir: Path | None,
    assets_dir: Path,
    staged_map: dict[str, str],
    enable_math: bool,
) -> list[str]:
    lines = str(md or "").replace("\r\n", "\n").splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue

        # 1. Fenced code
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            buf: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            if i < len(lines) and lines[i].strip().startswith("```"):
                i += 1
            card = _code_card_typst("\n".join(buf), lang)
            if card:
                out.append(card)
            continue

        # 2. Display $$...$$ block
        if stripped.startswith("$$"):
            if stripped.endswith("$$") and len(stripped) > 4:
                expr = stripped[2:-2].strip()
                i += 1
            else:
                mbuf = [stripped[2:]]
                i += 1
                while i < len(lines) and "$$" not in lines[i]:
                    mbuf.append(lines[i])
                    i += 1
                if i < len(lines):
                    tail = lines[i]
                    idx_end = tail.find("$$")
                    mbuf.append(tail[:idx_end])
                    i += 1
                expr = "\n".join(mbuf).strip()
            if enable_math and expr:
                conv = _latex_to_typst_math(expr)
                out.append(f"$ {conv} $\n")
            elif expr:
                out.append(_code_card_typst(expr, "math"))
            continue

        # 3. Markdown table
        if "|" in stripped and (i + 1) < len(lines) and _MD_TABLE_SEP_RE.match(lines[i + 1].strip()):
            headers = _split_md_cells(stripped)
            col_cnt = max(1, len(headers))
            i += 2
            rows: list[list[str]] = []
            while i < len(lines):
                rs = lines[i].strip()
                if not rs or "|" not in rs or rs.startswith("#"):
                    break
                if _MD_TABLE_SEP_RE.match(rs):
                    i += 1
                    continue
                cells = _split_md_cells(rs)
                if len(cells) < col_cnt:
                    cells.extend([""] * (col_cnt - len(cells)))
                rows.append(cells[:col_cnt])
                i += 1
            out.append(_table_typst(headers, rows, accent_soft=accent_soft, enable_math=enable_math))
            continue

        # 4. Embedded course image
        img_m = _MEDIA_IMG_RE.search(stripped)
        if img_m:
            rel = _stage_media_image(img_m.group(1), media_dir, assets_dir, staged_map)
            if rel:
                out.append(
                    f'#align(center)[#image("{_escape_typst_string(rel)}", width: 78%)]\n'
                )
            leftover = _ANY_IMG_RE.sub("", stripped).strip()
            if leftover:
                out.append(_format_inline_typst(leftover, enable_math=enable_math) + "\n\n")
            i += 1
            continue

        # 5. Horizontal rule
        if re.match(r"^[-*_]{3,}$", stripped):
            out.append('#line(length: 100%, stroke: 0.5pt + rgb("#CBD5E1"))\n#v(4pt)\n')
            i += 1
            continue

        # 6. Headings
        hm = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            fsize = {1: "13pt", 2: "11.5pt", 3: "10.5pt", 4: "10pt", 5: "9.8pt", 6: "9.5pt"}[lvl]
            out.append(
                f'#v(3pt)\n#text(size: {fsize}, weight: "bold", fill: rgb("#0B2545"))[{_format_inline_typst(hm.group(2), enable_math=enable_math)}]\n\n'
            )
            i += 1
            continue

        # 6. Callout / blockquote
        if stripped.startswith(">"):
            qbuf: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                qbuf.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            out.append(_callout_typst("", " ".join(qbuf), "blue", enable_math=enable_math))
            continue

        # 7. Bullet or numbered lists
        if re.match(r"^[-*•]\s+", stripped):
            items: list[str] = []
            while i < len(lines) and re.match(r"^[-*•]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*•]\s+", "", lines[i].strip()))
                i += 1
            for it in items:
                out.append(f"- {_format_inline_typst(it, enable_math=enable_math)}\n")
            out.append("\n")
            continue

        if re.match(r"^\d+[.)]\s+", stripped):
            nitems: list[str] = []
            while i < len(lines) and re.match(r"^\d+[.)]\s+", lines[i].strip()):
                nitems.append(re.sub(r"^\d+[.)]\s+", "", lines[i].strip()))
                i += 1
            for it in nitems:
                out.append(f"+ {_format_inline_typst(it, enable_math=enable_math)}\n")
            out.append("\n")
            continue

        # 8. Regular paragraph
        p_txt = _format_inline_typst(stripped, enable_math=enable_math)
        if p_txt:
            out.append(p_txt + "\n\n")
        i += 1
    return out


def _render_step_blocks_typst(
    step: dict[str, Any],
    *,
    accent_hex: str,
    accent_soft: str,
    media_dir: Path | None,
    assets_dir: Path,
    staged_map: dict[str, str],
    enable_math: bool,
) -> list[str]:
    out: list[str] = []
    blocks = step.get("blocks")
    used_blocks = False
    if isinstance(blocks, list) and blocks:
        for blk in blocks:
            if not isinstance(blk, dict):
                continue
            btype = str(blk.get("type") or "p").strip().lower()
            if btype in {"h", "heading", "h2", "h3"}:
                txt = strip_html_to_text(str(blk.get("text") or blk.get("title") or ""))
                if txt:
                    used_blocks = True
                    out.append(
                        f'#v(2pt)#text(size: 10.5pt, weight: "bold", fill: rgb("#0B2545"))[{_escape_typst(txt)}]\n\n'
                    )
            elif btype in {"p", "text"}:
                txt = str(blk.get("text") or "").strip()
                if txt:
                    used_blocks = True
                    out.extend(
                        _render_markdown_typst(
                            txt,
                            accent_soft=accent_soft,
                            media_dir=media_dir,
                            assets_dir=assets_dir,
                            staged_map=staged_map,
                            enable_math=enable_math,
                        )
                    )
            elif btype == "list":
                items = blk.get("items") or []
                if isinstance(items, list) and items:
                    used_blocks = True
                    ordered = bool(blk.get("ordered"))
                    prefix = "+" if ordered else "-"
                    for it in items:
                        out.append(f"{prefix} {_format_inline_typst(str(it), enable_math=enable_math)}\n")
                    out.append("\n")
            elif btype == "code":
                code_txt = str(blk.get("code") or blk.get("text") or "").strip("\n")
                if code_txt:
                    used_blocks = True
                    out.append(_code_card_typst(code_txt, str(blk.get("lang") or "")))
            elif btype == "callout":
                txt = str(blk.get("text") or "").strip()
                if txt:
                    used_blocks = True
                    tone = str(blk.get("tone") or "blue").strip().lower()
                    if tone == "accent":
                        tone = "blue"
                    elif tone == "warn":
                        tone = "amber"
                    out.append(
                        _callout_typst(
                            str(blk.get("title") or ""),
                            txt,
                            tone,
                            enable_math=enable_math,
                        )
                    )
            elif btype == "table":
                headers = [str(h) for h in (blk.get("headers") or [])]
                rows = [[str(c) for c in r] for r in (blk.get("rows") or []) if isinstance(r, list)]
                if headers or rows:
                    used_blocks = True
                    out.append(_table_typst(headers, rows, accent_soft=accent_soft, enable_math=enable_math))
            elif btype == "math":
                expr = str(blk.get("expr") or blk.get("text") or "").strip()
                if expr:
                    used_blocks = True
                    if enable_math:
                        out.append(f"$ {_latex_to_typst_math(expr)} $\n")
                    else:
                        out.append(_code_card_typst(expr, "math"))
            elif btype == "image":
                url = str(blk.get("url") or blk.get("src") or "")
                m = _MEDIA_IMG_RE.search(f"![img]({url})")
                if m:
                    rel = _stage_media_image(m.group(1), media_dir, assets_dir, staged_map)
                    if rel:
                        used_blocks = True
                        out.append(f'#align(center)[#image("{_escape_typst_string(rel)}", width: 78%)]\n')

    md = str(step.get("contentMd") or step.get("body") or "").strip()
    if md and not used_blocks:
        out.extend(
            _render_markdown_typst(
                md,
                accent_soft=accent_soft,
                media_dir=media_dir,
                assets_dir=assets_dir,
                staged_map=staged_map,
                enable_math=enable_math,
            )
        )
    elif md and used_blocks:
        # Добавляем таблицы/код из contentMd, если они не вошли в blocks.
        if "```" in md or "|" in md or "$$" in md or "/api/teacher-agent/media/" in md:
            has_table_or_code = any(
                isinstance(b, dict) and str(b.get("type") or "").lower() in {"table", "code"}
                for b in (blocks or [])
            )
            if not has_table_or_code:
                out.extend(
                    _render_markdown_typst(
                        md,
                        accent_soft=accent_soft,
                        media_dir=media_dir,
                        assets_dir=assets_dir,
                        staged_map=staged_map,
                        enable_math=enable_math,
                    )
                )
    return out


def _render_answer_key_entry(step: dict[str, Any], idx: int) -> str | None:
    kind = _logical_step_kind(step)
    if kind not in {"practice", "test", "code"}:
        return None
    title = strip_html_to_text(str(step.get("title") or step.get("prompt") or f"Задание {idx}"))
    ans = step.get("answer")
    qt = str(step.get("qtype") or "").strip().lower()
    ans_str = ""
    opts = step.get("options") if isinstance(step.get("options"), list) else []
    if qt == "single" and isinstance(ans, int) and 0 <= ans < len(opts):
        ans_str = strip_html_to_text(str(opts[ans]))
    elif qt == "multi" and isinstance(ans, list):
        picks = [strip_html_to_text(str(opts[i])) for i in ans if isinstance(i, int) and 0 <= i < len(opts)]
        ans_str = "; ".join(picks)
    elif qt == "order" and isinstance(ans, list):
        order_items = step.get("o") if isinstance(step.get("o"), list) else []
        ordered = [strip_html_to_text(str(order_items[i])) for i in ans if isinstance(i, int) and 0 <= i < len(order_items)]
        ans_str = " -> ".join(ordered)
    elif qt == "match" and isinstance(ans, list):
        left = step.get("l") if isinstance(step.get("l"), list) else []
        right = step.get("r") if isinstance(step.get("r"), list) else []
        pairs = [
            f"{strip_html_to_text(str(left[li]))} — {strip_html_to_text(str(right[ri]))}"
            for li, ri in enumerate(ans)
            if li < len(left) and isinstance(ri, int) and 0 <= ri < len(right)
        ]
        ans_str = "; ".join(pairs)
    elif ans is not None and str(ans).strip():
        ans_str = strip_html_to_text(str(ans))

    explain = strip_html_to_text(str(step.get("explain") or ""))
    if not ans_str and not explain:
        return None
    parts = [f"#strong[#{idx}. {_escape_typst(title[:70])}:] "]
    if ans_str:
        parts.append(f"Ответ: #strong[{_escape_typst(ans_str)}]. ")
    if explain:
        parts.append(_escape_typst(explain))
    return "".join(parts)


def _assemble_typst_source(
    *,
    course: dict[str, Any],
    scope_type: str,
    module_number: int,
    module_title: str,
    module_subtitle: str,
    topics: list[dict[str, Any]],
    media_dir: Path | None,
    assets_dir: Path,
    staged_map: dict[str, str],
    include_answers: bool,
    enable_math: bool,
) -> tuple[str, str, str]:
    course_title = strip_html_to_text(str(course.get("title") or "Учебный курс"))
    course_subject = strip_html_to_text(str(course.get("subject") or "Учебный материал"))
    tone = str(course.get("tone") or "blue").strip().lower()
    accent_hex, accent_soft, accent_brd = _TONE_HEX.get(tone, _TONE_HEX["blue"])

    clean_mod_title = _MOD_PREFIX_RE.sub("", strip_html_to_text(module_title or "")).strip() or f"Модуль {module_number}"
    clean_mod_sub = strip_html_to_text(module_subtitle or "")

    first_topic_title = ""
    if topics:
        first_topic_title = strip_html_to_text(str(topics[0].get("title") or "Тема занятия"))

    if scope_type == "module":
        doc_title = f"Модуль {module_number}: {clean_mod_title}"
        slug = _safe_pptx_slug(f"mod-{module_number}-{clean_mod_title}", "module")
    else:
        doc_title = first_topic_title or clean_mod_title
        slug = _safe_pptx_slug(doc_title, "topic")
    filename = f"vektor-{slug}.pdf"

    parts: list[str] = [
        '#set page(\n'
        '  paper: "a4",\n'
        '  margin: (top: 20mm, bottom: 18mm, x: 16mm),\n'
        '  header: [\n'
        '    #set text(size: 8pt, fill: rgb("#64748B"))\n'
        f'    #grid(columns: (1fr, auto), [{_escape_typst(course_title)}], [Модуль {module_number}])\n'
        '  ],\n'
        '  footer: [\n'
        '    #set text(size: 8pt, fill: rgb("#64748B"))\n'
        '    #line(length: 100%, stroke: 0.4pt + rgb("#CBD5E1"))\n'
        '    #v(3pt)\n'
        '    #grid(columns: (1fr, auto), [Вектор · Конспект и практикум], [Стр. #context counter(page).display("1 / 1", both: true)])\n'
        '  ],\n'
        ')\n',
        '#set text(lang: "ru", region: "RU", size: 9.8pt, fill: rgb("#141517"))\n',
        '#set par(leading: 0.62em, spacing: 0.72em)\n',
        '#show raw.where(block: false): it => box(fill: rgb("#F1F5F9"), inset: (x: 3pt, y: 1.5pt), outset: (y: 1pt), radius: 2.5pt, text(size: 8.6pt, fill: rgb("#0F172A"), it))\n',
        "\n",
        f'#block(width: 100%, fill: rgb("{accent_soft}"), stroke: (left: 4pt + rgb("{accent_hex}"), rest: 0.6pt + rgb("{accent_brd}")), inset: 12pt, radius: 6pt)[\n'
        f'  #text(size: 8.5pt, weight: "bold", fill: rgb("{accent_hex}"))[{_escape_typst(course_title)} · {_escape_typst(course_subject)} · Модуль {module_number}]\n'
        '  #v(3pt)\n'
        f'  #text(size: 16pt, weight: "bold", fill: rgb("#0B2545"))[{_escape_typst(doc_title)}]\n',
    ]
    if clean_mod_sub and scope_type == "module":
        parts.append(f'  #v(2pt)\n  #text(size: 9.5pt, fill: rgb("#475569"))[{_escape_typst(clean_mod_sub)}]\n')
    parts.append("]\n#v(8pt)\n")

    task_counter = 0
    answer_keys: list[str] = []

    for t_idx, topic in enumerate(topics):
        t_title = strip_html_to_text(str(topic.get("title") or f"Тема {t_idx + 1}"))
        steps = [s for s in (topic.get("steps") or []) if isinstance(s, dict)]
        if scope_type == "module" or len(topics) > 1:
            parts.append(
                f'#block(width: 100%, above: 10pt, below: 6pt, stroke: (bottom: 1pt + rgb("{accent_hex}")), inset: (bottom: 4pt))[\n'
                f'  #text(size: 12pt, weight: "bold", fill: rgb("#0B2545"))[Тема {t_idx + 1}. {_escape_typst(t_title)}]\n'
                "]\n"
            )

        if not steps:
            parts.append('#text(fill: rgb("#64748B"))[В этой теме пока нет заполненных шагов.]\n')
            continue

        for s_idx, step in enumerate(steps):
            kind = _logical_step_kind(step)
            kind_ru = _STEP_KIND_LABELS.get(kind, "Материал")
            s_title = strip_html_to_text(str(step.get("title") or step.get("badge") or f"Шаг {s_idx + 1}"))

            parts.append(
                f'#block(width: 100%, above: 6pt, below: 4pt, inset: (top: 6pt, bottom: 2pt))[\n'
                f'  #box(fill: rgb("{accent_soft}"), inset: (x: 5pt, y: 2pt), radius: 3pt)[#text(size: 7.8pt, weight: "bold", fill: rgb("{accent_hex}"))[{_escape_typst(kind_ru)}]]\n'
                f'  #h(6pt) #text(size: 10.8pt, weight: "bold", fill: rgb("#0B2545"))[{_escape_typst(s_title)}]\n'
                "]\n"
            )

            if kind == "theory":
                parts.extend(
                    _render_step_blocks_typst(
                        step,
                        accent_hex=accent_hex,
                        accent_soft=accent_soft,
                        media_dir=media_dir,
                        assets_dir=assets_dir,
                        staged_map=staged_map,
                        enable_math=enable_math,
                    )
                )
            elif kind in {"practice", "test"}:
                task_counter += 1
                prompt = str(step.get("prompt") or step.get("question") or "").strip()
                if prompt:
                    parts.append(_format_inline_typst(prompt, enable_math=enable_math) + "\n\n")
                qt = str(step.get("qtype") or "").strip().lower()
                opts = step.get("options") if isinstance(step.get("options"), list) else []
                if opts:
                    marker = "☐" if qt == "multi" else "○"
                    for opt in opts:
                        parts.append(f"- {marker} {_format_inline_typst(str(opt), enable_math=enable_math)}\n")
                    parts.append("\n")
                elif qt == "match":
                    left = step.get("l") if isinstance(step.get("l"), list) else []
                    right = step.get("r") if isinstance(step.get("r"), list) else []
                    rows_m = [
                        [f"{i + 1}. {left[i] if i < len(left) else ''}", f"{chr(65 + i)}. {right[i] if i < len(right) else ''}"]
                        for i in range(max(len(left), len(right)))
                    ]
                    if rows_m:
                        parts.append(
                            _table_typst(["Левая колонка", "Правая колонка"], rows_m, accent_soft=accent_soft, enable_math=enable_math)
                        )
                elif qt == "order":
                    oitems = step.get("o") if isinstance(step.get("o"), list) else []
                    for oi, ov in enumerate(oitems, 1):
                        parts.append(f"{oi}. {_format_inline_typst(str(ov), enable_math=enable_math)}\n")
                    parts.append("\n")
                elif qt == "classify":
                    citems = step.get("items") if isinstance(step.get("items"), list) else []
                    cats = step.get("cats") if isinstance(step.get("cats"), list) else []
                    if cats:
                        parts.append(f"#emph[Категории:] {_escape_typst(', '.join(str(c) for c in cats))}\n\n")
                    for ci in citems:
                        txt = ci.get("text") if isinstance(ci, dict) else ci
                        parts.append(f"- ☐ {_format_inline_typst(str(txt), enable_math=enable_math)}\n")
                    parts.append("\n")
                else:
                    parts.append('#text(size: 8.8pt, fill: rgb("#64748B"))[Ответ: \\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_\\_]\n\n')
                key_entry = _render_answer_key_entry(step, task_counter)
                if key_entry:
                    answer_keys.append(key_entry)
            elif kind == "code":
                task_counter += 1
                prompt = str(step.get("prompt") or "").strip()
                if prompt:
                    parts.append(_format_inline_typst(prompt, enable_math=enable_math) + "\n\n")
                lang = str(step.get("lang") or "python").strip()
                starter = str(step.get("starter") or "").strip()
                if starter:
                    parts.append(_code_card_typst(starter, lang))
                tests = step.get("tests") if isinstance(step.get("tests"), list) else []
                if tests:
                    t_rows: list[list[str]] = []
                    for tc in tests[:6]:
                        if isinstance(tc, dict):
                            t_rows.append([str(tc.get("stdin") or "—"), str(tc.get("expected") or "—")])
                    if t_rows:
                        parts.append(_table_typst(["Ввод (stdin)", "Ожидаемый вывод"], t_rows, accent_soft=accent_soft, enable_math=enable_math))
                key_entry = _render_answer_key_entry(step, task_counter)
                if key_entry:
                    answer_keys.append(key_entry)
            elif kind == "homework":
                fmt = strip_html_to_text(str(step.get("deliverableFormat") or "Любой формат"))
                deadline = _format_deadline_ru(step.get("deadline"))
                meta_badges = [f"Формат сдачи: {fmt}"]
                if deadline:
                    meta_badges.append(f"Срок: {deadline}")
                parts.append(
                    f'#box(fill: rgb("#FFFBEB"), stroke: 0.5pt + rgb("#FDE68A"), inset: (x: 6pt, y: 3pt), radius: 3pt)[#text(size: 8.5pt, weight: "semibold", fill: rgb("#B45309"))[{_escape_typst(" · ".join(meta_badges))}]]\n\n'
                )
                parts.extend(
                    _render_step_blocks_typst(
                        step,
                        accent_hex=accent_hex,
                        accent_soft=accent_soft,
                        media_dir=media_dir,
                        assets_dir=assets_dir,
                        staged_map=staged_map,
                        enable_math=enable_math,
                    )
                )
                rubric = step.get("rubric") if isinstance(step.get("rubric"), list) else []
                if rubric:
                    r_rows = [
                        [str(r.get("criterion") or r.get("title") or "Критерий"), f"{r.get('points') or 0} б."]
                        for r in rubric
                        if isinstance(r, dict)
                    ]
                    if r_rows:
                        parts.append(_table_typst(["Критерий оценки", "Баллы"], r_rows, accent_soft=accent_soft, enable_math=enable_math))

    if include_answers and answer_keys:
        parts.append(
            f'\n#pagebreak()\n#block(width: 100%, below: 6pt, stroke: (bottom: 1pt + rgb("{accent_hex}")), inset: (bottom: 4pt))[\n'
            '  #text(size: 12pt, weight: "bold", fill: rgb("#0B2545"))[Ключи и пояснения]\n'
            "]\n"
        )
        for ak in answer_keys:
            parts.append(f"- {ak}\n")

    return "".join(parts), filename, doc_title


def build_course_pdf(
    *,
    course: dict[str, Any],
    scope_type: str = "topic",
    module_number: int = 1,
    module_title: str = "",
    module_subtitle: str = "",
    topics: list[dict[str, Any]],
    media_dir: Path | None = None,
    include_answers: bool = False,
) -> dict[str, Any]:
    """Компилирует PDF-конспект темы или модуля через embedded Rust Typst."""
    t0 = time.perf_counter()
    clean_scope = "module" if str(scope_type).strip().lower() == "module" else "topic"
    topics_list = [t for t in topics if isinstance(t, dict)]

    with tempfile.TemporaryDirectory(prefix="vektor-typst-") as tmpdir:
        tmp_path = Path(tmpdir)
        assets_dir = tmp_path / "assets"
        staged_map: dict[str, str] = {}
        main_typ = tmp_path / "main.typ"

        src, filename, doc_title = _assemble_typst_source(
            course=course,
            scope_type=clean_scope,
            module_number=module_number,
            module_title=module_title,
            module_subtitle=module_subtitle,
            topics=topics_list,
            media_dir=media_dir,
            assets_dir=assets_dir,
            staged_map=staged_map,
            include_answers=bool(include_answers),
            enable_math=True,
        )
        main_typ.write_text(src, encoding="utf-8")
        try:
            pdf_bytes = typst.compile(str(main_typ), root=str(tmp_path))
        except Exception:
            # Резервная пересборка без математического режима, если пользовательский LaTeX сломан.
            src_fb, filename, doc_title = _assemble_typst_source(
                course=course,
                scope_type=clean_scope,
                module_number=module_number,
                module_title=module_title,
                module_subtitle=module_subtitle,
                topics=topics_list,
                media_dir=media_dir,
                assets_dir=assets_dir,
                staged_map=staged_map,
                include_answers=bool(include_answers),
                enable_math=False,
            )
            main_typ.write_text(src_fb, encoding="utf-8")
            pdf_bytes = typst.compile(str(main_typ), root=str(tmp_path))

    compile_ms = round((time.perf_counter() - t0) * 1000, 1)
    page_count = max(1, len(_PDF_PAGE_RE.findall(pdf_bytes)))
    return {
        "ok": True,
        "engine": PDF_ENGINE_NAME,
        "filename": filename,
        "title": doc_title,
        "scopeType": clean_scope,
        "sizeBytes": len(pdf_bytes),
        "compileMs": compile_ms,
        "pageCount": page_count,
        "dataBase64": base64.b64encode(pdf_bytes).decode("ascii"),
    }


def _assemble_document_typst_source(
    *,
    title: str,
    content_md: str,
    subtitle: str,
    tone: str,
    header_left: str,
    footer_left: str,
    media_dir: Path | None,
    assets_dir: Path,
    staged_map: dict[str, str],
    enable_math: bool,
    plain_fallback: bool = False,
) -> str:
    accent_hex, accent_soft, accent_brd = _TONE_HEX.get(tone, _TONE_HEX["blue"])
    hdr_left = header_left or title
    ftr_left = footer_left or "Вектор · Документ"

    parts: list[str] = [
        '#set page(\n'
        '  paper: "a4",\n'
        '  margin: (top: 20mm, bottom: 18mm, x: 16mm),\n'
        '  header: [\n'
        '    #set text(size: 8pt, fill: rgb("#64748B"))\n'
        f'    #grid(columns: (1fr, auto), [{_escape_typst(hdr_left)}], [Вектор])\n'
        '  ],\n'
        '  footer: [\n'
        '    #set text(size: 8pt, fill: rgb("#64748B"))\n'
        '    #line(length: 100%, stroke: 0.4pt + rgb("#CBD5E1"))\n'
        '    #v(3pt)\n'
        f'    #grid(columns: (1fr, auto), [{_escape_typst(ftr_left)}], [Стр. #context counter(page).display("1 / 1", both: true)])\n'
        '  ],\n'
        ')\n',
        '#set text(lang: "ru", region: "RU", size: 10pt, fill: rgb("#141517"))\n',
        '#set par(leading: 0.62em, spacing: 0.72em)\n',
        '#show raw.where(block: false): it => box(fill: rgb("#F1F5F9"), inset: (x: 3pt, y: 1.5pt), outset: (y: 1pt), radius: 2.5pt, text(size: 8.8pt, fill: rgb("#0F172A"), it))\n',
        "\n",
        f'#block(width: 100%, fill: rgb("{accent_soft}"), stroke: (left: 4pt + rgb("{accent_hex}"), rest: 0.6pt + rgb("{accent_brd}")), inset: 12pt, radius: 6pt)[\n'
        f'  #text(size: 16pt, weight: "bold", fill: rgb("#0B2545"))[{_escape_typst(title)}]\n',
    ]
    if subtitle:
        parts.append(f'  #v(3pt)\n  #text(size: 9.5pt, fill: rgb("#475569"))[{_escape_typst(subtitle)}]\n')
    parts.append("]\n#v(8pt)\n")

    if plain_fallback:
        safe_txt = strip_html_to_text(str(content_md or ""))
        for para in re.split(r"\n{2,}", safe_txt):
            clean_p = para.strip()
            if clean_p:
                parts.append(_escape_typst(clean_p) + "\n\n")
    else:
        body_chunks = _render_markdown_typst(
            content_md,
            accent_soft=accent_soft,
            media_dir=media_dir,
            assets_dir=assets_dir,
            staged_map=staged_map,
            enable_math=enable_math,
        )
        if body_chunks:
            parts.extend(body_chunks)
        else:
            parts.append('#text(fill: rgb("#64748B"))[Содержимое документа не заполнено.]\n')

    return "".join(parts)


def build_document_pdf(
    *,
    title: str,
    content_md: str,
    subtitle: str = "",
    filename: str = "",
    tone: str = "blue",
    header_left: str = "",
    footer_left: str = "Вектор · Документ",
    media_dir: Path | None = None,
    save_dir: Path | None = None,
    doc_id: str | None = None,
    include_base64: bool = False,
) -> dict[str, Any]:
    """Компилирует произвольный Markdown-документ в PDF через embedded Rust Typst."""
    t0 = time.perf_counter()
    clean_title = strip_html_to_text(str(title or "")).strip() or "Документ"
    clean_subtitle = strip_html_to_text(str(subtitle or "")).strip()
    clean_tone = str(tone or "blue").strip().lower()
    if clean_tone not in _TONE_HEX:
        clean_tone = "blue"
    clean_header = strip_html_to_text(str(header_left or "")).strip()
    clean_footer = strip_html_to_text(str(footer_left or "")).strip() or "Вектор · Документ"

    raw_fname = str(filename or "").strip()
    if raw_fname:
        stem = Path(raw_fname).stem
        out_filename = f"{_safe_pptx_slug(stem, 'document')}.pdf"
    else:
        out_filename = f"{_safe_pptx_slug(clean_title, 'document')}.pdf"

    with tempfile.TemporaryDirectory(prefix="vektor-typst-doc-") as tmpdir:
        tmp_path = Path(tmpdir)
        assets_dir = tmp_path / "assets"
        staged_map: dict[str, str] = {}
        main_typ = tmp_path / "main.typ"

        src = _assemble_document_typst_source(
            title=clean_title,
            content_md=str(content_md or ""),
            subtitle=clean_subtitle,
            tone=clean_tone,
            header_left=clean_header,
            footer_left=clean_footer,
            media_dir=media_dir,
            assets_dir=assets_dir,
            staged_map=staged_map,
            enable_math=True,
            plain_fallback=False,
        )
        main_typ.write_text(src, encoding="utf-8")
        try:
            pdf_bytes = typst.compile(str(main_typ), root=str(tmp_path))
        except Exception:
            try:
                src_no_math = _assemble_document_typst_source(
                    title=clean_title,
                    content_md=str(content_md or ""),
                    subtitle=clean_subtitle,
                    tone=clean_tone,
                    header_left=clean_header,
                    footer_left=clean_footer,
                    media_dir=media_dir,
                    assets_dir=assets_dir,
                    staged_map=staged_map,
                    enable_math=False,
                    plain_fallback=False,
                )
                main_typ.write_text(src_no_math, encoding="utf-8")
                pdf_bytes = typst.compile(str(main_typ), root=str(tmp_path))
            except Exception:
                src_plain = _assemble_document_typst_source(
                    title=clean_title,
                    content_md=str(content_md or ""),
                    subtitle=clean_subtitle,
                    tone=clean_tone,
                    header_left=clean_header,
                    footer_left=clean_footer,
                    media_dir=media_dir,
                    assets_dir=assets_dir,
                    staged_map=staged_map,
                    enable_math=False,
                    plain_fallback=True,
                )
                main_typ.write_text(src_plain, encoding="utf-8")
                pdf_bytes = typst.compile(str(main_typ), root=str(tmp_path))

    compile_ms = round((time.perf_counter() - t0) * 1000, 1)
    page_count = max(1, len(_PDF_PAGE_RE.findall(pdf_bytes)))
    out: dict[str, Any] = {
        "ok": True,
        "engine": PDF_ENGINE_NAME,
        "filename": out_filename,
        "title": clean_title,
        "subtitle": clean_subtitle,
        "sizeBytes": len(pdf_bytes),
        "compileMs": compile_ms,
        "pageCount": page_count,
    }
    if save_dir is not None:
        dest_dir = Path(save_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        file_prefix = re.sub(r"[^A-Za-z0-9_-]", "", str(doc_id or "")) or uuid.uuid4().hex[:8]
        out_path = dest_dir / f"{file_prefix}-{out_filename}"
        out_path.write_bytes(pdf_bytes)
        out["filePath"] = str(out_path)
    if include_base64:
        out["dataBase64"] = base64.b64encode(pdf_bytes).decode("ascii")
    return out
