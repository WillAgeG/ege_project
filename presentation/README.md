# Презентации проекта «Вектор»

В этой папке собраны **тексты по слайдам (Markdown)** и **исходный код генерации + HTML** всех презентаций проекта «Вектор».

## Тексты презентаций (`text/`)

| Файл | Презентация | Слайдов | Соответствующий PDF в `docs/business/` |
| :--- | :--- | :---: | :--- |
| [01_vektor_main_deck.md](text/01_vektor_main_deck.md) | Основная грантовая презентация «Вектор» × ООО «СмартОм» | 11 | `vektor_grant_deck_v2.pdf` |
| [02_vektor_market_strategy.md](text/02_vektor_market_strategy.md) | Анализ рынка репетиторства и стратегия роста | 6 | `vektor_market_strategy.pdf` |
| [03_vektor_swot_analysis.md](text/03_vektor_swot_analysis.md) | SWOT-анализ и матрица рисков | 3 | `vektor_swot_analysis.pdf` |
| [04_vektor_staffing_schedule.md](text/04_vektor_staffing_schedule.md) | Штатное расписание проектной команды | 2 | `vektor_staffing_schedule.pdf` |
| [05_vektor_smeta.md](text/05_vektor_smeta.md) | Смета расходов по проекту (3 млн ₽) | 2 | `smeta_vektor_smartom_3m.pdf` |
| [06_vektor_ai_grant_2026.md](text/06_vektor_ai_grant_2026.md) | Грант Лаборатории ИИ РС(Я) 2026 («Вектор ИИ») | 12 | `vektor_ai_grant_yakutia_2026.pdf` |
| [07_vektor_pitch_300k.md](text/07_vektor_pitch_300k.md) | Инвест-питч «Вектор ЕГЭ 2.0» (бюджет 300 000 ₽) | 36 | `vektor_ege_pitch_300k_yakutsk.pdf` |

## Исходный код (`code/`)

- `code/grant_deck_v2/` — генераторы презентаций и документов пакета `grant_deck_v2` (`build_deck.py`, `build_market_deck.py`, `build_swot_deck.py`, `build_staffing_deck.py`, `build_staffing_docx.py`, `build_smeta.py`), готовые `.html` и графика в `assets/`.
- `code/grant_pitch_2026/` — `build_grant_pitch.py` и `grant_pitch_16x10.html`.
- `code/pitch_300k_v4/` — `build_pitch_16x10.py`, `generate_charts_16x10.py` и `pitch_deck_16x10.html`.
