"""Извлечение текста и таблиц из документов (PDF, DOCX, XLSX, PPTX, ODT, RTF, EPUB и др.) на Rust-ядре `kreuzberg`."""

from __future__ import annotations

import io
from pathlib import Path
import re
from typing import Any

try:
    from kreuzberg import ExtractionConfig, OutputFormat, extract_bytes_sync  # type: ignore[import-not-found]
    _KREUZBERG_AVAILABLE = True
except ImportError:  # pragma: no cover
    ExtractionConfig = None  # type: ignore[assignment]
    OutputFormat = None  # type: ignore[assignment]
    extract_bytes_sync = None  # type: ignore[assignment]
    _KREUZBERG_AVAILABLE = False


MAX_DOCUMENT_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_EXTRACTED_CHARS = 180_000

_PLAIN_TEXT_EXTS = frozenset(
    {
        ".txt",
        ".md",
        ".markdown",
        ".sql",
        ".csv",
        ".tsv",
        ".py",
        ".js",
        ".ts",
        ".tsx",
        ".jsx",
        ".json",
        ".yaml",
        ".yml",
        ".css",
        ".log",
        ".ini",
        ".toml",
        ".sh",
        ".c",
        ".cpp",
        ".h",
        ".hpp",
        ".java",
        ".go",
        ".rs",
        ".rb",
        ".php",
        ".r",
        ".tex",
    }
)

_BINARY_DOC_MIME: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".rtf": "application/rtf",
    ".epub": "application/epub+zip",
    ".html": "text/html",
    ".htm": "text/html",
    ".xml": "application/xml",
    ".eml": "message/rfc822",
}

_BLOCKED_EXTS = frozenset(
    {
        ".exe",
        ".dmg",
        ".pkg",
        ".msi",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".iso",
        ".zip",
        ".rar",
        ".7z",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".mp4",
        ".mov",
        ".avi",
        ".mkv",
        ".webm",
        ".mp3",
        ".wav",
        ".ogg",
        ".flac",
        ".m4a",
    }
)

_OFFICE_PDF_EXTS = frozenset(
    {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".xlsm", ".pptx", ".ppt", ".odt", ".ods", ".odp", ".rtf", ".epub"}
)

_REVIEW_EXPLICIT_RE = re.compile(
    r"(?:проверь\s+(?:работ|дз|домашн|файл|код|решени|запрос)|проверить\s+(?:работ|дз|домашн)|"
    r"оцени\s+(?:работ|дз|решени|код)|по\s+критери\w*|рубрик\w*|оценк\w+\s+студент\w*|ревью\s+(?:работ|кода))",
    re.IGNORECASE,
)
_STUDENT_GRADING_WORD_RE = re.compile(
    r"(?:студент\w*|критери\w*|рубрик\w*|балл\w*|дз\b|домашн\w+\s+работ|оцени\s+работ)",
    re.IGNORECASE,
)
_GENERAL_DOC_QA_RE = re.compile(
    r"(?:выжимк\w*|перескаж\w*|кратк\w+|резюме|саммари|summary|перевед\w*|о\s+ч[её]м|"
    r"что\s+написано|объясни\s+(?:документ|файл|таблиц|отч[её]т|пункт)|проанализируй\s+(?:документ|файл|таблиц|отч[её]т)|"
    r"найди\s+в\s+(?:файле|документе|таблице|pdf|пдф)|сколько\s+(?:строк|страниц|итого)|"
    r"посчитай\s+(?:по\s+таблице|итог|сумм)|из\s+этого\s+(?:pdf|пдф|файла|документа))",
    re.IGNORECASE,
)
_SQL_BODY_RE = re.compile(
    r"\b(?:SELECT\s+.+\s+FROM\b|CREATE\s+TABLE\b|INSERT\s+INTO\b|INNER\s+JOIN\b|LEFT\s+JOIN\b)",
    re.IGNORECASE | re.DOTALL,
)


def is_binary_document_filename(filename: str | None) -> bool:
    ext = Path(str(filename or "").strip()).suffix.lower()
    return ext in _BINARY_DOC_MIME


def is_homework_review_attachment(
    message: str,
    attachment_text: str | None,
    attachment_filename: str | None = None,
) -> bool:
    """Отличает проверку студенческой работы (`review_submission`) от общего анализа PDF/DOCX/XLSX/TXT."""
    if not attachment_text or not str(attachment_text).strip():
        return False
    msg = str(message or "").strip()
    low_msg = msg.lower().replace("ё", "е")
    fname = str(attachment_filename or "").strip().lower()
    ext = Path(fname).suffix.lower() if fname else ""

    if _REVIEW_EXPLICIT_RE.search(low_msg):
        return True
    if _GENERAL_DOC_QA_RE.search(low_msg) and not _STUDENT_GRADING_WORD_RE.search(low_msg):
        return False
    if ext == ".sql" or "submission" in fname:
        return True
    head = str(attachment_text)[:1200]
    if _SQL_BODY_RE.search(head) and ext not in _OFFICE_PDF_EXTS:
        return True
    if ext in _OFFICE_PDF_EXTS:
        return bool(_STUDENT_GRADING_WORD_RE.search(low_msg) and any(k in low_msg for k in ("провер", "оцен", "балл", "критер")))
    return bool(any(k in low_msg for k in ("провер", "оцен", "критер", "студент")))


