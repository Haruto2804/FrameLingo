"""Provider calls are mocked. These tests never publish or read credentials."""

from concurrent.futures import ThreadPoolExecutor
import threading
import time
from unittest.mock import Mock

import pytest
import requests

import uploaders as u


def response(payload=None, *, status=200, headers=None):
    reply = Mock(status_code=status, headers=headers or {})
    reply.json.return_value = {} if payload is None else payload
    return reply


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"mock video bytes")
    return str(path)


def mock_fb(monkeypatch, finish):
    mock = Mock(side_effect=[
        response({"video_id": "123", "upload_url": "https://example.test/upload"}),
        response({"success": True}),
        finish,
    ])
    monkeypatch.setattr(u.requests, "post", mock)
    return mock


def test_facebook_only_reports_success_after_finish(monkeypatch, video):
    post = mock_fb(monkeypatch, response({"success": True}))
    result = u.upload_fb_reels("page", "test-token", video, "caption", scheduled_time=1234)
    assert isinstance(result, str)
    assert u.upload_success_fields(result)["remote_id"] == "123"
    assert post.call_args.kwargs["data"]["video_state"] == "SCHEDULED"
    assert all(call.kwargs["timeout"] for call in post.call_args_list)


@pytest.mark.parametrize("finish", [
    requests.exceptions.ReadTimeout("must never expose https://example.test/?token=secret"),
    response(status=502),
    response({}),
])
def test_facebook_finish_without_confirmation_is_uncertain(monkeypatch, video, finish):
    mock_fb(monkeypatch, finish)
    with pytest.raises(u.UploadOutcomeUnknown) as caught:
        u.upload_fb_reels("page", "test-token", video, "caption")
    fields = u.upload_error_fields(caught.value)
    assert fields["status"] == "uncertain"
    assert fields["remote_id"] == "123"
    assert "secret" not in fields["error"]


def test_facebook_expired_token_is_not_a_network_error(monkeypatch, video):
    post = Mock(return_value=response({"error": {"code": 190, "message": "secret"}}, status=400))
    monkeypatch.setattr(u.requests, "post", post)
    with pytest.raises(u.UploadAuthError) as caught:
        u.upload_fb_reels("page", "test-token", video, "caption")
    assert u.upload_error_fields(caught.value)["error_type"] == "auth"
    assert "secret" not in str(caught.value)
    assert post.call_count == 1


def test_network_error_before_publish_is_safe_to_retry(monkeypatch, video):
    monkeypatch.setattr(u.requests, "post", Mock(side_effect=requests.ConnectionError("secret")))
    with pytest.raises(u.UploadNetworkError) as caught:
        u.upload_fb_reels("page", "test-token", video, "caption")
    assert u.upload_error_fields(caught.value)["status"] == "failed"
    assert "secret" not in str(caught.value)


def mock_youtube(monkeypatch, finish):
    post = Mock(return_value=response(headers={"Location": "https://example.test/upload"}))
    put = Mock(side_effect=[finish])
    monkeypatch.setattr(u.requests, "post", post)
    monkeypatch.setattr(u.requests, "put", put)
    monkeypatch.setattr(u, "refresh_youtube_token", Mock(return_value="test-token"))
    return post, put


def test_youtube_requires_and_saves_video_id(monkeypatch, video):
    post, put = mock_youtube(monkeypatch, response({"id": "yt_video-1"}, status=201))
    result = u.upload_youtube_short("id", "secret", "refresh", video, "title", "caption")
    assert str(result) == "https://youtube.com/shorts/yt_video-1"
    assert u.upload_success_fields(result)["remote_id"] == "yt_video-1"
    assert post.call_args.kwargs["timeout"]
    assert put.call_args.kwargs["timeout"]


@pytest.mark.parametrize("finish", [
    response({"id": None}, status=201),
    response({}, status=308),
    requests.ConnectionError("sensitive signed upload URL"),
])
def test_youtube_incomplete_upload_is_uncertain(monkeypatch, video, finish):
    mock_youtube(monkeypatch, finish)
    with pytest.raises(u.UploadOutcomeUnknown):
        u.upload_youtube_short("id", "secret", "refresh", video, "title", "caption")


