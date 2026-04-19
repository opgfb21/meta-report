# Meta Report

Telegram-бот для автоматической выгрузки рекламной статистики из Meta (Facebook) Ads в Google Sheets.

---

## Что делает

- Забирает данные кампаний из **всех аккаунтов** Meta Business Manager
- Группирует по GEO (первые 2 символа названия кампании: AR, PE, CL, BR, PH, CO, ...)
- Считает производные метрики: CPA, CPR, CPI, CTR, CPM, Reg2Dep, Inst2Reg, Click2Inst
- Пишет отчёт в Google Sheets: шрифт Comfortaa, цветовые маркеры, тоталы, сортировка
- Отправляет краткую сводку в Telegram после каждой выгрузки
- Поддерживает **режим мониторинга** — автовыгрузка каждые N минут
- Управляется через постоянное reply-keyboard меню в Telegram
- Поддерживает **Custom Report**: уровень (campaign/adset/ad), период, GEO-фильтр

---

## Требования

| Компонент | Версия |
|-----------|--------|
| Python | 3.10 или новее |
| Доступ к интернету | Meta API + Google API |

---

## Развёртывание

### 1. Клонировать репозиторий

```bash
git clone https://github.com/opgfb21/meta-report.git
cd meta-report
```

### 2. Установить зависимости

```bash
python3 -m venv .venv
source .venv/bin/activate       # Linux / macOS
# .venv\Scripts\activate        # Windows

pip install -r requirements.txt
```

### 3. Создать Telegram-бота

