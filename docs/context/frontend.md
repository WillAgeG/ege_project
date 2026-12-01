# Контекст: Frontend SPA (`frontend/`)

> Zero-bundler SPA (ES6+ IIFE на `window.EGE`), проверяемый в `node`/`jsc`. Детали модулей — в [`product/marketplace-payments.md`](product/marketplace-payments.md), [`product/courses-homework.md`](product/courses-homework.md) и [`ai/teacher-agent.md`](ai/teacher-agent.md).

## 1. Порядок загрузки в [frontend/index.html](../../frontend/index.html)
Скрипты грузятся строго по DAG; `views/admin.js` удалён, `app.js` строго последний (`tests/check_app.js`):
1. **Head & CSS:** `core/theme-boot.js`, `ux-ui/styles/{base,brandbook,tables}.css`, `styles/{study,marketplace,course-builder,homework-review}.css`, `styles/teacher-agent*.css` (`7` файлов).
2. **Данные и банк:** `subjects/*.js` (`39` файлов, вкл. `table.js`), `data/{plan,essay,tutors,courses}.js`, `bank-core.js`.
3. **Ядро (`core/`, `11` модулей) + UI Kit:** `utils`, `gcal-shared`, `api` (`EGE.api`), `realtime`, `ux-ui/components/*`, `phone-pay`, `gestures`, `ux-ui/brandbook/*`, `market-bb-actions`.
4. **Экраны (`views/`, `24` модуля):** `trainer`, `course-templates`, `essay-guide` (`viewEssay`), `progress`, `marketplace`, `landing`, `tutor-{state,schedule,payouts,cabinet}`, `messenger`, `teacher-agent-*` (`8`) + `teacher-agent.js`, `course-builder-editors`, `course-builder`, `courses`, `homework-review`, `core/analytics`.
5. **Финал:** `app.js` (подключается **последним**). Отдельная страница дизайн-студии: `frontend/design-studio.html` (`/design`).

## 2. Карта `window.EGE`

| Модуль / Файл | Экспорты и экраны |
|---|---|
| `core/api.js` | `EGE.api` (`20` групп): `auth`, `docs`, `calendar`, `realtime`, `market`, `wallet`, `payments`, `tutors`, `chats`, `bookings`, `leads`, `contacts`, `tutor`, `tutorApplications`, `reviews`, `disputes`, `telegram`, `media`, `verifications`, `feedback` |
| `core/{realtime,market-bb-actions}.js` | `EGE.realtime` (`SSE`/`WS`/`parseIcsBusySlots`); `EGE.marketBb` (`land-*`, `mkt-*`, `bal-*`, `book-*`, `bb-*`, `fees-*`) |
| `views/{trainer,essay-guide,progress}.js` | Банк ЕГЭ-2027, Сочинение 27 (`viewEssay`), план поступления, статистика |
| `views/{marketplace,landing,messenger,tutor-*}.js` | Витрина/учёба (`#student-*-table`), кабинет репетитора, мессенджер ([`product/marketplace-payments.md`](product/marketplace-payments.md)) |
| `views/{courses,course-*,homework-review,teacher-agent*}.js` | Курсы/Monty/ДЗ ([`product/courses-homework.md`](product/courses-homework.md)) и ИИ ([`ai/teacher-agent.md`](ai/teacher-agent.md)) |
| `app.js` (~6 770 L) | `HOST_SITE`, `VIEWS` (`18` экранов), `renderChrome()`, `FORMS` |

## 3. Проверка
```bash
python3 tools/ctx.py actions <подстрока> && /System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc tests/check_app.js
```
