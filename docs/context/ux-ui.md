# Контекст: UX/UI и независимый UI Kit (`ux-ui/` и `vektor-ui-kit`)

> [!IMPORTANT]
> **Zero-API DAG:** внутри `ux-ui/` (`@vektor-ege/ui-kit` v1.2.0, [package.json](../../ux-ui/package.json)) запрещены `fetch(`, `EventSource`, `WebSocket`, `EGE.api`, `EGE.tutors`. Standalone-стенд: `http://127.0.0.1:8772`.

## 1. Токены и стили ([ux-ui/tokens.json](../../ux-ui/tokens.json) + `ux-ui/styles/`)

| Слой | Ключевые значения / файлы |
|---|---|
| **Light (`[data-theme="light"]`)** | `--bg: #F4F5F7`, `--surface: #FFFFFF`, `--accent: #0070FF`, `--confirm: #16A34A`, `--notif: #F97316`, `--bad: #FF2B4D`, `--pro: #7C3AED` |
| **OLED Dark (`:root`)** | `--bg: #000000`, `--surface: #16181D`, `--accent: #1D7BFF`, `--confirm: #22C55E`, `--notif: #FB923C`, `--pro: #A78BFA` |
| **Sakha & Предметы** | `--gold: #C59B5F`, `aurora #0EA5E9 / #10B981`; Bio `#7C3AED/#A855F7`, Chem `#0284C7/#38BDF8`, Rus `#EA580C/#FB923C` |
| **CSS (`5` файлов)** | `base.css` (`.shell`, `.btn`, `.switch`, `.side-tutor-bal`, `.rt-status-pill`, Admin UI Kit), `brandbook.css`, `tables.css` (`1..15+` cols, липкая 1-я при `>=7`, `@container`), `study.css`, `marketplace.css` |

## 2. JS-модули UI Kit (`ux-ui/components/`, `ux-ui/brandbook/`, `ux-ui/assets/`)

| Файл → Namespace | Основные экспорты |
|---|---|
| `components/icons.js` → `EGE.ui` | **`56` SVG-иконок**, `sakhaPatternSVG`, `sakhaOhyorHTML`, `BRAND_MARK_HTML`, `BRAND_WORDMARK_HTML`, `brandLockupHTML`, `triggerIconTileAnim` |
| `components/hh-components.js` → `EGE.hh` | `feeSplitHTML` (`94%/5%+1%`, свои `98%`), `bidBtnLabelHTML`, `priceHeadlineHTML`, `priceDiffTagsHTML`, `sliderTicksHTML`, `hhSelectHTML` |
| `components/charts.js` → `EGE.charts` | `CHART_STYLE_META` (`6` видов), `CHART_PALETTE_20`, `monotoneCubicPath` (Фрич–Карлсон), `stickChartHTML`, `multiLineChartHTML` (`20×30+`), `donutChartHTML` |
| `components/tables.js` → `EGE.charts` | `TABLE_PRESETS` (`5` пресетов), `dataTableHTML` (`1..15+` колонок; `showColsSwitch: false` в продукте) |
| `components/kit.js` → `EGE.kit` | `CATALOG_CATEGORIES` (`8`), **`27` карточек `CATALOG_ITEMS`**, `sideTutorBalanceHTML`, `topBalanceWidgetHTML`, Admin-виджеты, `messengerLinksHTML` |
| `brandbook/{subsites,brandbook}.js` | `11` подсайтов `/brandbook/*`, `18` контрактов `API_ENDPOINTS`, рендер `/brandbook` и `/fees` |
