import os
import sys
import unittest
import asyncio
from unittest.mock import AsyncMock, MagicMock

# Import bot
import bot

class TestActiveTaskResurrection(unittest.TestCase):
    def setUp(self):
        bot.RUNNING_VIDEO_TASKS.clear()
        self.admin_id = bot.ADMIN_USER_IDS[0] if bot.ADMIN_USER_IDS else 999999
        if not bot.ADMIN_USER_IDS:
            bot.ADMIN_USER_IDS.append(self.admin_id)

    def test_hub_dashboard_without_tasks(self):
        text, markup = bot.get_main_hub_dashboard()
        self.assertNotIn("TÁC VỤ VIDEO ĐANG XỬ LÝ (LIVE)", text)
        btn_texts = [btn.text for row in markup.inline_keyboard for btn in row]
        self.assertFalse(any("Đang Chạy" in t for t in btn_texts))

    def test_hub_dashboard_with_active_task(self):
        bot.RUNNING_VIDEO_TASKS["task_123"] = {
            "task_id": "task_123",
            "chat_id": 111,
            "series_id": "test_series",
            "series_name": "Tổng Tài",
            "episode": 3,
            "pct": 65,
            "current_step": "Đang dịch câu 40/60...",
            "mode_desc": "Lồng tiếng + Sub",
            "start_time": 1000.0,
            "status_msg_id": 999
        }
        text, markup = bot.get_main_hub_dashboard()
        self.assertIn("TÁC VỤ VIDEO ĐANG XỬ LÝ", text)
        self.assertIn("Tổng Tài", text)
        self.assertIn("[65%]", text)

        # Check button on top
        first_btn = markup.inline_keyboard[0][0]
        self.assertIn("Tổng Tài T3 (65%)", first_btn.text)
        self.assertEqual(first_btn.callback_data, "view_active_task_task_123")

    def test_clear_chat_preserves_active_task_message(self):
        bot.RUNNING_VIDEO_TASKS["task_active"] = {
            "task_id": "task_active",
            "chat_id": 12345,
            "status_msg_id": 888,
            "series_name": "Cổ Trang",
            "episode": 1,
            "pct": 50,
            "current_step": "Đang render video..."
        }

        # Mock bot client
        mock_bot = MagicMock()
        mock_bot.delete_messages = AsyncMock()
        mock_bot.send_message = AsyncMock(return_value=MagicMock(id=999))

        async def run_test():
            await bot.execute_clear_chat(mock_bot, chat_id=12345, trigger_msg_id=900)

        asyncio.run(run_test())

        # Check that message 888 was NOT in the deleted list
        mock_bot.delete_messages.assert_called()
        for call in mock_bot.delete_messages.call_args_list:
            deleted_ids = call.kwargs.get("message_ids") or (call.args[1] if len(call.args) > 1 else [])
            self.assertNotIn(888, deleted_ids)

        # Check that the sent message has notice and button to view active task
        sent_args = mock_bot.send_message.call_args
        sent_text = sent_args.kwargs.get("text") or sent_args.args[1]
        sent_markup = sent_args.kwargs.get("reply_markup")
        self.assertTrue("TÁC VỤ ĐANG XỬ LÝ TRONG NỀN" in sent_text or "HỆ THỐNG ĐANG XỬ LÝ VIDEO TRONG NỀN" in sent_text)
        self.assertIn("view_active_task_task_active", [btn.callback_data for row in sent_markup.inline_keyboard for btn in row])

    def test_progress_command_no_tasks(self):
        mock_bot = MagicMock()
        mock_message = MagicMock()
        mock_message.chat.id = 123
        mock_message.from_user.id = self.admin_id
        mock_message.from_user.is_self = False
        mock_message.reply_text = AsyncMock()

        asyncio.run(bot.handle_progress_command(mock_bot, mock_message))
        mock_message.reply_text.assert_called_once()
        reply_txt = mock_message.reply_text.call_args[0][0]
        self.assertIn("HIỆN TẠI KHÔNG CÓ TÁC VỤ VIDEO NÀO ĐANG XỬ LÝ", reply_txt)

    def test_progress_command_resurrects_dashboard(self):
        fake_status_msg = MagicMock(id=111)
        bot.RUNNING_VIDEO_TASKS["task_xyz"] = {
            "task_id": "task_xyz",
            "chat_id": 123,
            "series_id": "s1",
            "series_name": "Phim Hay",
            "episode": 2,
            "pct": 45,
            "current_step": "Đang bóc băng...",
            "mode_desc": "Hardsub",
            "start_time": 1000.0,
            "status_msg": fake_status_msg,
            "status_msg_id": 111
        }

        mock_bot = MagicMock()
        new_msg = MagicMock(id=222)
        mock_bot.send_message = AsyncMock(return_value=new_msg)
        mock_message = MagicMock()
        mock_message.chat.id = 123
        mock_message.from_user.id = self.admin_id
        mock_message.from_user.is_self = False

        asyncio.run(bot.handle_progress_command(mock_bot, mock_message))

        self.assertTrue(mock_bot.send_message.call_count >= 1)
        first_call = mock_bot.send_message.call_args_list[0]
        sent_txt = first_call.kwargs.get("text") or (first_call.args[1] if len(first_call.args) > 1 else "")
        self.assertIn("Phim Hay", sent_txt)
        self.assertIn("Tập 2", sent_txt)

        # Status msg in registry is updated to new_msg!
        self.assertEqual(bot.RUNNING_VIDEO_TASKS["task_xyz"]["status_msg_id"], 222)
        self.assertEqual(bot.RUNNING_VIDEO_TASKS["task_xyz"]["status_msg"], new_msg)

if __name__ == "__main__":
    unittest.main()
