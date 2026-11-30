"""Интеграция Remote-проектов ИИ-помощника и MCP DeepSeek Harness с Google Drive и GitHub."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import io
import re
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse
import xml.etree.ElementTree as ET
import zipfile

import httpx

_DEFAULT_TIMEOUT_SEC = 20.0
_MAX_FILE_BYTES = 65_536
_MAX_DOWNLOAD_BYTES = 512 * 1024
_MAX_SYNC_FILES = 12

_GDRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{18,80}$")
_GH_OWNER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_GH_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_GH_BRANCH_RE = re.compile(r"^[A-Za-z0-9_.+/-]{1,120}$")

_TEXT_EXTS = frozenset(
    {
        ".md",
        ".txt",
        ".py",
        ".sql",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".json",
        ".yml",
        ".yaml",
        ".toml",
        ".ini",
        ".cfg",
        ".env.example",
        ".html",
        ".htm",
        ".css",
        ".scss",
        ".csv",
        ".tsv",
        ".xml",
        ".sh",
        ".bash",
        ".rs",
        ".go",
        ".java",
        ".kt",
        ".cpp",
        ".c",
        ".h",
        ".hpp",
        ".r",
        ".ipynb",
    }
)
_SKIP_DIR_SEGMENTS = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "dist",
        "build",
        ".next",
        ".cache",
        "coverage",
        "target",
    }
)
_SKIP_FILES = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "Cargo.lock",
        "uv.lock",
    }
)


@dataclass
class RemoteSourceError(ValueError):
    """Ожидаемая прикладная ошибка доступа или разбора удалённого источника."""

    message: str
    status_code: int = 400

    def __str__(self) -> str:
        return self.message


def _client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(timeout=_DEFAULT_TIMEOUT_SEC, follow_redirects=True, transport=transport)


def _truncate_utf8(raw_text: str, limit_bytes: int = _MAX_FILE_BYTES) -> tuple[str, int]:
    encoded = str(raw_text or "").encode("utf-8", errors="replace")
    if len(encoded) > limit_bytes:
        encoded = encoded[:limit_bytes]
        text = encoded.decode("utf-8", errors="ignore") + "\n\n... [обрезано до 64 КБ]"
        return text, len(text.encode("utf-8", errors="ignore"))
    return str(raw_text or ""), len(encoded)


def _safe_filename(raw_name: str, fallback: str = "file.txt") -> str:
    clean = str(raw_name or "").replace("\\", "/").strip()
    if clean and "/" in clean:
        parts = [p.strip() for p in clean.split("/") if p.strip() and p.strip() not in {".", ".."}]
        clean = "__".join(parts[-3:]) if parts else fallback
    clean = clean.lstrip(".")
    clean = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._-]", "_", clean)[:120]
    if not clean or clean in {".", ".."}:
        return fallback
    return clean


def _looks_like_html_login(content_type: str, raw_bytes: bytes) -> bool:
    ct = (content_type or "").lower()
    head = raw_bytes[:2048].decode("utf-8", errors="ignore").lower()
    if "text/html" in ct and ("accounts.google.com" in head or "servicelogin" in head or "<title>google drive" in head):
        return True
    return "accounts.google.com/v3/signin" in head or "servicelogin" in head


def _extract_docx_text(raw_bytes: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            root = ET.fromstring(zf.read("word/document.xml"))
    except (zipfile.BadZipFile, ET.ParseError, OSError, ValueError):
        return ""
    lines: list[str] = []
    for p in root.iter():
        if not p.tag.endswith("}p"):
            continue
        txt = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t") and t.text).strip()
        if txt:
            lines.append(txt)
    return "\n".join(lines)


def parse_gdrive_ref(raw: str) -> dict[str, str]:
    """Разбирает URL Google Docs/Sheets/Slides/Drive или голый ID файла/папки."""
    val = str(raw or "").strip()
    if not val:
        raise RemoteSourceError("Укажите ссылку на Google Drive / Docs / Sheets или ID файла.")
    if _GDRIVE_ID_RE.match(val):
        return {
            "id": val,
            "kind": "file",
            "url": f"https://drive.google.com/file/d/{val}/view",
        }
    parsed = urlparse(val)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RemoteSourceError("Некорректная ссылка Google Drive.")
    host = (parsed.hostname or "").lower()
    if host not in {"drive.google.com", "docs.google.com"}:
        raise RemoteSourceError("Поддерживаются только ссылки на drive.google.com и docs.google.com.")

    path = parsed.path or ""
    if host == "docs.google.com":
        m_doc = re.search(r"/document/d/([A-Za-z0-9_-]{12,100})", path)
        if m_doc:
            fid = m_doc.group(1)
            return {"id": fid, "kind": "doc", "url": f"https://docs.google.com/document/d/{fid}/edit"}
        m_sheet = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]{12,100})", path)
        if m_sheet:
            fid = m_sheet.group(1)
            return {"id": fid, "kind": "sheet", "url": f"https://docs.google.com/spreadsheets/d/{fid}/edit"}
        m_slides = re.search(r"/presentation/d/([A-Za-z0-9_-]{12,100})", path)
        if m_slides:
            fid = m_slides.group(1)
            return {"id": fid, "kind": "slides", "url": f"https://docs.google.com/presentation/d/{fid}/edit"}

    m_folder = re.search(r"/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]{12,100})", path)
    if m_folder:
        fid = m_folder.group(1)
        return {"id": fid, "kind": "folder", "url": f"https://drive.google.com/drive/folders/{fid}"}

    m_file = re.search(r"/file/d/([A-Za-z0-9_-]{12,100})", path)
    if m_file:
        fid = m_file.group(1)
        return {"id": fid, "kind": "file", "url": f"https://drive.google.com/file/d/{fid}/view"}

    qs = parse_qs(parsed.query)
    if qs.get("id") and _GDRIVE_ID_RE.match(qs["id"][0]):
        fid = qs["id"][0]
        return {"id": fid, "kind": "file", "url": f"https://drive.google.com/file/d/{fid}/view"}

    raise RemoteSourceError("Не удалось распознать ID файла или папки из ссылки Google Drive.")


def parse_github_ref(raw: str, *, branch: str = "", subpath: str = "") -> dict[str, str]:
    """Разбирает GitHub URL (`github.com/owner/repo` + optional `/tree|blob/branch/path`) или `owner/repo[@branch]`."""
    val = str(raw or "").strip()
    if not val:
        raise RemoteSourceError("Укажите репозиторий GitHub (например owner/repo или ссылку github.com/owner/repo).")

    eff_branch = str(branch or "").strip()
    eff_subpath = str(subpath or "").strip().strip("/")
    if "\x00" in eff_subpath or ".." in eff_subpath.split("/"):
        raise RemoteSourceError("Некорректный путь в репозитории GitHub.")

    owner = ""
    repo = ""
    kind = "repo"

    if val.startswith(("http://", "https://")):
        parsed = urlparse(val)
        host = (parsed.hostname or "").lower()
        if host not in {"github.com", "www.github.com"}:
            raise RemoteSourceError("Поддерживаются только ссылки на github.com.")
        parts = [p for p in (parsed.path or "").split("/") if p]
        if len(parts) < 2:
            raise RemoteSourceError("Укажите полную ссылку на репозиторий: https://github.com/owner/repo.")
        owner, repo = parts[0], parts[1]
        if len(parts) >= 4 and parts[2] in {"tree", "blob"}:
            kind = "file" if parts[2] == "blob" else "tree"
            if not eff_branch:
                eff_branch = parts[3]
            if not eff_subpath and len(parts) > 4:
                eff_subpath = "/".join(parts[4:])
    else:
        clean = val.removeprefix("git@github.com:").strip("/")
        if "@" in clean and not eff_branch:
            clean, eff_branch = clean.split("@", 1)
        parts = [p for p in clean.split("/") if p]
        if len(parts) < 2:
            raise RemoteSourceError("Укажите репозиторий в формате owner/repo или URL GitHub.")
        owner, repo = parts[0], parts[1]
        if not eff_subpath and len(parts) > 2:
            eff_subpath = "/".join(parts[2:])

    if repo.endswith(".git"):
        repo = repo[:-4]
    if not _GH_OWNER_RE.match(owner) or not _GH_REPO_RE.match(repo):
        raise RemoteSourceError("Некорректное имя владельца или репозитория GitHub.")
    if eff_branch and (not _GH_BRANCH_RE.match(eff_branch) or ".." in eff_branch):
        raise RemoteSourceError("Некорректное имя ветки GitHub.")
    if "\x00" in eff_subpath or ".." in eff_subpath.split("/"):
        raise RemoteSourceError("Некорректный путь к папке/файлу в GitHub.")

    canonical = f"{owner}/{repo}"
    return {
        "owner": owner,
        "repo": repo,
        "fullName": canonical,
        "branch": eff_branch,
        "subpath": eff_subpath,
        "kind": kind,
        "url": f"https://github.com/{canonical}",
    }


def refresh_gdrive_access_token_if_needed(
    conn_row: dict[str, Any] | None,
    *,
    client_id: str | None,
    client_secret: str | None,
    store: Any | None = None,
    owner_id: str = "",
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Обновляет access_token Google Drive по refresh_token при истечении срока."""
    if not isinstance(conn_row, dict):
        return ""
    tok = str(conn_row.get("accessToken") or "").strip()
    ref_tok = str(conn_row.get("refreshToken") or "").strip()
    exp = int(conn_row.get("expiresAt") or 0)
    if tok and (not exp or exp > int(time.time()) + 60):
        return tok
    if not ref_tok or not client_id or not client_secret:
        return tok
    try:
        with _client(transport=transport) as cli:
            resp = cli.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": ref_tok,
                    "grant_type": "refresh_token",
                },
            )
            if resp.status_code != 200:
                return tok
            data = resp.json() or {}
            new_tok = str(data.get("access_token") or "").strip()
            if not new_tok:
                return tok
            new_exp = int(time.time()) + int(data.get("expires_in") or 3600)
            if store is not None and owner_id and hasattr(store, "upsert_remote_connection"):
                store.upsert_remote_connection(
                    owner_id=owner_id,
                    provider="gdrive",
                    access_token=new_tok,
                    refresh_token=ref_tok,
                    account_label=str(conn_row.get("accountLabel") or ""),
                    account_email=str(conn_row.get("accountEmail") or ""),
                    scope=str(conn_row.get("scope") or ""),
                    expires_at=new_exp,
                )
            return new_tok
    except httpx.HTTPError:
        return tok


