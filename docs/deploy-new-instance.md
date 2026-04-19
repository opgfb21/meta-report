# Деплой META Report Bot на новый инстанс

## Для пользователя (что и зачем)

Бот работает как фоновый процесс на сервере. Он:
- Слушает команды из Telegram
- Забирает статистику из Meta Graph API (8 BM-аккаунтов, 58 адсов)
- Пишет ежедневные отчёты в Google Sheets
- Может делать отчёты по расписанию или вручную

Чтобы перенести бот на новый сервер нужно:
1. Скопировать код и конфиги
2. Поставить Python и зависимости
3. Перенести Google-авторизацию (самый сложный шаг)
4. Запустить бот и проверить что он отвечает

**Критические файлы, которые нельзя терять:**
- `~/.claude/.google/token.json` — OAuth-токен Google (привязан к аккаунту)
- `~/.claude/.google/client_secret.json` — секрет OAuth-приложения
- `config/meta_tokens.json` — токены всех BM (можно переполучить, но муторно)
- `.env` — настройки бота

---

## Для агента (пошаговая инструкция)

### Предусловия
- Python 3.12+
- Доступ к новому серверу по SSH или как агент запущен прямо на нём
- Интернет (для pip, Telegram API, Meta API, Google API)

---

### Шаг 1 — Скопировать код бота

На **старом** сервере:
```bash
# Создаём архив кода и конфига
cd /home/ubuntu/Projects/CLAUDECLAW
tar czf /tmp/meta_report_deploy.tar.gz \
  META_Report_v1.1/ \
  config/meta_tokens.json
```

Перенести архив на новый сервер (scp, rsync, S3 — что удобно).

На **новом** сервере:
```bash
mkdir -p ~/Projects/CLAUDECLAW
cd ~/Projects/CLAUDECLAW
tar xzf /tmp/meta_report_deploy.tar.gz
```

---

### Шаг 2 — Скопировать Google-авторизацию

На **старом** сервере:
```bash
tar czf /tmp/google_auth.tar.gz -C ~/.claude .google/
```

На **новом** сервере:
```bash
mkdir -p ~/.claude
tar xzf /tmp/google_auth.tar.gz -C ~/.claude
# Проверить что файлы на месте:
ls ~/.claude/.google/
# Должно быть: token.json, client_secret.json, service_account.json
```

> **Важно:** `token.json` содержит refresh_token — Google позволяет одновременно несколько активных сессий, поэтому копирование не инвалидирует старый сервер.

---

### Шаг 3 — Настроить .env на новом сервере

```bash
cd ~/Projects/CLAUDECLAW/META_Report_v1.1
```

Отредактировать `.env` — поправить пути под новую машину:

```env
TELEGRAM_BOT_TOKEN=8320608527:AAGEAyeYyEDsavj73ewrClBQc9fqEmznecQ
TELEGRAM_CHAT_ID=1701192318

META_CONFIG_PATH=/home/ubuntu/Projects/CLAUDECLAW/config/meta_tokens.json
META_API_VERSION=v22.0

GOOGLE_TOKEN_PATH=~/.claude/.google/token.json
GOOGLE_CLIENT_SECRET_PATH=~/.claude/.google/client_secret.json
GOOGLE_DRIVE_PARENT_FOLDER_ID=1sNnBRIkGVNOCUVtkkXiJmaHY6XIU0k1K
GOOGLE_SERVICE_ACCOUNT_PATH=/nonexistent

MIN_SPEND=0
REPORT_SHEETS_FONT=Comfortaa
```

Если пользователь не `ubuntu` — заменить `/home/ubuntu/` на нужный путь.

---

### Шаг 4 — Создать venv и поставить зависимости

```bash
cd ~/Projects/CLAUDECLAW/META_Report_v1.1
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

Проверить что версия telegram правильная:
```bash
.venv/bin/pip show python-telegram-bot | grep Version
# Должно быть 20.x
```

---

### Шаг 5 — Проверить конфигурацию без запуска бота

```bash
cd ~/Projects/CLAUDECLAW/META_Report_v1.1

