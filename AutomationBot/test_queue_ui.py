import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import queue_manager as queue
from queue_ui import confirm_clear_queue, queue_page
from test_queue_durability import store  # noqa: F401


def test_pagination_has_stable_order_and_separate_history(store):
    ids = [queue.add_video_to_queue(i, "Video", f"{i}.mp4", scheduled_time=100)["queue_id"] for i in range(10)]
    queue.update_video_queue_item(ids[0], {"status": "completed", "finished_at": 101})
    first, page, pages, total = queue_page()
    second, _, _, _ = queue_page(page=1)
    assert (page, pages, total) == (0, 2, 9)
    assert len(first) == 8 and len(second) == 1
    assert len({item["queue_id"] for item in first + second}) == 9
    assert queue_page()[0] == first
    assert [item["queue_id"] for item in queue_page(history=True)[0]] == [ids[0]]


def test_bulk_clear_preserves_new_jobs_and_requires_same_user(store):
    async def scenario():
        previous = queue.add_video_to_queue(1, "Previous", "previous.mp4")
        owner = SimpleNamespace(message=SimpleNamespace(chat=SimpleNamespace(id=1)), from_user=SimpleNamespace(id=2),
                                answer=AsyncMock(), edit_message_text=AsyncMock())
        await confirm_clear_queue(owner, "clear_all_queue")
        buttons = owner.edit_message_text.call_args.kwargs["reply_markup"].inline_keyboard
        callback = buttons[0][0].callback_data
        new = queue.add_video_to_queue(2, "New", "new.mp4")
        owner.from_user.id = 3
        await confirm_clear_queue(owner, callback)
        assert queue.get_video_queue_item(previous["queue_id"])
        owner.from_user.id = 2
        await confirm_clear_queue(owner, callback)
        assert queue.get_video_queue_item(previous["queue_id"]) is None
        assert queue.get_video_queue_item(new["queue_id"])
    asyncio.run(scenario())
