# Meta Report — AI Agent Reference

Техническая документация для AI-агентов, которые обслуживают или развёртывают этот проект.

---

## Архитектура пайплайна

```
Meta Graph API
    └── Stat_Fetch          — забирает сырые данные из всех BM/аккаунтов
            └── Data_Transform  — фильтрация, метрики, GEO-группировка
                    └── Sheets_Writer   — запись в Google Sheets
                            └── TelegramNotifier — сводка в чат
```

Точки входа:
- `run_bot.py` — Telegram-бот с интерактивным меню
- `run.py` — пайплайн напрямую (без бота, для cron)

---

## Агенты

### Meta_To_Sheets (оркестратор)

**Файл:** `META_Report_v1.1/AGENT.md`

Запускает полный пайплайн: Stat_Fetch → Data_Transform → Sheets_Writer.

**Триггеры:** "выгрузи статистику в таблицу", "сделай отчёт", "run report", "daily report"

**Параметры:**
| Параметр | Обязательный | По умолч. | Описание |
|---|:---:|---|---|
| `config_path` | — | `config/meta_tokens.json` | Путь к токенам BM |
| `min_spend` | — | `0` | Пропускать кампании с расходом ниже |
| `sort_by` | — | `spend` | Поле сортировки |

**Период:** всегда сегодня. Дата берётся из `date_start` поля API.

**Итоговое сообщение:**
```
✅ Отчёт готов!
📅 Дата: {DD-MM-YYYY}
📊 ГЕО: AR, PE, CL, BR
🔢 Кампаний: 91 | Пропущено: 3
🔗 https://docs.google.com/spreadsheets/d/.../edit
```

---

### Stat_Fetch

**Файл:** `agents/stat-fetch/AGENT.md`

Обходит все BM из `config/meta_tokens.json`, для каждого аккаунта запрашивает кампании и инсайты.

**Триггеры:** "fetch stats", "выгрузи статистику", "pull ads data"

**Meta API endpoint:**
```
GET https://graph.facebook.com/v22.0/{account_id}/campaigns
?fields=id,name,status,daily_budget,
  insights.date_preset(today){spend,impressions,clicks,reach,actions,unique_actions,date_start}
&limit=100
&access_token={token}
```

**Фильтры кампаний:**
1. Название начинается с двух заглавных букв `[A-Z]{2}` — GEO-код
2. Название НЕ начинается с `[` — исключение boosted posts
3. Расход > `MIN_SPEND` (по умолчанию 0)

**Поля из `actions`:**
| action_type | Поле |
|---|---|
| `offsite_conversion.fb_pixel_lead` | `leads` |
| `offsite_conversion.fb_pixel_complete_registration` | `registrations` |
| `offsite_conversion.fb_pixel_purchase` | `purchases` |
| `link_click` | `link_clicks` |

**Обработка ошибок:**
- Код 190 (токен истёк) → BM помечается `fetch_error`, остальные продолжают
- Rate limit (4/17) → ждать 60с, повторить один раз
- Типографские кавычки в именах BM → заменять на прямые перед парсингом

**Формат вывода:**
```json
{
  "meta": { "fetched_at": "...", "date": "YYYY-MM-DD", "rows_total": N },
  "rows": [ { "bm_name", "account_id", "account_name", "campaign_id",
               "campaign_name", "campaign_daily_budget", "campaign_status",
               "date_start", "spend", "reach", "unique_clicks", "link_clicks",
               "leads", "registrations", "purchases" } ],
  "verification": [ { "bm_name", "account_name", "account_id", "status", "rows_fetched", "error" } ],
  "errors": []
}
```

**Статусы верификации:** `disabled` | `active - no_data` | `active - fetch_ok` | `active - fetch_error`

---

### Data_Transform

**Файл:** `agents/data-transform/AGENT.md`

Принимает вывод Stat_Fetch, считает метрики, группирует по GEO.

**Триггеры:** "transform data", "calculate metrics", "посчитай метрики"

**Параметры:**
| Параметр | По умолч. |
|---|---|
| `sort_by` | `spend` |
| `sort_order` | `desc` |
| `min_spend` | `0` |

**Метрики:**

| Поле | Формула |
|---|---|
| CPA | spend / purchases |
| Reg2Dep | purchases / registrations × 100 |
| CPR | spend / registrations |
| Inst2Reg | registrations / leads × 100 |
| CPI | spend / leads |
| Click2Inst | leads / link_clicks × 100 |
| CPC | spend / link_clicks |
| CTR | link_clicks / reach × 100 |
| CPM | spend / reach × 1000 |

Деление на 0 → `null`. Округление: 2 знака.

**Правило GEO:** первые 2 символа названия кампании, оба заглавные латинские. Иначе — строка скипается.

**Тоталы:** пересчитываются из суммарных значений (не среднее), для каждой GEO-группы отдельно.

**Сортировка строк данных:** Покупки ↓ → Регистрации ↓ → Лиды ↓ → Unique Clicks ↓

**Формат вывода:**
```json
{
  "meta": { "date": "YYYY-MM-DD", "rows_input": N, "rows_output": N, "rows_skipped_geo": N, "geos": ["AR", "PE"] },
  "geo_groups": {
    "AR": { "rows": [...], "totals": {...} }
  },
  "verification": [...],
  "skipped": [ { "campaign_name": "...", "reason": "invalid GEO prefix" } ]
}
```

---

### Sheets_Writer

**Файл:** `agents/sheets-writer/AGENT.md`

