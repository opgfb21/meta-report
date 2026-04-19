# META Report Bot — AI Agent Reference

Полная техническая документация для AI-агента, обслуживающего или развёртывающего этот проект.
Не привязана к конкретной модели или платформе.

---

## 1. Назначение системы

Telegram-бот, который:
1. Запрашивает статистику рекламных кампаний из Meta Graph API (Facebook Ads)
2. Считает производные метрики (CPA, CPR, CPI, CTR, CPM, …)
3. Записывает отчёт в Google Sheets (форматирование, цвета, тоталы, верификация)
4. Отправляет сводку в Telegram-чат
5. Управляется через постоянное reply-keyboard меню в Telegram

---

## 2. Архитектура

```
run_bot.py
  └─ meta_report/bot.py          ← Telegram Application (python-telegram-bot 20.x)
       ├─ MonitoringWorker        ← фоновый поток (recurring)
       ├─ _make_pipeline_fn()     ← фабрика основного пайплайна
       └─ _send_report_summary()  ← хелпер форматирования сводки

Пайплайн (Campaign Report):
  StatFetch → DataTransform → SheetsWriter → (attach _report_url to transform)

Пайплайн (Custom Report):
  CustomStatFetch → CustomDataTransform → CustomReportWriter

Авторизация Google:
  google_auth.get_credentials()
    ├─ Приоритет 1: service_account.json   (сервер)
    └─ Приоритет 2: token.json + client_secret.json  (OAuth2)
```

### Поток данных

```
Meta API
  → StatFetch.run(bms) → FetchResult
      → DataTransform.run(fetch) → TransformResult
          → SheetsWriter.run(transform) → {"spreadsheet_url": ...}
              → _send_report_summary(notifier, transform, url)
```

---

## 3. Структура файлов

```
META_Report_v1.1/
├── run_bot.py                    # точка входа бота
├── run.py                        # запуск только пайплайна (без бота)
├── reauth_google.py              # CLI-переавторизация Google OAuth
├── requirements.txt              # зависимости Python
├── .env                          # конфигурация (НЕ коммитить)
├── .env.example                  # шаблон конфигурации
├── custom_report_params.json     # состояние параметров Custom Report (авто)
│
├── config/
│   └── meta_tokens.json          # токены BM (создаётся вручную или через бота)
│
├── meta_report/
│   ├── __init__.py
│   ├── bot.py                    # Telegram-бот: меню, обработчики, навигация
│   ├── bot_state.py              # сохранение/загрузка CustomReportParams, валидаторы
│   ├── config.py                 # load_bm_tokens(), save_bm_tokens()
│   ├── models.py                 # датаклассы: CampaignRow, MetricRow, TransformResult, …
│   ├── meta_api.py               # MetaAPIClient — запросы к Graph API
│   ├── stat_fetch.py             # StatFetch — обход BM → аккаунты → кампании
│   ├── data_transform.py         # DataTransform — метрики, GEO-группировка, тоталы
│   ├── sheets_writer.py          # SheetsWriter — запись/обновление Google Sheets
│   ├── custom_stat_fetch.py      # CustomStatFetch — для Custom Report (level/period/geo)
│   ├── custom_data_transform.py  # CustomDataTransform
│   ├── custom_report_writer.py   # CustomReportWriter (наследует SheetsWriter)
│   ├── google_auth.py            # get_credentials() — SA или OAuth2
│   ├── monitoring.py             # MonitoringWorker — фоновый поток, _send_summary()
│   ├── orchestrator.py           # Orchestrator — используется в run.py
│   └── telegram.py               # TelegramNotifier — send(), send_report(), send_error()
│
├── tests/                        # pytest-тесты
└── docs/
    └── superpowers/
        ├── plans/
        └── specs/
```

---

## 4. Переменные окружения

Файл `.env` в корне проекта. Загружается через `python-dotenv` при старте.

