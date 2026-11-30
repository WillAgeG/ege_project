"""AST-разбор и автопроверка SQL-работ студентов на базе Rust-парсера sqlparser-rs (sqloxide)."""

from __future__ import annotations

import re
from typing import Any

import sqloxide

PARSER_ENGINE = "sqlparser-rs"

_AGG_FUNCTIONS = frozenset({
    "COUNT",
    "SUM",
    "AVG",
    "MIN",
    "MAX",
    "STRING_AGG",
    "ARRAY_AGG",
    "GROUP_CONCAT",
})

_FENCED_SQL_RE = re.compile(r"```(?:sql|postgresql|postgres|sqlite)?\s*\n([\s\S]*?)```", re.IGNORECASE)
_SQL_START_RE = re.compile(
    r"^\s*(?:--[^\n]*\n\s*|/\*[\s\S]*?\*/\s*)*(?:WITH\b|SELECT\b|INSERT\b|UPDATE\b|DELETE\b|CREATE\b)",
    re.IGNORECASE,
)


def _strip_sql_comments(sql: str) -> str:
    """Удаляет SQL-комментарии при поиске пояснений/текстовых фрагментов."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql or "", flags=re.DOTALL)
    return re.sub(r"--[^\n]*", " ", no_block)


def _ident_name(parts: Any) -> str:
    if not isinstance(parts, list):
        return ""
    tokens: list[str] = []
    for part in parts:
        if isinstance(part, dict):
            ident = part.get("Identifier")
            if isinstance(ident, dict) and ident.get("value"):
                tokens.append(str(ident["value"]))
            elif part.get("value"):
                tokens.append(str(part["value"]))
    return ".".join(tokens)


def _extract_table_name(relation: Any) -> str:
    if isinstance(relation, dict):
        tbl = relation.get("Table")
        if isinstance(tbl, dict):
            return _ident_name(tbl.get("name")) or "таблица"
        if "Derived" in relation:
            return "(подзапрос)"
    return "таблица"


def _parse_candidate_sql(sql_chunk: str) -> tuple[list[Any] | None, str | None]:
    last_err: str | None = None
    for dialect in ("postgres", "sqlite", "generic"):
        try:
            stmts = sqloxide.parse_sql(sql_chunk, dialect=dialect)
            return (list(stmts) if isinstance(stmts, list) else []), None
        except ValueError as exc:
            last_err = str(exc)
    return None, last_err


def _extract_sql_segments_from_mixed_text(raw: str) -> list[str]:
    """Извлекает SQL-фрагменты из работы с markdown-блоками или смешанным русским текстом."""
    fenced = [m.group(1).strip() for m in _FENCED_SQL_RE.finditer(raw) if m.group(1).strip()]
    if fenced:
        return fenced

    # Убираем очевидные русские прозаические строки (начинающиеся с кириллицы, не комментарии и не SQL-операторы)
    cleaned_lines: list[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith(("--", "/*")):
            cleaned_lines.append(line)
            continue
        if re.match(r"^[а-яА-ЯёЁ]", s):
            continue
        has_sql_kw = bool(
            re.search(
                r"\b(?:SELECT|FROM|WHERE|JOIN|INNER|LEFT|RIGHT|FULL|CROSS|ON|GROUP|HAVING|ORDER|WITH|AS|INSERT|UPDATE|DELETE|CREATE|VALUES|UNION|LIMIT|COUNT|SUM|AVG|MIN|MAX)\b",
                s,
                re.IGNORECASE,
            )
        )
        has_cyrillic = bool(re.search(r"[а-яА-ЯёЁ]", _strip_sql_comments(s)))
        has_quotes = "'" in s or '"' in s
        if has_cyrillic and not has_sql_kw and not has_quotes:
            continue
        cleaned_lines.append(line)

    candidate = "\n".join(cleaned_lines).strip()
    if not candidate:
        return []
    parts = [p.strip() for p in candidate.split(";") if p.strip()]
    return parts


def _parse_sql_statements(raw: str) -> tuple[list[Any], list[str]]:
    text = str(raw or "").strip()
    if not text:
        return [], []

    stmts, err = _parse_candidate_sql(text)
    if stmts is not None:
        return stmts, []

    segments = _extract_sql_segments_from_mixed_text(text)
    if not segments:
        return [], ([err] if err else [])

    # Сначала пробуем распарсить объединение очищенных сегментов целиком
    joined = ";\n".join(segments)
    stmts_joined, err_joined = _parse_candidate_sql(joined)
    if stmts_joined is not None:
        return stmts_joined, []

    parsed: list[Any] = []
    errors: list[str] = []
    for seg in segments:
        if not _SQL_START_RE.match(seg) and "JOIN" not in seg.upper() and "SELECT" not in seg.upper():
            continue
        seg_stmts, seg_err = _parse_candidate_sql(seg)
        if seg_stmts is not None:
            parsed.extend(seg_stmts)
        elif seg_err:
            errors.append(seg_err)

    if not parsed and not errors and (err_joined or err):
        errors.append(err_joined or err or "SQL syntax error")
    return parsed, errors


def _walk_ast(node: Any, info: dict[str, Any]) -> None:
    if isinstance(node, list):
        for item in node:
            _walk_ast(item, info)
        return
    if not isinstance(node, dict):
        return

    # 1. CTE (WITH ...) и ORDER BY в Query
    if "Query" in node and isinstance(node["Query"], dict):
        q = node["Query"]
        if q.get("with") is not None:
            info["hasCte"] = True
        if q.get("order_by") is not None:
            info["hasOrderBy"] = True

    # 2. Subquery внутри выражений (IN (SELECT ...), EXISTS (...), скалярные (SELECT ...))
    for sub_key in ("Subquery", "InSubquery", "Exists", "Derived"):
        if sub_key in node:
            info["hasSubquery"] = True

    # 3. Таблицы
    if "Table" in node and isinstance(node["Table"], dict):
        tname = _ident_name(node["Table"].get("name"))
        if tname and tname not in info["tables"]:
            info["tables"].append(tname)

    # 4. Select: GROUP BY, HAVING, DISTINCT, FROM + JOINS
    if "Select" in node and isinstance(node["Select"], dict):
        sel = node["Select"]
        if sel.get("distinct") is not None:
            info["hasDistinct"] = True
        if sel.get("having") is not None:
            info["hasHaving"] = True

        gb = sel.get("group_by")
        if isinstance(gb, dict):
            exprs_pair = gb.get("Expressions")
            if (
                isinstance(exprs_pair, (list, tuple))
                and exprs_pair
                and isinstance(exprs_pair[0], (list, tuple))
                and len(exprs_pair[0]) > 0
            ) or "All" in gb:
                info["hasGroupBy"] = True
        elif isinstance(gb, str) and gb == "All":
            info["hasGroupBy"] = True

        for from_item in sel.get("from") or []:
            if not isinstance(from_item, dict):
                continue
            for j in from_item.get("joins") or []:
                if not isinstance(j, dict):
                    continue
                target_tbl = _extract_table_name(j.get("relation"))
                jop = j.get("join_operator")
                op_key = next(iter(jop.keys()), "") if isinstance(jop, dict) else str(jop or "")
                if op_key in ("Inner", "Join"):
                    info["innerJoins"].append(target_tbl)
                elif op_key in ("Left", "LeftOuter"):
                    info["leftJoins"].append(target_tbl)
                elif op_key in ("Right", "RightOuter"):
                    info["rightJoins"].append(target_tbl)
                elif op_key == "FullOuter":
                    info["fullJoins"].append(target_tbl)
                elif op_key == "CrossJoin":
                    info["crossJoins"].append(target_tbl)

    # 5. Функции: агрегаты и оконные функции
    if "Function" in node and isinstance(node["Function"], dict):
        fn = node["Function"]
        fname = _ident_name(fn.get("name")).upper()
        if fn.get("over") is not None:
            info["hasWindow"] = True
        if fname in _AGG_FUNCTIONS and fname not in info["aggregates"]:
            info["aggregates"].append(fname)

    for v in node.values():
        if isinstance(v, (dict, list)):
            _walk_ast(v, info)


def inspect_sql_ast(submission_text: str) -> dict[str, Any]:
    """Разбирает SQL через Rust-парсер sqlparser-rs (sqloxide) и извлекает точные AST-признаки."""
    stmts, errors = _parse_sql_statements(submission_text)
    info: dict[str, Any] = {
        "parserEngine": PARSER_ENGINE,
        "statementsCount": len(stmts),
        "tables": [],
        "innerJoins": [],
        "leftJoins": [],
        "rightJoins": [],
        "fullJoins": [],
        "crossJoins": [],
        "hasGroupBy": False,
        "hasHaving": False,
        "aggregates": [],
        "hasCte": False,
        "hasSubquery": False,
        "hasWindow": False,
        "hasDistinct": False,
        "hasOrderBy": False,
        "syntaxErrors": errors[:3],
    }
    _walk_ast(stmts, info)
    return info


def _find_matching_snippet(text: str, pattern: str) -> str:
    m = re.search(pattern, text, flags=re.IGNORECASE)
    if not m:
        return ""
    start = text.rfind("\n", 0, m.start()) + 1
    end = text.find("\n", m.end())
    if end == -1:
        end = len(text)
    snippet = text[start:end].strip()
    if len(snippet) > 160:
        snippet = snippet[:157] + "..."
    return snippet


def _has_join_comparison(raw_text: str) -> tuple[bool, str]:
    """Проверяет наличие осмысленного сравнения INNER и LEFT JOIN / NULL в пояснении."""
    lower = (raw_text or "").lower()
    comparison_markers = (
        "разниц",
        "отлич",
        "сравн",
        "null",
        "больше строк",
        "меньше строк",
        "без совпад",
        "несовпад",
        "теря",
        "вывод",
    )
    hits = [kw for kw in comparison_markers if kw in lower]
    has_both_names = "inner" in lower and "left" in lower
    if hits and (has_both_names or "null" in lower or len(hits) >= 2):
        snippet = _find_matching_snippet(raw_text, "|".join(re.escape(h) for h in hits))
        return True, snippet
    return False, ""


def analyze_submission(
    *,
    material: dict[str, Any],
    submission_text: str,
    filename: str | None = None,
) -> dict[str, Any]:
    """Сопоставляет .sql-работу (через Rust AST sqlparser-rs) и пояснения с критериями курса."""
    raw = str(submission_text or "")
    ast_info = inspect_sql_ast(raw)
    rubric = material.get("rubric") or []
    section = material.get("section") or "Практика"
    source_ref = f"{material.get('docTitle', 'Материалы курса')} ({section})"

    breakdown: list[dict[str, Any]] = []
    suggested_total = 0
    max_total = 0

    for crit in rubric:
        cname = str(crit.get("name") or "Критерий")
        cmax = int(crit.get("maxPoints") or 0)
        max_total += cmax
        clower = cname.lower()

        if "inner join" in clower and "left join" in clower:
            inner_list = ast_info["innerJoins"]
            left_list = ast_info["leftJoins"]
            has_inner = len(inner_list) > 0
            has_left = len(left_list) > 0

            if has_inner and has_left:
                pts = cmax
                status = "met"
                evidence = (
                    f"AST (sqlparser-rs) подтвердил оба объединения: "
                    f"INNER JOIN ({', '.join(inner_list)}) и LEFT JOIN ({', '.join(left_list)})."
                )
                advice = "Оба типа объединения выполнены корректно."
            elif has_inner and not has_left:
                pts = cmax // 2
                status = "partial"
                evidence = (
                    f"AST (sqlparser-rs): найден INNER JOIN ({', '.join(inner_list)}), "
                    f"но запрос с LEFT JOIN отсутствует."
                )
                advice = (
                    "Добавьте второй SQL-запрос с `LEFT JOIN`, чтобы сохранить записи левой таблицы без совпадений "
                    "(например: `SELECT s.id, s.name, e.course_id FROM students s LEFT JOIN enrollments e ON e.student_id = s.id;`)."
                )
            elif has_left and not has_inner:
                pts = cmax // 2
                status = "partial"
                evidence = (
                    f"AST (sqlparser-rs): найден LEFT JOIN ({', '.join(left_list)}), "
                    f"но отдельный INNER JOIN отсутствует."
                )
                advice = "Добавьте отдельный запрос с `INNER JOIN` для сопоставления выборок."
            else:
                pts = 0
                status = "missing"
                evidence = "В SQL-дереве (AST) не найдены узлы INNER JOIN и LEFT JOIN."
                advice = "Напишите два отдельных SQL-запроса: с `INNER JOIN` и с `LEFT JOIN`."

        elif "сравнен" in clower or "поясн" in clower or "анализ" in clower:
            has_cmp, cmp_snip = _has_join_comparison(raw)
            if has_cmp:
                pts = cmax
                status = "met"
                evidence = f"Пояснение и сравнение найдены: «{cmp_snip}»."
                advice = "Вывод аргументирован."
            else:
                pts = 0
                status = "missing"
                evidence = "Пропущено сравнение результатов INNER JOIN и LEFT JOIN и объяснение появления NULL."
                advice = (
                    "Добавьте комментарий или текстовое пояснение: сравните число строк в результатах INNER JOIN и LEFT JOIN "
                    "и поясните, почему для строк без совпадений появляются значения NULL."
                )

        elif "group by" in clower or "having" in clower or "агрег" in clower:
            has_gb = bool(ast_info["hasGroupBy"])
            aggs = ast_info["aggregates"]
            has_agg = len(aggs) > 0
            has_hv = bool(ast_info["hasHaving"])
            if has_gb and has_agg and ("having" not in clower or has_hv):
                pts = cmax
                status = "met"
                hv_part = " и HAVING" if has_hv else ""
                evidence = f"AST (sqlparser-rs): найдены агрегаты ({', '.join(aggs)}), GROUP BY{hv_part}."
                advice = "Условия агрегации выполнены."
            elif has_gb or has_agg:
                pts = cmax // 2
                status = "partial"
                evidence = (
                    f"AST (sqlparser-rs): агрегаты={[x for x in aggs] or 'нет'}, "
                    f"GROUP BY={'да' if has_gb else 'нет'}, HAVING={'да' if has_hv else 'нет'}."
                )
                advice = "Убедитесь, что используются агрегатная функция, `GROUP BY` и фильтрация групп через `HAVING`."
            else:
                pts = 0
                status = "missing"
                evidence = "Конструкции агрегации (`GROUP BY` / `HAVING`) в SQL AST не обнаружены."
                advice = "Добавьте SQL-запрос с агрегатной функцией, `GROUP BY` и `HAVING`."

        elif "подзапрос" in clower or "subquery" in clower or "cte" in clower or "with" in clower:
            has_sub = bool(ast_info["hasSubquery"])
            has_cte = bool(ast_info["hasCte"])
            if has_sub or has_cte:
                pts = cmax
                status = "met"
                parts = []
                if has_cte:
                    parts.append("CTE (WITH)")
                if has_sub:
                    parts.append("подзапрос")
                evidence = f"AST (sqlparser-rs): обнаружено {', '.join(parts)}."
                advice = "Структура вложенных запросов корректна."
            else:
                pts = 0
                status = "missing"
                evidence = "В SQL AST не найдены CTE (`WITH`) или подзапросы."
                advice = "Используйте вложенный `SELECT` или конструкцию `WITH cte AS (...)`."

        elif "оконн" in clower or "window" in clower or "over" in clower:
            if ast_info["hasWindow"]:
                pts = cmax
                status = "met"
                evidence = "AST (sqlparser-rs): обнаружена оконная функция с предложением `OVER (...)`."
                advice = "Оконная функция применена корректно."
            else:
                pts = 0
                status = "missing"
                evidence = "Оконная функция `OVER (...)` в SQL AST не найдена."
                advice = "Добавьте оконную функцию (например `ROW_NUMBER() OVER (...)`)."

        else:
            has_body = len(raw.strip()) >= 20
            pts = cmax if has_body else 0
            status = "met" if has_body else "missing"
            evidence = "Фрагмент ответа присутствует." if has_body else "Ответ по критерию отсутствует."
            advice = "Соответствует требованиям." if has_body else f"Дополните работу по критерию «{cname}»."

        suggested_total += pts
        breakdown.append(
            {
                "criterion": cname,
                "maxPoints": cmax,
                "suggestedPoints": pts,
                "status": status,
                "evidence": evidence,
                "advice": advice,
                "sourceRef": source_ref,
            }
        )

    lines = [
        "### Черновик отзыва по работе" + (f" (`{filename}`)" if filename else ""),
        f"Источник критериев: **{source_ref}**",
        "",
        f"Предлагаемая оценка (черновик): **{suggested_total} / {max_total} баллов**",
        "",
        "#### Разбор по критериям",
    ]
    for item in breakdown:
        tag = "Выполнено" if item["status"] == "met" else ("Частично" if item["status"] == "partial" else "Пропущено")
        lines.append(
            f"- **{item['criterion']}** — {item['suggestedPoints']}/{item['maxPoints']} ({tag}): "
            f"{item['evidence']} Совет: {item['advice']}"
        )

    if ast_info["syntaxErrors"] and ast_info["statementsCount"] == 0:
        lines.append("")
        lines.append(f"- *Замечание синтаксиса SQL (sqlparser-rs):* `{ast_info['syntaxErrors'][0][:180]}`")

    lines.append("")
    lines.append("*Примечание: оценка и формулировки остаются черновиком до проверки и подтверждения преподавателем.*")

    return {
        "criteriaBreakdown": breakdown,
        "suggestedScore": suggested_total,
        "maxScore": max_total,
        "sourceRef": source_ref,
        "parserEngine": PARSER_ENGINE,
        "astSummary": ast_info,
        "contentMd": "\n".join(lines),
    }
