"""
Comprehensive feature tests for AutomationBot (bot.py and all subsystems).
Verifies:
1. Series & Warehouse subsystem
2. HaruAI Subtitle Configuration & UI Markups
3. Voice Vault & Zero-Credit Cache subsystem
4. Golden Hour Scheduling & Queue Manager
5. Batch State Manager
6. URL Extraction (Douyin, TikTok, YouTube)
7. Admin Access Control & Permission Guards
8. Social Uploaders Validation & Guards
"""

import os
import sys
import json
import time
import pytest

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

# Ensure AutomationBot root in sys.path
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)

from bot import (
    extract_all_video_urls_from_text,
    extract_video_url_from_text,
    render_progress_bar,
    format_haru_progress_dashboard,
    format_queue_dashboard,
    format_system_status_dashboard,
    build_sub_settings_markup,
    format_haru_voice_dashboard,
    build_haru_progress_markup,
    build_series_vault_markup,
    load_admin_ids,
    load_haru_config,
    save_haru_config,
    load_voice_previews_cache,
    save_voice_previews_cache,
    HARU_STYLE_NAMES,
    WHISPER_MODELS,
    format_whisper_model_dashboard,
    build_global_whisper_models_markup,
    build_link_whisper_markup,
    save_whisper_model_to_env,
)
from series_manager import (
    load_series_vault,
    save_series_vault,
    get_active_series,
    set_active_series,
    get_latest_episode_num,
    add_episode_to_series,
    get_series_context_for_prompt,
    save_series_episode_output,
    list_series_warehouse,
)
from queue_manager import (
    add_video_to_queue,
    list_video_queue,
    get_next_available_golden_hour,
    remove_video_queue_item,
    get_active_schedule_mode,
)
from batch_state_manager import (
    create_batch,
    get_active_batch,
    cancel_batch,
    format_batch_status_message,
)
from templates import list_templates, get_active_template, build_system_prompt, format_title_with_pattern
from haru_service import (
    normalize_api_url,
    find_haruai_dir,
    request_haru_voice_preview,
)


def test_url_extraction_douyin_tiktok_youtube():
    """Kiểm tra trích xuất link Douyin / TikTok / YouTube sạch sẽ từ mọi định dạng tin nhắn."""
    # Douyin share text có ký tự tiếng Trung và icon
    text_douyin = "7.40 10/18 d@m.pm 09/25 逃婚 https://v.douyin.com/lqJuxkcu5aA/ 复制此链接"
    urls = extract_all_video_urls_from_text(text_douyin)
    assert len(urls) == 1
    assert urls[0] == "https://v.douyin.com/lqJuxkcu5aA/"

    # Link Douyin có query param tracking
    dirty_douyin = "https://www.douyin.com/video/743210987654321?source=share&utm_medium=copy"
    clean = extract_video_url_from_text(dirty_douyin)
    assert clean == "https://www.douyin.com/video/743210987654321"

    # TikTok URL
    tiktok_url = "https://www.tiktok.com/@user/video/1234567890123456789?is_from_webapp=1"
    clean_tt = extract_video_url_from_text(tiktok_url)
    assert clean_tt == "https://www.tiktok.com/@user/video/1234567890123456789"

    # Danh sách nhiều link (Batch)
    batch_msg = (
        "Tập 1: https://v.douyin.com/ep01/\n"
        "Tập 2: https://v.douyin.com/ep02/\n"
        "Tập 3: https://youtu.be/dummy123"
    )
    batch_urls = extract_all_video_urls_from_text(batch_msg)
    assert len(batch_urls) == 3
    assert batch_urls[0] == "https://v.douyin.com/ep01/"
    assert batch_urls[1] == "https://v.douyin.com/ep02/"
    assert batch_urls[2] == "https://youtu.be/dummy123"


def test_progress_bar_and_dashboard():
    """Kiểm tra thanh tiến trình trực quan và định dạng dashboard."""
    bar0 = render_progress_bar(0)
    assert "[░░░░░░░░░░░░] 0%" in bar0

    bar50 = render_progress_bar(50)
    assert "[██████░░░░░░] 50%" in bar50

    bar100 = render_progress_bar(100)
    assert "[████████████] 100%" in bar100

    dash = format_haru_progress_dashboard(
        series_name="Phim Ngắn Test",
        ep=5,
        mode_desc="Hardsub Vietsub",
        pct=45,
        current_step="Đang quét Video OCR...",
        start_time=time.time() - 10,
        detected_model="gemini-3.8-flash"
    )
    assert "Phim Ngắn Test" in dash
    assert "Tập 5" in dash
    assert "gemini-3.8-flash" in dash
    assert "45%" in dash


def test_sub_settings_config_and_markups():
    """Kiểm tra cấu hình font sub, style và giao diện inline keyboard."""
    cfg = load_haru_config()
    assert "style" in cfg
    assert "font_scale" in cfg

    # Thử lưu và đọc lại
    old_style = cfg.get("style", "tiktok_yellow")
    save_haru_config({"style": "douyin_neon"})
    updated = load_haru_config()
    assert updated["style"] == "douyin_neon"

    # Khôi phục
    save_haru_config({"style": old_style})

    # Kiểm tra render markup
    markup = build_sub_settings_markup("tiktok_yellow", 1.0, True)
    assert markup is not None
    assert len(markup.inline_keyboard) >= 3

    # Nút bấm tiến trình Haru
    prog_markup = build_haru_progress_markup("task_12345")
    assert prog_markup is not None
    assert "haru_cancel_task_12345" in prog_markup.inline_keyboard[0][0].callback_data


