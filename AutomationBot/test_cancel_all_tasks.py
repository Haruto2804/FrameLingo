"""
Test suite for Cancel All Active Tasks button & functionality across all dashboards.
Verifies:
1. Hub Dashboard displays "Hủy / Xóa Toàn Bộ Tác Vụ Đang Chạy" button when tasks exist.
2. Queue Dashboard includes "Hủy / Xóa Toàn Bộ Tác Vụ Đang Chạy" button.
3. Progress markup dynamically includes "Hủy Toàn Bộ" when multiple tasks are running.
"""

import os
import sys

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)

from bot import (
    get_main_hub_dashboard,
    format_queue_dashboard,
    build_haru_progress_markup,
    RUNNING_VIDEO_TASKS,
)
from haru_service import ACTIVE_HARU_TASKS


def test_cancel_all_tasks_ui_buttons():
    # Setup mock running tasks
    RUNNING_VIDEO_TASKS["task_1"] = {
        "task_id": "task_1",
        "series_name": "Phim 1",
        "episode": 1,
        "pct": 20,
        "current_step": "Đang dịch..."
    }
    RUNNING_VIDEO_TASKS["task_2"] = {
        "task_id": "task_2",
        "series_name": "Phim 2",
        "episode": 2,
        "pct": 50,
        "current_step": "Đang render..."
    }

    # 1. Hub Dashboard
    txt, markup = get_main_hub_dashboard()
    hub_callbacks = [b.callback_data for row in markup.inline_keyboard for b in row]
    assert "cancel_all_active_tasks" in hub_callbacks, "Nút cancel_all_active_tasks thiếu trong Hub Dashboard!"

    # 2. Queue Dashboard
    q_txt, q_markup = format_queue_dashboard()
    q_callbacks = [b.callback_data for row in q_markup.inline_keyboard for b in row]
    assert "cancel_all_active_tasks" in q_callbacks, "Nút cancel_all_active_tasks thiếu trong Queue Dashboard!"

    # 3. Progress Markup with multiple active tasks
    p_markup = build_haru_progress_markup("task_1")
    p_callbacks = [b.callback_data for row in p_markup.inline_keyboard for b in row]
    assert "cancel_all_active_tasks" in p_callbacks, "Nút cancel_all_active_tasks thiếu trong Progress Markup khi có nhiều task!"

    # Cleanup
    RUNNING_VIDEO_TASKS.clear()
    ACTIVE_HARU_TASKS.clear()
    print("✅ test_cancel_all_tasks_ui_buttons PASSED!")


if __name__ == "__main__":
    test_cancel_all_tasks_ui_buttons()
    print("🎉 ALL CANCEL ALL TASKS CHECKS PASSED (1/1)!")

