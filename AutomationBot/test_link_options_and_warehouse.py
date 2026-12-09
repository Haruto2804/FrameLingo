import os
import sys
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

# Import components from bot.py
from bot import (
    PENDING_LINK_TASKS,
    GEMINI_TRANSLATION_MODELS,
    STT_ENGINES,
    build_link_dashboard_text,
    build_link_dashboard_markup,
    build_gemini_models_markup,
    build_gemini_status_text,
    build_link_voice_selection_markup,
    build_link_subcfg_markup,
    build_stt_engine_markup,
    process_video_link,
    execute_link_pipeline
)
from haru_service import run_haru_pipeline


def test_link_dashboard_text_and_markup():
    task_id = "test_task_123"
    PENDING_LINK_TASKS[task_id] = {
        "url": "https://v.douyin.com/lqJuxkcu5aA/",
        "series_id": "test_series",
        "series_name": "Phim Hắc Đạo",
        "episode": 5,
        "mode": "sub_only",
        "voice": "vi-VN-HoaiMyNeural",
        "style": "tiktok_yellow",
        "font_scale": 1.0,
        "gemini_model": "gemini-3.8-flash",
        "stt_engine": "hybrid",
        "bgm_mode": "demucs"
    }

    # Case 1: mode = sub_only (hides BGM, keeps original audio 100%)
    txt = build_link_dashboard_text(task_id)
    assert "XÁC NHẬN VIDEO" in txt or "TIẾP NHẬN LINK VIDEO" in txt
    assert "Phim Hắc Đạo".upper() in txt.upper()
    assert "Tập 5".upper() in txt.upper()
    assert "Gemini" in txt or "gemini" in txt.lower()
    assert "Chỉ Hardsub" in txt or "Chỉ làm Sub" in txt
    assert "Giữ nguyên gốc" in txt or "Âm thanh" in txt
    assert "Kho Phim Series" in txt
    assert "SenseVoice" in txt or "Lai" in txt

    markup = build_link_dashboard_markup(task_id)
    btn_texts = [b.text for row in markup.inline_keyboard for b in row]
    assert any("chế độ" in t.lower() for t in btn_texts)
    assert any("giọng" in t.lower() for t in btn_texts)
    assert not any("bgm" in t.lower() or "nhạc nền" in t.lower() for t in btn_texts)
    assert any("kiểu & cỡ sub" in t.lower() for t in btn_texts)
    assert any("bắt đầu tạo video" in t.lower() for t in btn_texts)
    assert any("stt:" in t.lower() for t in btn_texts)
    assert any("dịch:" in t.lower() for t in btn_texts)

    # Case 2: mode = full (shows BGM button & Demucs label)
    PENDING_LINK_TASKS[task_id]["mode"] = "full"
    txt_full = build_link_dashboard_text(task_id)
    assert "Demucs" in txt_full
    markup_full = build_link_dashboard_markup(task_id)
    btn_texts_full = [b.text for row in markup_full.inline_keyboard for b in row]
    assert any("bgm" in t.lower() or "nhạc nền" in t.lower() for t in btn_texts_full)


def test_stt_engine_selection_markup():
    task_id = "test_task_stt"
    PENDING_LINK_TASKS[task_id] = {
        "stt_engine": "sensevoice"
    }
    markup = build_stt_engine_markup(task_id)
    btn_texts = [b.text for row in markup.inline_keyboard for b in row]
    assert any("✅" in t and "Alibaba SenseVoice" in t for t in btn_texts)
    assert any("Alibaba SenseVoice" in t for t in btn_texts)
    assert any("Faster-Whisper" in t for t in btn_texts)


def test_gemini_models_markup_and_status():
    task_id = "test_task_456"
    PENDING_LINK_TASKS[task_id] = {
        "url": "https://v.douyin.com/abc/",
        "gemini_model": "gemini-3.5-flash-lite"
    }

    markup = build_gemini_models_markup(task_id)
    btn_texts = [b.text for row in markup.inline_keyboard for b in row]
    assert any("✅ Gemini 3.5 Flash Lite" in t for t in btn_texts)
    assert any("Gemini 3.8 Flash" in t for t in btn_texts)

    status_txt = build_gemini_status_text()
    assert "THÔNG SỐ & QUOTA CÁC MODEL DỊCH GEMINI" in status_txt
    assert "gemini-3.8-flash" in status_txt or "Gemini 3.8 Flash" in status_txt
    assert "500 RPD" in status_txt
    assert "Fallback thông minh" in status_txt