| Переменная | Обязательная | По умолчанию | Описание |
|-----------|:---:|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | жёстко вшит в код | Токен Telegram-бота от @BotFather |
| `TELEGRAM_CHAT_ID` | ✅ | жёстко вшит в код | ID чата для отправки уведомлений |
| `META_CONFIG_PATH` | — | `../config/meta_tokens.json` | Путь к файлу токенов BM |
| `META_API_VERSION` | — | `v22.0` | Версия Meta Graph API |
| `GOOGLE_TOKEN_PATH` | — | `~/.claude/.google/token.json` | Путь к OAuth2 token.json |
| `GOOGLE_CLIENT_SECRET_PATH` | — | `~/.claude/.google/client_secret.json` | Путь к client_secret.json |
| `GOOGLE_SERVICE_ACCOUNT_PATH` | — | `~/.claude/.google/service_account.json` | Путь к SA JSON (приоритет над OAuth2) |
| `GOOGLE_DRIVE_PARENT_FOLDER_ID` | ✅ | жёстко вшит в код | ID папки Google Drive для отчётов |
| `MIN_SPEND` | — | `0` | Минимальный расход для включения кампании |
| `REPORT_SHEETS_FONT` | — | `Comfortaa` | Шрифт Google Sheets |

**Важно**: значения по умолчанию для `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` и `GOOGLE_DRIVE_PARENT_FOLDER_ID` жёстко прописаны в коде как fallback — это продовые значения конкретного инстанса. При развёртывании нового инстанса **обязательно** переопределить через `.env`.

---

## 5. Конфигурационные файлы

### 5.1 `config/meta_tokens.json`

```json
{
  "business_managers": [
    {"name": "BG5", "token": "EAAG..."},
    {"name": "BG6", "token": "EAAG..."}
  ]
}
```

- Читается через `config.load_bm_tokens()`
- Записывается через `config.save_bm_tokens()` (бот через меню ⚙️ → 🔑 BM+Token)
- Автоматически исправляет типографские кавычки `"` → `"` в именах BM

### 5.2 `~/.claude/.google/service_account.json`

Стандартный JSON сервисного аккаунта Google. Приоритет над OAuth2.
Сервисный аккаунт должен иметь **Editor**-доступ к папке Google Drive (расшарить вручную).

Обязательные Google API:
- Google Drive API
- Google Sheets API

### 5.3 `~/.claude/.google/token.json`

OAuth2 user credentials. Генерируется через:
- Бот: ⚙️ Settings → 🔐 Google OAuth → вставить код
- CLI: `python reauth_google.py`

Формат: стандартный `google.oauth2.credentials.Credentials.to_json()`.
Поддерживается также YAML-обёртка формата `default: '...'`.

### 5.4 `~/.claude/.google/client_secret.json`

OAuth2 client secret от Google Cloud Console (тип приложения: Desktop).
Нужен только если используется OAuth2 (не SA).

### 5.5 `custom_report_params.json`

Автоматически создаётся при первом изменении параметров Custom Report.
```json
{"level": "ad", "period": "last_7d", "custom_start": "", "custom_end": "", "geo": "all"}
```

---

## 6. Meta Graph API

### Endpoint

```
GET https://graph.facebook.com/v22.0/{account_id}/campaigns
```

### Параметры запроса

```
fields=id,name,status,daily_budget,insights.date_preset(today){
  spend,impressions,clicks,reach,actions,action_values,unique_actions,date_start
}
```

### Фильтры кампаний

Кампания включается в отчёт если:
1. Название начинается с двух заглавных букв `[A-Z]{2}` (GEO-код)
2. Название НЕ начинается с `[` (исключение: boosted posts)
3. Расход за период > `MIN_SPEND` (по умолчанию 0, т.е. исключаются только нулевые)

### Метрики и их расчёт

| Поле | Источник | Формула |
|------|---------|---------|
| spend | API | прямо |
| impressions | API | прямо |
| clicks | unique_actions[link_click] | прямо |
| reach | API | прямо |
| leads | actions[offsite_conversion.fb_pixel_lead] | прямо |
| registrations | actions[offsite_conversion.fb_pixel_complete_registration] | прямо |
| purchases | actions[offsite_conversion.fb_pixel_purchase] | прямо |
| cpa | calculated | spend / purchases |
| reg2dep | calculated | purchases / registrations × 100 |
| cpr | calculated | spend / registrations |
| inst2reg | calculated | registrations / landing_page_views × 100 |
| cpi | calculated | spend / leads |
| click2inst | calculated | landing_page_views / clicks × 100 |
| cpc | calculated | spend / clicks |
| ctr | calculated | clicks / impressions × 100 |
| cpm | calculated | spend / impressions × 1000 |

