# Контекст: Конструктор курсов, 13 шаблонов, Monty и проверка ДЗ

> Интерактивные курсы (`/tutor-courses`), плеер ученика, серверная Rust-песочница Python и проверка домашних работ (`/tutor-homework`). Спецификация форматов: [`docs/COURSE_TEMPLATES.md`](../../COURSE_TEMPLATES.md).

## 1. Курсы и 13 шаблонов ОГЭ/ЕГЭ

| Компонент | Файлы и функционал |
|---|---|
| **Шаблоны (`13` `qtype`)** | `frontend/views/course-templates.js`: `single`, `multi`, `input`, `match`, `order`, `gaps`, `punct`, `classify`, `self`, `multi_input`, `table`, `text_pick`, `code` |
| **Конструктор и плеер** | `frontend/views/{course-builder-editors,course-builder,courses}.js`, `data/courses.js`, экспорт в `.pptx`/`.pdf`, инвайт-коды групп |
| **Rust-песочница Monty** | `backend/api/courses.py` (`POST /api/courses/run-python`): AST-валидатор (`13` разрешённых stdlib-модулей) + **`pydantic_monty.Monty`** (`2.0 с`, `64 МБ`, глубина рекурсии `250`, stdout `8192` симв., `20` запусков/мин на IP, `hidden: true` тесты скрывают `stdin`/`expected`) |

## 2. Проверка домашних работ (`/tutor-homework`)
- **UI (`/tutor-homework`):** `frontend/views/homework-review.js` + `styles/homework-review.css` — directory-матрица сдач по группам, зум, предпросмотр `.docx` / изображений / текста, выставление баллов.
- **Сервер и автопроверка:** `backend/api/ta_files_hw.py` (`/api/teacher-agent/homework/*`), [`homework_grader.py`](../../../backend/teacher_agent/homework_grader.py) (разбор рубрик и критериев), [`sql_review.py`](../../../backend/teacher_agent/sql_review.py) (статический разбор `.sql` без исполнения в БД).
- Предпросмотр презентаций и документов в курсах/ДЗ также опирается на `office_preview.py` (`pptx`/`pdf`/`docx`/`xlsx`).

## 3. Проверка
```bash
.venv/bin/pytest tests/test_teacher_agent_tools.py tests/test_server.py -q
/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc tests/check_app.js
```