def _clean_extracted_text(raw: str) -> str:
    txt = str(raw or "").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


def _ru_plur(n: int, one: str, few: str, many: str) -> str:
    n_abs = abs(int(n))
    m100 = n_abs % 100
    m10 = m100 % 10
    if 11 <= m100 <= 14:
        return many
    if m10 == 1:
        return one
    if 2 <= m10 <= 4:
        return few
    return many


def _build_summary(ext: str, char_count: int, page_count: int | None, sheet_count: int | None) -> str:
    tag = ext.lstrip(".").upper() or "FILE"
    if ext == ".pdf" and page_count and page_count > 0:
        return f"{tag} · {page_count} стр."
    if ext in {".xlsx", ".xls", ".xlsm", ".ods"} and sheet_count and sheet_count > 0:
        return f"{tag} · {sheet_count} {_ru_plur(sheet_count, 'лист', 'листа', 'листов')}"
    if ext in {".pptx", ".ppt", ".odp"} and page_count and page_count > 0:
        return f"{tag} · {page_count} сл."
    if char_count >= 1000:
        return f"{tag} · {max(1, round(char_count / 1000))} тыс. симв."
    return f"{tag} · {char_count} симв."


def _fallback_office_extract(raw_bytes: bytes, ext: str) -> tuple[str, int | None, int | None, str]:
    """Резервное извлечение для DOCX/XLSX/PPTX через уже установленные библиотеки, если kreuzberg недоступен."""
    if ext == ".docx":
        import docx  # type: ignore[import-not-found]

        doc = docx.Document(io.BytesIO(raw_bytes))
        parts: list[str] = []
        for p in doc.paragraphs:
            t = str(p.text or "").strip()
            if t:
                parts.append(t)
        for tbl in doc.tables:
            rows_md: list[str] = []
            for r_idx, row in enumerate(tbl.rows):
                cells = [re.sub(r"\s+", " ", str(c.text or "")).strip().replace("|", "\\|") for c in row.cells]
                rows_md.append("| " + " | ".join(cells) + " |")
                if r_idx == 0:
                    rows_md.append("| " + " | ".join("---" for _ in cells) + " |")
            if rows_md:
                parts.append("\n".join(rows_md))
        return "\n\n".join(parts), None, None, "python-docx"

    if ext in {".xlsx", ".xlsm"}:
        import openpyxl  # type: ignore[import-not-found]

        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            sheets = list(wb.sheetnames)
            parts = []
            for sname in sheets[:30]:
                ws = wb[sname]
                rows_md = []
                row_num = 0
                for raw_row in ws.iter_rows(values_only=True):
                    vals = ["" if v is None else str(v).strip().replace("|", "\\|").replace("\n", " ") for v in raw_row]
                    if not any(vals):
                        continue
                    rows_md.append("| " + " | ".join(vals) + " |")
                    if row_num == 0:
                        rows_md.append("| " + " | ".join("---" for _ in vals) + " |")
                    row_num += 1
                    if row_num >= 1500:
                        break
                if rows_md:
                    parts.append(f"## {sname}\n\n" + "\n".join(rows_md))
            return "\n\n".join(parts), None, len(sheets), "openpyxl"
        finally:
            wb.close()

    if ext == ".pptx":
        from pptx import Presentation  # type: ignore[import-not-found]

        prs = Presentation(io.BytesIO(raw_bytes))
        parts = []
        for idx, slide in enumerate(prs.slides, start=1):
            lines: list[str] = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.text_frame is not None:
                    t = str(shape.text_frame.text or "").strip()
                    if t:
                        lines.append(t)
                if getattr(shape, "has_table", False) and shape.table is not None:
                    for r_idx, row in enumerate(shape.table.rows):
                        cells = [re.sub(r"\s+", " ", str(c.text or "")).strip().replace("|", "\\|") for c in row.cells]
                        lines.append("| " + " | ".join(cells) + " |")
                        if r_idx == 0:
                            lines.append("| " + " | ".join("---" for _ in cells) + " |")
            if lines:
                parts.append(f"## Слайд {idx}\n\n" + "\n".join(lines))
        return "\n\n".join(parts), len(prs.slides), None, "python-pptx"

    raise ValueError(f"Формат «{ext}» не поддерживается резервным парсером.")


