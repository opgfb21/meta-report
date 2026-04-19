"""Telegram bot v2.0 — fully reply-keyboard driven for META Report."""
from __future__ import annotations
import logging
from telegram import (
    Update,
    InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton,
)
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    ContextTypes, MessageHandler, filters,
)
from .monitoring import MonitoringWorker
from .telegram import TelegramNotifier
from .bot_state import load_params, save_params, validate_geo, validate_custom_dates, load_monitoring_state, save_monitoring_state
from .models import CustomReportParams

logger = logging.getLogger(__name__)

# ── user_data keys ───────────────────────────────────────────────────────────
_MENU    = "menu"       # current menu state
_WAITING = "waiting_for"

# ── Menu states ──────────────────────────────────────────────────────────────
M_MAIN      = "main"
M_CAMPAIGN  = "campaign"
M_RECURRING = "recurring"
M_CUSTOM    = "custom"
M_LEVEL     = "level"
M_PERIOD    = "period"
M_STATUS    = "status"
M_SETTINGS  = "settings"
M_BM_LIST   = "bm_list"

# Back-navigation map
_PARENT = {
    M_CAMPAIGN:  M_MAIN,
    M_RECURRING: M_CAMPAIGN,
    M_CUSTOM:    M_MAIN,
    M_LEVEL:     M_CUSTOM,
    M_PERIOD:    M_CUSTOM,
    M_STATUS:    M_MAIN,
    M_SETTINGS:  M_MAIN,
    M_BM_LIST:   M_SETTINGS,
}

# Input-mode → menu to return to on Back/cancel
_INPUT_RETURN = {
    "geo":            M_CUSTOM,
    "custom_date":    M_CUSTOM,
    "period_minutes": M_SETTINGS,
    "bm_name":        M_BM_LIST,
    "bm_token":       M_BM_LIST,
    "oauth_code":     M_SETTINGS,
}

# ── Button labels ─────────────────────────────────────────────────────────────
BTN_BACK = "◀️ Back"

# Main
MENU_CAMPAIGN = "📊 Campaign Report"
MENU_CUSTOM   = "📈 Custom Report"
MENU_STATUS   = "ℹ️ Status"
MENU_SETTINGS = "⚙️ Settings"

# Campaign
BTN_MAKE_REPORT      = "▶️ Make Report"
BTN_RECURRING        = "🔄 Recurring"

# Recurring
BTN_RECURRING_START  = "▶️ Start"
BTN_RECURRING_STOP   = "⏹️ Stop"

# Custom
BTN_CUSTOM_MAKE      = "🚀 Make Report"
BTN_LEVEL            = "📊 Level"
BTN_PERIOD           = "📅 Period"
BTN_GEO              = "🌍 GEO"

# Level
BTN_LEVEL_CAMPAIGN   = "🏢 Campaign"
BTN_LEVEL_ADSET      = "📦 Adset"
BTN_LEVEL_AD         = "🎯 Ad"

# Period
BTN_PERIOD_TODAY     = "📅 Today"
BTN_PERIOD_YESTERDAY = "📅 Yesterday"
BTN_PERIOD_7D        = "📅 Last 7 days"
BTN_PERIOD_30D       = "📅 Last 30 days"
BTN_PERIOD_MONTH     = "📅 This month"
BTN_PERIOD_MAX       = "📅 Maximum"
BTN_PERIOD_CUSTOM    = "📅 Custom"

# Status
BTN_STOP_MONITORING  = "⏹️ Stop Monitoring"

# Settings
BTN_SETTINGS_PERIOD  = "⏱️ Period"
BTN_SETTINGS_BM      = "🔑 BM+Token"
BTN_SETTINGS_OAUTH   = "🔐 Google OAuth"

# BM list
BTN_BM_ADD           = "➕ Add BM"
BTN_BM_DELETE_PFX    = "🗑️ "

# Inline callback for delete confirmation
CB_BM_CONFIRM_PFX = "bm:confirm:"
CB_BM_CANCEL      = "bm:cancel"


