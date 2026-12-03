"""Типизированные UI-блоки (`uiBlocks[]`) и сборщик результатов инструментов без regex-эвристик.

Ключевой инвариант: чтение контекста (`get_schedule`, `search_course`, `read_mcp_resource`,
`gdrive_*`, `github_*`) сохраняется в `toolsCalled` и `sources`, но НЕ порождает UI-виджетов.
В `uiBlocks[]` и карточные поля попадают только те блоки, которые были явно сформированы
презентационным или целевым инструментом (`show_schedule_card`, `show_course_requirements`,
`prepare_assignment_proposal`, `prepare_publish`, `prepare_announcement`, `review_submission`,
`export_presentation`, `export_pdf`).
"""

from __future__ import annotations

from typing import Any

_UNIQUE_UI_BLOCK_TYPES = frozenset(
    {
        "schedule",
        "search",
        "course_proposal",
        "publish_proposal",
        "preview",
        "announcement_proposal",
        "review",
        "presentation",
        "pdf",
        "draft",
    }
)


def merge_sources(existing: list[dict[str, Any]], new_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Объединяет ссылки на источники (включая публичные веб-URL) без дублей."""
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for s in existing:
        if not isinstance(s, dict):
            continue
        url = str(s.get("url") or "").strip()
        clean_url = url if url.lower().startswith(("http://", "https://")) else ""
        key = ("url", clean_url) if clean_url else (s.get("docId"), s.get("section"))
        seen.add(key)
        item_copy = dict(s)
        if clean_url:
            item_copy["url"] = clean_url
        else:
            item_copy.pop("url", None)
        out.append(item_copy)

    for item in new_items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        clean_url = url if url.lower().startswith(("http://", "https://")) else ""
        key = ("url", clean_url) if clean_url else (item.get("docId"), item.get("section"))
        if key not in seen and (clean_url or item.get("docId") or item.get("section")):
            seen.add(key)
            entry: dict[str, Any] = {
                "docId": item.get("docId", ""),
                "docTitle": item.get("docTitle", ""),
                "section": item.get("section", ""),
                "title": item.get("title", ""),
            }
            if clean_url:
                entry["url"] = clean_url
            out.append(entry)
    return out


def _is_enrichment_proposal(block: dict[str, Any]) -> bool:
    if block.get("type") != "course_proposal":
        return False
    data = block.get("data")
    return isinstance(data, dict) and data.get("kind") == "search_enrichment"


def upsert_ui_block(blocks: list[dict[str, Any]], block: dict[str, Any]) -> None:
    """Добавляет или обновляет типизированный UI-блок в упорядоченном списке `uiBlocks`."""
    if not isinstance(block, dict):
        return
    btype = str(block.get("type") or "").strip()
    if not btype:
        return
    bdata = block.get("data")
    if bdata is None:
        return

    clean_block = {"type": btype, "data": bdata}
    if btype == "generated_file":
        fid = str(bdata.get("id") or "") if isinstance(bdata, dict) else ""
        for idx, prev in enumerate(blocks):
            if (
                isinstance(prev, dict)
                and prev.get("type") == "generated_file"
                and isinstance(prev.get("data"), dict)
                and fid
                and str(prev["data"].get("id") or "") == fid
            ):
                blocks[idx] = clean_block
                return
        blocks.append(clean_block)
        return

    if btype in _UNIQUE_UI_BLOCK_TYPES:
        for idx, prev in enumerate(blocks):
            if not isinstance(prev, dict) or prev.get("type") != btype:
                continue
            if btype == "course_proposal" and _is_enrichment_proposal(clean_block) and not _is_enrichment_proposal(prev):
                return
            blocks[idx] = clean_block
            return

    blocks.append(clean_block)


def collect_ui_blocks_and_artifacts(
    artifacts: dict[str, Any],
    res: dict[str, Any],
    *,
    tool_name: str | None = None,
) -> None:
    """Переносит проверенные источники, трассу и явно порождённые UI-блоки из результата инструмента."""
    if not isinstance(res, dict):
        return

    blocks = artifacts.setdefault("uiBlocks", [])
    if not isinstance(blocks, list):
        blocks = []
        artifacts["uiBlocks"] = blocks

    if isinstance(res.get("uiBlock"), dict):
        upsert_ui_block(blocks, res["uiBlock"])
    if isinstance(res.get("uiBlocks"), list):
        for blk in res["uiBlocks"]:
            if isinstance(blk, dict):
                upsert_ui_block(blocks, blk)

    if res.get("draft"):
        artifacts["draft"] = res["draft"]
        artifacts["sources"] = merge_sources(artifacts.get("sources") or [], res["draft"].get("sources") or [])

    if (
        res.get("criteriaBreakdown") is not None
        and res.get("suggestedScore") is not None
        and isinstance(res.get("draft"), dict)
    ):
        dr = res["draft"]
        rev_card = {
            "draftId": str(dr.get("id") or ""),
            "title": str(dr.get("title") or "Черновик отзыва"),
            "courseId": str(dr.get("courseId") or ""),
            "groupName": str(dr.get("groupName") or ""),
            "suggestedScore": int(res.get("suggestedScore") or 0),
            "maxScore": int(res.get("maxScore") or 0),
            "criteriaBreakdown": list(res.get("criteriaBreakdown") or []),
            "contentMd": str(dr.get("contentMd") or ""),
            "sources": list(res.get("sources") or dr.get("sources") or []),
            "status": str(dr.get("status") or "draft"),
            "version": int(dr.get("version") or 1),
        }
        artifacts["reviewCard"] = rev_card
        upsert_ui_block(blocks, {"type": "review", "data": rev_card})

    if res.get("preview"):
        artifacts["preview"] = res["preview"]
        upsert_ui_block(blocks, {"type": "preview", "data": res["preview"]})

    if res.get("presentation"):
        artifacts["presentation"] = res["presentation"]
        artifacts["sources"] = merge_sources(
            artifacts.get("sources") or [],
            res["presentation"].get("sources") or [],
        )
        upsert_ui_block(blocks, {"type": "presentation", "data": res["presentation"]})

    if res.get("pdfDocument"):
        artifacts["pdfDocument"] = res["pdfDocument"]
        artifacts["sources"] = merge_sources(
            artifacts.get("sources") or [],
            res["pdfDocument"].get("sources") or [],
        )
        upsert_ui_block(blocks, {"type": "pdf", "data": res["pdfDocument"]})

    if isinstance(res.get("generatedFiles"), list) and res["generatedFiles"]:
        cur_files = artifacts.setdefault("generatedFiles", [])
        existing_ids = {str(g.get("id") or "") for g in cur_files if isinstance(g, dict)}
        for g in res["generatedFiles"]:
            if isinstance(g, dict):
                gid = str(g.get("id") or "")
                if gid not in existing_ids:
                    existing_ids.add(gid)
                    cur_files.append(g)
                upsert_ui_block(blocks, {"type": "generated_file", "data": g})

    if res.get("scheduleCard"):
        incoming_sc = res["scheduleCard"]
        existing_sc = artifacts.get("scheduleCard")
        existing_wks = (existing_sc.get("weeks") or []) if isinstance(existing_sc, dict) else []
        incoming_wks = (incoming_sc.get("weeks") or []) if isinstance(incoming_sc, dict) else []
        if not existing_sc or len(incoming_wks) >= len(existing_wks):
            artifacts["scheduleCard"] = incoming_sc
            upsert_ui_block(blocks, {"type": "schedule", "data": incoming_sc})

    if res.get("searchCard"):
        artifacts["searchCard"] = res["searchCard"]
        upsert_ui_block(blocks, {"type": "search", "data": res["searchCard"]})

    if res.get("requirements"):
        cur_cp = artifacts.get("courseProposal")
        has_assign_req = bool(
            artifacts.get("requirementsCard")
            and isinstance(cur_cp, dict)
            and cur_cp.get("kind") != "search_enrichment"
        )
        is_ui_search = tool_name in {"show_course_requirements", "prepare_assignment_proposal", None}
        if is_ui_search and not (tool_name == "show_course_requirements" and has_assign_req):
            artifacts["requirementsCard"] = res["requirements"]

    if res.get("courseProposal") is not None:
        incoming_cp = res["courseProposal"]
        existing_cp = artifacts.get("courseProposal")
        is_enrichment = isinstance(incoming_cp, dict) and incoming_cp.get("kind") == "search_enrichment"
        has_non_enrich = isinstance(existing_cp, dict) and existing_cp.get("kind") != "search_enrichment"
        if not (is_enrichment and has_non_enrich):
            artifacts["courseProposal"] = incoming_cp
            upsert_ui_block(blocks, {"type": "course_proposal", "data": incoming_cp})

    if res.get("publishProposal") is not None:
        artifacts["publishProposal"] = res["publishProposal"]
        upsert_ui_block(blocks, {"type": "publish_proposal", "data": res["publishProposal"]})

    if res.get("announcementProposal") is not None:
        artifacts["announcementProposal"] = res["announcementProposal"]
        upsert_ui_block(blocks, {"type": "announcement_proposal", "data": res["announcementProposal"]})

    if res.get("triggeredCommand"):
        incoming_cmd = str(res["triggeredCommand"])
        existing_cmd = artifacts.get("triggeredCommand")
        if existing_cmd != "@задание" or incoming_cmd == "@задание":
            artifacts["triggeredCommand"] = incoming_cmd
            artifacts["autoCommand"] = incoming_cmd

    if res.get("matches"):
        artifacts["sources"] = merge_sources(artifacts.get("sources") or [], res["matches"])
    if res.get("sources"):
        artifacts["sources"] = merge_sources(artifacts.get("sources") or [], res["sources"])
    if res.get("needsClarification"):
        artifacts["needsClarification"] = True
        artifacts["courseChoices"] = res.get("courseChoices") or []
    if res.get("hasConflict"):
        artifacts["hasConflict"] = True
        artifacts["conflictSources"] = res.get("conflictSources") or []
    if res.get("automationsChanged"):
        artifacts["automationsChanged"] = True
