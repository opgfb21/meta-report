import os
import requests

class TelegramNotifier:
    def __init__(self, token: str | None = None, chat_id: str | None = None):
        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN", "8677211191:AAGwImfLULBWq4zTdHKBsWuDdV_ApiEdlL4")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID", "1701192318")

    def send(self, text: str) -> None:
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        resp = requests.post(url, json={"chat_id": self.chat_id, "text": text}, timeout=10)
        resp.raise_for_status()

    def send_report(self, date: str, geos: list[str], campaigns: int, skipped: int, url: str) -> None:
        geo_str = ", ".join(geos)
        self.send(
            f"✅ Отчёт готов!\n"
            f"📅 Дата: {date}\n"
            f"📊 ГЕО: {geo_str}\n"
            f"🔢 Кампаний: {campaigns} | Пропущено: {skipped}\n"
            f"🔗 {url}"
        )

    def send_error(self, stage: str, error: str) -> None:
        self.send(f"❌ META Report failed at {stage}:\n{error}")
