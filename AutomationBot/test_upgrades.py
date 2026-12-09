import os
import sys
import shutil
import tempfile
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot import (
    smart_prune,
    check_upload_auth_preflight,
    format_system_disk_dashboard,
    build_link_voice_selection_markup,
    PENDING_LINK_TASKS,
    load_haru_config,
    save_haru_config
)

def test_smart_prune_and_disk_headroom(monkeypatch, tmp_path):
    """Kiểm tra smart_prune dọn sạch file rác và trả về dung lượng chính xác."""
    monkeypatch.chdir(tmp_path)
    for name in ("RUNNING_VIDEO_TASKS", "ACTIVE_HARU_TASKS"):
        monkeypatch.setattr("bot." + name, {})
    monkeypatch.setattr("bot.get_in_use_media_paths", lambda: set())
    # Tạo một số file rác giả lập
    os.makedirs("downloads", exist_ok=True)
    junk_files = [
        os.path.join("downloads", "temp_test_junk.mp4"),
        os.path.join("downloads", "temp_part_1.part"),
        os.path.join("downloads", "tiktok_post_error_test.png"),
        os.path.join("downloads", "preview_capcut_test_99999999.mp3")
    ]
    for jf in junk_files:
        with open(jf, "wb") as f:
            f.write(b"dummy junk content" * 10)
        os.utime(jf, (1, 1))

    # Chạy smart_prune với force=True
    cleaned, free_gb = smart_prune(min_free_gb=0, force=True)
    assert cleaned >= len(junk_files), f"Expected at least {len(junk_files)} cleaned, got {cleaned}"
    assert free_gb > 0, "free_gb must be positive"

    # Đảm bảo file rác đã bị xoá
    for jf in junk_files:
        assert not os.path.exists(jf), f"File {jf} should have been deleted"


def test_check_upload_auth_preflight():
    """Kiểm tra kiểm tra nhanh xác thực mạng xã hội (TikTok, Facebook, YouTube)."""
    res = check_upload_auth_preflight()
    assert "tiktok" in res
    assert "facebook" in res
    assert "youtube" in res

    for plat in ("tiktok", "facebook", "youtube"):
        assert "ok" in res[plat]
        assert "status" in res[plat]
        assert "detail" in res[plat]


def test_format_system_disk_dashboard():
    """Kiểm tra dashboard ổ đĩa hiển thị thông tin RAM, Swap, Preflight và các nút điều khiển."""
    text, markup = format_system_disk_dashboard()
    assert "BÁO CÁO TÀI NGUYÊN & Ổ CỨNG VPS" in text
    assert "Ổ cứng SSD:" in text
    assert "Kho Phim (`series_data/`):" in text
    assert "MẠNG XÃ HỘI (PRE-FLIGHT):" in text

    cbs = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert "trigger_system_cleanup" in cbs
    assert "disk_offload_guide" in cbs
    assert "refresh_disk_status" in cbs
    assert "open_warehouse" in cbs


def test_link_quick_exec_button():
    """Kiểm tra nút 'Tạo Nhanh 1-Chạm' xuất hiện ngay trên đầu menu chọn giọng."""
    task_id = "test_quick_task_123"
    PENDING_LINK_TASKS[task_id] = {
        "url": "https://v.douyin.com/abc123xyz/",
        "series_id": "test_quick_series",
        "series_name": "Series Test Nhanh",
        "episode": 5,
        "mode": "full",
        "voice": "capcut_review_phim",
        "style": "capcut_white",
        "font_scale": 1.7,
        "gemini_model": "gemini-3.5-flash-lite",
        "stt_engine": "sensevoice",
        "whisper_model": "large-v3-turbo",
        "bgm_mode": "ducking"
    }

    markup = build_link_voice_selection_markup(task_id, filter_prov="capcut", page=1)
    first_btn = markup.inline_keyboard[0][0]
    assert first_btn.callback_data == f"link_quick_exec_{task_id}"
    assert "TẠO NHANH 1-CHẠM" in first_btn.text

    # Dọn dẹp
    PENDING_LINK_TASKS.pop(task_id, None)