def test_subcfg_and_voice_markups():
    task_id = "test_task_789"
    PENDING_LINK_TASKS[task_id] = {
        "url": "https://v.douyin.com/xyz/",
        "voice": "vi-VN-HoaiMyNeural",
        "style": "tiktok_yellow",
        "font_scale": 1.2
    }

    v_markup = build_link_voice_selection_markup(task_id, filter_prov="edge")
    v_btns = [b.text for row in v_markup.inline_keyboard for b in row]
    selected = next(button for row in v_markup.inline_keyboard for button in row
                    if button.callback_data == f"link_set_voice_{task_id}_vi-VN-HoaiMyNeural")
    assert "✅" in selected.text
    assert any("Nam Minh" in t for t in v_btns)

    s_markup = build_link_subcfg_markup(task_id)
    s_btns = [b.text for row in s_markup.inline_keyboard for b in row]
    assert any("✅" in t and "Vàng" in t for t in s_btns)
    assert any("✅" in t and "1.2x" in t for t in s_btns)


def test_update_warehouse_metadata_status_argument():
    from series_manager import update_warehouse_episode_metadata
    # Ensure calling with status='completed' does not raise TypeError
    res = update_warehouse_episode_metadata("non_existent_series", 1, title="Test", status="completed")
    assert res is True
    from series_manager import get_warehouse_episode
    assert get_warehouse_episode("non_existent_series", 1)["metadata"]["status"] == "completed"


@pytest.mark.asyncio
async def test_process_video_link_initialization():
    bot_mock = AsyncMock()
    msg_mock = MagicMock()
    msg_mock.id = 9999
    msg_mock.text = "https://v.douyin.com/lqJuxkcu5aA/"
    msg_mock.chat.id = 1111
    msg_mock.reply_text = AsyncMock()

    await process_video_link(bot_mock, msg_mock, "https://v.douyin.com/lqJuxkcu5aA/")

    assert "9999" in PENDING_LINK_TASKS
    task = PENDING_LINK_TASKS["9999"]
    assert task["url"] == "https://v.douyin.com/lqJuxkcu5aA/"
    assert task["mode"] in ("sub_only", "full", "voice_only")
    assert task["bgm_mode"] in ("demucs", "ducking")
    assert task["gemini_model"] in [m["id"] for m in GEMINI_TRANSLATION_MODELS]
    assert task.get("stt_engine") in ("hybrid", "sensevoice", "whisper")
    msg_mock.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_execute_link_pipeline_destination_warehouse_not_queue(tmp_path):
    task_id = "test_exec_task"
    dummy_video = str(tmp_path / "test_out.mp4")
    with open(dummy_video, "w") as f:
        f.write("video data")

    PENDING_LINK_TASKS[task_id] = {
        "url": "https://v.douyin.com/sample/",
        "series_id": "test_s",
        "series_name": "Test Series",
        "episode": 3,
        "mode": "sub_only",
        "voice": "vi-VN-HoaiMyNeural",
        "style": "tiktok_yellow",
        "font_scale": 1.0,
        "gemini_model": "gemini-3.8-flash",
        "stt_engine": "hybrid",
        "bgm_mode": "demucs"
    }

    bot_mock = AsyncMock()
    bot_mock.send_video = AsyncMock()
    query_msg_mock = AsyncMock()
    query_msg_mock.chat.id = 1234
    query_msg_mock.edit_text = AsyncMock()

    with patch("bot.run_haru_pipeline", new_callable=AsyncMock) as mock_pipe, \
         patch("bot.save_series_episode_output") as mock_save, \
         patch("bot.add_video_to_queue") as mock_queue, \
         patch("bot.add_episode_to_series"), \
         patch("bot.update_warehouse_episode_metadata"):

        mock_pipe.return_value = {
            "success": True,
            "output_path": dummy_video,
            "srt_path": None,
            "summary": "Tập 3 thành công"
        }
        mock_save.return_value = {
            "video_path": dummy_video,
            "srt_path": None
        }

        await execute_link_pipeline(bot_mock, query_msg_mock, task_id)

        # 1. Pipeline must be called with gemini_model, stt_engine & bgm_mode
        mock_pipe.assert_called_once()
        _, kwargs = mock_pipe.call_args
        assert kwargs["gemini_model"] == "gemini-3.8-flash"
        assert kwargs["stt_engine"] == "hybrid"
        assert kwargs["bgm_mode"] == "demucs"
        assert kwargs["mode"] == "sub_only"

        # 2. Saved to warehouse
        mock_save.assert_called_once()

        # 3. MUST NOT CALL add_video_to_queue (Must save to warehouse, not queue!)
        mock_queue.assert_not_called()

        # 4. Sent video to chat
        bot_mock.send_video.assert_called_once()
        caption = bot_mock.send_video.call_args[1]["caption"]
        assert "LƯU VÀO KHO PHIM" in caption
        assert "không tự động vào hàng duyệt" in caption