### Обработка ошибок API

- `TokenExpiredError` → BM помечается как `fetch_error` в листе Верификация, остальные BM продолжают
- Прочие ошибки → логируются, BM помечается как `fetch_error`

---

## 7. Google Sheets: структура отчёта

### Имя файла

- Campaign Report: `META_Report_DD-MM-YYYY` (дата = `date_start` из API)
- Custom Report: `Custom_Report_DD-MM-YYYY`

### Родительская папка

`GOOGLE_DRIVE_PARENT_FOLDER_ID` → подпапка `Campaign_Reports` создаётся автоматически.

### Листы

- По одному листу на каждый GEO (AR, PE, CL, BR, …)
- Лист `Верификация` — все аккаунты с результатом и статусом
- Лист `Пороги` — пороговые значения метрик (только Campaign Report)

### Колонки (A–W, 23 штуки)

```
A: Кабинет (BM - Account)
B–E: Кампания (название разбито по | на 4 ячейки)
F: Тип бюджета (DAILY/LIFETIME)
G: Бюджет ($)
H: Статус (ACTIVE/PAUSED, жирный, зелёный если ACTIVE)
I: Расход ($)
J: Покупки
K: CPA ($)
L: Reg2Dep (%)
M: Регистрации
N: CPR ($)
O: Inst2Reg (%)
P: Лиды
Q: CPI ($)
R: Click2Inst (%)
S: Unique Clicks
T: CPC ($)
U: CTR (%)
V: CPM ($)
W: Охват
```

### Форматирование

- Шрифт: `REPORT_SHEETS_FONT` (по умолчанию Comfortaa) — везде
- Заголовок: size 12, bold, center, bg `#666666` (rgb 0.4,0.4,0.4), белый текст, фильтр
- Тоталы: size 12, bold, bg `#CCCCCC` (rgb 0.8,0.8,0.8)
- Статус ACTIVE: тёмно-зелёный текст `#6AA84F`
- Числовые колонки (I–V): правое выравнивание
- Бюджет (G): центр
- Числа: формат `X,XX` с запятой как разделителем дробной части
- Нулевые значения: `-`
- Автоподбор ширины колонок
- Заморозка строки 1
- Сортировка строк данных: Покупки ↓ → Регистрации ↓ → Лиды ↓ → Unique Clicks ↓

### Поведение при перезаписи

Если файл с таким именем уже существует — **полностью перезаписывается** (очищаются все листы).
Поиск по имени в Drive API: `name='...' and '{PARENT}' in parents and trashed=false`.

---

## 8. Telegram-бот: навигация

### Архитектура меню

Бот использует **Reply Keyboard** (постоянное меню снизу) для всей навигации.
Inline keyboard используется **только** для подтверждения удаления BM.

### Иерархия меню

```
Главное (M_MAIN)
├── 📊 Campaign Report (M_CAMPAIGN)
│   ├── ▶️ Make Report          → запуск пайплайна
│   ├── 🔄 Recurring (M_RECURRING)
│   │   ├── ▶️ Start
│   │   ├── ⏹️ Stop
│   │   └── ◀️ Back → Campaign
│   └── ◀️ Back → Main
├── 📈 Custom Report (M_CUSTOM)
│   ├── 🚀 Make Report          → запуск custom-пайплайна
│   ├── 📊 Level (M_LEVEL)
│   │   ├── 🏢 Campaign / 📦 Adset / 🎯 Ad
│   │   └── ◀️ Back → Custom
│   ├── 📅 Period (M_PERIOD)
│   │   ├── Today/Yesterday/Last 7d/Last 30d/This month/Maximum/Custom
│   │   └── ◀️ Back → Custom
│   ├── 🌍 GEO                  → ввод текста (AR,PE,CL или all)
│   └── ◀️ Back → Main
├── ℹ️ Status (M_STATUS)
│   ├── ⏹️ Stop Monitoring       → только если активен
│   └── ◀️ Back → Main
└── ⚙️ Settings (M_SETTINGS)
    ├── ⏱️ Period               → ввод числа (мин, минимум 30)
    ├── 🔑 BM+Token (M_BM_LIST)
    │   ├── 🗑️ {BM Name}        → inline-подтверждение удаления
    │   ├── ➕ Add BM            → ввод имени → ввод токена
    │   └── ◀️ Back → Settings
    ├── 🔐 Google OAuth         → ввод кода авторизации
    └── ◀️ Back → Main
```

