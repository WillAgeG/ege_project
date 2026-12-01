# Контекст: Маркетплейс, СБП, эскроу, платежи и мессенджер

> Механика торга репетиторов, кошелёк/эскроу, ЮKassa/Pally, выплаты ФНС НПД, мессенджер и `.ics`-календарь.

## 1. Экономика и правила маркетплейса
- **Ставки и слоты:** шаг торга **`±50 ₽`**; рабочие слоты `10:00–23:00` (базовый коридор `10:00–20:00`), пересчёт часовых поясов `Asia/Yakutsk (UTC+9)` ↔ `Europe/Moscow (UTC+3)`.
- **Пополнение баланса:** **СБП `0%`**, **карты РФ `+3%`**; старт на уроки от **`490 ₽`** (ИИ-тренажёр `390 ₽`), повторные пополнения от **`100 ₽`**.
- **Сплит и эскроу:** ученики площадки — **`94%` репетитору / `5%` сервис + `1%` СБП** (`8%` мини-группы); свои ученики — **`98%` (`1% + 1%`)**. Сбор скрыт на карточке подбора и раскрывается на `/fees`. Автоотмена неподтверждённых заявок и автозачисление выполняются фоновым `backend/scheduler.py`.
- **Выводы и НПД:** вывод от **`500 ₽`** на СБП (`bank_id`) или карту Мир с проверкой ИНН (`statusnpd.nalog.ru`) и авточеком НПД (`422-ФЗ`).

## 2. Модули и интеграции

| Контур | Backend | Frontend |
|---|---|---|
| **Витрина и заявки** | [`api/marketplace.py`](../../../backend/api/marketplace.py) (`/api/market/*`, `/api/tutors*`, `/api/tutor/profiles*`, `/api/bookings*`, `/api/disputes`) | `views/marketplace.js`, `views/landing.js`, `data/tutors.js`, `views/tutor-{state,schedule,payouts,cabinet}.js` |
| **Эквайринг и возвраты** | [`api/payments.py`](../../../backend/api/payments.py), [`yookassa.py`](../../../backend/yookassa.py), [`pally.py`](../../../backend/pally.py) (`POST /` редирект, `/shop-verification-{token}.txt`) | `core/phone-pay.js`, модалки пополнения/возврата |
| **Выплаты и НПД** | [`api/payouts.py`](../../../backend/api/payouts.py), [`payouts.py`](../../../backend/payouts.py), [`npd_fns.py`](../../../backend/npd_fns.py) | `views/tutor-payouts.js`, `ux-ui/components/hh-components.js` |
| **Мессенджер и `.ics`** | [`api/chat.py`](../../../backend/api/chat.py), [`api/realtime_calendar.py`](../../../backend/api/realtime_calendar.py), [`realtime.py`](../../../backend/realtime.py), [`calendar_sync.py`](../../../backend/calendar_sync.py) | `views/messenger.js`, `core/realtime.js`, `core/gcal-shared.js` |

## 3. Проверка
```bash
.venv/bin/pytest tests/test_marketplace_api.py tests/test_yookassa.py tests/test_pally.py tests/test_payouts_npd.py tests/test_chat.py tests/test_realtime_calendar.py -q
```