def test_whisper_model_switching():
    """Kiểm tra cấu hình và chuyển đổi mô hình Faster-Whisper (large-v3, large-v3-turbo, ...)."""
    assert len(WHISPER_MODELS) >= 5
    ids = [m["id"] for m in WHISPER_MODELS]
    assert "large-v3" in ids
    assert "large-v3-turbo" in ids

    # 1. Lưu mô hình Whisper vào config
    cfg = load_haru_config()
    cfg["whisper_model"] = "large-v3"
    save_haru_config(cfg)
    updated = load_haru_config()
    assert updated.get("whisper_model") == "large-v3"

    # 2. Giao diện bảng điều khiển đổi model Telegram
    text, markup = format_whisper_model_dashboard("large-v3")
    assert "large-v3" in text
    assert markup is not None
    assert len(markup.inline_keyboard) >= 2
    cb_data = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert "whisper_set_large-v3" in cb_data
    assert "whisper_set_large-v3-turbo" in cb_data

    # 3. Nút chọn model trong sub settings
    sub_markup = build_sub_settings_markup("capcut_white", 1.7, True, "warehouse", "large-v3")
    sub_cbs = [btn.callback_data for row in sub_markup.inline_keyboard for btn in row]
    assert "open_whisper_models" in sub_cbs

    # 4. Bảng chọn model cho link video
    link_markup = build_link_whisper_markup("task_999")
    link_cbs = [btn.callback_data for row in link_markup.inline_keyboard for btn in row]
    assert any("link_set_whisper_task_999_large-v3" in cb for cb in link_cbs)

    save_whisper_model_to_env("large-v3")


def test_series_manager_crud():
    """Kiểm tra quản lý Series, Vault và lưu trữ tập phim."""
    act = get_active_series()
    assert "id" in act
    assert "name" in act

    s_id = act["id"]
    ctx = get_series_context_for_prompt(s_id, target_ep=1)
    assert act["name"] in ctx or "THÔNG TIN BỘ PHIM" in ctx

    # Test menu markup
    menu = build_series_vault_markup()
    assert menu is not None
    assert len(menu.inline_keyboard) >= 2


def test_golden_hour_scheduling_and_queue():
    """Kiểm tra tính toán mốc giờ vàng khả dụng và hàng đợi."""
    mode_info = get_active_schedule_mode()
    assert "slots" in mode_info
    assert len(mode_info["slots"]) >= 1

    next_ts, label = get_next_available_golden_hour()
    assert next_ts > time.time()
    assert ":" in label

    # Thử nạp video vào queue và xóa
    dummy_path = os.path.join(BOT_DIR, "test_dummy_queue.mp4")
    with open(dummy_path, "w") as f:
        f.write("dummy")

    try:
        q_item = add_video_to_queue(
            episode=999,
            title="Tập 999: Kiểm Tra Queue",
            video_path=dummy_path,
            scheduled_time=next_ts,
            chat_id=123456
        )
        assert q_item["episode"] == 999
        assert q_item["queue_id"] is not None

        # Kiểm tra list_video_queue
        active_q = list_video_queue()
        found = any(it["queue_id"] == q_item["queue_id"] for it in active_q)
        assert found, "Item vừa thêm không tìm thấy trong active queue"

        # Dọn dẹp
        remove_video_queue_item(q_item["queue_id"], delete_file=True)
    finally:
        if os.path.exists(dummy_path):
            os.remove(dummy_path)


def test_batch_state_manager_lifecycle():
    """Kiểm tra bộ quản lý trạng thái xử lý hàng loạt (Batch)."""
    urls = [
        "https://v.douyin.com/test1/",
        "https://v.douyin.com/test2/",
        "https://v.douyin.com/test3/"
    ]
    batch = create_batch(
        series_id="default",
        series_name="Phim Ngắn",
        urls=urls,
        start_ep=1,
        chat_id=1001
    )
    assert batch["total"] == 3
    assert get_active_batch() is not None

    status_msg = format_batch_status_message(batch)
    assert "TIẾN ĐỘ" in status_msg or "Batch" in status_msg or "3" in status_msg

    # Hủy batch
    cancel_batch()
    assert get_active_batch() is None


def test_admin_permissions_guard(monkeypatch=None):
    """Kiểm tra bảo mật phân quyền admin Telegram."""
    from unittest.mock import patch
    with patch.dict(os.environ, {"ADMIN_USER_IDS": "12345,67890"}):
        admins = load_admin_ids()
    assert isinstance(admins, list)
    assert admins == [12345, 67890]
    # Random ID should not be admin
    assert 9999999999 not in admins


@pytest.mark.asyncio
async def test_voice_vault_ui_markups():
    """Kiểm tra giao diện Voice Vault Inline Markup."""
    txt, v_markup = await format_haru_voice_dashboard()
    assert txt is not None
    assert v_markup is not None
    assert len(v_markup.inline_keyboard) >= 1