### Состояния user_data

```python
ctx.user_data["menu"]        # текущее меню: "main"|"campaign"|"recurring"|"custom"|"level"|"period"|"status"|"settings"|"bm_list"
ctx.user_data["waiting_for"] # ожидание ввода: "geo"|"custom_date"|"period_minutes"|"bm_name"|"bm_token"|"oauth_code"|None
ctx.user_data["bm_name_input"] # промежуточное имя BM при добавлении
```

### Карта переходов "Back"

```python
{
    "campaign":  "main",
    "recurring": "campaign",
    "custom":    "main",
    "level":     "custom",
    "period":    "custom",
    "status":    "main",
    "settings":  "main",
    "bm_list":   "settings",
}
```

### Карта возврата из режима ввода текста

```python
{
    "geo":            "custom",
    "custom_date":    "custom",
    "period_minutes": "settings",
    "bm_name":        "bm_list",
    "bm_token":       "bm_list",
    "oauth_code":     "settings",
}
```

---

## 9. MonitoringWorker (Recurring)

- Работает в отдельном daemon-потоке
- Запускает `pipeline_fn()` каждые `period_minutes` минут (минимум 30)
- При ошибке шлёт `notify_fn(f"❌ Ошибка мониторинга: {e}")`
- После каждого успешного запуска шлёт `_send_summary()` — компактная таблица по GEO
- Отслеживает дельту расходов (✅ рост >5%, ❗ падение >5%)
- `transform._report_url` — URL Google Sheets, добавляется к сводке если присутствует

### Формат сводки

```
📈 DD.MM.YYYY HH:MM
AR | $1 250 | 12 | $104,17 | 48 | $26,04 | 120 | $10,42
PE | $890  | 8  | $111,25 | 32 | $27,81 | 95  | $9,37
—
Total: $2 780
🔗 https://docs.google.com/spreadsheets/d/.../edit
```

Колонки: `GEO | Расход | Покупки | CPA | Регистрации | CPR | Лиды | CPI`

---

## 10. Google авторизация

### Приоритет

```
1. GOOGLE_SERVICE_ACCOUNT_PATH (или ~/.claude/.google/service_account.json)
   → если файл существует, используется сервисный аккаунт

2. GOOGLE_TOKEN_PATH + GOOGLE_CLIENT_SECRET_PATH
   → OAuth2 user credentials
   → если токен истёк и есть refresh_token → авторефреш
   → обновлённый токен записывается обратно в token.json
```

### OAuth2 flow в боте

1. Пользователь жмёт ⚙️ Settings → 🔐 Google OAuth
2. Бот генерирует auth URL (InstalledAppFlow, redirect_uri=OOB)
3. Пользователь открывает URL, авторизуется, копирует код
4. Вставляет код в чат
5. Бот вызывает `flow.fetch_token(code=...)`, сохраняет `creds.to_json()` → token.json

**Важно**: flow пересоздаётся при получении кода (stateless), не хранится в памяти между запросами.

---

## 11. Запуск и управление процессом

### Запуск

```bash
cd /path/to/META_Report_v1.1
source .venv/bin/activate
nohup python run_bot.py >> /tmp/meta_bot.log 2>&1 &
```

### Проверка