# ── Reply keyboard builders ───────────────────────────────────────────────────
def _rk(*rows) -> ReplyKeyboardMarkup:
    """Shortcut: build a persistent, resized reply keyboard."""
    return ReplyKeyboardMarkup(
        [[KeyboardButton(b) for b in row] for row in rows],
        resize_keyboard=True,
        is_persistent=True,
    )

def _kb_main()      -> ReplyKeyboardMarkup:
    return _rk([MENU_CAMPAIGN, MENU_CUSTOM], [MENU_STATUS, MENU_SETTINGS])

def _kb_campaign()  -> ReplyKeyboardMarkup:
    return _rk([BTN_MAKE_REPORT, BTN_RECURRING], [BTN_BACK])

def _kb_recurring() -> ReplyKeyboardMarkup:
    return _rk([BTN_RECURRING_START, BTN_RECURRING_STOP], [BTN_BACK])

def _kb_custom()    -> ReplyKeyboardMarkup:
    return _rk([BTN_CUSTOM_MAKE], [BTN_LEVEL, BTN_PERIOD, BTN_GEO], [BTN_BACK])

def _kb_level()     -> ReplyKeyboardMarkup:
    return _rk([BTN_LEVEL_CAMPAIGN, BTN_LEVEL_ADSET, BTN_LEVEL_AD], [BTN_BACK])

def _kb_period()    -> ReplyKeyboardMarkup:
    return _rk(
        [BTN_PERIOD_TODAY, BTN_PERIOD_YESTERDAY],
        [BTN_PERIOD_7D, BTN_PERIOD_30D],
        [BTN_PERIOD_MONTH, BTN_PERIOD_MAX],
        [BTN_PERIOD_CUSTOM],
        [BTN_BACK],
    )

def _kb_status(is_running: bool) -> ReplyKeyboardMarkup:
    rows = ([BTN_STOP_MONITORING],) if is_running else ()
    return _rk(*rows, [BTN_BACK])

def _kb_settings()  -> ReplyKeyboardMarkup:
    return _rk([BTN_SETTINGS_PERIOD, BTN_SETTINGS_BM], [BTN_SETTINGS_OAUTH], [BTN_BACK])

def _kb_bm_list(bms: list[dict]) -> ReplyKeyboardMarkup:
    rows = [[f"{BTN_BM_DELETE_PFX}{bm.get('name', f'BM{i+1}')}"] for i, bm in enumerate(bms)]
    rows.append([BTN_BM_ADD])
    rows.append([BTN_BACK])
    return _rk(*rows)

def _kb_input() -> ReplyKeyboardMarkup:
    """Minimal keyboard shown while waiting for text input."""
    return _rk([BTN_BACK])


# ── Menu state → keyboard + header text ──────────────────────────────────────
def _menu_keyboard(state: str, worker=None, params_fn=None) -> tuple[str, ReplyKeyboardMarkup]:
    """Return (header_text, keyboard) for a given menu state."""
    if state == M_MAIN:
        return "META Report — выбери раздел 👇", _kb_main()
    if state == M_CAMPAIGN:
        return "📊 Campaign Report", _kb_campaign()
    if state == M_RECURRING:
        status = "активен" if worker and worker.is_running else "остановлен"
        return f"🔄 Recurring Report\nМониторинг: {status}", _kb_recurring()
    if state == M_CUSTOM:
        p = params_fn() if params_fn else None
        text = p.display() if p else "📈 Custom Report"
        return text, _kb_custom()
    if state == M_LEVEL:
        return "📊 Выберите уровень:", _kb_level()
    if state == M_PERIOD:
        return "📅 Выберите период:", _kb_period()
    if state == M_STATUS:
        if worker and worker.is_running:
            nxt = worker.next_run_at
            ns = nxt.strftime("%H:%M:%S") if nxt else "—"
            text = f"✅ Мониторинг активен\nПериод: {worker.period_minutes} мин\nСледующий запуск: {ns}"
        else:
            text = f"⛔ Мониторинг остановлен\nПериод: {worker.period_minutes if worker else '?'} мин"
        return text, _kb_status(worker.is_running if worker else False)
    if state == M_SETTINGS:
        return "⚙️ Settings", _kb_settings()
    if state == M_BM_LIST:
        return "🔑 BM+Token", None  # caller loads BMs dynamically
    return "META Report", _kb_main()


