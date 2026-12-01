"""Общесистемный гибридный RAG-поиск на Rust-движке LanceDB (BM25 + стемминг + опечатки + векторы)."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
import re
import threading
import time
from typing import Any

import lancedb
from lancedb.index import FTS
from lancedb.query import MatchQuery, MultiMatchQuery
from lancedb.rerankers import RRFReranker
import psycopg
from psycopg.rows import dict_row
import pyarrow as pa

from .. import fast_json as json
from ..html_sanitize import strip_html_to_text

from .chunk_uploads import _write_json_atomic
from .store import TeacherAgentStore

SEARCH_BACKEND_NAME = "lancedb-rust"
_TABLE_NAME = "rag_docs"
_META_FILE = "index_meta.json"
_VECTORS_FILE = "vectors_cache.json"

_STOP_WORDS = frozenset({
    "найди", "найти", "покажи", "показать", "поищи", "ищи", "поиск", "пожалуйста",
    "мне", "нам", "по", "в", "во", "на", "из", "для", "за", "при", "под", "над",
    "все", "всё", "вся", "весь", "какие", "какой", "какая", "какое", "есть", "ли",
    "про", "о", "об", "и", "а", "но", "или", "с", "со", "к", "ко", "у", "от", "до",
    "это", "как", "где", "что", "чем", "кого", "чего", "нужно", "нужны", "хочу",
    "система", "системе", "систему", "платформа", "платформе", "умный",
})

_STEP_KIND_MAP = {
    "homework": ("homework", "ДЗ"),
    "code": ("code", "Код"),
    "test": ("task", "Тест"),
    "practice": ("task", "Практика"),
    "quiz": ("task", "Практика"),
    "theory": ("theory", "Теория"),
}

_KIND_ORDER_LABELS = {
    "course": "курсы",
    "homework": "ДЗ",
    "code": "задачи с кодом",
    "task": "задачи и тесты",
    "theory": "теория",
    "material": "методички",
    "tutor": "преподаватели",
    "schedule": "расписание",
    "presentation": "презентации",
    "draft": "черновики",
    "publication": "публикации",
}

_CLEAN_MD_RE = re.compile(r"```[\s\S]*?```|!\[[^\]]*\]\([^)]+\)|\{/?(?:c|bg)(?::[a-z]+)?\}|\+\+|~~|\*\*|__|`")
_FILE_TAG_RE = re.compile(r"\[file:([^|\]]+)(?:\|[^\]]+)?\]\([^)]+\)")
_LINK_TAG_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_TOKEN_RE = re.compile(r"[a-zа-яё0-9-]+", re.IGNORECASE)

_INDEX_LOCK = threading.RLock()
_INDEX_CACHE: dict[str, "LanceRagIndex"] = {}


def _norm_ru(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").lower().replace("ё", "е")).strip()


def _clean_snippet(text: str, max_len: int = 160) -> str:
    s = strip_html_to_text(str(text or ""))
    s = _FILE_TAG_RE.sub(r"Файл: \1", s)
    s = _LINK_TAG_RE.sub(r"\1", s)
    s = _CLEAN_MD_RE.sub(" ", s)
    s = re.sub(r"[#>*]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        return s[: max_len - 1].rstrip() + "…"
    return s


def _build_fts_query(query: str) -> str:
    tokens = _TOKEN_RE.findall(_norm_ru(query))
    filtered = [tok.strip("-") for tok in tokens if tok.strip("-") and tok.strip("-") not in _STOP_WORDS]
    if filtered:
        return " ".join(filtered)
    return _norm_ru(query)


def _detect_intent_kinds(query: str) -> set[str]:
    q = str(query or "").lower().replace("ё", "е")
    boosted: set[str] = set()
    if any(k in q for k in ("задач", "задан", "дз", "домашн", "практ", "тест", "код", "упражн", "прим")):
        boosted.update({"task", "code", "homework", "material"})
    if any(k in q for k in ("распис", "пар", "аудитор", "когда", "заняти")):
        boosted.add("schedule")
    if any(k in q for k in ("презент", "слайд", "pptx")):
        boosted.add("presentation")
    if any(k in q for k in ("преподав", "репетитор", "автор", "профессор", "доцент")):
        boosted.update({"tutor", "course"})
    if "курс" in q:
        boosted.add("course")
    return boosted


def _load_main_db_context(main_database_url: str | None) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Читает имена владельцев (oltp.users) и опубликованных преподавателей (oltp.tutors) из PostgreSQL."""
    owners_map: dict[str, str] = {}
    tutors_rows: list[dict[str, Any]] = []
    dsn = str(main_database_url or "").strip()
    if not dsn:
        return owners_map, tutors_rows
    try:
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=3) as conn:
            has_users = conn.execute("SELECT to_regclass('oltp.users') AS reg").fetchone()["reg"]
            if has_users:
                for u in conn.execute("SELECT id, username, display_name FROM oltp.users").fetchall():
                    uid = str(u["id"])
                    disp = str(u["display_name"] or u["username"] or "").strip()
                    if disp:
                        owners_map[uid] = disp
                        owners_map[f"user:{uid}"] = disp
            has_tutors = conn.execute("SELECT to_regclass('oltp.tutors') AS reg").fetchone()["reg"]
            if has_tutors:
                has_pub = conn.execute(
                    """
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'oltp' AND table_name = 'tutors' AND column_name = 'is_published'
                    LIMIT 1
                    """
                ).fetchone()
                where_pub = "WHERE is_published = TRUE" if has_pub else ""
                for t in conn.execute(f"SELECT * FROM oltp.tutors {where_pub} LIMIT 200").fetchall():
                    tutors_rows.append(dict(t))
    except psycopg.Error:
        return owners_map, tutors_rows
    return owners_map, tutors_rows