1. Открой [@BotFather](https://t.me/BotFather) → `/newbot` → скопируй токен
2. Узнай свой `chat_id` через [@userinfobot](https://t.me/userinfobot) → `/start`

### 4. Настроить окружение

```bash
cp .env.example .env
```

Заполни `.env`:

```env
# Telegram
TELEGRAM_BOT_TOKEN=1234567890:XXXXXXXXXXXXXXXXXXXXXXXXXX
TELEGRAM_CHAT_ID=123456789

# Meta / Facebook
META_CONFIG_PATH=./config/meta_tokens.json
META_API_VERSION=v22.0

# Google
GOOGLE_SERVICE_ACCOUNT_PATH=~/.google/service_account.json
GOOGLE_DRIVE_PARENT_FOLDER_ID=<ID папки на Google Drive>

# Опционально
MIN_SPEND=0
REPORT_SHEETS_FONT=Comfortaa
```

### 5. Создать файл токенов Meta

```bash
mkdir -p config
```

`config/meta_tokens.json`:

```json
{
  "business_managers": [
    { "name": "BG5", "token": "EAAG..." },
    { "name": "BG6", "token": "EAAG..." }
  ]
}
```

Токен BM: [Business Manager](https://business.facebook.com) → Настройки → Интеграции → API и SDK → Системный токен. Права: `ads_read`, `business_management`.

### 6. Настроить Google авторизацию

**Вариант A: Сервисный аккаунт** (рекомендуется для серверов)

1. [Google Cloud Console](https://console.cloud.google.com) → IAM → Сервисные аккаунты → Создать
2. Включить: Google Drive API, Google Sheets API
3. Скачать JSON-ключ → сохранить как `~/.google/service_account.json`
4. Расшарить папку Google Drive на email сервисного аккаунта

**Вариант B: OAuth2** (для личного использования)

1. Google Cloud Console → Credentials → OAuth 2.0 Client ID → Desktop app
2. Скачать `client_secret.json` → сохранить как `~/.google/client_secret.json`
3. После запуска бота: ⚙️ Settings → 🔐 Google OAuth → вставить код

### 7. Настроить папку Google Drive

Скопировать ID папки из URL:
```
https://drive.google.com/drive/folders/1sNnBRIkGVNOCUVtkkXiJmaHY6XIU0k1K
                                        ↑ это GOOGLE_DRIVE_PARENT_FOLDER_ID
```

### 8. Запустить

```bash
source .venv/bin/activate
nohup python run_bot.py >> bot.log 2>&1 &
echo "PID: $!"
```

Первая команда боту: `/start` — появится постоянное меню.

---

## Управление через меню

```
[📊 Campaign Report]  [📈 Custom Report]
[ℹ️ Status]            [⚙️ Settings]
```

| Кнопка | Действие |
|--------|----------|
| 📊 Campaign Report → ▶️ Make Report | Разовая выгрузка всех кампаний за сегодня |
| 📊 Campaign Report → 🔄 Recurring | Автовыгрузка каждые N минут |
| 📈 Custom Report | Настраиваемый отчёт: уровень, период, GEO |
| ℹ️ Status | Статус мониторинга |
| ⚙️ Settings | Интервал, BM-токены, Google OAuth |

---

## Остановка и перезапуск

```bash
pkill -f run_bot.py
nohup python run_bot.py >> bot.log 2>&1 &
```

Никогда не запускай два экземпляра одновременно — Telegram вернёт `Conflict`.

---

## Запуск без бота (cron / ручной)

```bash
python run.py
```

Запускает пайплайн напрямую без Telegram-интерфейса.

---

## Тесты

```bash
pytest tests/ -v
```

---

## Структура проекта

```
meta-report/
├── meta_report/
│   ├── bot.py                   # Telegram-бот, меню, обработчики
│   ├── bot_state.py             # Custom Report params, валидация
│   ├── config.py                # Загрузка / сохранение BM-токенов
│   ├── models.py                # Датаклассы
│   ├── meta_api.py              # Клиент Meta Graph API
│   ├── stat_fetch.py            # Обход BM → аккаунты → кампании
│   ├── data_transform.py        # Метрики, GEO-группировка, тоталы
│   ├── sheets_writer.py         # Запись в Google Sheets
│   ├── custom_stat_fetch.py     # Custom Report: запрос данных
│   ├── custom_data_transform.py # Custom Report: трансформация
│   ├── custom_report_writer.py  # Custom Report: запись
│   ├── google_auth.py           # SA или OAuth2
│   ├── monitoring.py            # Фоновый воркер (Recurring)
│   ├── orchestrator.py          # Точка входа для run.py
│   └── telegram.py              # TelegramNotifier
├── config/
│   └── meta_tokens.json         # Токены BM (создать вручную, не коммитить)
├── tests/
├── run_bot.py                   # Точка входа бота
├── run.py                       # Запуск пайплайна без бота
├── reauth_google.py             # CLI-переавторизация Google OAuth
├── requirements.txt
└── .env.example
```

---

## Переменные окружения

| Переменная | Обязательная | Описание |
|-----------|:---:|---------|
| `TELEGRAM_BOT_TOKEN` | ✅ | Токен бота от @BotFather |
| `TELEGRAM_CHAT_ID` | ✅ | ID чата для уведомлений |
| `META_CONFIG_PATH` | — | Путь к `meta_tokens.json` (по умолч. `./config/meta_tokens.json`) |
| `META_API_VERSION` | — | Версия Graph API (по умолч. `v22.0`) |
| `GOOGLE_SERVICE_ACCOUNT_PATH` | — | Путь к SA JSON (приоритет над OAuth2) |
| `GOOGLE_TOKEN_PATH` | — | Путь к OAuth2 `token.json` |
| `GOOGLE_CLIENT_SECRET_PATH` | — | Путь к `client_secret.json` |
| `GOOGLE_DRIVE_PARENT_FOLDER_ID` | ✅ | ID родительской папки Drive |
| `MIN_SPEND` | — | Минимальный расход кампании (по умолч. `0`) |
| `REPORT_SHEETS_FONT` | — | Шрифт в таблице (по умолч. `Comfortaa`) |

---

## Частые проблемы

| Проблема | Решение |
|---------|---------|
| `TELEGRAM_BOT_TOKEN not set` | Проверь `.env` |
| `Token expired for BM...` | ⚙️ Settings → 🔑 BM+Token → обновить токен |
| `Conflict: terminated by other getUpdates` | Запущено 2 экземпляра — `pkill -f run_bot.py`, запустить один |
| Google API 403 | SA не имеет доступа к папке Drive → расшарить папку на email SA |
| Пустой отчёт | Все кампании с нулевым расходом (фильтр `MIN_SPEND`) |
| Меню не появляется | Отправить `/start` |

---

## Логи

```bash
tail -f bot.log
```
