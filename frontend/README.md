# Frontend — Клиентский стек «Вектор»

## Технологический стек

- **Рендеринг и архитектура:** Zero-bundler SPA на чистом **HTML5 / CSS3 / ES6+ (IIFE с пространством имён `EGE`)** без Webpack/Vite — мгновенная загрузка и прямой запуск в браузере, `node` и `jsc`.
- **Адаптивность и анимации:** CSS Custom Properties (`--bg`, `--accent`, `--notif`, `--pro`), `@container` queries, CSS Transitions/Keyframes (56 SVG-иконок и авто-моушен на лендинге).
- **Хранение состояния и сеть:** Оптимистичный кэш в `localStorage`, централизованный клиент [`core/api.js`](core/api.js) (`EGE.api`, 20 групп эндпоинтов), Realtime SSE/WebSocket [`core/realtime.js`](core/realtime.js) и синхронизация документов `/api/docs/*`.

## Структура `frontend/`

| Путь | Ответственность |
| :--- | :--- |
| [`index.html`](index.html), [`design-studio.html`](design-studio.html) | Оболочка SPA (inline-токены без FOUC, подключение `ux-ui/styles/` и `frontend/styles/`, строгий порядок `<script>` перед `app.js`) и страница дизайн-студии `/design`. |
| [`app.js`](app.js) | Корневой оркестратор приложения (~6 770 строк): `HOST_SITE`, роутинг `VIEWS` (`home`, `tests`, `study`, `subject`, `topic`, `quiz`, `essay`, `plan`, `stats`, `cabinet`, `teacher-agent`, `tutor-courses`, `tutor-homework`, `market`, `landing`, `brandbook`, `fees`, `profile`), chrome меню (5 пунктов ученика, 8 пунктов преподавателя), делегаторы `ACTIONS`/`FORMS`. **Подключается строго последним.** |
| [`bank-core.js`](bank-core.js) | Сборка банка заданий `EGE.loadBank()`, детерминированные хеш-ID вопросов и наложение табличных патчей. |
| [`core/`](core) | `11` базовых модулей: `theme-boot.js`, `host-config.js`, `utils.js` (`EGE.utils`), `gcal-shared.js`, `api.js` (`EGE.api`), `realtime.js` (`EGE.realtime`), `phone-pay.js`, `gestures.js`, `market-bb-actions.js`, `analytics.js`, `legal-theme.js`. |
| [`styles/`](styles) | `9` таблиц стилей: `study.css`, `marketplace.css`, `course-builder.css`, `homework-review.css` + 5 модульных стилей ИИ-помощника (`teacher-agent.css`, `teacher-agent-comm.css`, `teacher-agent-rail.css`, `teacher-agent-sub.css`, `teacher-agent-cards.css`). |
| [`views/`](views) | `22` экранных модуля: `trainer.js`, `course-templates.js` (13 форматов ОГЭ/ЕГЭ), `essay-guide.js` (`viewEssay`), `progress.js`, `marketplace.js`, `landing.js`, кабинет преподавателя (`tutor-{state,schedule,payouts,cabinet}.js`), `messenger.js`, конструктор курсов (`course-builder-editors.js`, `course-builder.js`, `courses.js`), `homework-review.js` и 7 модулей ИИ-помощника (`teacher-agent-{state,voice,local,cards,rail,actions}.js`, `teacher-agent.js`). (`views/admin.js` в SPA удалён — админка перенесена в `admin_streamlit/`.) |
| [`data/`](data) | [`tutors.js`](data/tutors.js) (анкеты, `commissionSplit`: `94% / 5% + 1% СБП`, свои `98%`), [`plan.js`](data/plan.js), [`essay.js`](data/essay.js), [`courses.js`](data/courses.js). |
| [`subjects/`](subjects) | `39` файлов банка заданий и конспектов (Биология, Русский, Химия) + [`table.js`](subjects/table.js). |

## HTTP-роутинг статики

Файлы из `frontend/` отдаются бэкендом по коротким корневым URL (`/app.js`, `/bank-core.js`, `/styles/*`, `/core/*`, `/views/*`, `/data/*`, `/subjects/*`, `/assets/*`), а дизайн-система — по префиксу `/ux-ui/...` (allowlist в [`backend/shell.py`](../backend/shell.py)).

## Связь с UI Kit и общий стек

- UI-примитивы, графики (`EGE.charts`) и форматирование контактов/баланса (`EGE.kit`) вынесены в [`../ux-ui/`](../ux-ui/README.md); `frontend/data/tutors.js` и вьюхи лишь делегируют туда без циклических зависимостей.
- Доменный справочник Frontend SPA и порядок загрузки: [`../docs/context/frontend.md`](../docs/context/frontend.md) (роутер контекста: [`../GEMINI.md`](../GEMINI.md)).
