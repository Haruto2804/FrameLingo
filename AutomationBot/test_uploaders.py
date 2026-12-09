import os
import sys

# Dam bao encoding utf-8 tren Windows
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

from uploaders import upload_fb_reels, upload_youtube_short, upload_tiktok, post_fb_feed
from bot import parse_schedule_time
from templates import (
    build_system_prompt, 
    list_templates, 
    set_active_template,
    get_active_poster,
    set_active_poster,
    remove_active_poster
)

def run_checks():
    # 1. Kiểm tra cấu hình Prompt và Templates
    prompt = build_system_prompt()
    assert "episode_hook" in prompt, "Thiếu episode_hook trong prompt"
    assert "tiktok_caption" in prompt, "Thiếu tiktok_caption trong prompt"
    assert "reels_caption" in prompt, "Thiếu reels_caption trong prompt"

    tpls = list_templates()
    assert len(tpls) >= 4, "Phải có ít nhất 4 mẫu template"
    assert set_active_template("hai_cham_biem") == True

    # Kiểm tra tính năng lưu/xóa Poster bìa (bảo toàn poster thật nếu đang có)
    saved_real_poster = get_active_poster()
    dummy_poster = "test_dummy_poster.jpg"
    with open(dummy_poster, "w") as f:
        f.write("dummy")
    set_active_poster(dummy_poster)
    assert get_active_poster() == dummy_poster, "Lỗi lưu active_poster"
    # Dọn dẹp dummy
    if os.path.exists(dummy_poster):
        os.remove(dummy_poster)
    if saved_real_poster and os.path.exists(saved_real_poster):
        set_active_poster(saved_real_poster)
    else:
        remove_active_poster()

    # 2. Kiểm tra guard của Facebook
    try:
        upload_fb_reels("", "", "dummy.mp4", "test")
        assert False, "Phải báo lỗi khi thiếu FB credentials"
    except Exception as e:
        assert "Chưa cấu hình" in str(e)

    # 3. Kiểm tra guard của YouTube
    try:
        upload_youtube_short("", "", "", "dummy.mp4", "title", "desc")
        assert False, "Phải báo lỗi khi thiếu YouTube credentials"
    except Exception as e:
        assert "Chưa cấu hình" in str(e)

    # 4. Kiểm tra guard của TikTok
    try:
        upload_tiktok("", "", "", "", "nonexistent.mp4", "caption")
        assert False, "Phải báo lỗi khi file video không tồn tại"
    except Exception as e:
        assert "Không tìm thấy file video" in str(e) or "Chưa kết nối" in str(e)

    # 5. Kiểm tra guard của Facebook Page Feed (Bài viết Fanpage & Lên lịch)
    try:
        post_fb_feed("", "", "test content")
        assert False, "Phải báo lỗi khi thiếu FB credentials cho post_fb_feed"
    except Exception as e:
        assert "Chưa cấu hình" in str(e)

    # 6. Kiểm tra parse_schedule_time
    ts_time = parse_schedule_time("20:30")
    assert ts_time is not None and isinstance(ts_time, int)
    ts_date = parse_schedule_time("30/10/2026 09:15")
    assert ts_date is not None and isinstance(ts_date, int)
    assert parse_schedule_time("chuoi_khong_hop_le") is None

    # 7. Kiểm tra trích xuất số tập thông minh từ tên file và caption
    from templates import extract_episode_from_text
    assert extract_episode_from_text("Tap_10.mp4") == 10
    assert extract_episode_from_text("video-ep-12.mp4") == 12
    assert extract_episode_from_text("Tập 5 kịch tính") == 5
    assert extract_episode_from_text("chap.99.mp4") == 99
    assert extract_episode_from_text("42") == 42
    assert extract_episode_from_text("video_khong_so.mp4") is None

    # 8. Kiểm tra progress_callback trong make_progress_updater
    import asyncio
    from bot import make_progress_updater
    
    class DummyMsg:
        def __init__(self):
            self.last_text = ""
            self.edit_count = 0
        async def edit_text(self, text):
            self.last_text = text
            self.edit_count += 1

    async def _test_updater():
        dmsg = DummyMsg()
        updater = make_progress_updater(dmsg, "TIÊU ĐỀ")
        updater("[1/5] Bắt đầu")
        await asyncio.sleep(0.05)
        assert "TIÊU ĐỀ" in dmsg.last_text
        assert "[1/5] Bắt đầu" in dmsg.last_text
        assert dmsg.edit_count == 1
        # Thử gọi ngay lập tức trong 1s (phải bị debounce chặn)
        updater("[2/5] Bị debounce")
        await asyncio.sleep(0.05)
        assert dmsg.edit_count == 1  # Chưa tăng vì debounce
        
    asyncio.run(_test_updater())

    print("✅ Tất cả kiểm tra logic cơ bản đều đạt (All self-checks passed)!")

if __name__ == "__main__":
    run_checks()
