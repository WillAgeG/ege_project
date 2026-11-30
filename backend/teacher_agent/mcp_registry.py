"""Реестр инструментов ИИ-агента в формате MCP (Model Context Protocol) + OpenAI/GigaChat function schemas."""

from __future__ import annotations

from typing import Any

MCP_TOOL_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "name": "get_schedule",
        "title": "Расписание преподавателя",
        "description": (
            "Получить расписание занятий, рабочие дела и планы преподавателя на произвольный период: "
            "сегодня, завтра, вчера, позавчера, послезавтра, любую дату (date_from/date_to), неделю, две недели, "
            "месяц, следующий/прошлый месяц, через год, через много лет или сразу несколько дат (ranges). "
            "Все фильтры опциональны: для конкретных дат и относительных сдвигов передавай date_from и date_to (YYYY-MM-DD) с period='custom', "
            "про сегодня — period='today', про завтра — period='tomorrow', на месяц — period='month', на следующий месяц — period='next_month', "
            "для общих запросов («покажи расписание», «мои дела покаж», «на эту и следующую неделю») — period='two_weeks'. "
            "Никогда не отвечай «я не могу видеть ваши дела» без вызова этого инструмента."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "enum": ["two_weeks", "today", "tomorrow", "week", "month", "next_month", "next", "all", "custom"],
                    "description": "Период: two_weeks (эта и следующая неделя), today, tomorrow, week, month, next_month, next, all или custom при указании date_from/date_to/ranges.",
                },
                "date_iso": {
                    "type": "string",
                    "description": "Опциональная точная дата YYYY-MM-DD.",
                },
                "date_from": {
                    "type": "string",
                    "description": "Опциональная начальная дата периода YYYY-MM-DD.",
                },
                "date_to": {
                    "type": "string",
                    "description": "Опциональная конечная дата периода YYYY-MM-DD.",
                },
                "range_label": {
                    "type": "string",
                    "description": "Человекочитаемый заголовок периода (например «Вчера», «Через 38 лет», «Ноябрь 2026»).",
                },
                "ranges": {
                    "type": "array",
                    "description": "Список нескольких временных интервалов для составных вопросов («сегодня, завтра, через год, через 38 лет»).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "date_from": {"type": "string"},
                            "date_to": {"type": "string"},
                            "label": {"type": "string"},
                            "range_label": {"type": "string"},
                            "horizon": {"type": "string"},
                            "empty_message": {"type": "string"},
                            "allow_weekly_mirror": {"type": "boolean"},
                            "out_of_range": {"type": "boolean"},
                        },
                    },
                },
                "course": {
                    "type": "string",
                    "description": "Фильтр по названию или ID курса.",
                },
                "group": {
                    "type": "string",
                    "description": "Фильтр по учебной группе (например ИС-21, ПИ-22).",
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": "@расписание",
        },
    },
    {
        "name": "search_course",
        "title": "Поиск требований и материалов по курсам и кафедре",
        "description": (
            "Умный поиск по методическим материалам и требованиям своих курсов и опубликованных курсов кафедры "
            "с точными ссылками на документ и раздел (и условным предложением дополнить курс при наличии пробела)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Поисковый запрос (тема, JOIN, требования к практике, дедлайн и т.п.).",
                },
                "course": {
                    "type": "string",
                    "description": "ID или название курса (если уже уточнён).",
                },
                "scope": {
                    "type": "string",
                    "enum": ["department", "own", "all"],
                    "description": "Область поиска: department (свои курсы и кафедра, по умолчанию), own (только свои), all.",
                },
                "include_proposal": {
                    "type": "boolean",
                    "description": "Включить умный расчёт предложения дополнить собственный курс.",
                },
            },
            "required": ["query"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": "@поиск",
        },
    },
    {
        "name": "prepare_assignment_proposal",
        "title": "Подготовка практики / задания с выбором курса",
        "description": (
            "Подготовить практику, лабораторную или задание по теме для группы и предложить варианты размещения: "
            "создать новый курс или дополнить один из собственных курсов (выбор курса, модуля и новой/существующей темы). "
            "Ничего не записывает в БД до явного подтверждения преподавателя."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Исходный запрос преподавателя (например «Подготовь практику по JOIN для ИС-21»).",
                },
                "topic": {
                    "type": "string",
                    "description": "Тема практики или задания (если выделена отдельно).",
                },
                "group_name": {
                    "type": "string",
                    "description": "Учебная группа (например ИС-21).",
                },
                "course_query": {
                    "type": "string",
                    "description": (
                        "Опциональный фильтр ПО НАЗВАНИЮ КУРСА: передавай ТОЛЬКО если преподаватель явно назвал "
                        "конкретный курс; не передавай сюда тему занятия вроде JOIN."
                    ),
                },
            },
            "required": ["query"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": "@задание",
        },
    },
    {
        "name": "prepare_publish_assignment",
        "title": "Подготовка публикации задания из памяти или скрытых тем",
        "description": (
            "Ищет задание в памяти текущего чата для публикации группе; если в памяти не найдено — "
            "предлагает выбрать собственный курс, модуль и скрытую тему/модуль, а при отсутствии скрытых "
            "предлагает создать новое задание. Ничего не публикует без явного подтверждения преподавателя."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "group_name": {"type": "string"},
                "course_id": {"type": "string"},
                "module_id": {"type": "string"},
                "topic_id": {"type": "string"},
            },
            "required": ["query"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": None,
        },
    },
    {
        "name": "prepare_announcement",
        "title": "Подготовка объявления для группы (чат, WhatsApp, Telegram)",
        "description": (
            "Проверяет существование учебной группы среди курсов преподавателя (при отсутствии предлагает выбрать существующую), "
            "подставляет подтверждённую тему, дату и срок и готовит текст с кнопками отправки в чат группы, WhatsApp и Telegram."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "group_name": {"type": "string"},
                "course_id": {"type": "string"},
                "topic": {"type": "string"},
                "event_date": {"type": "string"},
                "deadline": {"type": "string"},
            },
            "required": ["query"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": None,
        },
    },
    {
        "name": "save_draft",
        "title": "Черновик плана, ДЗ или объявления",
        "description": "Создать или обновить редактируемый черновик плана занятия, домашнего задания или объявления (НЕ публикует).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "draft_id": {"type": "string"},
                "kind": {"type": "string", "enum": ["lesson_plan", "homework", "announcement", "review"]},
                "course_id": {"type": "string"},
                "group_name": {"type": "string"},
                "title": {"type": "string"},
                "content_md": {"type": "string"},
                "deadline": {"type": "string"},
            },
            "required": ["kind", "course_id", "group_name", "title", "content_md"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "commandAlias": None,
        },
    },
    {
        "name": "prepare_publish_preview",
        "title": "Предпросмотр публикации",
        "description": "Сформировать предпросмотр публикации (курс, группа, текст, срок) и токен подтверждения для преподавателя.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "draft_id": {"type": "string"},
            },
            "required": ["draft_id"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "commandAlias": None,
        },
    },
    {
        "name": "export_presentation",
        "title": "Экспорт презентации PPTX",
        "description": "Собрать редактируемую презентацию PPTX по созданной практике, теме или модулю курса со ссылками на источники.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "course_id": {"type": "string"},
                "group_name": {"type": "string"},
                "topic": {"type": "string"},
                "topic_id": {"type": "string"},
                "module_id": {"type": "string"},
                "scope_type": {"type": "string", "enum": ["topic", "module"]},
                "draft_id": {"type": "string"},
            },
            "required": ["course_id", "topic"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": None,
        },
    },
    {
        "name": "review_submission",
        "title": "Проверка работы студента",
        "description": "Проверить сданную работу студента (текст или .sql) по критериям курса и сохранить черновик отзыва.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "course_id": {"type": "string"},
                "assignment_query": {"type": "string"},
                "submission_text": {"type": "string"},
                "filename": {"type": "string"},
                "group_name": {"type": "string"},
            },
            "required": ["course_id", "assignment_query", "submission_text"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "commandAlias": None,
        },
    },
    {
        "name": "gdrive_list_files",
        "title": "Список файлов Google Drive",
        "description": (
            "Показывает список файлов и папок в подключённом Google Drive или в папке активного Remote-проекта. "
            "Можно фильтровать по folder_id и поисковому запросу query."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder_id": {"type": "string", "description": "ID папки Google Drive (если не указан — корень Диска или папка проекта)."},
                "query": {"type": "string", "description": "Поиск по названию файла в Google Drive."},
                "limit": {"type": "integer", "description": "Максимум файлов (по умолчанию 20)."},
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": "@gdrive",
        },
    },
    {
        "name": "gdrive_read_file",
        "title": "Чтение файла Google Drive / Docs / Sheets",
        "description": (
            "Читает содержимое документа Google Docs, таблицы Sheets, презентации Slides или текстового файла Google Drive "
            "по ссылке (url) или file_id. Работает как по OAuth-подключению, так и по публичной ссылке."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Ссылка на Google Docs / Sheets / Slides / Drive."},
                "file_id": {"type": "string", "description": "ID файла Google Drive (если не указана ссылка)."},
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": "@gdrive",
        },
    },
    {
        "name": "github_list_files",
        "title": "Файлы репозитория GitHub",
        "description": (
            "Возвращает список файлов и директорий в репозитории GitHub (по умолчанию используется репозиторий активного Remote-проекта)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Репозиторий owner/repo или URL GitHub (необязательно для Remote-проекта)."},
                "path": {"type": "string", "description": "Путь к директории внутри репозитория (пусто — корень)."},
                "branch": {"type": "string", "description": "Имя ветки (опционально)."},
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": "@github",
        },
    },
    {
        "name": "github_read_file",
        "title": "Чтение файла из репозитория GitHub",
        "description": (
            "Читает текстовый или кодовый файл из репозитория GitHub (по умолчанию используется репозиторий активного Remote-проекта)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Путь к файлу в репозитории (например README.md или src/app.py)."},
                "repo": {"type": "string", "description": "Репозиторий owner/repo или URL GitHub (необязательно для Remote-проекта)."},
                "branch": {"type": "string", "description": "Имя ветки (опционально)."},
            },
            "required": ["path"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "commandAlias": "@github",
        },
    },
)

