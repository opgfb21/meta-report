"""Background monitoring worker: runs full pipeline every N minutes."""
import threading
import time
import logging
from datetime import datetime, timedelta
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class MonitoringWorker:
    def __init__(self, pipeline_fn: Callable, notify_fn: Callable[[str], None]):
        """
        pipeline_fn: callable that runs full pipeline and returns TransformResult
        notify_fn: callable(text) that sends a Telegram message
        """
        self._pipeline_fn = pipeline_fn
        self._notify_fn = notify_fn
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._period_minutes: int = 30
        self._next_run_at: Optional[datetime] = None
        self._lock = threading.Lock()
        self._last_geo_spends: dict[str, float] = {}
        self._last_total_spend: float = 0.0

    def start(self, period_minutes: int = 30) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._period_minutes = period_minutes
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)

    def set_period(self, minutes: int) -> None:
        with self._lock:
            self._period_minutes = minutes

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop_event.is_set())

    @property
    def next_run_at(self) -> Optional[datetime]:
        return self._next_run_at

    @property
    def period_minutes(self) -> int:
        return self._period_minutes

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._next_run_at = datetime.now() + timedelta(minutes=self._period_minutes)
            try:
                transform_result = self._pipeline_fn()
                self._send_summary(transform_result)
                del transform_result  # free ~50 MB before the 30-min sleep
            except Exception as e:
                logger.exception("Monitoring pipeline error: %s", e)
                try:
                    self._notify_fn(f"\u274c \u041e\u0448\u0438\u0431\u043a\u0430 \u043c\u043e\u043d\u0438\u0442\u043e\u0440\u0438\u043d\u0433\u0430: {e}")
                except Exception:
                    pass
            # Wait for period, checking stop event every second
            deadline = time.monotonic() + self._period_minutes * 60
            while time.monotonic() < deadline:
                if self._stop_event.is_set():
                    return
                time.sleep(1)

    def _send_summary(self, transform_result) -> None:
        """Send compact GEO summary. Format: GEO | spend | buys | CPA | regs | CPR | leads | CPI"""
        timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")

        def fmt_spend(v):
            if v is None or v == 0:
                return "-"
            return f"${int(round(v)):,}".replace(",", "\u00a0")

        def fmt(v):
            if v is None or v == 0:
                return "-"
            return f"${v:,.2f}".replace(",", "\u00a0").replace(".", ",")

        def fmt_int(v):
            if not v:
                return "0"
            return f"{v:,}".replace(",", "\u00a0")

        def delta_icon(curr: float, prev: float | None) -> str:
            if prev is None or prev == 0:
                return ""
            if curr > prev * 1.05:
                return " \u2705"
            if curr < prev * 0.95:
                return " \u2757"
            return ""

        current_geo_spends: dict[str, float] = {}
        messages = []
        for geo, group in sorted(transform_result.geo_groups.items()):
            t = group.totals
            current_geo_spends[geo] = t.spend
            prev_spend = self._last_geo_spends.get(geo)
            icon = delta_icon(t.spend, prev_spend)
            line = " | ".join([
                geo + icon,
                fmt_spend(t.spend),
                fmt_int(t.purchases),
                fmt(t.cpa),
                fmt_int(t.registrations),
                fmt(t.cpr),
                fmt_int(t.leads),
                fmt(t.cpi),
            ])
            messages.append(line)

        total_spend = sum(g.totals.spend for g in transform_result.geo_groups.values())
        prev_total = self._last_total_spend if self._last_total_spend else None
        total_delta = delta_icon(total_spend, prev_total)

        if messages:
            text = (
                f"\U0001f4ca {timestamp}\n"
                + "\n".join(messages)
                + f"\n—\nTotal{total_delta}: {fmt_spend(total_spend)}"
            )
            url = getattr(transform_result, "_report_url", "")
            if url:
                text += f"\n🔗 {url}"
            self._notify_fn(text)

        # Store for next run
        self._last_geo_spends = current_geo_spends
        self._last_total_spend = total_spend