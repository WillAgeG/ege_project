"""Реестр инструментов ИИ-агента в формате MCP (Model Context Protocol) + OpenAI/GigaChat function schemas."""

from __future__ import annotations

import time
from typing import Any

from .mcp_resources import (
    list_mcp_resource_templates,
    list_mcp_resources,
    read_mcp_resource,
)

_SCHEDULE_INPUT_SCHEMA: dict[str, Any] = {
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
}

MCP_TOOL_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "name": "get_current_time",
        "title": "Текущее локальное время",
        "description": (
            "Возвращает точное текущее локальное время (HH:MM), часовой пояс, смещение UTC и текущую дату "
            "(data-only: НЕ выводит карточку календаря). Используй на вопросы «сколько сейчас времени», "
            "«который час», «какое время», «какая сегодня дата»."
        ),
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "time_data",
            "uiSurface": None,
            "commandAlias": None,
        },
    },
    {
        "name": "get_schedule",
        "title": "Прочитать расписание (только данные)",
        "description": (
            "Читает данные расписания занятий в фоне (data-only: НЕ выводит виджет календаря в чат). "
            "Используй, чтобы тихо узнать длительность пары, группу или аудиторию перед подготовкой плана, "
            "объявления или презентации. Если преподаватель просит ПОКАЗАТЬ расписание/календарь — используй `show_schedule_card`."
        ),
        "inputSchema": _SCHEDULE_INPUT_SCHEMA,
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "schedule_data",
            "uiSurface": None,
            "commandAlias": None,
        },
    },
    {
        "name": "show_schedule_card",
        "title": "Показать карточку расписания",
        "description": (
            "Получить расписание занятий, рабочие дела и планы преподавателя и ПОКАЗАТЬ интерактивную карточку "
            "календаря в чате: сегодня, завтра, вчера, позавчера, послезавтра, любую дату (date_from/date_to), неделю, "
            "две недели, месяц, следующий/прошлый месяц, через год, через много лет или сразу несколько дат (ranges)."
        ),
        "inputSchema": _SCHEDULE_INPUT_SCHEMA,
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "schedule_ui",
            "uiSurface": "schedule",
            "commandAlias": "@расписание",
        },
    },
    {
        "name": "search_course",
        "title": "Поиск материалов курса (только данные)",
        "description": (
            "Ищет методические указания, форматы сдачи, шкалы и критерии в курсах и кафедре в фоне "
            "(data-only: НЕ выводит поисковую карточку и не предлагает дополнять курс). "
            "Используй как опору перед подготовкой плана, слайдов, PDF или проверкой ДЗ. "
            "Если преподаватель просит ПОКАЗАТЬ требования или материалы — используй `show_course_requirements`."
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
            },
            "required": ["query"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "course_data",
            "uiSurface": None,
            "commandAlias": None,
        },
    },
    {
        "name": "show_course_requirements",
        "title": "Показать требования и материалы курса",
        "description": (
            "Поиск по методическим материалам и требованиям своих курсов и кафедры с выводом карточки требований, "
            "источников и (при необходимости) предложением дополнить курс."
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
                    "description": "Включить предложение дополнить собственный курс при пробеле в программе.",
                },
            },
            "required": ["query"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "course_ui",
            "uiSurface": "search",
            "commandAlias": "@поиск",
        },
    },
    {
        "name": "prepare_assignment_proposal",
        "title": "Подготовка адаптивного плана практики и ДЗ с выбором курса",
        "description": (
            "Подготовить адаптивный план практики/занятия или задание по теме для группы на основе твоего плана "
            "(длительность duration_min, произвольный список тем topics[] с реальными задачами, примерами кода/SQL, "
            "мини-тестами и таймингом, плюс опциональное домашнее задание homework) и предложить варианты размещения: "
            "создать новый курс или дополнить один из собственных курсов. Ничего не записывает в БД до подтверждения преподавателя."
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
                "duration_min": {
                    "type": "integer",
                    "description": (
                        "Целевая длительность занятия в минутах (например 45, 90, 120, 180 — подбирай адаптивно под запрос "
                        "и сложность темы, по умолчанию 90 мин для стандартной пары)."
                    ),
                },
                "topics": {
                    "type": "array",
                    "description": (
                        "Адаптивный список тем/этапов занятия (произвольное число тем под длительность и материал). "
                        "Каждая тема содержит реальный разбор, задачи, примеры кода/SQL и при необходимости мини-тесты."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": "Название темы/этапа."},
                            "minutes": {"type": "integer", "description": "Длительность этапа в минутах."},
                            "summary": {"type": "string", "description": "Краткая цель или описание этапа."},
                            "content_md": {
                                "type": "string",
                                "description": (
                                    "Подробный учебный материал и задания в Markdown: постановка задач, схемы, "
                                    "реальные примеры кода/SQL в ``` блоках, разбор граничных случаев."
                                ),
                            },
                            "quiz": {
                                "type": "array",
                                "description": "Опциональные мини-тесты или вопросы самопроверки по этой теме.",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "title": {"type": "string"},
                                        "qtype": {"type": "string", "description": "single, multi, input или self"},
                                        "prompt": {"type": "string", "description": "Текст вопроса или задания."},
                                        "options": {
                                            "type": "array",
                                            "items": {"type": "string"},
                                            "description": "Варианты ответа для single/multi.",
                                        },
                                        "answer": {"description": "Индекс (single), список индексов (multi) или эталонный ответ (input)."},
                                        "explain": {"type": "string", "description": "Пояснение правильного ответа."},
                                    },
                                },
                            },
                            "steps": {
                                "type": "array",
                                "description": "Опциональный явный список шагов (theory, practice, test) внутри темы.",
                                "items": {"type": "object"},
                            },
                        },
                        "required": ["title"],
                    },
                },
                "homework": {
                    "type": "object",
                    "description": (
                        "Опциональный черновик домашнего задания (не передавай, если преподаватель не просил ДЗ или оно не требуется). "
                        "При передаче добавляется отдельной темой с критериями."
                    ),
                    "properties": {
                        "title": {"type": "string", "description": "Название ДЗ."},
                        "content_md": {"type": "string", "description": "Подробная формулировка ДЗ и заданий в Markdown."},
                        "deliverable_format": {"type": "string", "description": "Формат сдачи (например SQL-файл .sql и пояснение)."},
                        "rubric": {
                            "type": "array",
                            "description": "Критерии оценивания ДЗ.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                    "maxPoints": {"type": "integer"},
                                },
                            },
                        },
                        "rubric_text": {"type": "string", "description": "Текстовая сводка критериев (если не передан rubric[])."},
                        "deadline": {"type": "string", "description": "Опциональный срок сдачи (YYYY-MM-DD или текст)."},
                        "hidden": {"type": "boolean", "description": "Скрыть ли тему-черновик от студентов до публикации (по умолчанию true)."},
                    },
                },
                "save_as_draft": {
                    "type": "boolean",
                    "description": "Также сохранить план как черновик в базе (только в режиме «Работа», опционально).",
                },
            },
            "required": ["query", "duration_min", "topics"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "assignment",
            "uiSurface": "course_proposal",
            "commandAlias": "@задание",
        },
    },
    {
        "name": "prepare_publish",
        "title": "Подготовка публикации задания или предпросмотра",
        "description": (
            "Единый инструмент публикации: если передан `draft_id`, формирует предпросмотр публикации и токен подтверждения; "
            "иначе ищет подготовленное задание в памяти чата или среди скрытых тем курса. Ничего не публикует без клика преподавателя."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Запрос на публикацию (если не передан draft_id)."},
                "draft_id": {"type": "string", "description": "ID черновика для предпросмотра публикации (если есть активный черновик)."},
                "group_name": {"type": "string"},
                "course_id": {"type": "string"},
                "module_id": {"type": "string"},
                "topic_id": {"type": "string"},
                "deadline": {"type": "string", "description": "Срок сдачи, например 06.12.2026 18:00."},
                "content_md": {"type": "string", "description": "Обновлённый текст задания при правке перед публикацией."},
                "title": {"type": "string", "description": "Заголовок задания."},
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "publish",
            "uiSurface": "publish",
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
            "category": "announcement",
            "uiSurface": "announcement_proposal",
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
            "category": "draft",
            "uiSurface": "draft",
            "commandAlias": None,
        },
    },
    {
        "name": "export_presentation",
        "title": "Экспорт презентации PPTX",
        "description": (
            "Собрать редактируемую презентацию PPTX по практике, теме, модулю курса или загруженному материалу со ссылками на источники. "
            "Для качественной презентации передавай подробный `slides_spec` (обычно 8–14 слайдов: титульный `cover`, план `agenda`, "
            "теория и разбор примеров с `content_md` / таблицами / блоками кода, практические задания, типовые ошибки `callout`, "
            "домашнее задание и критерии оценивания, итоги `summary`, плюс заметки преподавателя `notes`). "
            "Пропускай `slides_spec` только если нужно дословно выгрузить уже полностью наполненный многотемный модуль курса."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "course_id": {"type": "string", "description": "ID или название курса (необязательно, если передан `slides_spec`)."},
                "group_name": {"type": "string"},
                "topic": {"type": "string", "description": "Название презентации / темы практики."},
                "topic_id": {"type": "string"},
                "module_id": {"type": "string"},
                "scope_type": {"type": "string", "enum": ["topic", "module"]},
                "draft_id": {"type": "string"},
                "tone": {
                    "type": "string",
                    "enum": ["blue", "emerald", "amber", "violet", "rose", "slate"],
                    "description": "Цветовая палитра презентации.",
                },
                "slides_spec": {
                    "type": "array",
                    "description": "Структурированный список слайдов (рекомендуется 8–14 слайдов для полноценного занятия).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "layout": {
                                "type": "string",
                                "enum": ["cover", "agenda", "divider", "content", "summary"],
                                "description": "Тип макета слайда.",
                            },
                            "badge": {"type": "string", "description": "Короткий бейдж для cover/divider (например, «ПРАКТИКА» или «ТЕМА 01»)."},
                            "kicker": {"type": "string", "description": "Надзаголовок слайда."},
                            "title": {"type": "string", "description": "Заголовок слайда."},
                            "bullets": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Ключевые тезисы слайда.",
                            },
                            "content_md": {
                                "type": "string",
                                "description": "Развёрнутое содержимое в Markdown (подзаголовки, абзацы, списки, таблицы, блоки кода ```lang).",
                            },
                            "code": {"type": "string", "description": "Опциональный блок кода/SQL (рендерится тёмной карточкой)."},
                            "code_lang": {"type": "string", "description": "Язык кода (sql, python, js и т.д.)."},
                            "table": {
                                "type": "object",
                                "properties": {
                                    "headers": {"type": "array", "items": {"type": "string"}},
                                    "rows": {
                                        "type": "array",
                                        "items": {"type": "array", "items": {"type": "string"}},
                                    },
                                },
                                "description": "Нативная таблица PowerPoint для сравнений, схем и критериев.",
                            },
                            "callout": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "text": {"type": "string"},
                                    "tone": {"type": "string", "enum": ["accent", "amber", "emerald"]},
                                },
                                "description": "Акцентная карточка (важное правило, частая ошибка, совет).",
                            },
                            "notes": {"type": "string", "description": "Заметки докладчика/преподавателя к слайду."},
                            "footer": {"type": "string", "description": "Нижний колонтитул / источник слайда."},
                        },
                        "required": ["title"],
                    },
                },
            },
            "required": ["topic"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "export",
            "uiSurface": "presentation",
            "commandAlias": None,
        },
    },
    {
        "name": "export_pdf",
        "title": "Сборка PDF-документа",
        "description": (
            "Собрать скачиваемый PDF-файл: произвольный документ, конспект, шпаргалку, резюме, контрольную работу, "
            "отчёт или материалы темы/модуля курса с формулами LaTeX, таблицами и блоками кода. "
            "Работает в режимах «Чат» и «Работа»."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Заголовок PDF-документа."},
                "content_md": {
                    "type": "string",
                    "description": (
                        "Полное структурированное содержимое в Markdown (заголовки, списки, таблицы, "
                        "блоки кода ```lang, формулы $...$ и $$...$$). Необязательно только при экспорте темы/модуля курса по course_id."
                    ),
                },
                "subtitle": {"type": "string", "description": "Подзаголовок или мета-описание под заголовком."},
                "filename": {"type": "string", "description": "Имя выходного файла, например sql-join-cheatsheet.pdf."},
                "tone": {
                    "type": "string",
                    "enum": ["blue", "emerald", "amber", "violet", "rose", "slate"],
                    "description": "Цветовой акцент шапки документа.",
                },
                "course_id": {"type": "string", "description": "ID или название курса (при экспорте материалов курса в PDF)."},
                "topic": {"type": "string", "description": "Название темы или модуля курса."},
                "topic_id": {"type": "string"},
                "module_id": {"type": "string"},
                "scope_type": {"type": "string", "enum": ["topic", "module"]},
                "include_answers": {"type": "boolean", "description": "Включить ключи ответов (для конспекта/теста курса)."},
            },
            "required": ["title"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "export",
            "uiSurface": "pdf",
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
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "review",
            "uiSurface": "review",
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
            "category": "remote_gdrive",
            "uiSurface": None,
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
            "category": "remote_gdrive",
            "uiSurface": None,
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
            "category": "remote_github",
            "uiSurface": None,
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
            "category": "remote_github",
            "uiSurface": None,
            "commandAlias": "@github",
        },
    },
    {
        "name": "create_scheduled_task",
        "title": "Создать расписание (Cron / отложенный запуск)",
        "description": (
            "Создаёт постоянное серверное расписание или одноразовый отложенный запуск ИИ-агента "
            "(переживает перезапуски сервера). Передай `cron_expr` из 5 полей (например `30 8 * * 1-5`) "
            "для регулярного запуска или `delay_minutes` / `run_at_iso` для одноразового запуска."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Краткое понятное название расписания на русском."},
                "prompt": {"type": "string", "description": "Подробная инструкция, которую агент выполнит в заданное время."},
                "cron_expr": {"type": "string", "description": "5-полевое cron-выражение (`мин час день месяц дн_нед`), например `30 8 * * 1-5`."},
                "delay_minutes": {"type": "integer", "description": "Задержка в минутах для одноразового отложенного запуска."},
                "run_at_iso": {"type": "string", "description": "ISO дата/время одноразового запуска (если не заданы cron_expr и delay_minutes)."},
                "tz_name": {"type": "string", "description": "Часовой пояс IANA (по умолчанию `Asia/Yakutsk`)."},
                "project_id": {"type": "string", "description": "ID проекта «Работы» (опционально)."},
            },
            "required": ["title", "prompt"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "category": "automations",
            "uiSurface": None,
        },
    },
    {
        "name": "list_scheduled_tasks",
        "title": "Список расписаний (Cron)",
        "description": "Возвращает настроенные серверные расписания и отложенные задачи преподавателя.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "active_only": {"type": "boolean", "description": "Показать только активные расписания."},
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "automations",
            "uiSurface": None,
        },
    },
    {
        "name": "update_scheduled_task",
        "title": "Управление расписанием (Cron)",
        "description": "Приостанавливает (`pause`), возобновляет (`resume`), обновляет (`update`), немедленно запускает (`run_now`) или удаляет (`delete`) расписание.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "ID расписания (например `sched-...`)."},
                "action": {
                    "type": "string",
                    "enum": ["pause", "resume", "update", "run_now", "delete"],
                    "description": "Действие над расписанием.",
                },
                "title": {"type": "string"},
                "prompt": {"type": "string"},
                "cron_expr": {"type": "string"},
                "tz_name": {"type": "string"},
            },
            "required": ["task_id", "action"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "category": "automations",
            "uiSurface": None,
        },
    },
    {
        "name": "start_background_job",
        "title": "Запустить фоновую задачу",
        "description": (
            "Ставит тяжёлую или длительную задачу в асинхронную фоновую очередь сервера Вектор "
            "и сразу возвращает `jobId`. Результат сохраняется в БД и отдельной рабочей сессии."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Короткое название фоновой задачи."},
                "prompt": {"type": "string", "description": "Полное задание для автономного выполнения в фоне."},
                "project_id": {"type": "string", "description": "ID проекта «Работы» (опционально)."},
                "model_id": {"type": "string", "description": "Модель (по умолчанию текущая/базовая)."},
            },
            "required": ["title", "prompt"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "category": "automations",
            "uiSurface": None,
        },
    },
    {
        "name": "list_background_jobs",
        "title": "Список фоновых задач",
        "description": "Возвращает статус и сводку фоновых задач преподавателя.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["queued", "running", "completed", "failed", "cancelled"],
                    "description": "Фильтр по статусу (необязательно).",
                },
                "limit": {"type": "integer", "description": "Максимум записей (по умолчанию 20)."},
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "automations",
            "uiSurface": None,
        },
    },
    {
        "name": "get_background_job",
        "title": "Статус и результат фоновой задачи",
        "description": "Возвращает подробный статус, прогресс и итоговый текст/ошибку фоновой задачи по `job_id`.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "ID фоновой задачи (`job-...`)."},
            },
            "required": ["job_id"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "automations",
            "uiSurface": None,
        },
    },
    {
        "name": "cancel_background_job",
        "title": "Отменить фоновую задачу",
        "description": "Останавливает выполняющуюся или стоящую в очереди фоновую задачу по `job_id`.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "ID фоновой задачи (`job-...`)."},
            },
            "required": ["job_id"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "category": "automations",
            "uiSurface": None,
        },
    },
    {
        "name": "web_search",
        "title": "Поиск в интернете",
        "description": (
            "Ищет актуальную информацию в открытом интернете (новости, обновления игр и ПО, "
            "патчноуты, курсы валют, погода, свежие события, документация) и возвращает список "
            "релевантных результатов с URL и фрагментами текста. Для чтения полного текста статьи "
            "по найденной ссылке дополнительно используй `web_fetch`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Поисковый запрос на русском или английском языке."},
                "topic": {
                    "type": "string",
                    "enum": ["general", "news"],
                    "description": "Тип поиска: 'news' для свежих новостей/обновлений, иначе 'general'.",
                },
                "time_range": {
                    "type": "string",
                    "enum": ["day", "week", "month", "year"],
                    "description": "Ограничение давности результатов (необязательно).",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Количество результатов (1–8, по умолчанию 5).",
                },
            },
            "required": ["query"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "web_search",
            "uiSurface": None,
        },
    },
    {
        "name": "web_fetch",
        "title": "Чтение веб-страницы",
        "description": (
            "Загружает публичную HTTP/HTTPS-страницу по точному URL и извлекает очищенный читаемый текст "
            "(заголовок и содержимое статьи/документации без HTML-навигации и скриптов)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Полный публичный URL вида https://..."},
                "max_chars": {
                    "type": "integer",
                    "description": "Максимум символов текста страницы (1000–10500, по умолчанию 9000).",
                },
            },
            "required": ["url"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "web_search",
            "uiSurface": None,
        },
    },
    {
        "name": "render_chart",
        "title": "Построение графика (PNG/SVG)",
        "description": (
            "Строит и рендерит чёткий график или диаграмму в PNG (по умолчанию) или SVG на Rust-движке Vega-Lite "
            "и автоматически отображает картинку в ответе + сохраняет в «Мои файлы». "
            "Можно передать либо полную спецификацию Vega-Lite v5 в `spec` (с inline-данными в `data.values`, без внешних URL), "
            "либо упрощённые поля `chart_type` (`bar`, `line`, `area`, `scatter`, `pie`, `donut`) и `data`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Заголовок графика (на русском или языке пользователя).",
                },
                "spec": {
                    "type": "object",
                    "description": (
                        "Полная спецификация Vega-Lite v5 с inline `data.values` (внешние `data.url` запрещены). "
                        "Используй для сложных многослойных, группированных или кастомных графиков."
                    ),
                },
                "chart_type": {
                    "type": "string",
                    "enum": ["bar", "line", "area", "scatter", "pie", "donut"],
                    "description": "Тип графика в упрощённом режиме (если не передан `spec`).",
                },
                "data": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Массив объектов данных для упрощённого режима, например [{\"Месяц\": \"Янв\", \"Продажи\": 120}].",
                },
                "x_field": {"type": "string", "description": "Имя поля для оси X (или категорий для pie/donut)."},
                "y_field": {"type": "string", "description": "Имя поля для оси Y (или значений для pie/donut)."},
                "series_field": {"type": "string", "description": "Опциональное поле группировки серий/цвета."},
                "x_title": {"type": "string", "description": "Подпись оси X (опционально)."},
                "y_title": {"type": "string", "description": "Подпись оси Y (опционально)."},
                "format": {
                    "type": "string",
                    "enum": ["png", "svg"],
                    "description": "Формат файла: 'png' (по умолчанию, 2x Retina) или 'svg'.",
                },
                "width": {"type": "integer", "description": "Ширина графика в пикселях (240–1400, по умолчанию 680)."},
                "height": {"type": "integer", "description": "Высота графика в пикселях (180–1000, по умолчанию 380)."},
                "filename": {"type": "string", "description": "Желаемое имя файла (опционально)."},
            },
            "required": ["title"],
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "category": "chart",
            "uiSurface": "generated_file",
        },
    },
)