READ_ONLY_TOOL_NAMES: frozenset[str] = frozenset(
    t["name"] for t in MCP_TOOL_DEFINITIONS if bool((t.get("annotations") or {}).get("readOnlyHint"))
)
LLM_ALLOWED_TOOL_NAMES: frozenset[str] = frozenset(t["name"] for t in MCP_TOOL_DEFINITIONS)


def list_mcp_tools(agent_mode: str = "work") -> list[dict[str, Any]]:
    """Возвращает каталог MCP-инструментов, разрешённых в текущем режиме ('chat' или 'work')."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    out: list[dict[str, Any]] = []
    for item in MCP_TOOL_DEFINITIONS:
        if eff_mode == "chat" and item["name"] not in READ_ONLY_TOOL_NAMES:
            continue
        out.append({
            "name": item["name"],
            "title": item["title"],
            "description": item["description"],
            "inputSchema": item["inputSchema"],
            "annotations": dict(item.get("annotations") or {}),
        })
    return out


def build_openai_tool_schemas(agent_mode: str = "work") -> list[dict[str, Any]]:
    """Преобразует MCP-реестр в OpenAI/GigaChat function-calling schemas."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["inputSchema"],
            },
        }
        for tool in list_mcp_tools(agent_mode=agent_mode)
    ]