def gdrive_list_files(
    *,
    access_token: str,
    folder_id: str = "",
    query: str = "",
    limit: int = 25,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Возвращает список файлов/папок из Google Drive OAuth API v3."""
    clean_tok = str(access_token or "").strip()
    if not clean_tok:
        raise RemoteSourceError("Google Drive не подключён через OAuth.", 401)
    lim = max(1, min(50, int(limit or 25)))
    q_parts = ["trashed = false"]
    clean_folder = str(folder_id or "").strip()
    if clean_folder:
        if not _GDRIVE_ID_RE.match(clean_folder):
            raise RemoteSourceError("Некорректный folder_id Google Drive.")
        q_parts.append(f"'{clean_folder}' in parents")
    clean_query = str(query or "").strip().replace("'", "\\'")[:80]
    if clean_query:
        q_parts.append(f"name contains '{clean_query}'")

    with _client(transport=transport) as cli:
        try:
            resp = cli.get(
                "https://www.googleapis.com/drive/v3/files",
                headers={"Authorization": f"Bearer {clean_tok}"},
                params={
                    "q": " and ".join(q_parts),
                    "pageSize": lim,
                    "orderBy": "folder,modifiedTime desc",
                    "fields": "files(id,name,mimeType,modifiedTime,size,webViewLink)",
                },
            )
        except httpx.HTTPError as exc:
            raise RemoteSourceError(f"Ошибка соединения с Google Drive: {exc}", 502) from exc

    if resp.status_code == 401:
        raise RemoteSourceError("Сессия Google Drive истекла — переподключите аккаунт Google.", 401)
    if resp.status_code != 200:
        raise RemoteSourceError(f"Google Drive API вернул HTTP {resp.status_code}.", 502)

    raw_files = (resp.json() or {}).get("files") or []
    items: list[dict[str, Any]] = []
    for f in raw_files:
        if not isinstance(f, dict) or not f.get("id"):
            continue
        mime = str(f.get("mimeType") or "")
        items.append(
            {
                "id": str(f["id"]),
                "name": str(f.get("name") or f["id"]),
                "mimeType": mime,
                "isFolder": mime == "application/vnd.google-apps.folder",
                "modifiedTime": str(f.get("modifiedTime") or ""),
                "size": int(f["size"]) if str(f.get("size") or "").isdigit() else 0,
                "webViewLink": str(f.get("webViewLink") or f"https://drive.google.com/file/d/{f['id']}/view"),
            }
        )
    return {"ok": True, "files": items}


def _export_ext_for_gapp(mime_or_kind: str) -> tuple[str, str, str]:
    low = (mime_or_kind or "").lower()
    if "spreadsheet" in low or low == "sheet":
        return "text/csv", ".csv", "csv"
    if "presentation" in low or low == "slides":
        return "text/plain", ".txt", "txt"
    return "text/plain", ".txt", "txt"


def gdrive_read_file(
    *,
    ref: str,
    access_token: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Читает файл или экспортирует Google Docs/Sheets/Slides (по OAuth-токену или по публичной ссылке)."""
    parsed_ref = parse_gdrive_ref(ref)
    fid = parsed_ref["id"]
    kind = parsed_ref["kind"]
    if kind == "folder":
        raise RemoteSourceError("Передана ссылка на папку — для неё используйте список файлов (gdrive_list_files).")

    clean_tok = str(access_token or "").strip()
    with _client(transport=transport) as cli:
        if clean_tok:
            try:
                meta_resp = cli.get(
                    f"https://www.googleapis.com/drive/v3/files/{quote(fid, safe='')}",
                    headers={"Authorization": f"Bearer {clean_tok}"},
                    params={"fields": "id,name,mimeType,size,webViewLink"},
                )
            except httpx.HTTPError as exc:
                raise RemoteSourceError(f"Ошибка чтения метаданных Google Drive: {exc}", 502) from exc
            if meta_resp.status_code == 401:
                raise RemoteSourceError("Сессия Google Drive истекла — переподключите аккаунт.", 401)
            if meta_resp.status_code == 404:
                raise RemoteSourceError("Файл не найден в Google Drive или нет доступа.", 404)
            if meta_resp.status_code != 200:
                raise RemoteSourceError(f"Google Drive API вернул HTTP {meta_resp.status_code}.", 502)

            meta = meta_resp.json() or {}
            orig_name = str(meta.get("name") or f"gdrive-{fid[:8]}")
            mime = str(meta.get("mimeType") or "")
            web_url = str(meta.get("webViewLink") or parsed_ref["url"])

            if mime.startswith("application/vnd.google-apps."):
                if mime == "application/vnd.google-apps.folder":
                    raise RemoteSourceError("Выбрана папка Google Drive, а не файл.")
                exp_mime, exp_ext, _ = _export_ext_for_gapp(mime)
                try:
                    dl_resp = cli.get(
                        f"https://www.googleapis.com/drive/v3/files/{quote(fid, safe='')}/export",
                        headers={"Authorization": f"Bearer {clean_tok}"},
                        params={"mimeType": exp_mime},
                    )
                except httpx.HTTPError as exc:
                    raise RemoteSourceError(f"Ошибка экспорта документа Google: {exc}", 502) from exc
                if dl_resp.status_code != 200:
                    raise RemoteSourceError(f"Не удалось экспортировать Google-документ (HTTP {dl_resp.status_code}).", 502)
                raw_bytes = dl_resp.content[:_MAX_DOWNLOAD_BYTES]
                fname = orig_name if orig_name.lower().endswith(exp_ext) else f"{orig_name}{exp_ext}"
                text, size = _truncate_utf8(raw_bytes.decode("utf-8", errors="replace"))
                return {
                    "ok": True,
                    "id": fid,
                    "name": _safe_filename(fname, f"doc-{fid[:8]}{exp_ext}"),
                    "mimeType": exp_mime,
                    "url": web_url,
                    "content": text,
                    "size": size,
                }

            try:
                dl_resp = cli.get(
                    f"https://www.googleapis.com/drive/v3/files/{quote(fid, safe='')}",
                    headers={"Authorization": f"Bearer {clean_tok}"},
                    params={"alt": "media"},
                )
            except httpx.HTTPError as exc:
                raise RemoteSourceError(f"Ошибка скачивания файла Google Drive: {exc}", 502) from exc
            if dl_resp.status_code != 200:
                raise RemoteSourceError(f"Не удалось скачать файл Google Drive (HTTP {dl_resp.status_code}).", 502)
            raw_bytes = dl_resp.content[:_MAX_DOWNLOAD_BYTES]
            if orig_name.lower().endswith(".docx") or "wordprocessingml" in mime:
                extracted = _extract_docx_text(raw_bytes)
                fname_txt = re.sub(r"\.docx$", ".txt", orig_name, flags=re.IGNORECASE)
                text, size = _truncate_utf8(extracted or "(Пустой DOCX или не удалось извлечь текст)")
                return {
                    "ok": True,
                    "id": fid,
                    "name": _safe_filename(fname_txt, f"doc-{fid[:8]}.txt"),
                    "mimeType": "text/plain",
                    "url": web_url,
                    "content": text,
                    "size": size,
                }
            if b"\x00" in raw_bytes[:2048]:
                raise RemoteSourceError("Файл является бинарным и не может быть прочитан как текст.")
            text, size = _truncate_utf8(raw_bytes.decode("utf-8", errors="replace"))
            return {
                "ok": True,
                "id": fid,
                "name": _safe_filename(orig_name, f"file-{fid[:8]}.txt"),
                "mimeType": mime or "text/plain",
                "url": web_url,
                "content": text,
                "size": size,
            }

        # Режим публичной ссылки («Доступ по ссылке») без OAuth-токена
        if kind == "doc":
            exp_url = f"https://docs.google.com/document/d/{quote(fid, safe='')}/export?format=txt"
            default_name = f"google-doc-{fid[:8]}.txt"
        elif kind == "sheet":
            exp_url = f"https://docs.google.com/spreadsheets/d/{quote(fid, safe='')}/export?format=csv"
            default_name = f"google-sheet-{fid[:8]}.csv"
        elif kind == "slides":
            exp_url = f"https://docs.google.com/presentation/d/{quote(fid, safe='')}/export?format=txt"
            default_name = f"google-slides-{fid[:8]}.txt"
        else:
            exp_url = f"https://drive.google.com/uc?export=download&id={quote(fid, safe='')}"
            default_name = f"gdrive-{fid[:8]}.txt"

        try:
            dl_resp = cli.get(exp_url)
        except httpx.HTTPError as exc:
            raise RemoteSourceError(f"Ошибка загрузки по ссылке Google Drive: {exc}", 502) from exc

        if dl_resp.status_code in {401, 403} or _looks_like_html_login(
            dl_resp.headers.get("content-type", ""),
            dl_resp.content,
        ):
            raise RemoteSourceError(
                "Файл закрыт от общего доступа. Включите в Google Диск «Доступ по ссылке» или подключите аккаунт Google Drive.",
                403,
            )
        if dl_resp.status_code != 200:
            raise RemoteSourceError(
                f"Не удалось прочитать файл Google Drive по ссылке (HTTP {dl_resp.status_code}).",
                404 if dl_resp.status_code == 404 else 502,
            )

        cd = dl_resp.headers.get("content-disposition", "")
        cd_match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)"?', cd, flags=re.IGNORECASE)
        fname = cd_match.group(1).strip() if cd_match else default_name
        raw_bytes = dl_resp.content[:_MAX_DOWNLOAD_BYTES]
        if b"\x00" in raw_bytes[:2048]:
            raise RemoteSourceError("Файл по ссылке бинарный — используйте Google Docs/Sheets/текстовый файл или .docx.")
        text, size = _truncate_utf8(raw_bytes.decode("utf-8", errors="replace"))
        return {
            "ok": True,
            "id": fid,
            "name": _safe_filename(fname, default_name),
            "mimeType": str(dl_resp.headers.get("content-type") or "text/plain"),
            "url": parsed_ref["url"],
            "content": text,
            "size": size,
        }


