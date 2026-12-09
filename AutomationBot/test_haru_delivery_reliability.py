"""Exercise actual Haru delivery paths with HTTP and filesystem state isolated."""

import asyncio
from collections import deque
from unittest.mock import AsyncMock

import pytest

import haru_service as haru


class Response:
    def __init__(self, status=200, payload=None, chunks=None):
        self.status = status
        self.payload = payload
        self.chunks = deque(chunks or [])
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def json(self):
        return self.payload

    async def text(self):
        return str(self.payload)

    async def read(self, _):
        value = self.chunks.popleft() if self.chunks else b""
        if isinstance(value, Exception):
            raise value
        return value


class Session:
    def __init__(self, jobs, downloads):
        self.jobs = deque(jobs)
        self.downloads = {path: deque(responses) for path, responses in downloads.items()}
        self.submissions = 0
        self.polls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    def post(self, *_args, **_kwargs):
        self.submissions += 1
        return Response(payload={"success": True, "data": {"id": "test-job"}})

    def get(self, url, **_kwargs):
        if url.endswith("/api/jobs/test-job"):
            self.polls += 1
            job = self.jobs.popleft() if len(self.jobs) > 1 else self.jobs[0]
            if isinstance(job, Response):
                return job
            return Response(payload={"data": job})
        return self.downloads[url].popleft()


