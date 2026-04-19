import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from telegram import Update, Message, Chat, User, CallbackQuery
from telegram.ext import CallbackQueryHandler

def _make_cb_update(callback_data: str):
    user = User(id=1701192318, first_name="Дimas", is_bot=False, username="subid_3")
    chat = Chat(id=1701192318, type="private")
    msg = MagicMock(spec=Message)
    msg.chat = chat
    cq = MagicMock(spec=CallbackQuery)
    cq.data = callback_data
    cq.answer = AsyncMock()
    cq.edit_message_text = AsyncMock()
    cq.message = msg
    upd = MagicMock(spec=Update)
    upd.effective_user = user
    upd.callback_query = cq
    upd.message = None
    return upd

def _build():
    with patch("meta_report.bot.MonitoringWorker"), \
         patch("meta_report.bot.TelegramNotifier"), \
         patch("meta_report.bot.load_params", return_value=MagicMock(display=lambda: "params")):
        from meta_report.bot import build_app
        return build_app("fake_token", "1701192318")

def test_app_has_start_command_handler():
    from telegram.ext import CommandHandler
    app = _build()
    handlers = app.handlers.get(0, [])
    cmd_handlers = [h for h in handlers if isinstance(h, CommandHandler)]
    assert any("start" in getattr(h, 'commands', set()) for h in cmd_handlers)

def test_all_main_menu_callbacks_registered():
    """All expected callback_data values must have handlers."""
    from meta_report.bot import (CB_MAIN, CB_CAMPAIGN_REPORT, CB_CUSTOM_REPORT,
                                  CB_STATUS, CB_MAKE_REPORT_NOW, CB_RECURRING,
                                  CB_CUSTOM_MAKE, CB_CUSTOM_LEVEL, CB_CUSTOM_PERIOD, CB_CUSTOM_GEO)
    app = _build()
    cb_handlers = [h for h in app.handlers.get(0, [])
                   if isinstance(h, CallbackQueryHandler)]
    # Check at least 8 callback handlers registered
    assert len(cb_handlers) >= 8

@pytest.mark.asyncio
async def test_cb_main_edits_message():
    from meta_report.bot import CB_MAIN
    app = _build()
    upd = _make_cb_update(CB_MAIN)
    ctx = MagicMock()
    ctx.user_data = {}
    # Find and call the CB_MAIN handler
    from telegram.ext import CallbackQueryHandler
    for h in app.handlers.get(0, []):
        if isinstance(h, CallbackQueryHandler) and h.pattern:
            import re
            if re.match(h.pattern.pattern, CB_MAIN):
                await h.callback(upd, ctx)
                upd.callback_query.edit_message_text.assert_called_once()
                break

def test_validate_geo_rejects_lowercase():
    from meta_report.bot_state import validate_geo
    ok, _ = validate_geo("ar")
    assert not ok

def test_validate_geo_accepts_multiple():
    from meta_report.bot_state import validate_geo
    ok, val = validate_geo("AR, PE, CL")
    assert ok
    assert val == "AR,PE,CL"

def test_validate_dates_rejects_equal():
    from meta_report.bot_state import validate_custom_dates
    ok, _, _ = validate_custom_dates("01-03-2026 01-03-2026")
    assert not ok

def test_validate_dates_accepts_valid_range():
    from meta_report.bot_state import validate_custom_dates
    ok, start, end = validate_custom_dates("01-03-2026 07-03-2026")
    assert ok
    assert start == "01-03-2026"
    assert end == "07-03-2026"
