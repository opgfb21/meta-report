# Рестарт Meta Report Telegram Bot

## Расположение

```
/home/ubuntu/Projects/CLAUDECLAW/META_Report_v1.1/
```

PID-файл бота: `/tmp/meta_bot.pid`  
Лог-файл бота: `/tmp/meta_bot_v13.log`

---

## 1. Проверить — запущен ли бот

```bash
ps aux | grep run_bot.py | grep -v grep
```

Если есть строка с `.venv/bin/python run_bot.py` — бот работает.  
Если пусто — не запущен.

Также можно проверить через PID-файл:

```bash
cat /tmp/meta_bot.pid
```

---

## 2. Остановить бот

```bash
kill $(cat /tmp/meta_bot.pid)
```

Если PID-файл не существует или процесс завис — принудительно:

```bash
pkill -f run_bot.py
```

Убедиться, что процесс завершён:

```bash
ps aux | grep run_bot.py | grep -v grep
```

Вывод должен быть пустым.

---

## 3. Запустить бот

```bash
cd /home/ubuntu/Projects/CLAUDECLAW/META_Report_v1.1
nohup .venv/bin/python run_bot.py > /dev/null 2>&1 &
echo "Bot started, PID: $!"
```

---

## 4. Рестарт одной командой (стоп + старт)

```bash
pkill -f run_bot.py; sleep 2; \
cd /home/ubuntu/Projects/CLAUDECLAW/META_Report_v1.1 && \
nohup .venv/bin/python run_bot.py > /dev/null 2>&1 & \
echo "Restarted, PID: $!"
```

---

## 5. Проверить логи

Последние 50 строк:

```bash
tail -50 /tmp/meta_bot_v13.log
```

Следить в реальном времени:

```bash
tail -f /tmp/meta_bot_v13.log
```

Признак нормальной работы в логах:

```
[INFO] __main__: Starting bot polling (attempt #1)...
[INFO] telegram.ext.Application: Application started
```

---

## 6. Полный цикл: проверка → рестарт → проверка логов

```bash
# Шаг 1: смотрим статус
ps aux | grep run_bot.py | grep -v grep

# Шаг 2: останавливаем
pkill -f run_bot.py && sleep 2

# Шаг 3: запускаем
cd /home/ubuntu/Projects/CLAUDECLAW/META_Report_v1.1
nohup .venv/bin/python run_bot.py > /dev/null 2>&1 &
echo "PID: $!"

# Шаг 4: проверяем логи
sleep 3 && tail -20 /tmp/meta_bot_v13.log
```