# ── App ───────────────────────────────────────────────────────────────────────
def build_app(token: str, chat_id: str) -> Application:
    notifier = TelegramNotifier(token=token, chat_id=chat_id)
    worker = MonitoringWorker(
        pipeline_fn=_make_pipeline_fn(),
        notify_fn=notifier.send,
    )
    _mon = load_monitoring_state()
    if _mon["running"]:
        logger.info("Resuming monitoring (period=%d min) from saved state.", _mon["period_minutes"])
        worker.start(_mon["period_minutes"])

    _p: list[CustomReportParams] = [load_params()]

    def params() -> CustomReportParams:
        return _p[0]

    def set_params(p: CustomReportParams) -> None:
        _p[0] = p
        save_params(p)

    async def _go(update: Update, ctx: ContextTypes.DEFAULT_TYPE, state: str,
                  text: str | None = None) -> None:
        """Switch to a menu state, sending the appropriate keyboard."""
        ctx.user_data[_MENU] = state
        ctx.user_data[_WAITING] = None
        from .config import load_bm_tokens
        if state == M_BM_LIST:
            bms = load_bm_tokens()
            lines = "\n".join(
                f"{i+1}. {bm.get('name','?')} — `{bm.get('token','')[:8]}…`"
                for i, bm in enumerate(bms)
            ) if bms else "Список пуст."
            msg = text or f"🔑 BM+Token\n\n{lines}"
            await update.message.reply_text(msg, parse_mode="Markdown",
                                            reply_markup=_kb_bm_list(bms))
            return

        hdr, kb = _menu_keyboard(state, worker=worker, params_fn=params)
        parse_md = state == M_CUSTOM
        await update.message.reply_text(
            text or hdr,
            parse_mode="Markdown" if parse_md else None,
            reply_markup=kb,
        )

    # ── Commands ──────────────────────────────────────────────────────────────
    async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_MENU] = M_MAIN
        ctx.user_data[_WAITING] = None
        await update.message.reply_text(
            "META Report — выбери раздел 👇", reply_markup=_kb_main()
        )

    async def cmd_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        if worker.is_running:
            worker.stop()
        ctx.user_data[_MENU] = M_MAIN
        ctx.user_data[_WAITING] = None
        await update.message.reply_text("🛑 Мониторинг остановлен", reply_markup=_kb_main())

    # ── Inline: BM delete confirmation ───────────────────────────────────────
    async def cb_bm_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        idx_str = update.callback_query.data[len(CB_BM_CONFIRM_PFX):]
        from .config import load_bm_tokens, save_bm_tokens
        try:
            idx = int(idx_str)
            bms = load_bm_tokens()
            removed = bms.pop(idx)
            save_bm_tokens(bms)
            name = removed.get("name", f"BM{idx+1}")
        except (ValueError, IndexError):
            await update.callback_query.answer("Ошибка")
            return
        await update.callback_query.answer(f"Удалено: {name}")
        bms_fresh = load_bm_tokens()
        lines = "\n".join(
            f"{i+1}. {bm.get('name','?')} — `{bm.get('token','')[:8]}…`"
            for i, bm in enumerate(bms_fresh)
        ) if bms_fresh else "Список пуст."
        ctx.user_data[_MENU] = M_BM_LIST
        await update.callback_query.edit_message_text(
            f"✅ BM *{name}* удалён\n\n🔑 BM+Token\n\n{lines}",
            parse_mode="Markdown",
        )
        await update.callback_query.message.reply_text(
            "🔑 BM+Token", reply_markup=_kb_bm_list(bms_fresh)
        )

    async def cb_bm_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer()
        from .config import load_bm_tokens
        bms = load_bm_tokens()
        lines = "\n".join(
            f"{i+1}. {bm.get('name','?')} — `{bm.get('token','')[:8]}…`"
            for i, bm in enumerate(bms)
        ) if bms else "Список пуст."
        await update.callback_query.edit_message_text(
            f"🔑 BM+Token\n\n{lines}", parse_mode="Markdown"
        )

    # ── Main text handler ─────────────────────────────────────────────────────
    async def handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        text    = update.message.text.strip()
        waiting = ctx.user_data.get(_WAITING)
        menu    = ctx.user_data.get(_MENU, M_MAIN)

        # ── Back button ───────────────────────────────────────────────────────
        if text == BTN_BACK:
            if waiting:
                # Cancel text input, return to originating menu
                target = _INPUT_RETURN.get(waiting, M_MAIN)
                ctx.user_data[_WAITING] = None
                ctx.user_data.pop("bm_name_input", None)
            else:
                target = _PARENT.get(menu, M_MAIN)
            await _go(update, ctx, target)
            return

        # ── While waiting for text input, ignore other buttons ────────────────
        if waiting:
            await _handle_input(update, ctx, text, waiting, params, set_params, worker)
            return

        # ── Main menu ─────────────────────────────────────────────────────────
        if text == MENU_CAMPAIGN:
            await _go(update, ctx, M_CAMPAIGN)
            return
        if text == MENU_CUSTOM:
            await _go(update, ctx, M_CUSTOM)
            return
        if text == MENU_STATUS:
            await _go(update, ctx, M_STATUS)
            return
        if text == MENU_SETTINGS:
            await _go(update, ctx, M_SETTINGS)
            return

        # ── Campaign ──────────────────────────────────────────────────────────
        if text == BTN_MAKE_REPORT:
            ctx.user_data[_MENU] = M_CAMPAIGN
            await update.message.reply_text("⏳ Выгрузка запущена…", reply_markup=_kb_campaign())
            try:
                result = _make_pipeline_fn()()
                _send_report_summary(notifier, result, getattr(result, "_report_url", ""))
                await update.message.reply_text("✅ Готово", reply_markup=_kb_campaign())
            except Exception as e:
                logger.exception("Pipeline error")
                await update.message.reply_text(f"❌ Ошибка: {e}", reply_markup=_kb_campaign())
            return

        if text == BTN_RECURRING:
            await _go(update, ctx, M_RECURRING)
            return

        # ── Recurring ─────────────────────────────────────────────────────────
        if text == BTN_RECURRING_START:
            ctx.user_data[_MENU] = M_RECURRING
            if not worker.is_running:
                worker.start(worker.period_minutes)
            save_monitoring_state(running=True, period_minutes=worker.period_minutes)
            await update.message.reply_text(
                f"✅ Запущен (каждые {worker.period_minutes} мин)",
                reply_markup=_kb_recurring(),
            )
            return

        if text == BTN_RECURRING_STOP:
            ctx.user_data[_MENU] = M_RECURRING
            if worker.is_running:
                worker.stop()
            save_monitoring_state(running=False, period_minutes=worker.period_minutes)
            await update.message.reply_text("🛑 Мониторинг остановлен", reply_markup=_kb_recurring())
            return

        # ── Status ────────────────────────────────────────────────────────────
        if text == BTN_STOP_MONITORING:
            if worker.is_running:
                worker.stop()
            await _go(update, ctx, M_STATUS)
            return

        # ── Custom ────────────────────────────────────────────────────────────
        if text == BTN_CUSTOM_MAKE:
            ctx.user_data[_MENU] = M_CUSTOM
            await update.message.reply_text("⏳ Custom Report запущен…", reply_markup=_kb_custom())
            try:
                p = params()
                from .config import load_bm_tokens
                from .custom_stat_fetch import CustomStatFetch
                from .custom_data_transform import CustomDataTransform
                from .custom_report_writer import CustomReportWriter
                bms = load_bm_tokens()
                fetch     = CustomStatFetch().run(bms, p)
                transform = CustomDataTransform().run(fetch)
                result    = CustomReportWriter().run(transform)
                _send_report_summary(notifier, transform, result["spreadsheet_url"])
                await update.message.reply_text(
                    params().display(), parse_mode="Markdown", reply_markup=_kb_custom()
                )
            except Exception as e:
                logger.exception("Custom report error")
                await update.message.reply_text(f"❌ Ошибка: {e}", reply_markup=_kb_custom())
            return

        if text == BTN_LEVEL:
            await _go(update, ctx, M_LEVEL)
            return
        if text == BTN_PERIOD:
            await _go(update, ctx, M_PERIOD)
            return
        if text == BTN_GEO:
            ctx.user_data[_MENU] = M_CUSTOM
            ctx.user_data[_WAITING] = "geo"
            await update.message.reply_text(
                "Введите GEO коды через запятую (AR, PE, CL) или 'all':",
                reply_markup=_kb_input(),
            )
            return

        # ── Level selection ───────────────────────────────────────────────────
        level_map = {BTN_LEVEL_CAMPAIGN: "campaign", BTN_LEVEL_ADSET: "adset", BTN_LEVEL_AD: "ad"}
        if text in level_map:
            p = params(); p.level = level_map[text]; set_params(p)
            await update.message.reply_text(
                f"✅ Level: {level_map[text]}", reply_markup=_kb_level()
            )
            return

        # ── Period selection ──────────────────────────────────────────────────
        period_map = {
            BTN_PERIOD_TODAY:     "today",
            BTN_PERIOD_YESTERDAY: "yesterday",
            BTN_PERIOD_7D:        "last_7d",
            BTN_PERIOD_30D:       "last_30d",
            BTN_PERIOD_MONTH:     "this_month",
            BTN_PERIOD_MAX:       "maximum",
        }
        if text in period_map:
            p = params(); p.period = period_map[text]; p.custom_start = ""; p.custom_end = ""
            set_params(p)
            await update.message.reply_text(
                f"✅ Period: {period_map[text]}", reply_markup=_kb_period()
            )
            return

        if text == BTN_PERIOD_CUSTOM:
            ctx.user_data[_MENU] = M_CUSTOM
            ctx.user_data[_WAITING] = "custom_date"
            await update.message.reply_text(
                "Введите диапазон: ДД-ММ-ГГГГ ДД-ММ-ГГГГ\nПример: 01-03-2026 07-03-2026",
                reply_markup=_kb_input(),
            )
            return

        # ── Settings ──────────────────────────────────────────────────────────
        if text == BTN_SETTINGS_PERIOD:
            ctx.user_data[_MENU] = M_SETTINGS
            ctx.user_data[_WAITING] = "period_minutes"
            await update.message.reply_text(
                f"⏱️ Текущий период: {worker.period_minutes} мин\n"
                "Введите новый период (мин, минимум 30):",
                reply_markup=_kb_input(),
            )
            return

        if text == BTN_SETTINGS_BM:
            await _go(update, ctx, M_BM_LIST)
            return

        if text == BTN_SETTINGS_OAUTH:
            await _handle_oauth_start(update, ctx)
            return

        # ── BM list: delete ───────────────────────────────────────────────────
        if text.startswith(BTN_BM_DELETE_PFX):
            bm_name = text[len(BTN_BM_DELETE_PFX):]
            from .config import load_bm_tokens
            bms = load_bm_tokens()
            idx = next((i for i, b in enumerate(bms) if b.get("name") == bm_name), None)
            if idx is None:
                await update.message.reply_text("❌ BM не найден", reply_markup=_kb_bm_list(bms))
                return
            await update.message.reply_text(
                f"🗑️ Удалить BM *{bm_name}*?\n\nПодтвердите:",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("✅ Да, удалить", callback_data=f"{CB_BM_CONFIRM_PFX}{idx}"),
                     InlineKeyboardButton("❌ Отмена",      callback_data=CB_BM_CANCEL)],
                ]),
            )
            return

        if text == BTN_BM_ADD:
            ctx.user_data[_MENU] = M_BM_LIST
            ctx.user_data[_WAITING] = "bm_name"
            await update.message.reply_text(
                "➕ Добавить BM\n\nВведите название BM:", reply_markup=_kb_input()
            )
            return

    # ── Text input sub-handler ────────────────────────────────────────────────
    async def _handle_input(update, ctx, text, waiting, params, set_params, worker):
        if waiting == "geo":
            ok, val = validate_geo(text)
            if not ok:
                await update.message.reply_text(f"❌ {val}\nПопробуй снова:")
                return
            p = params(); p.geo = val; set_params(p)
            ctx.user_data[_WAITING] = None
            await update.message.reply_text(
                f"✅ GEO: {val}\n\n" + p.display(),
                parse_mode="Markdown",
                reply_markup=_kb_custom(),
            )
            ctx.user_data[_MENU] = M_CUSTOM

        elif waiting == "custom_date":
            ok, start, end = validate_custom_dates(text)
            if not ok:
                await update.message.reply_text(f"❌ {end}\nПример: 01-03-2026 07-03-2026")
                return
            p = params(); p.period = "custom"; p.custom_start = start; p.custom_end = end
            set_params(p)
            ctx.user_data[_WAITING] = None
            await update.message.reply_text(
                f"✅ Период: {start} — {end}\n\n" + p.display(),
                parse_mode="Markdown",
                reply_markup=_kb_custom(),
            )
            ctx.user_data[_MENU] = M_CUSTOM

        elif waiting == "period_minutes":
            from .bot_state import validate_period
            ok, val = validate_period(text)
            if not ok:
                await update.message.reply_text(f"❌ {val}\nПопробуй снова:")
                return
            worker.set_period(val)
            save_monitoring_state(running=worker.is_running, period_minutes=val)
            ctx.user_data[_WAITING] = None
            ctx.user_data[_MENU] = M_SETTINGS
            await update.message.reply_text(
                f"✅ Период обновлён: {val} мин", reply_markup=_kb_settings()
            )

        elif waiting == "bm_name":
            if not text:
                await update.message.reply_text("❌ Название не может быть пустым. Попробуй снова:")
                return
            ctx.user_data["bm_name_input"] = text
            ctx.user_data[_WAITING] = "bm_token"
            await update.message.reply_text(
                f"Имя: *{text}*\nВведите токен BM:", parse_mode="Markdown"
            )

        elif waiting == "bm_token":
            if not text:
                await update.message.reply_text("❌ Токен не может быть пустым. Попробуй снова:")
                return
            from .config import load_bm_tokens, save_bm_tokens
            bm_name = ctx.user_data.get("bm_name_input", "New BM")
            bms = load_bm_tokens()
            bms.append({"name": bm_name, "token": text})
            save_bm_tokens(bms)
            ctx.user_data[_WAITING] = None
            ctx.user_data.pop("bm_name_input", None)
            ctx.user_data[_MENU] = M_BM_LIST
            lines = "\n".join(
                f"{i+1}. {bm.get('name','?')} — `{bm.get('token','')[:8]}…`"
                for i, bm in enumerate(bms)
            )
            await update.message.reply_text(
                f"✅ BM *{bm_name}* добавлен\n\n🔑 BM+Token\n\n{lines}",
                parse_mode="Markdown",
                reply_markup=_kb_bm_list(bms),
            )

        elif waiting == "oauth_code":
            from pathlib import Path
            from google_auth_oauthlib.flow import InstalledAppFlow
            ctx.user_data[_WAITING] = None
            ctx.user_data[_MENU] = M_SETTINGS
            SECRET_PATH = Path.home() / ".claude" / ".google" / "client_secret.json"
            SCOPES = [
                "https://www.googleapis.com/auth/drive",
                "https://www.googleapis.com/auth/spreadsheets",
                "https://www.googleapis.com/auth/documents",
                "https://www.googleapis.com/auth/calendar",
                "https://www.googleapis.com/auth/contacts",
                "https://mail.google.com/",
            ]
            try:
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(SECRET_PATH), SCOPES,
                    redirect_uri="urn:ietf:wg:oauth:2.0:oob",
                )
                flow.fetch_token(code=text.strip())
                creds = flow.credentials
                token_path = Path.home() / ".claude" / ".google" / "token.json"
                token_path.parent.mkdir(parents=True, exist_ok=True)
                token_path.write_text(creds.to_json())
            except Exception as e:
                await update.message.reply_text(
                    f"❌ Ошибка: {e}\nПопробуй снова через ⚙️ Settings → 🔐 Google OAuth.",
                    reply_markup=_kb_settings(),
                )
                return
            await update.message.reply_text(
                "✅ Google OAuth обновлён успешно!\nТокен сохранён.",
                reply_markup=_kb_settings(),
            )

    async def _handle_oauth_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        from pathlib import Path
        from google_auth_oauthlib.flow import InstalledAppFlow
        SECRET_PATH = Path.home() / ".claude" / ".google" / "client_secret.json"
        SCOPES = [
            "https://www.googleapis.com/auth/drive",
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/documents",
            "https://www.googleapis.com/auth/calendar",
            "https://www.googleapis.com/auth/contacts",
            "https://mail.google.com/",
        ]
        ctx.user_data[_MENU] = M_SETTINGS
        if not SECRET_PATH.exists():
            await update.message.reply_text(
                f"❌ `client_secret.json` не найден.\nПуть: `{SECRET_PATH}`\n\n"
                "Скачай из Google Cloud Console и положи по этому пути.",
                parse_mode="Markdown",
                reply_markup=_kb_settings(),
            )
            return
        flow = InstalledAppFlow.from_client_secrets_file(
            str(SECRET_PATH), SCOPES,
            redirect_uri="urn:ietf:wg:oauth:2.0:oob",
        )
        auth_url, _ = flow.authorization_url(prompt="consent")
        ctx.user_data[_WAITING] = "oauth_code"
        await update.message.reply_text(
            "🔐 Google OAuth\n\n"
            f"1. Открой ссылку в браузере:\n{auth_url}\n\n"
            "2. Авторизуй доступ, скопируй код от Google.\n"
            "3. Вставь код в этот чат.",
            reply_markup=_kb_input(),
        )

    # ── Handler registration ──────────────────────────────────────────────────
    app = Application.builder().token(token).build()
    async def _error_handler(update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        logger.exception("Unhandled telegram exception (update=%s): %s", update, ctx.error)

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("stop",  cmd_stop))
    app.add_handler(CallbackQueryHandler(cb_bm_confirm, pattern=f"^{CB_BM_CONFIRM_PFX}"))
    app.add_handler(CallbackQueryHandler(cb_bm_cancel,  pattern=f"^{CB_BM_CANCEL}$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_error_handler(_error_handler)
    return app


def _make_pipeline_fn():
    from .config import load_bm_tokens
    from .stat_fetch import StatFetch
    from .data_transform import DataTransform
    from .sheets_writer import SheetsWriter

    def pipeline():
        bms = load_bm_tokens()
        fetch = StatFetch().run(bms)
        transform = DataTransform().run(fetch)
        sheets_result = SheetsWriter().run(transform)
        transform._report_url = sheets_result["spreadsheet_url"]
        return transform
    return pipeline


def _send_report_summary(notifier, transform, url: str = "") -> None:
    """Send compact GEO summary after any report. Same format as MonitoringWorker._send_summary."""
    from datetime import datetime

    def fmt_spend(v):
        if not v:
            return "-"
        return f"${int(round(v)):,}".replace(",", "\u00a0")

    def fmt(v):
        if not v:
            return "-"
        return f"${v:,.2f}".replace(",", "\u00a0").replace(".", ",")

    def fmt_int(v):
        if not v:
            return "0"
        return f"{v:,}".replace(",", "\u00a0")

    timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    lines = []
    for geo, group in sorted(transform.geo_groups.items()):
        t = group.totals
        lines.append(" | ".join([
            geo,
            fmt_spend(t.spend),
            fmt_int(t.purchases),
            fmt(t.cpa),
            fmt_int(t.registrations),
            fmt(t.cpr),
            fmt_int(t.leads),
            fmt(t.cpi),
        ]))

    if not lines:
        return

    total_spend = sum(g.totals.spend for g in transform.geo_groups.values())
    text = (
        f"📊 {timestamp}\n"
        + "\n".join(lines)
        + f"\n—\nTotal: {fmt_spend(total_spend)}"
    )
    if url:
        text += f"\n🔗 {url}"
    notifier.send(text)
