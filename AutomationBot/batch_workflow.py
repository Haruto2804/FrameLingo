"""Batch coordination shared by initial execution and resume."""

import os
from functools import wraps

import batch_state_manager as state
from queue_manager import enqueue_post_data, get_next_available_golden_hour


def one_batch_at_a_time(run):
    running = False

    @wraps(run)
    async def guarded(bot, message, batch_state, status_msg):
        nonlocal running
        if running:
            await status_msg.edit_text("Batch đang chạy. Dùng /batch_status để xem tiến độ.")
            return
        running = True
        try:
            return await run(bot, message, batch_state, status_msg)
        finally:
            running = False

    guarded.is_running = lambda: running
    return guarded


def usable_video(path):
    try:
        return bool(path and os.path.isfile(path) and os.path.getsize(path) > 0)
    except OSError:
        return False


async def render_or_resume_episode(item, render, checkpoint):
    """Reuse a committed download so a failed queue insert does not rerender."""
    downloaded = item.get("render_result")
    if isinstance(downloaded, dict) and usable_video(downloaded.get("output_path")):
        return downloaded
    result = await render()
    if not usable_video(result.get("output_path")):
        raise FileNotFoundError("HaruAI chưa trả về file video hợp lệ.")
    # Only persist fields needed to resume; avoid copying job payloads or credentials.
    downloaded = {key: result[key] for key in (
        "output_path", "srt_path", "summary", "metadata", "episode_hook", "glossary", "job_id", "task_id",
    ) if key in result}
    if not checkpoint(render_result=downloaded):
        raise RuntimeError("Không lưu được checkpoint sau khi tải video.")
    return result


async def prepare_batch_episode(batch, item, render, archive, acknowledge):
    """Checkpoint the download and the warehouse record separately."""
    batch_id, index = batch["batch_id"], item["idx"]
    archived = item.get("warehouse_post")
    if isinstance(archived, dict) and usable_video(archived.get("video_path")):
        return archived

    def checkpoint(**fields):
        return state.update_batch_item(batch_id, index, "processing", **fields)

    result = await render_or_resume_episode(item, render, checkpoint)
    acknowledge(result)
    archived = await archive(result)
    if not usable_video(archived.get("video_path")):
        raise FileNotFoundError("Kho chưa lưu được video.")
    if not checkpoint(warehouse_post=archived):
        raise RuntimeError("Không lưu được checkpoint video trong kho.")
    return archived


def finish_batch_episode(batch, item, post, *, auto_queue, chat_id):
    """Create the queue entry before committing completion. Replays reuse its ID."""
    batch_id, index = batch["batch_id"], item["idx"]
    entry = None
    if auto_queue:
        scheduled_at, _ = get_next_available_golden_hour()
        entry = enqueue_post_data(post, chat_id=chat_id, scheduled_time=scheduled_at,
                                  idempotency_key=f"batch:{batch_id}:{index}")
    scheduled = entry["scheduled_time_str"] if entry else ""
    if not state.update_batch_item(
        batch_id, index, "completed", output_video=post["video_path"], title=post["formatted_title"],
        hook=post["ai_hook"], sched_time=scheduled, queue_id=entry["queue_id"] if entry else None,
        render_result=None, warehouse_post=None,
    ):
        raise RuntimeError("Không lưu được checkpoint hoàn tất tập.")
    return entry, scheduled