def handle_mcp_jsonrpc(
    payload: dict[str, Any],
    *,
    tools: Any,
    owner_id: str,
    request_id: str = "req-mcp",
    trace_id: str = "tr-mcp",
) -> dict[str, Any]:
    """Обрабатывает стандартный MCP JSON-RPC 2.0 запрос (initialize, tools/list, tools/call)."""
    rpc_id = payload.get("id")
    method = str(payload.get("method") or "").strip()
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "vektor-teacher-agent-mcp", "version": "1.0.0"},
                "capabilities": {"tools": {"listChanged": False}},
            },
        }

    if method == "tools/list":
        mode = str(params.get("mode") or "work")
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"tools": list_mcp_tools(agent_mode=mode)},
        }

    if method == "tools/call":
        tname = str(params.get("name") or "").strip()
        targs = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if not tname or tname not in LLM_ALLOWED_TOOL_NAMES:
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "error": {"code": -32602, "message": f"Инструмент «{tname}» не зарегистрирован в MCP."},
            }
        res = tools.dispatch_tool(
            tname,
            targs,
            owner_id=owner_id,
            request_id=request_id,
            trace_id=trace_id,
        )
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "isError": not bool(res.get("ok", True)),
                "structuredContent": res,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "error": {"code": -32601, "message": f"Неизвестный MCP-метод: {method}"},
    }
