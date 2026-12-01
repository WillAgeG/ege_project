# UX/UI — Дизайн-система и брендбук «Вектор»

Слой дизайн-системы `@vektor-ege/ui-kit` (v1.2.0, [`package.json`](package.json)) полностью отделён от бизнес-логики фронтенда (`Zero-API`), чтобы все экраны (`/landing`, `/`, `/student`, `/tutor`, `/teacher-agent`, `/market`, `/brandbook`, `/fees`) опирались на единые токены, иконки и компоненты в стиле **hh.ru**.

## Содержимое папки

| Путь | Назначение |
| :--- | :--- |
| [`tokens.json`](tokens.json) | Машиночитаемый реестр цветовых токенов Light (`#FFFFFF` / `#F4F5F7` / `#0070FF`) и OLED Dark (`#000000` / `#16181D` / `#1D7BFF`), оранжевых уведомлений (`#F97316` / `#FB923C`), фиолетовых профи-тегов (`#7C3AED` / `#A78BFA`), зелёного подтверждения (`#16A34A` / `#22C55E`), типографики `Inter` + `IBM Plex Mono` и отступов. |
| [`styles/`](styles) | `5` таблиц стилей: [`base.css`](styles/base.css) (`.shell`, кнопки, модалки, тосты, `.side-tutor-bal`, `.rt-status-pill`, `.cal-sync-card`, Admin UI Kit), [`brandbook.css`](styles/brandbook.css), [`tables.css`](styles/tables.css) (`1..15+` колонок, липкая 1-я колонка при `>= 7` cols, `@container` карточная трансформация), а также синхронизируемые `study.css` и `marketplace.css` для standalone-стенда. |
| [`components/icons.js`](components/icons.js) | Библиотека из **`56` SVG-иконок** (`stroke-width: 1.8`, `viewBox="0 0 24 24"`, включая якутские орнаменты `ohyorCross`, `sakhaStar`, `sakhaLattice`, `sakhaKun`), `sakhaPatternSVG`, `sakhaOhyorHTML`, `BRAND_MARK_HTML`, `BRAND_WORDMARK_HTML`, `brandLockupHTML`, `GOOGLE_SVG`, `triggerIconTileAnim`. |
| [`components/hh-components.js`](components/hh-components.js) | Переиспользуемые UI-паттерны hh.ru (`EGE.hh`): `priceHeadlineHTML`, `priceDiffTagsHTML`, `bidBtnLabelHTML`, `sakhaBidInnerHTML`, `sliderTicksHTML`, `hhSelectHTML`, `hhMultiSelectHTML`, `tutorAvatarHTML` и `feeSplitHTML` (`94% / 5% + 1% СБП`; `98%` для своих учеников). |
| [`components/charts.js`](components/charts.js) | Визуализация данных (`EGE.charts`): `6` стилей графиков (`CHART_STYLE_META`), палитра `CHART_PALETTE_20`, сплайн Фрича–Карлсона `monotoneCubicPath`, `stickChartHTML`, `multiLineChartHTML` (до `20` линий × `30+` точек), `lineChartHTML` и `donutChartHTML`. |
| [`components/tables.js`](components/tables.js) | Адаптивные таблицы `dataTableHTML` (`1..15+` колонок, `5` пресетов `TABLE_PRESETS`: `requests`, `students`, `payouts`, `exams`, `admin`), дополняющие `window.EGE.charts`. |
| [`components/kit.js`](components/kit.js) | **Единый UI-каталог (`EGE.kit`) — Single Source of Truth**: реестр из `27` карточек `CATALOG_ITEMS`, баланс/вывод (`sideTutorBalanceHTML`, `topBalanceWidgetHTML`, `walletSummaryBarHTML`), лендинг-блоки, Admin/Telemetry UI Kit и канонические маски/ссылки `WA / TG / MAX` (`messengerLinksHTML`). |
| [`brandbook/subsites.js`](brandbook/subsites.js), [`brandbook/brandbook.js`](brandbook/brandbook.js) | Реестр подсайтов `/brandbook/{hub,home,mobile,desktop,ui-kit,marketplace,dataviz,api,admin,data,all}`, `18` контрактов `API_ENDPOINTS`, интерактивный стенд `/brandbook` (со стресс-переключателями таблиц/графиков) и страница комиссий `/fees`. |
| [`assets/`](assets) | Иллюстрации hero и анимированные логотипы (`logo-animated.svg` и др.). |

## Жёсткие правила визуала и изоляции

1. **Zero-API:** внутри `ux-ui/` запрещены `fetch(`, `EventSource`, `WebSocket`, `EGE.api`, `EGE.tutors`.
2. **Палитра:** основной цвет — синий `#0070FF` / `#1D7BFF` (без `#13794b`). Оранжевый — уведомления (`#F97316` / `#FB923C`), фиолетовый — профи-ставка выше рынка (`#7C3AED` / `#A78BFA`), зелёный (`#16A34A` / `#22C55E`) — статус подтверждения.
3. **Экономика:** комиссия `5%` + `1%` СБП (итог `94%` преподавателю; `98%` со своих учеников) скрыта на карточке подбора и раскрывается на `/fees`. Шаг торга — `±50 ₽`.
4. **Без FOUC:** базовые inline CSS-токены (`--accent: #0070ff`, `--accent: #1d7bff`) дублируются в `<style>` внутри `frontend/index.html`.
5. Доменный справочник UX/UI и UI Kit: [`../docs/context/ux-ui.md`](../docs/context/ux-ui.md) (роутер контекста: [`../GEMINI.md`](../GEMINI.md)).
