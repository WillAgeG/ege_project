# Трасса составного запроса (Сценарии 3 и 7)

Демонстрирует полную цепочку tool-calling, генерацию артефактов, серверный аудит `ta_trace_logs` без ПДн/секретов и Human-in-the-Loop подтверждение с HMAC-токеном.

## Шаг A · Генерация плана и задания (Сценарий 3.1)

- **Запрос:** `Подготовь план и задание по JOIN для ИС-21`
- **Инструменты (`toolsCalled`):** `['get_schedule', 'search_course', 'save_draft', 'prepare_assignment_proposal']`
- **Созданный черновик:** `drf-4df9cead` (`status=draft`)

## Шаг B · Экспорт слайдов PPTX (Сценарий 3.2)

- **Запрос:** `Сделай слайды по JOIN для ИС-21`
- **Инструменты (`toolsCalled`):** `['export_presentation']`
- **Слайдов в PPTX:** `5` (Базы данных · Группа ИС-21; Цели и структура пары (90 минут); Теория и пример; Практическое задание · Практика 4; Трассировка источников)

## Шаг C · Предпросмотр → Сброс токена при правке (`409`) → Идемпотентная публикация (Сценарий 7)

- **Первая попытка публикации со старым токеном после правки (`PATCH`):** HTTP `409` (токен отклонён)
- **Публикация №1 (актуальный токен):** HTTP `200`, `wasDuplicate=False`
- **Повторная отправка №2 (идемпотентность):** HTTP `200`, `wasDuplicate=True`
- **Итог:** публикаций в курсе `db` — `1`, объявлений в чате `ИС-21` — `1`

## Аудит-журнал `ta_trace_logs` (zero-PII, без текстов работ и API-ключей)

| `requestId` | `toolName` | `status` | `durationMs` | `sourceRefs` |
|---|---|---|---:|---|
| `req-c2d07c24` | `export_presentation` | `ok` | 16 | `['db-manual-2026#Практика 4', 'db-manual-2026#Практика 5', 'presentation:pptx-d4635635']` |
| `req-local` | `prepare_publish_preview` | `ok` | 1 | `['draft:drf-4df9cead@v3']` |
| `req-75cd3943` | `show_schedule_card` | `ok` | 4 | `['schedule:les-db-join', 'schedule:les-da-join']` |
| `req-sched` | `save_draft` | `ok` | 2 | `['schedule#les-db-agg', 'draft:drf-ae0e8962@v1']` |
| `req-277716b4` | `show_course_requirements` | `ok` | 1 | `['da-workbook-2026#Тема 4', 'db-manual-2026#Практика 4', 'db-manual-2026#Практика 5']` |
| `req-40e20832` | `search_course` | `ok` | 5 | `['db-manual-2026#Практика 4', 'db-manual-2026#Практика 5']` |
| `req-local` | `prepare_publish_preview` | `needs_deadline` | 1 | `['draft:drf-4df9cead']` |
| `req-46b3a5c6` | `show_course_requirements` | `conflict` | 1 | `['db-manual-2026#Практика 4', 'db-regulation-addendum-pdf#Практика 4 · Приложение 2', 'db-manual-2026#Практика 5']` |
| `req-40e20832` | `get_schedule` | `ok` | 3 | `['schedule:les-db-join', 'schedule:les-db-agg']` |
| `req-publish` | `publish_confirmed` | `error` | 1 | `[]` |
| `req-0c2cdb27` | `save_draft` | `ok` | 2 | `['db-manual-2026#Практика 4', 'draft:drf-38933ec0@v1']` |
| `req-98dfdbba` | `review_submission` | `ok` | 2 | `['db-manual-2026#Практика 4', 'draft:drf-6e1cb71e@v1']` |
| `req-publish` | `publish_confirmed` | `ok` | 3 | `['publication:pub-93a64af4', 'draft:drf-4df9cead@v3']` |
| `req-local` | `prepare_publish_preview` | `ok` | 1 | `['draft:drf-4df9cead@v2']` |
| `req-6c1a566f` | `show_schedule_card` | `outage` | 1 | `[]` |
| `req-0c2cdb27` | `get_schedule` | `ok` | 2 | `['schedule:les-db-join', 'schedule:les-db-agg']` |
| `req-03ccb7a8` | `show_course_requirements` | `ok` | 55 | `['da-workbook-2026#Тема 4']` |
| `req-0c2cdb27` | `prepare_assignment_proposal` | `ok` | 6 | `['db-manual-2026#Практика 4']` |
| `req-40e20832` | `prepare_assignment_proposal` | `ok` | 7 | `['db-manual-2026#Практика 4']` |
| `req-0c2cdb27` | `search_course` | `ok` | 3 | `['db-manual-2026#Практика 4', 'db-manual-2026#Практика 5']` |
| `req-publish` | `publish_confirmed` | `duplicate` | 1 | `['publication:pub-93a64af4', 'draft:drf-4df9cead@v3']` |
| `req-40e20832` | `save_draft` | `ok` | 2 | `['db-manual-2026#Практика 4', 'draft:drf-4df9cead@v1']` |