```bash
pgrep -af run_bot.py
tail -20 /tmp/meta_bot.log
```

### Остановка

```bash
pkill -f run_bot.py
```

### Перезапуск

```bash
pkill -f run_bot.py
sleep 1
nohup python run_bot.py >> /tmp/meta_bot.log 2>&1 &
```

**Критично**: никогда не запускать два экземпляра одновременно — Telegram вернёт `Conflict: terminated by other getUpdates request` и навигация сломается (состояние меню хранится в памяти одного процесса).

---

## 12. Режим пайплайна без бота

```bash
python run.py
```

Запускает `Orchestrator` напрямую: `StatFetch → DataTransform → SheetsWriter → TelegramNotifier`.
Не требует Telegram-бота. Используется для ручного запуска или cron.

---

## 13. Тесты

```bash
source .venv/bin/activate
pytest tests/ -v
```

Покрыты: модели, трансформации, бот-состояние, Google Auth, StatFetch (mock), SheetsWriter (mock), мониторинг.

---

## 14. Типичные сбои и диагностика

### Бот не отвечает

1. Проверить, запущен ли процесс: `pgrep -af run_bot.py`
2. Смотреть лог: `tail -50 /tmp/meta_bot.log`
3. Убедиться что только один экземпляр: если несколько — убить все, запустить один

### `Token expired for BM...`

- Токен Meta истёк или отозван
- Действие: сгенерировать новый токен в Meta Business Manager → обновить через ⚙️ Settings → 🔑 BM+Token

### `Google API 403 / 404`

- Для SA: сервисный аккаунт не имеет доступа к папке Drive → расшарить папку на email SA
- Для OAuth2: токен истёк и не обновился → переавторизоваться через ⚙️ Settings → 🔐 Google OAuth

### Пустой отчёт / нет данных

- Все кампании с нулевым расходом отфильтрованы (`MIN_SPEND`)
- Нет кампаний с GEO-паттерном (`[A-Z]{2}` в начале названия)
- Дата в отчёте берётся из `date_start` в ответе API, а не из системной даты

### `client_secret.json не найден`

- Путь: `~/.claude/.google/client_secret.json`
- Или переопределить через `GOOGLE_CLIENT_SECRET_PATH` в `.env`

### Меню не появляется

- Отправить `/start` — это инициализирует Reply Keyboard
- Reply Keyboard не передаётся при обычных сообщениях, только при `/start` или после смены меню

---

## 15. Переменные состояния в памяти процесса

Вся навигация меню хранится в `Application.user_data` (python-telegram-bot) — **in-memory, не персистентна**. При перезапуске бота состояние сбрасывается. Это нормально: пользователь жмёт `/start` и всё восстанавливается.

`custom_report_params.json` — единственное персистентное состояние, записывается на диск при каждом изменении параметров.

---

## 16. Зависимости

```
python-telegram-bot>=20.0,<21.0   # async Telegram bot framework
requests==2.32.3                  # Meta API calls (sync)
google-api-python-client==2.154.0 # Google Sheets/Drive API
google-auth==2.37.0               # Google credential management
google-auth-oauthlib==1.2.1       # OAuth2 flow
python-dotenv==1.0.1              # .env loading
pytest==8.3.4                     # tests
pytest-mock==3.14.0               # mocking in tests
```

---

## 17. Чеклист развёртывания нового инстанса

- [ ] Python 3.10+, pip, venv
- [ ] `pip install -r requirements.txt`
- [ ] Создан Telegram-бот через @BotFather
- [ ] Получен `chat_id` (через @userinfobot)
- [ ] Заполнен `.env` (токен, chat_id, папка Drive)
- [ ] Создан `config/meta_tokens.json` с хотя бы одним BM
- [ ] Настроена Google-авторизация (SA или OAuth2)
- [ ] Папка Google Drive расшарена на SA (если используется SA)
- [ ] Бот запущен: `nohup python run_bot.py >> bot.log 2>&1 &`
- [ ] Отправлена команда `/start` в Telegram
- [ ] Нажата кнопка ▶️ Make Report — убедиться что отчёт создан и пришла сводка