READ_ONLY_TOOL_NAMES: frozenset[str] = frozenset(
    t["name"] for t in MCP_TOOL_DEFINITIONS if bool((t.get("annotations") or {}).get("readOnlyHint"))
)
LLM_ALLOWED_TOOL_NAMES: frozenset[str] = frozenset(t["name"] for t in MCP_TOOL_DEFINITIONS)
LEGACY_TOOL_ALIASES: frozenset[str] = frozenset({"prepare_publish_assignment", "prepare_publish_preview"})
DISPATCH_ALLOWED_TOOL_NAMES: frozenset[str] = LLM_ALLOWED_TOOL_NAMES | LEGACY_TOOL_ALIASES


def list_mcp_tools(
    agent_mode: str = "work",
    *,
    allowed_names: set[str] | frozenset[str] | tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """Возвращает каталог MCP-инструментов с учётом режима ('chat'/'work') и динамического гейтинга."""
    eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
    allow_set = set(allowed_names) if allowed_names is not None else None
    out: list[dict[str, Any]] = []
    for item in MCP_TOOL_DEFINITIONS:
        if eff_mode == "chat" and item["name"] not in READ_ONLY_TOOL_NAMES:
            continue
        if allow_set is not None and item["name"] not in allow_set:
            continue
        out.append({
            "name": item["name"],
            "title": item["title"],
            "description": item["description"],
            "inputSchema": item["inputSchema"],
            "annotations": dict(item.get("annotations") or {}),
        })
    return out


def build_openai_tool_schemas(
    agent_mode: str = "work",
    *,
    allowed_names: set[str] | frozenset[str] | tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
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
        for tool in list_mcp_tools(agent_mode=agent_mode, allowed_names=allowed_names)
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
                "protocolVersion": "2025-03-26",
                "serverInfo": {"name": "vektor-teacher-agent-mcp", "version": "1.0.0"},
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
            },
        }

    if method == "tools/list":
        mode = str(params.get("mode") or "work")
        use_code_mode = bool(params.get("code_mode") or params.get("codeMode")) or mode in ("code", "chat_code")
        if use_code_mode:
            from .code_mode import list_code_mode_mcp_tools

            eff_mode = "chat" if mode in ("chat", "chat_code") else "work"
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {"tools": list_code_mode_mcp_tools(agent_mode=eff_mode)},
            }
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"tools": list_mcp_tools(agent_mode=mode)},
        }

    if method == "resources/list":
        try:
            res = list_mcp_resources(tools.store, owner_id, include_ui_meta=False)
            return {"jsonrpc": "2.0", "id": rpc_id, "result": res}
        except (ValueError, LookupError, PermissionError) as exc:
            return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": str(exc)}}

    if method == "resources/templates/list":
        res = list_mcp_resource_templates(include_ui_meta=False)
        return {"jsonrpc": "2.0", "id": rpc_id, "result": res}

    if method == "resources/read":
        uri = str(params.get("uri") or "").strip()
        t0 = time.monotonic()
        try:
            res = read_mcp_resource(tools.store, owner_id, uri)
            tools.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="read_mcp_resource",
                status="ok",
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
                source_refs=[uri],
            )
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {"contents": res["contents"]},
            }
        except (ValueError, LookupError, PermissionError) as exc:
            tools.store.record_trace(
                owner_id=owner_id,
                request_id=request_id,
                trace_id=trace_id,
                tool_name="read_mcp_resource",
                status="error",
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
                source_refs=[uri] if uri else [],
            )
            return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": str(exc)}}

    if method == "tools/call":
        tname = str(params.get("name") or "").strip()
        targs = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if tname in {"search_tools", "execute_code"}:
            from .code_mode import execute_code_mode_script, search_code_mode_tools

            raw_mode = str(params.get("mode") or targs.get("mode") or "work").strip().lower()
            eff_mode = "chat" if raw_mode in {"chat", "chat_code"} else "work"
            if tname == "search_tools":
                res = search_code_mode_tools(
                    query=str(targs.get("query") or ""),
                    category=str(targs.get("category") or ""),
                    agent_mode=eff_mode,
                    include_resources=bool(getattr(tools, "store", None) is not None),
                )
            else:
                res = execute_code_mode_script(
                    code=str(targs.get("code") or ""),
                    tool_caller=lambda inner_n, inner_a: tools.dispatch_tool(
                        inner_n,
                        inner_a,
                        owner_id=owner_id,
                        request_id=request_id,
                        trace_id=trace_id,
                    ),
                    agent_mode=eff_mode,
                    store=getattr(tools, "store", None),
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
        if not tname or tname not in DISPATCH_ALLOWED_TOOL_NAMES:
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
