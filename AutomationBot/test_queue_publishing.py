"""Exercise bot's publisher with real queue storage and mocked platforms."""
import ast
import asyncio
import logging
import os
from pathlib import Path
import time
from unittest.mock import AsyncMock, Mock

import queue_manager as queue
from test_queue_durability import store  # noqa: F401 (isolated SQLite fixture)
import uploaders


def load_publisher(fb, yt, tt):
    # Importing bot.py starts reading the operator's configuration. Load the
    # publisher alone and substitute platform clients and Telegram boundaries.
    path = Path(__file__).with_name("bot.py")
    module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    publisher = next(
        node for node in module.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "publish_single_queue_item"
    )
    namespace = {
        "Client": object,
        "InlineKeyboardMarkup": Mock(),
        "InlineKeyboardButton": Mock(),
        "asyncio": asyncio,
        "time": time,
        "os": os,
        "logger": logging.getLogger(__name__),
        "ADMIN_USER_IDS": [],
        "FB_PAGE_ID": "test-page",
        "YOUTUBE_CLIENT_ID": "test-client",
        "YOUTUBE_CLIENT_SECRET": "test-secret",
        "TIKTOK_CLIENT_KEY": "test-client",
        "TIKTOK_CLIENT_SECRET": "test-secret",
        "TIKTOK_REFRESH_TOKEN": "test-refresh",
        "TIKTOK_SESSION_ID": "test-session",
        "get_fb_page_access_token": lambda: "test-token",
        "get_latest_youtube_refresh_token": lambda: "test-token",
        "claim_video_queue_item": queue.claim_video_queue_item,
        "update_video_queue_item": queue.update_video_queue_item,
        "get_video_queue_item": queue.get_video_queue_item,
        "ensure_poster_for_video": lambda **kwargs: None,
        "get_current_episode": lambda: 1,
        "set_current_episode": Mock(),
        "upload_fb_reels": fb,
        "upload_youtube_short": yt,
        "upload_tiktok": tt,
        "UploadOutcomeUnknown": uploaders.UploadOutcomeUnknown,
        "upload_error_fields": uploaders.upload_error_fields,
        "upload_success_fields": uploaders.upload_success_fields,
    }
    isolated = ast.Module(body=[publisher], type_ignores=[])
    exec(compile(isolated, str(path), "exec"), namespace)
    return namespace["publish_single_queue_item"]


def test_partial_failure_only_retries_unfinished_channel(store, tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"fake clip")
    item = queue.add_video_to_queue(1, "Test", str(clip))
    qid = item["queue_id"]
    fb = Mock(return_value=uploaders.UploadReceipt("https://example.test/fb", "fb"))
    yt = Mock(side_effect=[
        uploaders.UploadNetworkError("Test connection failure"),
        uploaders.UploadReceipt("https://example.test/yt", "yt"),
    ])
    tt = Mock(return_value=uploaders.UploadReceipt("https://example.test/tt", "tt"))
    publisher = load_publisher(fb, yt, tt)

    asyncio.run(publisher(AsyncMock(), item))
    checkpoint = queue.get_video_queue_item(qid)
    assert checkpoint["status"] == "failed"
    assert checkpoint["targets"]["facebook"]["status"] == "completed"
    assert checkpoint["targets"]["facebook"]["remote_id"] == "fb"
    assert checkpoint["targets"]["youtube"]["status"] == "failed"
    assert checkpoint["targets"]["youtube"]["error_type"] == "network"
    assert checkpoint["targets"]["tiktok"]["status"] == "completed"
    assert clip.is_file()

    asyncio.run(publisher(AsyncMock(), checkpoint, manual=True))
    final = queue.get_video_queue_item(qid)
    assert final["status"] == "completed"
    assert final["targets"]["youtube"]["remote_id"] == "yt"
    assert [fb.call_count, yt.call_count, tt.call_count] == [1, 2, 1]
    assert clip.is_file()


def test_uncertain_publish_waits_for_explicit_confirmation(store, tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"fake clip")
    item = queue.add_video_to_queue(1, "Test", str(clip), enable_yt=False, enable_tt=False)
    qid = item["queue_id"]
    fb = Mock(side_effect=[
        uploaders.UploadOutcomeUnknown("Test ambiguous result", remote_id="prior-id"),
        uploaders.UploadReceipt("https://example.test/fb", "confirmed-id"),
    ])
    publisher = load_publisher(fb, Mock(), Mock())
    asyncio.run(publisher(AsyncMock(), item))
    checkpoint = queue.get_video_queue_item(qid)
    assert checkpoint["targets"]["facebook"]["status"] == "uncertain"
    assert checkpoint["targets"]["facebook"]["remote_id"] == "prior-id"

    asyncio.run(publisher(AsyncMock(), checkpoint, manual=True))
    assert fb.call_count == 1
    asyncio.run(publisher(AsyncMock(), checkpoint, manual=True, allow_uncertain=True))
    assert fb.call_count == 2
    assert queue.get_video_queue_item(qid)["status"] == "completed"