Записывает вывод Data_Transform в Google Sheets.

**Триггеры:** "write to sheets", "запиши в таблицу", "create report in sheets"

**Имя файла:** `META_Report_DD-MM-YYYY`  
**Папка:** `Campaign_Reports` (подпапка `GOOGLE_DRIVE_PARENT_FOLDER_ID`)

**Если файл существует** → полностью перезаписать (очистить все листы).

**Структура листов:**
- По одному листу на GEO (AR, PE, CL, BR, ...)
- Лист `Верификация` — все аккаунты с результатом

**Структура колонок (A–W):**

| Кол | Поле | Формат |
|---|---|---|
| A | Кабинет (BM - Account) | — |
| B–E | Кампания (разбивка по `\|` на 4 ячейки) | — |
| F | Тип бюджета | center |
| G | Бюджет ($) | center |
| H | Статус | center, bold; ACTIVE → `#6AA84F` |
| I | Расход ($) | right |
| J | Покупки | right |
| K | CPA ($) | right |
| L | Reg2Dep (%) | right |
| M | Регистрации | right |
| N | CPR ($) | right |
| O | Inst2Reg (%) | right |
| P | Лиды | right |
| Q | CPI ($) | right |
| R | Click2Inst (%) | right |
| S | Unique Clicks | right |
| T | CPC ($) | right |
| U | CTR (%) | right |
| V | CPM ($) | right |
| W | Охват | right |

**Форматирование:**
- Шрифт: Comfortaa везде
- Заголовок: размер 12, bold, center, bg `#666666`, белый текст, фильтр
- Тоталы: размер 12, bold, bg `#CCCCCC`
- Числа: `X,XX` (запятая как разделитель), нули → `-`
- Автоподбор ширины, заморозка строки 1

**Формат вывода:**
```json
{
  "status": "success",
  "spreadsheet_id": "...",
  "spreadsheet_url": "https://docs.google.com/spreadsheets/d/.../edit",
  "filename": "META_Report_DD-MM-YYYY",
  "sheets_written": ["AR", "PE", "Верификация"],
  "rows_written": N
}
```

---

## Google авторизация

Приоритет:
1. `GOOGLE_SERVICE_ACCOUNT_PATH` (или `~/.google/service_account.json`) — если файл существует
2. `GOOGLE_TOKEN_PATH` + `GOOGLE_CLIENT_SECRET_PATH` — OAuth2

OAuth2 авторефреш: если токен истёк и есть `refresh_token` → обновляется автоматически, записывается обратно в `token.json`.

Обязательные Google API: Drive API, Sheets API.

---

## Переменные окружения

| Переменная | Обязательная | По умолч. | Описание |
|-----------|:---:|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | — | Токен бота |
| `TELEGRAM_CHAT_ID` | ✅ | — | ID чата |
| `META_CONFIG_PATH` | — | `./config/meta_tokens.json` | Токены BM |
| `META_API_VERSION` | — | `v22.0` | Версия Graph API |
| `GOOGLE_SERVICE_ACCOUNT_PATH` | — | `~/.google/service_account.json` | SA JSON |
| `GOOGLE_TOKEN_PATH` | — | `~/.google/token.json` | OAuth2 token |
| `GOOGLE_CLIENT_SECRET_PATH` | — | `~/.google/client_secret.json` | OAuth2 secret |
| `GOOGLE_DRIVE_PARENT_FOLDER_ID` | ✅ | — | ID папки Drive |
| `MIN_SPEND` | — | `0` | Порог расхода |
| `REPORT_SHEETS_FONT` | — | `Comfortaa` | Шрифт таблицы |

---

## Запуск и управление процессом

```bash
# Запуск
nohup python run_bot.py >> bot.log 2>&1 &

# Проверка
pgrep -af run_bot.py
tail -20 bot.log

# Остановка
pkill -f run_bot.py

# Перезапуск
pkill -f run_bot.py && sleep 1 && nohup python run_bot.py >> bot.log 2>&1 &
```

**Критично:** никогда не запускать два экземпляра одновременно.

---

## Диагностика

| Симптом | Причина | Действие |
|---------|---------|----------|
| Бот не отвечает | Процесс упал | `pgrep -af run_bot.py`, смотреть лог |
| `Conflict: terminated by other getUpdates` | 2 экземпляра | `pkill -f run_bot.py`, запустить один |
| `Token expired for BM...` | Токен Meta истёк | Обновить через ⚙️ Settings → 🔑 BM+Token |
| Google 403 | SA не имеет доступа к папке | Расшарить папку Drive на email SA |
| Пустой отчёт | Нулевой расход / нет GEO-кампаний | Проверить фильтры и названия кампаний |
| `client_secret.json не найден` | Неверный путь | `GOOGLE_CLIENT_SECRET_PATH` в `.env` |

---

## Чеклист развёртывания

- [ ] Python 3.10+, venv, `pip install -r requirements.txt`
- [ ] Telegram-бот создан через @BotFather, получен `chat_id`
- [ ] `.env` заполнен (токен, chat_id, папка Drive)
- [ ] `config/meta_tokens.json` создан с хотя бы одним BM
- [ ] Google-авторизация настроена (SA или OAuth2)
- [ ] Папка Drive расшарена на email SA (если SA)
- [ ] `nohup python run_bot.py >> bot.log 2>&1 &`
- [ ] Отправить `/start` боту
- [ ] Нажать ▶️ Make Report — убедиться что отчёт создан и пришла сводка
