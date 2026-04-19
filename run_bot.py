#!/usr/bin/env python3
"""Telegram bot entry point. Run as persistent process with auto-restart."""
import asyncio
import logging
import logging.handlers
import os
import signal
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

LOG_FILE = Path("/tmp/meta_bot_v13.log")
PID_FILE = Path("/tmp/meta_bot.pid")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        ),
    ],
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

_shutdown = False


def _on_signal(signum, frame):
    global _shutdown
    logger.info("Signal %s received — shutting down.", signum)
    _shutdown = True


signal.signal(signal.SIGTERM, _on_signal)
signal.signal(signal.SIGINT, _on_signal)


def _acquire_pid_lock() -> bool:
    """Return True if we got the lock, False if another instance is already running."""
    if PID_FILE.exists():
        try:
            existing_pid = int(PID_FILE.read_text().strip())
            os.kill(existing_pid, 0)  # raises if process is dead
            logger.error("Another instance already running (PID %d). Exiting.", existing_pid)
            return False
        except (ProcessLookupError, ValueError):
            pass  # stale PID file
    PID_FILE.write_text(str(os.getpid()))
    return True


def _release_pid_lock() -> None:
    try:
        # Only remove if it's our PID
        if PID_FILE.exists() and PID_FILE.read_text().strip() == str(os.getpid()):
            PID_FILE.unlink()
    except Exception:
        pass


def main():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "8677211191:AAGwImfLULBWq4zTdHKBsWuDdV_ApiEdlL4")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "1701192318")

    if not token:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        sys.exit(1)

    if not _acquire_pid_lock():
        sys.exit(1)

    try:
        _run(token, chat_id)
    finally:
        _release_pid_lock()


def _run(token: str, chat_id: str) -> None:
    from meta_report.bot import build_app

    attempt = 0
    backoff = 5
    max_backoff = 120

    while not _shutdown:
        attempt += 1
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            logger.info("Starting bot polling (attempt #%d)...", attempt)
            app = build_app(token=token, chat_id=chat_id)
            app.run_polling(allowed_updates=["message", "callback_query"])
            # run_polling returned normally — either clean shutdown or unexpected exit
            if _shutdown:
                break
            logger.warning("run_polling exited without error — restarting in %ds.", backoff)
        except KeyboardInterrupt:
            logger.info("KeyboardInterrupt — stopping.")
            break
        except Exception:
            logger.exception("Bot crashed on attempt #%d — restarting in %ds.", attempt, backoff)

        if _shutdown:
            break

        time.sleep(backoff)
        backoff = min(backoff * 2, max_backoff)   # exponential backoff, cap at 2 min

        logger.info("Bot process exited cleanly.")


if __name__ == "__main__":
    main()