def extract_document_bytes(
    raw_bytes: bytes,
    filename: str,
    *,
    content_type: str | None = None,
    max_chars: int = MAX_EXTRACTED_CHARS,
) -> dict[str, Any]:
    """Извлекает текст и таблицы из загруженного файла (PDF/DOCX/XLSX/PPTX/ODT/RTF/EPUB/TXT)."""
    clean_name = Path(str(filename or "document.txt")).name.strip()[:180] or "document.txt"
    ext = Path(clean_name).suffix.lower()

    if not raw_bytes:
        return {"ok": False, "code": "empty_file", "error": f"Файл «{clean_name}» пуст."}
    if len(raw_bytes) > MAX_DOCUMENT_UPLOAD_BYTES:
        return {
            "ok": False,
            "code": "file_too_large",
            "error": "Файл слишком большой (максимум 20 МБ).",
        }
    if ext in _BLOCKED_EXTS:
        return {
            "ok": False,
            "code": "unsupported_format",
            "error": f"Формат «{ext}» не поддерживается для чтения. Прикрепите PDF, DOCX, XLSX, PPTX, текст или изображение.",
        }

    eff_max_chars = max(1000, min(MAX_EXTRACTED_CHARS, int(max_chars or MAX_EXTRACTED_CHARS)))

    if ext in _PLAIN_TEXT_EXTS or (not ext and str(content_type or "").lower().startswith("text/")):
        try:
            decoded = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            decoded = raw_bytes.decode("cp1251", errors="replace")
        cleaned = _clean_extracted_text(decoded)
        if not cleaned:
            return {"ok": False, "code": "empty_text", "error": f"В файле «{clean_name}» нет текста."}
        orig_len = len(cleaned)
        truncated = orig_len > eff_max_chars
        trimmed = cleaned[:eff_max_chars].rstrip()
        return {
            "ok": True,
            "filename": clean_name,
            "ext": ext or ".txt",
            "mimeType": str(content_type or "text/plain"),
            "engine": "plain_text",
            "text": trimmed,
            "charCount": len(trimmed),
            "originalCharCount": orig_len,
            "truncated": truncated,
            "pageCount": None,
            "summary": _build_summary(ext or ".txt", len(trimmed), None, None),
        }

    mime_type = _BINARY_DOC_MIME.get(ext)
    if not mime_type:
        ct_clean = str(content_type or "").split(";", 1)[0].strip().lower()
        if ct_clean in _BINARY_DOC_MIME.values():
            mime_type = ct_clean
        else:
            return {
                "ok": False,
                "code": "unsupported_format",
                "error": f"Формат файла «{clean_name}» не поддерживается. Поддерживаются PDF, DOCX, XLSX, PPTX, ODT, RTF, EPUB и текстовые файлы.",
            }

    extracted_raw = ""
    page_count: int | None = None
    sheet_count: int | None = None
    engine_used = "kreuzberg"
    kreuz_err = ""

    if _KREUZBERG_AVAILABLE and extract_bytes_sync is not None and ExtractionConfig is not None and OutputFormat is not None:
        try:
            cfg = ExtractionConfig(
                use_cache=False,
                output_format=OutputFormat.MARKDOWN,
                disable_ocr=True,
            )
            res = extract_bytes_sync(raw_bytes, mime_type, cfg)
            extracted_raw = str(getattr(res, "content", "") or "")
            meta = getattr(res, "metadata", None)
            if isinstance(meta, dict):
                pc = meta.get("page_count") or meta.get("slide_count")
                if isinstance(pc, int) and pc > 0:
                    page_count = pc
                sc = meta.get("sheet_count")
                if isinstance(sc, int) and sc > 0:
                    sheet_count = sc
        except Exception as exc:  # noqa: BLE001
            kreuz_err = f"{type(exc).__name__}: {exc}"
            extracted_raw = ""

    if not extracted_raw.strip() and ext in {".docx", ".xlsx", ".xlsm", ".pptx"}:
        try:
            fb_txt, fb_pages, fb_sheets, fb_eng = _fallback_office_extract(raw_bytes, ext)
            if fb_txt.strip():
                extracted_raw = fb_txt
                page_count = page_count or fb_pages
                sheet_count = sheet_count or fb_sheets
                engine_used = fb_eng
        except Exception as exc:  # noqa: BLE001
            if not kreuz_err:
                kreuz_err = f"{type(exc).__name__}: {exc}"

    cleaned = _clean_extracted_text(extracted_raw)
    if not cleaned:
        if ext == ".pdf":
            return {
                "ok": False,
                "code": "empty_text",
                "error": (
                    "В PDF не найден текстовый слой (возможно, это скан или картинка). "
                    "Прикрепите скриншот или фото страницы — модель распознает его напрямую."
                ),
            }
        if kreuz_err:
            return {
                "ok": False,
                "code": "extract_failed",
                "error": f"Не удалось прочитать файл «{clean_name}» (возможно, он повреждён или защищён паролем).",
            }
        return {
            "ok": False,
            "code": "empty_text",
            "error": f"В документе «{clean_name}» не найдено извлекаемого текста.",
        }

    orig_len = len(cleaned)
    truncated = orig_len > eff_max_chars
    trimmed = cleaned[:eff_max_chars].rstrip()
    return {
        "ok": True,
        "filename": clean_name,
        "ext": ext,
        "mimeType": mime_type,
        "engine": engine_used,
        "text": trimmed,
        "charCount": len(trimmed),
        "originalCharCount": orig_len,
        "truncated": truncated,
        "pageCount": page_count,
        "summary": _build_summary(ext, len(trimmed), page_count, sheet_count),
    }