@pytest.fixture
def mock_api(monkeypatch, tmp_path):
    monkeypatch.setattr(haru, "find_haruai_dir", lambda: None)
    monkeypatch.setattr(haru.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(haru, "ACTIVE_HARU_TASKS", {})
    monkeypatch.setattr(haru, "HARU_JOB_DIR", tmp_path / "job-checkpoints")

    def install(jobs, downloads):
        session = Session(jobs, downloads)
        monkeypatch.setattr(haru.aiohttp, "ClientSession", lambda **_: session)
        return session

    return install


def run_api(tmp_path, callback=None, mode="full", task_id=None):
    return asyncio.run(haru._run_haru_api(
        api_url="http://worker:4000",
        source_path_or_url="https://example.invalid/video",
        output_path=str(tmp_path / "output.mp4"),
        mode=mode,
        style="test",
        font_scale=1.0,
        voice="test",
        on_part_completed=callback,
        task_id=task_id,
    ))


@pytest.mark.parametrize("response", [Response(status=404), Response(chunks=[])])
def test_missing_or_empty_final_download_never_reports_success(tmp_path, mock_api, response):
    mock_api([{"status": "COMPLETED", "outputUrl": "/output.mp4"}], {
        "http://worker:4000/output.mp4": [response],
    })
    with pytest.raises(haru.HaruDeliveryError):
        run_api(tmp_path)
    assert not (tmp_path / "output.mp4").exists()
    assert not list(tmp_path.glob("*.part"))


def test_interrupted_download_preserves_existing_file(tmp_path, mock_api):
    original = tmp_path / "output.mp4"
    original.write_bytes(b"previous-complete-video")
    mock_api([{"status": "COMPLETED", "outputUrl": "/output.mp4"}], {
        "http://worker:4000/output.mp4": [Response(chunks=[b"partial", OSError("disconnected")])],
    })
    with pytest.raises(haru.HaruDeliveryError):
        run_api(tmp_path)
    assert original.read_bytes() == b"previous-complete-video"
    assert not list(tmp_path.glob("*.part"))


def test_part_download_and_callback_retried_before_acknowledging(tmp_path, mock_api):
    part = {"partIndex": 1, "totalParts": 1, "outputUrl": "/part.mp4", "srtUrl": "/part.srt"}
    mock_api([{"status": "COMPLETED", "completedParts": [part], "outputUrl": "/output.mp4"}], {
        "http://worker:4000/part.mp4": [
            Response(chunks=[b"partial", OSError("disconnected")]),
            Response(chunks=[b"whole-video"]),
        ],
        "http://worker:4000/part.srt": [Response(chunks=[b"subtitle"])],
        "http://worker:4000/output.mp4": [Response(chunks=[b"combined-video"])],
    })
    received = []

    async def callback(part_data):
        from pathlib import Path
        received.append(Path(part_data["video_path"]).read_bytes())
        assert Path(part_data["srt_path"]).read_bytes() == b"subtitle"
        if len(received) == 1:
            raise RuntimeError("warehouse temporarily unavailable")

    result = run_api(tmp_path, callback)
    assert result["success"] is True
    assert received == [b"whole-video", b"whole-video"]
    assert not list(tmp_path.glob("*.part"))


def test_failed_part_callback_cannot_report_completed(tmp_path, mock_api):
    part = {"partIndex": 1, "outputUrl": "/part.mp4"}
    mock_api([{"status": "COMPLETED", "completedParts": [part]}], {
        "http://worker:4000/part.mp4": [Response(chunks=[b"video"])],
    })
    callback = AsyncMock(side_effect=RuntimeError("warehouse unavailable"))
    with pytest.raises(haru.HaruDeliveryError) as caught:
        run_api(tmp_path, callback)
    assert callback.await_count == 3
    assert caught.value.completed_parts == [part]
    assert list(tmp_path.glob("part_*.mp4"))
    assert haru.ACTIVE_HARU_TASKS == {}


def test_delivered_multipart_job_does_not_require_combined_video(tmp_path, mock_api):
    parts = [{"partIndex": index, "outputUrl": f"/part{index}.mp4"} for index in (1, 2)]
    mock_api([{"status": "COMPLETED", "completedParts": parts}], {
        f"http://worker:4000/part{index}.mp4": [Response(chunks=[b"video"])] for index in (1, 2)
    })
    callback = AsyncMock()
    result = run_api(tmp_path, callback)
    assert callback.await_count == 2
    assert result["success"] is True
    assert result["total_parts"] == 2
    assert result["output_path"] is None


def test_transcription_requires_real_subtitle_output(tmp_path, mock_api):
    mock_api([{"status": "COMPLETED"}], {})
    with pytest.raises(haru.HaruDeliveryError):
        run_api(tmp_path, mode="transcribe_only")


def test_transcription_can_use_inline_subtitles(tmp_path, mock_api):
    mock_api([{"status": "COMPLETED", "originalSrtContent": "1\n00:00:00,000 --> 00:00:01,000\nHello\n"}], {})
    result = run_api(tmp_path, mode="transcribe_only")
    assert result["success"] is True
    assert (tmp_path / "output.srt").is_file()


def test_delivery_failure_does_not_rerender_via_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(haru, "_run_haru_api", AsyncMock(side_effect=haru.HaruDeliveryError("download failed")))
    fallback = AsyncMock()
    monkeypatch.setattr(haru, "_run_haru_cli", fallback)
    monkeypatch.setattr(haru, "find_haruai_dir", lambda: str(tmp_path))
    with pytest.raises(haru.HaruDeliveryError):
        asyncio.run(haru.run_haru_pipeline(
            "https://example.invalid/video", output_path=str(tmp_path / "video.mp4"),
            whisper_model="test", stt_engine="sensevoice",
        ))
    fallback.assert_not_called()


def test_resume_saved_job_after_disconnection_never_submits_again(tmp_path, mock_api):
    initial = mock_api([Response(status=503)], {})
    with pytest.raises(haru.HaruTrackingError, match="test-job"):
        run_api(tmp_path, task_id="batch-b:1")
    assert initial.submissions == 1
    assert initial.polls == 6

    resumed = mock_api([{"status": "COMPLETED", "outputUrl": "/output.mp4"}], {
        "http://worker:4000/output.mp4": [Response(chunks=[b"whole-video"])],
    })
    result = run_api(tmp_path, task_id="batch-b:1")
    assert result["job_id"] == "test-job"
    assert resumed.submissions == 0
    assert (tmp_path / "output.mp4").read_bytes() == b"whole-video"
    assert not haru.acknowledge_haru_job("batch-b:1", "some-other-job")
    assert haru.acknowledge_haru_job("batch-b:1", "test-job")


def test_unknown_submission_is_not_repeated(tmp_path, mock_api, monkeypatch):
    session = mock_api([{"status": "PROCESSING"}], {})

    def disconnect(*_args, **_kwargs):
        raise asyncio.TimeoutError()

    monkeypatch.setattr(session, "post", disconnect)
    with pytest.raises(haru.HaruTrackingError, match="Mất phản hồi"):
        run_api(tmp_path, task_id="batch-b:2")
    restarted = mock_api([{"status": "PROCESSING"}], {})
    with pytest.raises(haru.HaruTrackingError, match="Kiểm tra danh sách job"):
        run_api(tmp_path, task_id="batch-b:2")
    assert restarted.submissions == restarted.polls == 0


def test_missing_announced_part_cannot_report_completed(tmp_path, mock_api):
    parts = [{"partIndex": index, "totalParts": 3, "outputUrl": f"/part{index}.mp4"} for index in (1, 3)]
    mock_api([{"status": "COMPLETED", "completedParts": parts}], {
        f"http://worker:4000/part{index}.mp4": [Response(chunks=[b"video"])] for index in (1, 3)
    })
    callback = AsyncMock()
    with pytest.raises(haru.HaruDeliveryError):
        run_api(tmp_path, callback)
    assert callback.await_count == 2


def test_resume_does_not_resend_acknowledged_parts(tmp_path, mock_api):
    part_one = {"partIndex": 1, "totalParts": 2, "outputUrl": "/part1.mp4"}
    part_two = {"partIndex": 2, "totalParts": 2, "outputUrl": "/part2.mp4"}
    mock_api([{"status": "PROCESSING", "completedParts": [part_one]}, Response(status=503)], {
        "http://worker:4000/part1.mp4": [Response(chunks=[b"part-one"])],
    })
    first_callback = AsyncMock()
    with pytest.raises(haru.HaruTrackingError):
        run_api(tmp_path, first_callback, task_id="video:1")
    first_callback.assert_awaited_once()

    resumed = mock_api([{"status": "COMPLETED", "completedParts": [part_one, part_two]}], {
        "http://worker:4000/part2.mp4": [Response(chunks=[b"part-two"])],
    })
    second_callback = AsyncMock()
    result = run_api(tmp_path, second_callback, task_id="video:1")
    assert result["total_parts"] == 2
    assert resumed.submissions == 0
    second_callback.assert_awaited_once()
    assert second_callback.await_args.args[0]["part_index"] == 2


def test_batch_preflight_preserves_local_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(haru, "check_haru_worker_health", AsyncMock(return_value={"online": False}))
    monkeypatch.setattr(haru, "find_haruai_dir", lambda: str(tmp_path))
    monkeypatch.delenv("HARUAI_REMOTE_ONLY", raising=False)
    with pytest.raises(haru.HaruWorkerOfflineError):
        asyncio.run(haru.check_haru_batch_ready())
    (tmp_path / "worker").mkdir()
    (tmp_path / "worker" / "cli.py").touch()
    assert asyncio.run(haru.check_haru_batch_ready())["local_fallback"]
    monkeypatch.setenv("HARUAI_REMOTE_ONLY", "1")
    with pytest.raises(haru.HaruWorkerOfflineError):
        asyncio.run(haru.check_haru_batch_ready())