def gdrive_import_source(
    *,
    url_or_id: str,
    access_token: str = "",
    max_files: int = _MAX_SYNC_FILES,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Импортирует файл или папку Google Drive в список файлов проекта."""
    parsed = parse_gdrive_ref(url_or_id)
    if parsed["kind"] == "folder":
        if not str(access_token or "").strip():
            raise RemoteSourceError(
                "Для импорта всей папки Google Drive подключите Google Drive через OAuth (или вставьте прямую ссылку на документ/файл).",
                400,
            )
        listing = gdrive_list_files(
            access_token=access_token,
            folder_id=parsed["id"],
            limit=min(30, max(5, max_files * 2)),
            transport=transport,
        )
        imported: list[dict[str, Any]] = []
        for item in listing.get("files") or []:
            if len(imported) >= max_files:
                break
            if item.get("isFolder"):
                continue
            try:
                f_res = gdrive_read_file(ref=item["id"], access_token=access_token, transport=transport)
                imported.append({"name": f_res["name"], "content": f_res["content"], "size": f_res["size"]})
            except RemoteSourceError:
                continue
        if not imported:
            raise RemoteSourceError("В указанной папке Google Drive не найдено читаемых текстовых документов.")
        return {
            "ok": True,
            "source": {
                "connected": True,
                "id": parsed["id"],
                "kind": "folder",
                "url": parsed["url"],
                "syncedCount": len(imported),
                "mode": "oauth",
            },
            "files": imported,
        }

    single = gdrive_read_file(ref=url_or_id, access_token=access_token, transport=transport)
    return {
        "ok": True,
        "source": {
            "connected": True,
            "id": single["id"],
            "kind": parsed["kind"],
            "name": single["name"],
            "url": single["url"],
            "syncedCount": 1,
            "mode": "oauth" if str(access_token or "").strip() else "public_link",
        },
        "files": [{"name": single["name"], "content": single["content"], "size": single["size"]}],
    }


def _gh_headers(access_token: str = "") -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Vektor-EGE",
    }
    tok = str(access_token or "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return headers


def github_list_repos(
    *,
    access_token: str,
    query: str = "",
    limit: int = 25,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Возвращает репозитории пользователя GitHub (доступные через OAuth-токен)."""
    tok = str(access_token or "").strip()
    if not tok:
        raise RemoteSourceError("GitHub не подключён через OAuth.", 401)
    lim = max(1, min(50, int(limit or 25)))
    with _client(transport=transport) as cli:
        try:
            resp = cli.get(
                "https://api.github.com/user/repos",
                headers=_gh_headers(tok),
                params={"sort": "updated", "per_page": lim, "affiliation": "owner,collaborator,organization_member"},
            )
        except httpx.HTTPError as exc:
            raise RemoteSourceError(f"Ошибка соединения с GitHub: {exc}", 502) from exc
    if resp.status_code == 401:
        raise RemoteSourceError("Сессия GitHub истекла — переподключите аккаунт GitHub.", 401)
    if resp.status_code != 200:
        raise RemoteSourceError(f"GitHub API вернул HTTP {resp.status_code}.", 502)

    needle = str(query or "").strip().lower()
    repos: list[dict[str, Any]] = []
    for r in resp.json() or []:
        if not isinstance(r, dict) or not r.get("full_name"):
            continue
        full_name = str(r["full_name"])
        if needle and needle not in full_name.lower() and needle not in str(r.get("description") or "").lower():
            continue
        repos.append(
            {
                "id": int(r.get("id") or 0),
                "fullName": full_name,
                "private": bool(r.get("private")),
                "defaultBranch": str(r.get("default_branch") or "main"),
                "description": str(r.get("description") or "")[:140],
                "url": str(r.get("html_url") or f"https://github.com/{full_name}"),
            }
        )
    return {"ok": True, "repos": repos}


def github_list_files(
    *,
    repo_ref: str,
    path: str = "",
    branch: str = "",
    access_token: str = "",
    limit: int = 60,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Возвращает содержимое директории репозитория GitHub через Contents API."""
    parsed = parse_github_ref(repo_ref, branch=branch, subpath=path)
    owner = parsed["owner"]
    repo = parsed["repo"]
    eff_path = parsed["subpath"]
    eff_branch = parsed["branch"]
    api_path = quote(eff_path, safe="/") if eff_path else ""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{api_path}".rstrip("/")
    params = {"ref": eff_branch} if eff_branch else {}

    with _client(transport=transport) as cli:
        try:
            resp = cli.get(url, headers=_gh_headers(access_token), params=params)
        except httpx.HTTPError as exc:
            raise RemoteSourceError(f"Ошибка запроса к GitHub API: {exc}", 502) from exc

    if resp.status_code == 404:
        raise RemoteSourceError("Репозиторий или путь в GitHub не найден (или репозиторий приватный без OAuth).", 404)
    if resp.status_code in {401, 403}:
        raise RemoteSourceError("Нет доступа к репозиторию GitHub — подключите GitHub через OAuth.", 403)
    if resp.status_code != 200:
        raise RemoteSourceError(f"GitHub API вернул HTTP {resp.status_code}.", 502)

    data = resp.json()
    entries_raw = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    lim = max(1, min(100, int(limit or 60)))
    items: list[dict[str, Any]] = []
    for entry in entries_raw[:lim]:
        if not isinstance(entry, dict):
            continue
        items.append(
            {
                "name": str(entry.get("name") or ""),
                "path": str(entry.get("path") or ""),
                "type": str(entry.get("type") or "file"),
                "size": int(entry.get("size") or 0),
                "url": str(entry.get("html_url") or ""),
            }
        )
    return {
        "ok": True,
        "repo": parsed["fullName"],
        "branch": eff_branch,
        "path": eff_path,
        "items": items,
    }


def github_read_file(
    *,
    repo_ref: str,
    path: str = "",
    branch: str = "",
    access_token: str = "",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Читает текстовый файл из репозитория GitHub."""
    parsed = parse_github_ref(repo_ref, branch=branch, subpath=path)
    owner = parsed["owner"]
    repo = parsed["repo"]
    eff_path = parsed["subpath"]
    if not eff_path:
        raise RemoteSourceError("Укажите путь к файлу в репозитории GitHub.")
    eff_branch = parsed["branch"]
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{quote(eff_path, safe='/')}"
    params = {"ref": eff_branch} if eff_branch else {}

    with _client(transport=transport) as cli:
        try:
            resp = cli.get(url, headers=_gh_headers(access_token), params=params)
        except httpx.HTTPError as exc:
            raise RemoteSourceError(f"Ошибка чтения файла GitHub: {exc}", 502) from exc

    if resp.status_code == 404:
        raise RemoteSourceError(f"Файл «{eff_path}» не найден в {parsed['fullName']}.", 404)
    if resp.status_code in {401, 403}:
        raise RemoteSourceError("Нет доступа к файлу GitHub — подключите GitHub через OAuth.", 403)
    if resp.status_code != 200:
        raise RemoteSourceError(f"GitHub API вернул HTTP {resp.status_code}.", 502)

    data = resp.json() or {}
    if isinstance(data, list) or data.get("type") == "dir":
        raise RemoteSourceError(f"«{eff_path}» является директорией, а не файлом.")

    raw_bytes = b""
    b64_content = str(data.get("content") or "")
    encoding = str(data.get("encoding") or "").lower()
    if encoding == "base64" and b64_content:
        try:
            raw_bytes = base64.b64decode(b64_content, validate=False)
        except Exception:
            raw_bytes = b""
    if not raw_bytes and data.get("download_url"):
        dl_url = str(data["download_url"])
        dl_parsed = urlparse(dl_url)
        if dl_parsed.hostname in {"raw.githubusercontent.com", "api.github.com"}:
            with _client(transport=transport) as cli:
                dl_resp = cli.get(dl_url, headers=_gh_headers(access_token))
                if dl_resp.status_code == 200:
                    raw_bytes = dl_resp.content[:_MAX_DOWNLOAD_BYTES]

    if b"\x00" in raw_bytes[:2048]:
        raise RemoteSourceError(f"Файл «{eff_path}» является бинарным и пропущен.")

    text, size = _truncate_utf8(raw_bytes.decode("utf-8", errors="replace"))
    return {
        "ok": True,
        "repo": parsed["fullName"],
        "branch": eff_branch,
        "path": str(data.get("path") or eff_path),
        "name": _safe_filename(str(data.get("path") or eff_path), "file.txt"),
        "url": str(data.get("html_url") or f"https://github.com/{owner}/{repo}/blob/{eff_branch or 'main'}/{eff_path}"),
        "content": text,
        "size": size,
    }


def _is_candidate_repo_file(rel_path: str, size: int) -> bool:
    if size > 200_000 or not rel_path:
        return False
    parts = [p for p in rel_path.split("/") if p]
    if any(seg in _SKIP_DIR_SEGMENTS or seg.startswith(".") for seg in parts[:-1]):
        return False
    fname = parts[-1]
    if fname in _SKIP_FILES:
        return False
    low = fname.lower()
    if low in {"readme", "readme.md", "dockerfile", "makefile", "license"}:
        return True
    return any(low.endswith(ext) for ext in _TEXT_EXTS)


def _repo_file_priority(rel_path: str) -> tuple[int, int, str]:
    low = rel_path.lower()
    if low in {"readme.md", "readme"}:
        return (0, 0, low)
    if low.endswith(".md"):
        return (1, rel_path.count("/"), low)
    if any(low.endswith(ext) for ext in (".py", ".sql", ".js", ".ts", ".rs", ".go")):
        return (2, rel_path.count("/"), low)
    return (3, rel_path.count("/"), low)


def github_import_repo(
    *,
    repo_ref: str,
    branch: str = "",
    subpath: str = "",
    access_token: str = "",
    max_files: int = _MAX_SYNC_FILES,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Импортирует README и ключевые исходники/материалы из репозитория GitHub."""
    parsed = parse_github_ref(repo_ref, branch=branch, subpath=subpath)
    owner = parsed["owner"]
    repo = parsed["repo"]
    eff_branch = parsed["branch"]
    eff_subpath = parsed["subpath"]

    if parsed["kind"] == "file" and eff_subpath:
        single = github_read_file(
            repo_ref=parsed["fullName"],
            path=eff_subpath,
            branch=eff_branch,
            access_token=access_token,
            transport=transport,
        )
        return {
            "ok": True,
            "source": {
                "connected": True,
                "repo": parsed["fullName"],
                "branch": eff_branch or "main",
                "subpath": eff_subpath,
                "url": parsed["url"],
                "syncedCount": 1,
                "mode": "oauth" if str(access_token or "").strip() else "public",
            },
            "files": [{"name": single["name"], "content": single["content"], "size": single["size"]}],
        }

    headers = _gh_headers(access_token)
    with _client(transport=transport) as cli:
        try:
            meta_resp = cli.get(f"https://api.github.com/repos/{owner}/{repo}", headers=headers)
        except httpx.HTTPError as exc:
            raise RemoteSourceError(f"Ошибка подключения к GitHub: {exc}", 502) from exc

        if meta_resp.status_code == 404:
            raise RemoteSourceError(
                "Репозиторий GitHub не найден (если он приватный — подключите аккаунт GitHub через OAuth).",
                404,
            )
        if meta_resp.status_code in {401, 403}:
            raise RemoteSourceError("Нет доступа к репозиторию GitHub — подключите GitHub через OAuth.", 403)
        if meta_resp.status_code != 200:
            raise RemoteSourceError(f"GitHub API вернул HTTP {meta_resp.status_code}.", 502)

        meta = meta_resp.json() or {}
        if not eff_branch:
            eff_branch = str(meta.get("default_branch") or "main")

        tree_items: list[dict[str, Any]] = []
        try:
            tree_resp = cli.get(
                f"https://api.github.com/repos/{owner}/{repo}/git/trees/{quote(eff_branch, safe='')}",
                headers=headers,
                params={"recursive": "1"},
            )
            if tree_resp.status_code == 200:
                tree_items = [
                    it
                    for it in ((tree_resp.json() or {}).get("tree") or [])
                    if isinstance(it, dict) and it.get("type") == "blob"
                ]
        except httpx.HTTPError:
            tree_items = []

    sub_prefix = f"{eff_subpath}/" if eff_subpath else ""
    candidates: list[str] = []
    for item in tree_items:
        p = str(item.get("path") or "").strip("/")
        sz = int(item.get("size") or 0)
        if sub_prefix and not (p == eff_subpath or p.startswith(sub_prefix)):
            continue
        if _is_candidate_repo_file(p, sz):
            candidates.append(p)

    candidates.sort(key=_repo_file_priority)
    selected_paths = candidates[: max(1, min(15, int(max_files or _MAX_SYNC_FILES)))]

    imported: list[dict[str, Any]] = []
    for rel_p in selected_paths:
        try:
            f_res = github_read_file(
                repo_ref=parsed["fullName"],
                path=rel_p,
                branch=eff_branch,
                access_token=access_token,
                transport=transport,
            )
            imported.append({"name": f_res["name"], "content": f_res["content"], "size": f_res["size"]})
        except RemoteSourceError:
            continue

    if not imported and not eff_subpath:
        # Fallback на корень Contents API, если git/trees пуст или недоступен
        listing = github_list_files(
            repo_ref=parsed["fullName"],
            path="",
            branch=eff_branch,
            access_token=access_token,
            limit=max_files,
            transport=transport,
        )
        for item in listing.get("items") or []:
            if len(imported) >= max_files:
                break
            if item.get("type") != "file":
                continue
            p = str(item.get("path") or "")
            if not _is_candidate_repo_file(p, int(item.get("size") or 0)):
                continue
            try:
                f_res = github_read_file(
                    repo_ref=parsed["fullName"],
                    path=p,
                    branch=eff_branch,
                    access_token=access_token,
                    transport=transport,
                )
                imported.append({"name": f_res["name"], "content": f_res["content"], "size": f_res["size"]})
            except RemoteSourceError:
                continue

    if not imported:
        raise RemoteSourceError("В репозитории не найдено подходящих текстовых или кодовых файлов для импорта.")

    return {
        "ok": True,
        "source": {
            "connected": True,
            "repo": parsed["fullName"],
            "branch": eff_branch,
            "subpath": eff_subpath,
            "url": parsed["url"],
            "syncedCount": len(imported),
            "mode": "oauth" if str(access_token or "").strip() else "public",
        },
        "files": imported,
    }
