import asyncio
from unittest.mock import AsyncMock, Mock

import batch_state_manager as batch
from batch_workflow import one_batch_at_a_time, render_or_resume_episode


def test_downloaded_render_is_reused_when_scheduling_fails(tmp_path):
    clip = tmp_path / "video.mp4"
    clip.write_bytes(b"clip")
    render = AsyncMock(return_value={"output_path": str(clip), "job_id": "remote"})
    checkpoint = Mock(return_value=True)
    first = asyncio.run(render_or_resume_episode({}, render, checkpoint))
    replay = asyncio.run(render_or_resume_episode(checkpoint.call_args.kwargs, render, checkpoint))
    assert replay == first
    render.assert_awaited_once()


def test_second_resume_cannot_start_until_first_releases():
    async def run():
        entered, release = asyncio.Event(), asyncio.Event()

        @one_batch_at_a_time
        async def worker(*_):
            entered.set()
            await release.wait()

        status = AsyncMock()
        task = asyncio.create_task(worker(None, None, {}, status))
        await entered.wait()
        await worker(None, None, {}, status)
        status.edit_text.assert_awaited_once()
        release.set()
        await task
        assert not worker.is_running()
    asyncio.run(run())


def test_batch_history_and_options_survive_next_batch(monkeypatch):
    state = {}
    monkeypatch.setattr(batch, "_load_batch_state", lambda: state or None)

    def save(value):
        state.update(value)
        return True

    monkeypatch.setattr(batch, "_save_batch_state", save)
    first = batch.create_batch("s", "Series", ["first"], 1, 42, {"auto_queue": False})
    assert batch.update_batch_item(first["batch_id"], 1, "completed")
    assert batch.complete_batch(first["batch_id"])
    second = batch.create_batch("s", "Series", ["second"], 2, 42, {"auto_queue": True})
    assert second["history"][0]["options"] == {"auto_queue": False}
    assert second["history"][0]["status"] == "completed"