def test_youtube_quota_is_not_reauthentication(monkeypatch, video):
    mock_youtube(monkeypatch, response({"error": {"errors": [{"reason": "quotaExceeded"}]}}, status=403))
    with pytest.raises(u.UploadQuotaError):
        u.upload_youtube_short("id", "secret", "refresh", video, "title", "caption")


@pytest.mark.parametrize("is_draft,status", [(False, "PUBLISH_COMPLETE"), (True, "SEND_TO_USER_INBOX")])
def test_tiktok_api_checks_status_after_binary_upload(monkeypatch, video, is_draft, status):
    post = Mock(side_effect=[
        response({"data": {"upload_url": "https://example.test/upload", "publish_id": "tt-id"}}),
        response({"data": {"status": status}}),
    ])
    monkeypatch.setattr(u, "refresh_tiktok_token", Mock(return_value="test-token"))
    monkeypatch.setattr(u.requests, "post", post)
    monkeypatch.setattr(u.requests, "put", Mock(return_value=response(status=201)))
    result = u.upload_tiktok_api("id", "secret", "refresh", video, "caption", is_draft=is_draft)
    assert result.remote_id == "tt-id"
    init, status_request = post.call_args_list
    assert ("/inbox/" in init.args[0]) == is_draft
    assert ("post_info" in init.kwargs["json"]) != is_draft
    assert status_request.kwargs["json"] == {"publish_id": "tt-id"}


def test_tiktok_processing_is_not_publish_success(monkeypatch):
    post = Mock(return_value=response({"data": {"status": "PROCESSING_UPLOAD"}}))
    monkeypatch.setattr(u.requests, "post", post)
    with pytest.raises(u.UploadOutcomeUnknown) as caught:
        u._wait_for_tiktok_api_confirmation({}, "tt-id", is_draft=False, timeout=0)
    assert caught.value.remote_id == "tt-id"


def test_token_warning_uses_earliest_expiry(monkeypatch):
    get = Mock(return_value=response({"data": {
        "is_valid": True, "expires_at": 0, "data_access_expires_at": 7201,
    }}))
    monkeypatch.setattr(u.requests, "get", get)
    warning = u.facebook_token_warning("test-token", now=1)
    assert "2 giờ" in warning
    assert "test-token" not in warning
    assert "test-token" not in get.call_args.args[0]


def test_tiktok_caption_cannot_overwrite_other_clip(monkeypatch, tmp_path):
    from playwright import sync_api

    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    existing = tmp_path / "same title.mp4"
    existing.write_bytes(b"other episode")
    driver = Mock()
    renamed_contents = []

    def stop_before_launch(**kwargs):
        renamed_contents.extend(path.read_bytes() for path in tmp_path.glob(".tiktok-*/same title.mp4"))
        raise RuntimeError("fake launch failure")

    driver.chromium.launch.side_effect = stop_before_launch
    context = Mock()
    context.__enter__ = Mock(return_value=driver)
    context.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(sync_api, "sync_playwright", Mock(return_value=context))
    with pytest.raises(u.UploadError):
        u.upload_tiktok_playwright("test-session", str(source), "same title")
    driver.chromium.launch.assert_called_once()
    assert renamed_contents == [b"source"]
    assert existing.read_bytes() == b"other episode"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["same title.mp4", "source.mp4"]


def test_same_channel_uploads_do_not_overlap(monkeypatch, video):
    counts = {"active": 0, "peak": 0}
    guard = threading.Lock()

    def post(url, **kwargs):
        phase = kwargs.get("data", {}).get("upload_phase") if isinstance(kwargs.get("data"), dict) else None
        if phase == "start":
            with guard:
                counts["active"] += 1
                counts["peak"] = max(counts["active"], counts["peak"])
            time.sleep(0.005)
            return response({"video_id": "123", "upload_url": "https://example.test/upload"})
        if phase == "finish":
            with guard:
                counts["active"] -= 1
        return response({"success": True})

    monkeypatch.setattr(u.requests, "post", post)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: u.upload_fb_reels("page", "test", video, "clip"), range(12)))
    assert len(results) == 12
    assert counts == {"active": 0, "peak": 1}