def _make_doc(
    *,
    doc_id: str,
    kind: str,
    kind_label: str,
    title: str,
    source: str,
    tags: str,
    body: str,
    snippet: str,
    course_id: str,
    topic_id: str,
    tab: str,
    download_url: str,
    owner_id: str,
    is_published: bool,
) -> dict[str, Any]:
    embed_text = f"{kind_label}: {title}. {source}. {snippet}"
    title_raw = _norm_ru(f"{title} {tags}")
    search_text = _norm_ru(f"{title} {source} {tags} {body}")
    c_hash = hashlib.sha256(f"{kind_label}|{title}|{source}|{tags}|{body}".encode("utf-8", errors="ignore")).hexdigest()[:16]
    return {
        "id": doc_id,
        "kind": kind,
        "kindLabel": kind_label,
        "title": title,
        "source": source,
        "tags": tags,
        "body": body,
        "snippet": snippet,
        "courseId": course_id,
        "topicId": topic_id,
        "tab": tab,
        "downloadUrl": download_url,
        "owner_id": str(owner_id or ""),
        "is_published": bool(is_published),
        "content_hash": c_hash,
        "title_raw": title_raw or _norm_ru(title),
        "search_text": search_text or _norm_ru(title),
        "embed_text": embed_text,
    }


def _compute_corpus_signature(store: TeacherAgentStore, main_database_url: str | None) -> str:
    """Быстро проверяет, изменился ли корпус данных, без полной пересборки индекса."""
    with store.connection() as conn:
        c_stat = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(updated_at), '') AS mx, COALESCE(SUM(is_published), 0) AS sp, COALESCE(SUM(LENGTH(template_steps_json)), 0) AS sl FROM ta_courses"
        ).fetchone()
        m_stat = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(id), '') AS mx, COALESCE(SUM(LENGTH(content_md)), 0) AS sl FROM ta_materials WHERE is_injection_doc = 0"
        ).fetchone()
        s_stat = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(id), '') AS mx FROM ta_schedule WHERE status != 'cancelled'"
        ).fetchone()
        p_stat = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(created_at), '') AS mx FROM ta_presentations"
        ).fetchone()
        d_stat = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(updated_at), '') AS mx FROM ta_drafts"
        ).fetchone()
        pb_stat = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(published_at), '') AS mx FROM ta_publications"
        ).fetchone()

    main_sig = "none"
    eff_url = str(main_database_url or store.database_url or "").strip()
    if eff_url:
        try:
            with psycopg.connect(eff_url, row_factory=dict_row, connect_timeout=2) as mconn:
                u_cnt = 0
                t_cnt = 0
                t_mx = ""
                if mconn.execute("SELECT to_regclass('oltp.users') AS reg").fetchone()["reg"]:
                    u_cnt = int(mconn.execute("SELECT COUNT(*) AS cnt FROM oltp.users").fetchone()["cnt"] or 0)
                if mconn.execute("SELECT to_regclass('oltp.tutors') AS reg").fetchone()["reg"]:
                    tr = mconn.execute("SELECT COUNT(*) AS cnt, COALESCE(MAX(updated_at)::text, '') AS mx FROM oltp.tutors").fetchone()
                    t_cnt = int(tr["cnt"] or 0)
                    t_mx = str(tr["mx"] or "")
                main_sig = f"pg:{u_cnt}:{t_cnt}:{t_mx}"
        except psycopg.Error:
            main_sig = "pg_err"

    raw = "|".join([
        str(tuple(c_stat.values())),
        str(tuple(m_stat.values())),
        str(tuple(s_stat.values())),
        str(tuple(p_stat.values())),
        str(tuple(d_stat.values())),
        str(tuple(pb_stat.values())),
        main_sig,
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def collect_all_system_rag_docs(
    *,
    store: TeacherAgentStore,
    main_database_url: str | None = None,
) -> list[dict[str, Any]]:
    """Собирает полный корпус документов по всей системе с атрибутами доступа (owner_id, is_published)."""
    eff_url = str(main_database_url or store.database_url or "").strip() or None
    owners_map, tutors_rows = _load_main_db_context(eff_url)
    docs: list[dict[str, Any]] = []
    courses_list: list[dict[str, Any]] = []

    with store.connection() as conn:
        for r in conn.execute("SELECT * FROM ta_courses ORDER BY updated_at DESC, id ASC").fetchall():
            courses_list.append(store._row_to_course(r))

        m_rows = conn.execute(
            """
            SELECT m.*, c.title AS course_title, c.owner_id AS course_owner_id,
                   c.subject AS course_subject, c.is_published AS course_published
            FROM ta_materials m
            JOIN ta_courses c ON c.id = m.course_id
            WHERE m.is_injection_doc = 0
            ORDER BY m.priority DESC, m.id ASC
            """
        ).fetchall()

        sched_rows = conn.execute(
            """
            SELECT s.*, c.title AS course_title, c.owner_id AS course_owner_id
            FROM ta_schedule s
            JOIN ta_courses c ON c.id = s.course_id
            WHERE s.status != 'cancelled'
            ORDER BY s.date_iso ASC, s.start_time ASC
            """
        ).fetchall()

        pres_rows = conn.execute(
            """
            SELECT p.*, c.title AS course_title, c.owner_id AS course_owner_id, c.is_published AS course_published
            FROM ta_presentations p
            LEFT JOIN ta_courses c ON c.id = p.course_id
            ORDER BY p.created_at DESC
            """
        ).fetchall()

        draft_rows = conn.execute(
            """
            SELECT d.*, c.title AS course_title, c.owner_id AS course_owner_id
            FROM ta_drafts d
            JOIN ta_courses c ON c.id = d.course_id
            ORDER BY d.updated_at DESC
            """
        ).fetchall()

        pub_rows = conn.execute(
            """
            SELECT p.*, c.title AS course_title
            FROM ta_publications p
            LEFT JOIN ta_courses c ON c.id = p.course_id
            ORDER BY p.published_at DESC
            """
        ).fetchall()

    # 1. Курсы и шаги (теория, практика, тесты, код, ДЗ)
    for c in courses_list:
        cid = str(c["id"])
        c_title = str(c.get("title") or "Курс").strip()
        c_owner = str(c.get("ownerId") or "")
        c_pub = bool(c.get("isPublished", True))
        author = owners_map.get(c_owner) or owners_map.get(c_owner.removeprefix("user:")) or ""
        tags = f"{c.get('subject') or ''} {c.get('categoryPath') or ''} {' '.join(c.get('groups') or [])} {author}".strip()
        template_steps = c.get("templateSteps") or []
        course_body = str(c.get("description") or "")
        if c_owner == "platform" and template_steps:
            module_names = list(dict.fromkeys(str(st.get("module") or "").strip() for st in template_steps if str(st.get("module") or "").strip()))
            topic_names = list(dict.fromkeys(str(st.get("topicTitle") or "").strip() for st in template_steps if str(st.get("topicTitle") or "").strip()))
            extra = "\n".join(x for x in [" · ".join(module_names), " · ".join(topic_names)] if x)
            if extra:
                course_body = f"{course_body}\n{extra}".strip()
        docs.append(
            _make_doc(
                doc_id=f"course:{cid}",
                kind="course",
                kind_label="Курс",
                title=c_title,
                source=" · ".join(x for x in [c.get("subject") or "Курс", author] if x),
                tags=tags,
                body=course_body,
                snippet=_clean_snippet(c.get("description") or c.get("categoryPath") or f"Курс «{c_title}»"),
                course_id=cid,
                topic_id="",
                tab="structure",
                download_url="",
                owner_id=c_owner,
                is_published=c_pub,
            )
        )
        if c_owner == "platform":
            continue

        for idx, st in enumerate(template_steps):
            if not isinstance(st, dict):
                continue
            raw_k = str(st.get("kind") or "theory").strip().lower()
            if str(st.get("qtype") or "").strip().lower() == "code":
                raw_k = "code"
            norm_kind, kind_lbl = _STEP_KIND_MAP.get(raw_k, ("theory", "Материал"))
            st_title = str(st.get("title") or st.get("badge") or f"Шаг {idx + 1}").strip()
            topic_title = str(st.get("topicTitle") or "").strip()
            mod_title = str(st.get("module") or "").strip()
            blocks_txt = " ".join(
                str(b.get("text") or "") + " " + " ".join(str(x) for x in (b.get("items") or []))
                for b in (st.get("blocks") or [])
                if isinstance(b, dict)
            )
            opts_txt = " ".join(str(o) for o in (st.get("options") or []))
            body_txt = " ".join(
                str(x)
                for x in (
                    st.get("prompt") or "",
                    st.get("contentMd") or "",
                    blocks_txt,
                    opts_txt,
                    st.get("rubricText") or "",
                    st.get("explain") or "",
                )
                if str(x).strip()
            )
            src_parts = [c_title]
            if mod_title:
                src_parts.append(mod_title)
            if topic_title:
                src_parts.append(topic_title)
            if author:
                src_parts.append(author)
            docs.append(
                _make_doc(
                    doc_id=f"step:{cid}:{st.get('id') or idx}",
                    kind=norm_kind,
                    kind_label=kind_lbl,
                    title=st_title,
                    source=" · ".join(src_parts),
                    tags=f"{c_title} {c.get('subject') or ''} {topic_title} {mod_title} {author} {st.get('badge') or ''} {st.get('deliverableFormat') or ''}",
                    body=body_txt,
                    snippet=_clean_snippet(st.get("prompt") or st.get("contentMd") or blocks_txt or st_title),
                    course_id=cid,
                    topic_id=str(st.get("topicId") or ""),
                    tab="structure",
                    download_url="",
                    owner_id=c_owner,
                    is_published=c_pub,
                )
            )

    # 2. Методические материалы
    for mr in m_rows:
        m = store._row_to_material(mr)
        c_owner = str(mr["course_owner_id"] or "")
        author = owners_map.get(c_owner) or owners_map.get(c_owner.removeprefix("user:")) or ""
        docs.append(
            _make_doc(
                doc_id=f"material:{m['id']}",
                kind="material",
                kind_label="Методичка",
                title=m["title"],
                source=" · ".join(x for x in [mr["course_title"] or "", m["section"], m["docTitle"], author] if x),
                tags=f"{mr['course_title'] or ''} {mr['course_subject'] or ''} {m['docTitle']} {m['section']} {author} {m['deliverableFormat']}",
                body=m["contentMd"],
                snippet=_clean_snippet(m["contentMd"] or m["docTitle"]),
                course_id=m["courseId"],
                topic_id="",
                tab="materials",
                download_url="",
                owner_id=c_owner,
                is_published=bool(mr["course_published"]),
            )
        )

    # 3. Расписание (только для владельца)
    for sr in sched_rows:
        s_title = f"{sr['course_title'] or 'Пара'} — {sr['topic']} ({sr['group_name']})"
        s_meta = f"{sr['date_iso']} {sr['start_time']}–{sr['end_time']} · {sr['room']}"
        docs.append(
            _make_doc(
                doc_id=f"sched:{sr['id']}",
                kind="schedule",
                kind_label="Расписание",
                title=s_title,
                source=f"Расписание · {sr['group_name']}",
                tags=f"{sr['course_title'] or ''} {sr['group_name']} {sr['kind']} {sr['room']}",
                body=f"{sr['topic']} {s_meta}",
                snippet=_clean_snippet(s_meta),
                course_id=str(sr["course_id"] or ""),
                topic_id="",
                tab="",
                download_url="",
                owner_id=str(sr["course_owner_id"] or ""),
                is_published=False,
            )
        )

    # 4. Презентации PPTX
    for pr in pres_rows:
        docs.append(
            _make_doc(
                doc_id=f"pptx:{pr['id']}",
                kind="presentation",
                kind_label="Презентация",
                title=str(pr["topic"] or pr["filename"]),
                source=" · ".join(x for x in [pr["course_title"] or "Презентация PPTX", pr["group_name"]] if x),
                tags=f"{pr['course_title'] or ''} {pr['group_name']} презентация pptx",
                body=str(pr["slides_json"] or ""),
                snippet=_clean_snippet(f"Файл: {pr['filename']} · Группа: {pr['group_name']}"),
                course_id=str(pr["course_id"] or ""),
                topic_id="",
                tab="",
                download_url=f"/api/teacher-agent/presentations/{pr['id']}/download",
                owner_id=str(pr["course_owner_id"] or ""),
                is_published=bool(pr["course_published"]),
            )
        )

    # 5. Черновики и публикации (личные)
    for dr in draft_rows:
        docs.append(
            _make_doc(
                doc_id=f"draft:{dr['id']}",
                kind="draft",
                kind_label="Черновик",
                title=str(dr["title"] or "Черновик"),
                source=f"Черновик · {dr['course_title'] or dr['group_name']}",
                tags=f"{dr['course_title'] or ''} {dr['group_name']} {dr['kind']}",
                body=str(dr["content_md"] or ""),
                snippet=_clean_snippet(dr["content_md"] or dr["title"]),
                course_id=str(dr["course_id"] or ""),
                topic_id="",
                tab="",
                download_url="",
                owner_id=str(dr["course_owner_id"] or ""),
                is_published=False,
            )
        )

    for pb in pub_rows:
        docs.append(
            _make_doc(
                doc_id=f"pub:{pb['id']}",
                kind="publication",
                kind_label="Публикация",
                title=str(pb["title"] or "Публикация"),
                source=f"Публикация · {pb['group_name']}",
                tags=f"{pb['course_title'] or ''} {pb['group_name']} {pb['kind']}",
                body=str(pb["content_md"] or ""),
                snippet=_clean_snippet(pb["content_md"] or pb["title"]),
                course_id=str(pb["course_id"] or ""),
                topic_id="",
                tab="",
                download_url="",
                owner_id=str(pb["owner_id"] or ""),
                is_published=False,
            )
        )

    # 6. Опубликованные преподаватели платформы (admin_tutors)
    for t in tutors_rows:
        full_name = str(t.get("full_name") or "").strip()
        subj = str(t.get("subject") or "").strip()
        if not full_name:
            continue
        subj_val = t.get("subjects_json") or ""
        exam_val = t.get("exams_json") or ""
        subj_txt = " ".join(str(x) for x in subj_val) if isinstance(subj_val, list) else str(subj_val)
        exam_txt = " ".join(str(x) for x in exam_val) if isinstance(exam_val, list) else str(exam_val)
        skills = f"{subj_txt} {exam_txt} {t.get('custom_skills') or ''}"
        bio_full = " ".join(
            str(x) for x in (t.get("headline") or "", t.get("bio") or "", t.get("education") or "") if str(x).strip()
        )
        docs.append(
            _make_doc(
                doc_id=f"tutor:{t.get('id')}",
                kind="tutor",
                kind_label="Преподаватель",
                title=full_name,
                source=" · ".join(x for x in [subj, str(t.get("city") or "").strip()] if x) or "Каталог преподавателей",
                tags=f"{full_name} {subj} {skills} {t.get('city') or ''}",
                body=bio_full,
                snippet=_clean_snippet(t.get("headline") or t.get("bio") or f"{subj} · {t.get('city') or ''}"),
                course_id="",
                topic_id="",
                tab="",
                download_url="",
                owner_id="",
                is_published=True,
            )
        )

    return docs


def collect_system_rag_chunks(
    *,
    store: TeacherAgentStore,
    owner_id: str,
    main_database_url: str | None = None,
) -> list[dict[str, Any]]:
    """Обратно-совместимый сборщик доступных пользователю документов."""
    all_docs = collect_all_system_rag_docs(store=store, main_database_url=main_database_url)
    return [d for d in all_docs if d["is_published"] or d["owner_id"] == owner_id]


class LanceRagIndex:
    """Персистентный встроенный индекс LanceDB (Rust BM25 FTS + опечатки + кешированные векторы)."""

    def __init__(self, index_dir: Path) -> None:
        self.index_dir = Path(index_dir)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.meta_path = self.index_dir / _META_FILE
        self.vectors_path = self.index_dir / _VECTORS_FILE
        self._lock = threading.RLock()
        self._db = lancedb.connect(str(self.index_dir))
        self._table = self._db.open_table(_TABLE_NAME) if _TABLE_NAME in self._db.list_tables().tables else None
        meta = self._load_json(self.meta_path)
        self._corpus_sig = str(meta.get("corpus_sig") or "")
        self._has_vectors = bool(meta.get("has_vectors") or False)
        self._vector_dim = int(meta.get("vector_dim") or 0)
        self._embeddings_model = str(meta.get("embeddings_model") or "")
        self._vectors_cache: dict[str, list[float]] = self._load_vectors_cache()

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _load_vectors_cache(self) -> dict[str, list[float]]:
        raw = self._load_json(self.vectors_path)
        vecs = raw.get("vectors")
        return vecs if isinstance(vecs, dict) else {}

    def _save_meta(self) -> None:
        _write_json_atomic(
            self.meta_path,
            {
                "corpus_sig": self._corpus_sig,
                "has_vectors": self._has_vectors,
                "vector_dim": self._vector_dim,
                "embeddings_model": self._embeddings_model,
            },
        )

    def _save_vectors_cache(self) -> None:
        _write_json_atomic(
            self.vectors_path,
            {
                "embeddings_model": self._embeddings_model,
                "vector_dim": self._vector_dim,
                "vectors": self._vectors_cache,
            },
        )

    def _build_arrow_table(self, docs: list[dict[str, Any]]) -> tuple[pa.Table, bool, int]:
        vec_dim = self._vector_dim
        if vec_dim <= 0:
            for d in docs:
                v = self._vectors_cache.get(d["content_hash"])
                if isinstance(v, list) and v:
                    vec_dim = len(v)
                    break

        has_vec_flags: list[bool] = []
        vec_values: list[list[float]] = []
        any_vec = False
        if vec_dim > 0:
            zero_vec = [0.0] * vec_dim
            for d in docs:
                v = self._vectors_cache.get(d["content_hash"])
                if isinstance(v, list) and len(v) == vec_dim:
                    has_vec_flags.append(True)
                    vec_values.append([float(x) for x in v])
                    any_vec = True
                else:
                    has_vec_flags.append(False)
                    vec_values.append(zero_vec)
        else:
            has_vec_flags = [False] * len(docs)

        cols: dict[str, pa.Array] = {
            "id": pa.array([d["id"] for d in docs], type=pa.string()),
            "kind": pa.array([d["kind"] for d in docs], type=pa.string()),
            "kindLabel": pa.array([d["kindLabel"] for d in docs], type=pa.string()),
            "title": pa.array([d["title"] for d in docs], type=pa.string()),
            "source": pa.array([d["source"] for d in docs], type=pa.string()),
            "tags": pa.array([d["tags"] for d in docs], type=pa.string()),
            "body": pa.array([d["body"] for d in docs], type=pa.string()),
            "snippet": pa.array([d["snippet"] for d in docs], type=pa.string()),
            "courseId": pa.array([d["courseId"] for d in docs], type=pa.string()),
            "topicId": pa.array([d["topicId"] for d in docs], type=pa.string()),
            "tab": pa.array([d["tab"] for d in docs], type=pa.string()),
            "downloadUrl": pa.array([d["downloadUrl"] for d in docs], type=pa.string()),
            "owner_id": pa.array([d["owner_id"] for d in docs], type=pa.string()),
            "is_published": pa.array([bool(d["is_published"]) for d in docs], type=pa.bool_()),
            "content_hash": pa.array([d["content_hash"] for d in docs], type=pa.string()),
            "title_raw": pa.array([d["title_raw"] for d in docs], type=pa.string()),
            "search_text": pa.array([d["search_text"] for d in docs], type=pa.string()),
            "embed_text": pa.array([d["embed_text"] for d in docs], type=pa.string()),
            "has_vector": pa.array(has_vec_flags, type=pa.bool_()),
        }
        if any_vec and vec_dim > 0:
            cols["vector"] = pa.array(vec_values, type=pa.list_(pa.float32(), vec_dim))
        else:
            vec_dim = 0
            any_vec = False
        return pa.table(cols), any_vec, vec_dim

    def _rebuild_table(self, docs: list[dict[str, Any]], sig: str) -> None:
        if not docs:
            if _TABLE_NAME in self._db.list_tables().tables:
                self._db.drop_table(_TABLE_NAME)
            self._table = None
            self._has_vectors = False
            self._corpus_sig = sig
            self._save_meta()
            return

        arrow_tbl, any_vec, vec_dim = self._build_arrow_table(docs)
        tbl = self._db.create_table(_TABLE_NAME, data=arrow_tbl, mode="overwrite")

        ru_fts = FTS(
            language="Russian",
            stem=True,
            remove_stop_words=True,
            ascii_folding=False,
            with_position=False,
        )
        raw_fts = FTS(
            language="Russian",
            stem=False,
            remove_stop_words=False,
            ascii_folding=False,
            with_position=False,
        )
        tbl.create_index("title", config=ru_fts, replace=True)
        tbl.create_index("tags", config=ru_fts, replace=True)
        tbl.create_index("search_text", config=ru_fts, replace=True)
        tbl.create_index("title_raw", config=raw_fts, replace=True)

        self._table = tbl
        self._has_vectors = any_vec
        self._vector_dim = vec_dim
        self._corpus_sig = sig
        self._save_meta()

    def ensure_synced(self, store: TeacherAgentStore, main_database_url: str | None) -> int:
        with self._lock:
            sig = _compute_corpus_signature(store, main_database_url)
            if sig == self._corpus_sig and (self._table is not None or self._corpus_sig != ""):
                if self._table is not None:
                    return 0
            docs = collect_all_system_rag_docs(store=store, main_database_url=main_database_url)
            self._rebuild_table(docs, sig)
            return len(docs)

    @staticmethod
    def _acl_where(owner_id: str) -> str:
        safe = str(owner_id or "").replace("'", "''")
        return f"is_published = true OR owner_id = '{safe}'"

    def count_accessible(self, owner_id: str) -> int:
        with self._lock:
            if self._table is None:
                return 0
            return int(self._table.count_rows(self._acl_where(owner_id)))

    def missing_vector_docs(self, owner_id: str, model: str, max_docs: int = 128) -> list[dict[str, str]]:
        with self._lock:
            if self._table is None:
                return []
            if model and self._embeddings_model and model != self._embeddings_model:
                self._vectors_cache = {}
                self._vector_dim = 0
                self._has_vectors = False
            where = self._acl_where(owner_id)
            rows = self._table.search().where(where).select(["content_hash", "embed_text"]).limit(2000).to_list()
            missing: list[dict[str, str]] = []
            seen_hashes: set[str] = set()
            for r in rows:
                ch = str(r.get("content_hash") or "")
                if not ch or ch in seen_hashes:
                    continue
                seen_hashes.add(ch)
                if ch not in self._vectors_cache:
                    missing.append({"content_hash": ch, "embed_text": str(r.get("embed_text") or "")})
                    if len(missing) >= max_docs:
                        break
            return missing

    def save_vectors(
        self,
        *,
        store: TeacherAgentStore,
        main_database_url: str | None,
        model: str,
        new_vectors: dict[str, list[float]],
    ) -> None:
        if not new_vectors:
            return
        with self._lock:
            first_vec = next(iter(new_vectors.values()), None)
            if not first_vec:
                return
            dim = len(first_vec)
            if (model and self._embeddings_model and model != self._embeddings_model) or (
                self._vector_dim > 0 and self._vector_dim != dim
            ):
                self._vectors_cache = {}
            self._embeddings_model = model or self._embeddings_model
            self._vector_dim = dim
            for k, vec in new_vectors.items():
                if isinstance(vec, list) and len(vec) == dim:
                    self._vectors_cache[k] = [float(x) for x in vec]
            self._save_vectors_cache()
            docs = collect_all_system_rag_docs(store=store, main_database_url=main_database_url)
            sig = _compute_corpus_signature(store, main_database_url)
            self._rebuild_table(docs, sig)

    def _run_fts_and_fuzzy(
        self,
        *,
        fts_q: str,
        where_clause: str,
        intent_kinds: set[str],
        top_k: int,
    ) -> dict[str, dict[str, Any]]:
        """Выполняет нативный Rust BM25 поиск по нескольким полям + нечёткий поиск с опечатками."""
        hits: dict[str, dict[str, Any]] = {}
        if self._table is None or not fts_q:
            return hits

        def _merge(rows: list[dict[str, Any]], weight: float, key: str) -> None:
            for r in rows:
                did = str(r.get("id") or "")
                if not did:
                    continue
                raw_score = float(r.get("_score") or 0.0)
                if raw_score <= 0.0:
                    continue
                entry = hits.setdefault(did, {"row": r, "lex": 0.0, "fts_hit": False})
                entry["fts_hit"] = True
                weighted = raw_score * weight
                if key == "multi":
                    entry["lex"] = max(entry["lex"], weighted)
                else:
                    entry["lex"] = max(entry["lex"], weighted * 0.72)

        # 1. Нативный Rust MultiMatch (BM25 + Russian Snowball стеммер) по title, tags, search_text
        try:
            multi_q = MultiMatchQuery(fts_q, ["title", "tags", "search_text"], boosts=[3.2, 2.2, 1.0])
            multi_rows = self._table.search(multi_q).where(where_clause, prefilter=True).limit(top_k).to_list()
            _merge(multi_rows, 1.0, "multi")
        except Exception:
            stem_rows = (
                self._table.search(MatchQuery(fts_q, "search_text"))
                .where(where_clause, prefilter=True)
                .limit(top_k)
                .to_list()
            )
            _merge(stem_rows, 1.0, "multi")

        # 2. Нативный Rust Fuzzy-поиск по нестеммированному title_raw (ловит опечатки вида «математичский»)
        try:
            fuzzy_q = MatchQuery(fts_q, "title_raw", fuzziness=2, prefix_length=2)
            fuzzy_rows = self._table.search(fuzzy_q).where(where_clause, prefilter=True).limit(top_k).to_list()
            _merge(fuzzy_rows, 1.0, "fuzzy")
        except Exception:
            pass

        if intent_kinds:
            for entry in hits.values():
                if entry["row"].get("kind") in intent_kinds:
                    entry["lex"] += 0.35

        return hits

    def query_hybrid(
        self,
        *,
        owner_id: str,
        fts_q: str,
        q_vec: list[float] | None,
        intent_kinds: set[str],
        limit: int,
    ) -> tuple[str, list[dict[str, Any]]]:
        with self._lock:
            if self._table is None:
                return "lancedb_fts", []

            where = self._acl_where(owner_id)
            top_k = max(24, limit * 3)
            merged = self._run_fts_and_fuzzy(
                fts_q=fts_q,
                where_clause=where,
                intent_kinds=intent_kinds,
                top_k=top_k,
            )

            if not (q_vec and self._has_vectors and len(q_vec) == self._vector_dim):
                items = list(merged.values())
                for it in items:
                    it["final"] = it["lex"]
                items.sort(key=lambda x: x["final"], reverse=True)
                return "lancedb_fts", items

            # Нативный Rust векторный поиск (cosine)
            vec_rows = (
                self._table.search(q_vec, vector_column_name="vector")
                .metric("cosine")
                .where(where, prefilter=True)
                .limit(top_k)
                .to_list()
            )
            for r in vec_rows:
                did = str(r.get("id") or "")
                if not did or not r.get("has_vector"):
                    continue
                dist = float(r.get("_distance") if r.get("_distance") is not None else 1.0)
                cos_sim = max(0.0, min(1.0, 1.0 - dist))
                entry = merged.setdefault(did, {"row": r, "lex": 0.0, "fts_hit": False})
                entry["sem"] = max(float(entry.get("sem") or 0.0), cos_sim)

            # Нативный Rust Hybrid Search + RRFReranker (Vector + FTS объединяются внутри LanceDB)
            if fts_q:
                try:
                    hyb_rows = (
                        self._table.search(query_type="hybrid", vector_column_name="vector", fts_columns="search_text")
                        .vector(q_vec)
                        .text(fts_q)
                        .where(where, prefilter=True)
                        .rerank(RRFReranker())
                        .limit(top_k)
                        .to_list()
                    )
                    for r in hyb_rows:
                        did = str(r.get("id") or "")
                        if not did:
                            continue
                        rrf = float(r.get("_relevance_score") or 0.0)
                        entry = merged.setdefault(did, {"row": r, "lex": 0.0, "fts_hit": False})
                        entry["rrf"] = max(float(entry.get("rrf") or 0.0), rrf)
                except Exception:
                    pass

            max_lex = max((float(it.get("lex") or 0.0) for it in merged.values()), default=0.0) or 1.0
            relevant: list[dict[str, Any]] = []
            for it in merged.values():
                lex = float(it.get("lex") or 0.0)
                sem = float(it.get("sem") or 0.0)
                rrf = float(it.get("rrf") or 0.0)
                if not it.get("fts_hit") and sem < 0.42:
                    continue
                norm_lex = (lex / max_lex) if lex > 0 else 0.0
                kind_bonus = 0.08 if it["row"].get("kind") in intent_kinds else 0.0
                it["final"] = (0.50 * norm_lex) + (0.42 * sem) + min(0.15, rrf * 2.0) + kind_bonus
                relevant.append(it)

            relevant.sort(key=lambda x: x["final"], reverse=True)
            return "hybrid_embeddings", relevant


def _get_rag_index(store: TeacherAgentStore) -> LanceRagIndex:
    index_dir = Path(store.data_dir).resolve() / "rag_lancedb"
    db_key = f"{store.database_url}|{store.schema}|{index_dir}"
    with _INDEX_LOCK:
        cached = _INDEX_CACHE.get(db_key)
        if cached is not None and cached.index_dir == index_dir:
            return cached
        idx = LanceRagIndex(index_dir)
        _INDEX_CACHE[db_key] = idx
        return idx


async def run_system_rag_search(
    *,
    store: TeacherAgentStore,
    orchestrator: Any,
    owner_id: str,
    query: str,
    main_database_url: str | None = None,
    limit: int = 8,
    scope: str = "all",
    include_proposal: bool = False,
) -> dict[str, Any]:
    """Выполняет гибридный RAG-поиск через LanceDB (Rust FTS/BM25 + опечатки + кешированные Giga-Embeddings)."""
    from .course_advisor import (
        build_search_enrichment_proposal,
        classify_course_scope,
        extract_group_from_query,
        extract_requirements_for_query,
        _collect_teacher_dept_context,
        _group_variants,
    )

    eff_main_url = str(main_database_url or store.database_url or "").strip() or None
    clean_q = re.sub(r"\s+", " ", str(query or "").strip())
    fts_q = _build_fts_query(clean_q)
    intent_kinds = _detect_intent_kinds(clean_q)
    top_n = max(1, min(20, int(limit or 8)))
    raw_scope = str(scope or "all").strip().lower()
    eff_scope = raw_scope if raw_scope in {"all", "department", "own"} else "all"

    rag_idx = _get_rag_index(store)
    await asyncio.to_thread(rag_idx.ensure_synced, store, eff_main_url)
    corpus_count = await asyncio.to_thread(rag_idx.count_accessible, owner_id)

    q_vec: list[float] | None = None
    embeddings_model = ""

    if (
        orchestrator is not None
        and getattr(orchestrator, "config", None) is not None
        and orchestrator.config.enabled
        and corpus_count > 0
        and len(clean_q) >= 2
        and (
            getattr(orchestrator, "_http_transport", None) is not None
            or time.monotonic() >= float(getattr(orchestrator, "_rag_emb_backoff_until", 0.0) or 0.0)
        )
    ):
        cfg_model = str(getattr(orchestrator.config, "embeddings_model", "") or "")
        missing_docs = await asyncio.to_thread(rag_idx.missing_vector_docs, owner_id, cfg_model, 64)
        inputs = [clean_q] + [d["embed_text"] for d in missing_docs]
        emb_timeout = 3.5 if missing_docs else 2.0
        try:
            emb_res = await asyncio.wait_for(orchestrator.create_embeddings(inputs=inputs), timeout=emb_timeout)
            emb_data = emb_res.get("data") if isinstance(emb_res, dict) and emb_res.get("ok") else None
            if isinstance(emb_data, list) and len(emb_data) >= 1:
                q_cand = emb_data[0].get("embedding") or []
                if isinstance(q_cand, list) and q_cand:
                    q_vec = [float(x) for x in q_cand]
                    embeddings_model = str(emb_res.get("model") or cfg_model or "")
                    if missing_docs and len(emb_data) == len(inputs):
                        new_vecs: dict[str, list[float]] = {}
                        for i, doc_meta in enumerate(missing_docs):
                            c_vec = emb_data[i + 1].get("embedding") or []
                            if isinstance(c_vec, list) and len(c_vec) == len(q_vec):
                                new_vecs[doc_meta["content_hash"]] = [float(x) for x in c_vec]
                        if new_vecs:
                            await asyncio.to_thread(
                                rag_idx.save_vectors,
                                store=store,
                                main_database_url=eff_main_url,
                                model=embeddings_model,
                                new_vectors=new_vecs,
                            )
            elif getattr(orchestrator, "_http_transport", None) is None:
                orchestrator._rag_emb_backoff_until = time.monotonic() + 60.0
        except (asyncio.TimeoutError, Exception):
            q_vec = None
            embeddings_model = ""
            if getattr(orchestrator, "_http_transport", None) is None:
                orchestrator._rag_emb_backoff_until = time.monotonic() + 60.0

    engine, relevant = await asyncio.to_thread(
        rag_idx.query_hybrid,
        owner_id=owner_id,
        fts_q=fts_q,
        q_vec=q_vec,
        intent_kinds=intent_kinds,
        limit=max(top_n, 16) if eff_scope != "all" else top_n,
    )

    all_courses = store.list_courses()
    course_by_id = {c["id"]: c for c in all_courses}
    own_courses = [c for c in all_courses if str(c.get("ownerId") or "") == owner_id]
    teacher_depts, teacher_subjects = _collect_teacher_dept_context(own_courses)
    known_groups = [g for c in all_courses for g in (c.get("groups") or [])]
    group_hint = extract_group_from_query(clean_q, known_groups)
    group_vars = {v.lower() for v in _group_variants(group_hint)}

    mat_by_id = {f"material:{m['id']}": m for m in store.list_materials()}
    step_meta: dict[str, dict[str, str]] = {}
    for c in all_courses:
        for idx_s, st in enumerate(c.get("templateSteps") or []):
            if not isinstance(st, dict):
                continue
            sid_key = f"step:{c['id']}:{st.get('id') or idx_s}"
            step_meta[sid_key] = {
                "docTitle": f"Программа курса «{c['title']}»",
                "section": " · ".join(x for x in (st.get("module") or "", st.get("topicTitle") or "") if x),
            }

    enriched: list[dict[str, Any]] = []
    for it in relevant:
        row = it["row"]
        rid = str(row.get("id") or "")
        cid = str(row.get("courseId") or "")
        c_obj = course_by_id.get(cid)
        if c_obj is not None:
            c_scope, scope_lbl = classify_course_scope(c_obj, owner_id, teacher_depts, teacher_subjects)
        elif str(row.get("owner_id") or "") == owner_id:
            c_scope, scope_lbl = "own", "Мой курс"
        else:
            c_scope, scope_lbl = "platform", "Платформа"

        score = float(it.get("final") or 0.0)
        if eff_scope != "all":
            if c_scope == "own":
                score += 0.35
            elif c_scope == "department":
                score += 0.20
            if group_vars and c_obj:
                c_grps = {str(g or "").strip().lower() for g in (c_obj.get("groups") or [])}
                if any(gv in c_grps for gv in group_vars):
                    score += 0.45

        doc_title = ""
        section = ""
        if rid in mat_by_id:
            mat = mat_by_id[rid]
            doc_title = str(mat.get("docTitle") or "")
            section = str(mat.get("section") or "")
        elif rid in step_meta:
            doc_title = step_meta[rid]["docTitle"]
            section = step_meta[rid]["section"]
        elif c_obj is not None:
            doc_title = str(c_obj.get("title") or "")
            section = str(c_obj.get("subject") or c_obj.get("categoryPath") or "")

        enriched.append({
            "id": rid,
            "kind": row["kind"],
            "kindLabel": row["kindLabel"],
            "title": row["title"],
            "source": row["source"],
            "snippet": row["snippet"],
            "courseId": cid,
            "topicId": row["topicId"],
            "tab": row["tab"],
            "downloadUrl": row["downloadUrl"],
            "courseScope": c_scope,
            "scopeLabel": scope_lbl,
            "docTitle": doc_title,
            "section": section,
            "score": round(score, 3),
        })

    if eff_scope != "all":
        enriched.sort(key=lambda r: r["score"], reverse=True)
        if eff_scope == "own":
            scoped_hits = [r for r in enriched if r["courseScope"] == "own"]
            if scoped_hits:
                enriched = scoped_hits
        else:
            dept_own_hits = [r for r in enriched if r["courseScope"] in {"own", "department"}]
            if dept_own_hits:
                enriched = dept_own_hits

    results = enriched[:top_n]

    requirements: list[dict[str, Any]] = []
    search_scope_label = "Вся система"
    proposal = None
    proposal_decision: dict[str, Any] = {"shouldPropose": False, "reason": "not_requested", "score": 0.0}

    if include_proposal or eff_scope != "all":
        requirements, search_scope_label = extract_requirements_for_query(
            store=store,
            owner_id=owner_id,
            query=clean_q,
            scope=eff_scope if eff_scope != "all" else "department",
            limit=3,
        )
    if include_proposal:
        proposal, proposal_decision = build_search_enrichment_proposal(
            store=store,
            owner_id=owner_id,
            query=clean_q,
            requirements=requirements,
            rag_results=results,
        )

    if requirements and (include_proposal or eff_scope != "all"):
        top_req = requirements[0]
        summary = (
            f"Требования ({top_req['scopeLabel'].lower()}): "
            f"источник «{top_req['docTitle']}», раздел «{top_req['section']}»."
        )
        if len(requirements) > 1:
            summary += f" Всего найдено источников требований: {len(requirements)}."
    elif results:
        cat_labels: list[str] = []
        for r in results:
            lbl = _KIND_ORDER_LABELS.get(r["kind"], r["kindLabel"].lower())
            if lbl not in cat_labels:
                cat_labels.append(lbl)
        cats_txt = ", ".join(cat_labels[:4])
        summary = f"Нашёл {len(results)} материалов по системе ({cats_txt}) для запроса «{clean_q}»:"
    else:
        summary = (
            f"Проверил всю систему (курсы, задачи, методички, расписание, презентации и преподавателей — {corpus_count} записей): "
            f"по запросу «{clean_q}» совпадений пока не найдено. Попробуйте уточнить тему или добавьте курс и материалы в разделе «Курсы»."
        )

    return {
        "ok": True,
        "query": clean_q,
        "engine": engine,
        "searchBackend": SEARCH_BACKEND_NAME,
        "embeddingsModel": embeddings_model,
        "corpusCount": corpus_count,
        "searchScope": eff_scope,
        "searchScopeLabel": search_scope_label,
        "summary": summary,
        "results": results,
        "requirements": requirements,
        "proposal": proposal,
        "proposalDecision": proposal_decision,
    }