# Проверить что мета-токены грузятся
.venv/bin/python -c "
from meta_report.config import load_bm_tokens
bms = load_bm_tokens()
print(f'BMs loaded: {len(bms)}')
for bm in bms:
    print(f'  - {bm[\"name\"]}')
"

# Проверить что Google авторизация работает
.venv/bin/python -c "
from meta_report.google_auth import get_credentials
creds = get_credentials()
print(f'Google auth OK, valid={creds.valid}')
"
```

Если Google-токен протух (valid=False) — обновить:
```bash
.venv/bin/python -c "
from meta_report.google_auth import get_credentials
from google.auth.transport.requests import Request
creds = get_credentials()
if not creds.valid:
    creds.refresh(Request())
    print('Token refreshed')
else:
    print('Token is valid')
"
```

Если refresh не помогает — нужна повторная OAuth-авторизация через `reauth_google.py` (требует браузер).

---

### Шаг 6 — Запустить бот

```bash
cd ~/Projects/CLAUDECLAW/META_Report_v1.1
nohup .venv/bin/python run_bot.py >> /tmp/meta_bot_v14.log 2>&1 &
echo "PID: $!"
```

Подождать 3 секунды и проверить что процесс живёт:
```bash
sleep 3 && ps aux | grep "[r]un_bot.py"
```

Проверить лог:
```bash
tail -20 /tmp/meta_bot_v14.log
# Должно быть: "Starting bot polling..." и "Application started"
```

---

### Шаг 7 — Проверить через Telegram

Написать боту `/start` или нажать кнопку в меню.

Бот должен ответить меню с кнопками: Campaign Report / Custom Report / Status / Settings.

---

### Шаг 8 — Остановить старый инстанс (если нужно)

**Важно:** два экземпляра бота с одним токеном конфликтуют (`Conflict: terminated by other getUpdates request`). Перед запуском нового — остановить старый:

```bash
# На старом сервере:
pkill -f "python run_bot.py"
```

Или если старый сервер уже недоступен — просто запустить новый, он вытеснит старый через Telegram API.

---

### Автозапуск (опционально)

Если нужен рестарт при падении — добавить в cron:

```bash
crontab -e
```

```cron
*/5 * * * * pgrep -f "run_bot.py" > /dev/null || (cd /home/ubuntu/Projects/CLAUDECLAW/META_Report_v1.1 && nohup .venv/bin/python run_bot.py >> /tmp/meta_bot_v14.log 2>&1 &)
```

---

### Диагностика — типичные ошибки

| Ошибка | Причина | Решение |
|--------|---------|---------|
| `Conflict: terminated by other getUpdates` | Два экземпляра бота с одним токеном | Убить старый процесс |
| `google.auth.exceptions.RefreshError` | Протух refresh_token | Повторная OAuth-авторизация (`reauth_google.py`) |
| `FileNotFoundError: meta_tokens.json` | Неправильный `META_CONFIG_PATH` в `.env` | Поправить путь |
| `ModuleNotFoundError` | venv не активирован или pip install не запускался | Повторить шаг 4 |
| Бот не отвечает в Telegram | Неправильный `TELEGRAM_BOT_TOKEN` в `.env` | Проверить токен |

---

## Файловая структура на новом сервере

```
~/
├── .claude/
│   └── .google/
│       ├── token.json          ← OAuth refresh token
│       ├── client_secret.json  ← OAuth app credentials
│       └── service_account.json← SA (не используется, но нужен файл)
└── Projects/CLAUDECLAW/
    ├── config/
    │   └── meta_tokens.json    ← BM tokens (8 BMs)
    └── META_Report_v1.1/
        ├── .env                ← env vars (отредактировать пути)
        ├── .venv/              ← virtualenv (создать на месте)
        ├── requirements.txt
        ├── run_bot.py          ← точка входа
        └── meta_report/        ← модуль бота
```
