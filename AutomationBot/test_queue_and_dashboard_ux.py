import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock
from bot import format_queue_dashboard, render_dashboard_message, ACTIVE_DASHBOARD_MSG, PENDING_POSTS
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def test_batch_dashboard_reflects_saved_destination(monkeypatch):
    import bot
    task = {"batch_dest": "queue"}
    monkeypatch.setattr(bot, "PENDING_BATCH_TASKS", {"batch": task})
    assert "Kho và lịch tự động" in bot.build_batch_dashboard_text("batch")
    task["batch_dest"] = "warehouse"
    assert "Kho Phim Series (Warehouse)" in bot.build_batch_dashboard_text("batch")

def test_format_queue_dashboard_empty(monkeypatch):
    import bot
    for name in ("PENDING_POSTS", "PENDING_ARTICLES", "RUNNING_VIDEO_TASKS", "ACTIVE_HARU_TASKS"):
        monkeypatch.setattr(bot, name, {})
    monkeypatch.setattr(bot, "queue_page", lambda **_: ([], 0, 1, 0))
    txt, markup = format_queue_dashboard()
    assert "Hàng đợi hiện tại đang trống" in txt
    assert isinstance(markup, InlineKeyboardMarkup)

def test_format_queue_dashboard_with_items():
    PENDING_POSTS["test_item"] = {
        "episode": 5,
        "formatted_title": "Tập 5 Siêu Phẩm",
        "ai_hook": "Hook giật gân"
    }
    try:
        txt, markup = format_queue_dashboard()
        assert "BẢNG ĐIỀU KHIỂN HÀNG ĐỢI" in txt
        assert "Tập 5" in txt
        assert isinstance(markup, InlineKeyboardMarkup)
        # Verify no 2-arg append bug
        assert len(markup.inline_keyboard) >= 3
    finally:
        PENDING_POSTS.clear()

@pytest.mark.asyncio
async def test_render_dashboard_ux_deletes_old_and_sends_new():
    bot = MagicMock()
    bot.delete_messages = AsyncMock()
    new_mock_msg = MagicMock()
    new_mock_msg.id = 999
    bot.send_message = AsyncMock(return_value=new_mock_msg)

    user_msg = MagicMock()
    user_msg.delete = AsyncMock()

    chat_id = 12345
    ACTIVE_DASHBOARD_MSG[chat_id] = 111  # Old dashboard from earlier

    markup = InlineKeyboardMarkup([[InlineKeyboardButton("Test", callback_data="test")]])
    res = await render_dashboard_message(bot, chat_id, "Dashboard mới", markup, user_message=user_msg)

    # User message should be deleted
    user_msg.delete.assert_called_once()
    # Old dashboard should be deleted so it doesn't get left stranded high up in history
    bot.delete_messages.assert_called_once_with(chat_id=chat_id, message_ids=[111])
    # New dashboard sent at the bottom
    bot.send_message.assert_called_once_with(chat_id=chat_id, text="Dashboard mới", reply_markup=markup)
    # Active dashboard updated
    assert ACTIVE_DASHBOARD_MSG[chat_id] == 999

