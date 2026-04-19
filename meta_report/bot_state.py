"""Persistent storage for Custom Report parameters."""
from __future__ import annotations
import dataclasses, json, os, re
from datetime import datetime
from .models import CustomReportParams

_DEFAULT_STATE_FILE = os.path.join(os.path.dirname(__file__), "..", "custom_report_params.json")
_MONITORING_STATE_FILE = os.path.join(os.path.dirname(__file__), "..", "monitoring_state.json")
import sys as _sys
if _sys.modules.get(__name__) is None or not hasattr(_sys.modules.get(__name__, object()), "STATE_FILE"):
    STATE_FILE = _DEFAULT_STATE_FILE
_GEO_CODE_RE = re.compile(r"^[A-Z]{2}$")


def _state_file() -> str:
    """Return current STATE_FILE path (supports monkeypatching in tests)."""
    import sys
    return sys.modules[__name__].STATE_FILE


def load_params() -> CustomReportParams:
    try:
        with open(_state_file()) as f:
            data = json.load(f)
        valid_fields = {f.name for f in dataclasses.fields(CustomReportParams)}
        return CustomReportParams(**{k: v for k, v in data.items() if k in valid_fields})
    except Exception:
        return CustomReportParams()


def save_params(params: CustomReportParams) -> None:
    path = _state_file()
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(dataclasses.asdict(params), f)
    os.replace(tmp, path)


def validate_geo(raw: str) -> tuple[bool, str]:
    """Return (ok, normalized_value|error_msg). 'all' is always valid."""
    stripped = raw.strip()
    if stripped.lower() == "all":
        return True, "all"
    codes = [c.strip() for c in stripped.split(",") if c.strip()]
    if not codes:
        return False, "Введите коды GEO или 'all'"
    for code in codes:
        if not _GEO_CODE_RE.match(code):
            return False, f"Неверный код: {code!r} (нужно 2 заглавные буквы, например AR)"
    return True, ",".join(codes)


def validate_custom_dates(raw: str) -> tuple[bool, str, str]:
    """Parse 'DD-MM-YYYY DD-MM-YYYY'. Returns (ok, start_str, end_str|error_msg)."""
    parts = raw.strip().split()
    if len(parts) != 2:
        return False, "", "Нужно два значения: ДД-ММ-ГГГГ ДД-ММ-ГГГГ"
    fmt = "%d-%m-%Y"
    try:
        start = datetime.strptime(parts[0], fmt)
        end = datetime.strptime(parts[1], fmt)
    except ValueError:
        return False, "", "Неверный формат. Используй ДД-ММ-ГГГГ ДД-ММ-ГГГГ"
    if end <= start:
        return False, "", "Конечная дата должна быть строго позже начальной (минимум 1 день)"
    return True, parts[0], parts[1]


def load_monitoring_state() -> dict:
    """Return {running: bool, period_minutes: int}."""
    try:
        with open(_MONITORING_STATE_FILE) as f:
            data = json.load(f)
        return {
            "running": bool(data.get("running", False)),
            "period_minutes": int(data.get("period_minutes", 30)),
        }
    except Exception:
        return {"running": False, "period_minutes": 30}


def save_monitoring_state(running: bool, period_minutes: int) -> None:
    tmp = _MONITORING_STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"running": running, "period_minutes": period_minutes}, f)
    os.replace(tmp, _MONITORING_STATE_FILE)


def validate_period(raw: str) -> tuple[bool, int | str]:
    """Validate monitoring period. Returns (True, int_minutes) or (False, error_msg)."""
    stripped = raw.strip()
    try:
        minutes = int(stripped)
    except ValueError:
        return False, "Введите целое число (минуты)"
    if minutes < 30:
        return False, "Минимальный период — 30 минут"
    return True, minutes
