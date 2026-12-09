"""
Self-check runnable test for HaruAI Integration & Series Memory Vault.
Zero-dependency assert-based test according to Senior Dev rules.
"""
import sys
import os
import json

# Đảm bảo import được các module trong AutomationBot
curr_dir = os.path.dirname(os.path.abspath(__file__))
if curr_dir not in sys.path:
    sys.path.insert(0, curr_dir)

from series_manager import (
    load_series_vault,
    save_series_vault,
    create_series,
    get_series,
    list_series,
    add_episode_to_series,
    get_latest_episode_num,
    get_series_context_for_prompt,
    delete_series,
    format_series_dashboard,
    load_characters_vault,
    get_series_character_data,
    add_character_to_series,
    delete_character_from_series,
    add_glossary_term,
    delete_glossary_term,
    build_strict_glossary_prompt,
    format_characters_dashboard,
    save_series_episode_output,
    list_series_warehouse,
    get_warehouse_episode,
    delete_warehouse_episode,
    clear_series_warehouse,
    update_warehouse_episode_metadata,
    format_warehouse_dashboard
)
from haru_service import find_haruai_dir


def test_series_manager():
    print("[1/3] Testing series_manager.py...")
    test_id = "test_series_autocheck"
    # Dọn dẹp nếu có
    delete_series(test_id)

    # 1. Tạo series mới
    s = create_series(test_id, "Phim Test Ký Ức", "Nhân vật A (Sếp - Tôi), Nhân vật B (Nhân viên - Em)")
    assert s["name"] == "Phim Test Ký Ức", "Tên series không khớp!"
    assert "Nhân vật A" in s["characters"], "Nhân vật không khớp!"

    # 2. Thêm Tập 1
    add_episode_to_series(
        test_id,
        episode_num=1,
        title="Tập 1: Bắt đầu",
        summary="Nhân vật B vào phỏng vấn, gặp sếp A.",
        hook="Gặp mặt định mệnh"
    )
    assert get_latest_episode_num(test_id) == 1, "Số tập lớn nhất phải là 1"

    # 3. Lấy Context cho Tập 2
    ctx = get_series_context_for_prompt(test_id, target_ep=2)
    assert "Phim Test Ký Ức" in ctx, "Prompt context phải chứa tên phim"
    assert "Tóm tắt tập trước (Tập 1)" in ctx, "Prompt context phải chứa tóm tắt tập 1"
    assert "Nhân vật B vào phỏng vấn" in ctx, "Prompt context phải chứa nội dung tập 1"

    # 4. Kiểm tra dashboard format
    txt = format_series_dashboard(test_id)
    assert "KÝ ỨC SERIES" in txt, "Dashboard chi tiết phải hiển thị Ký ức"

    # 5. Dọn dẹp
    delete_series(test_id)
    print("  -> series_manager.py: PASS!")


def test_series_characters():
    print("[1b/6] Testing series_characters.json & character vault CRUD...")
    # 1. Kiểm tra load vault
    c_vault = load_characters_vault()
    assert isinstance(c_vault, dict), "Characters vault phải là dict"

    # 2. Test CRUD thêm nhân vật, từ điển và sinh prompt
    test_s_id = "test_char_series"
    add_character_to_series(test_s_id, name="Hoàng Thượng", role="Hoàng đế", self_pronoun="Trẫm", call_others="Nàng")
    add_glossary_term(test_s_id, "皇上", "Hoàng Thượng")
    
    check_data = get_series_character_data(test_s_id)
    assert any(c["name"] == "Hoàng Thượng" for c in check_data.get("characters", [])), "Thêm nhân vật thất bại"
    assert check_data.get("glossary", {}).get("皇上") == "Hoàng Thượng", "Thêm từ điển thất bại"

    # 3. Test prompt sinh ra
    prompt_str = build_strict_glossary_prompt(test_s_id)
    assert "BẢNG TỪ ĐIỂN TÊN RIÊNG" in prompt_str, "Phải có tiêu đề từ điển"
    assert "Hoàng Thượng" in prompt_str, "Phải có tên Hoàng Thượng"
    assert "Trẫm" in prompt_str, "Phải có xưng hô Trẫm"

    # 4. Test format_characters_dashboard
    dash = format_characters_dashboard(test_s_id)
    assert "DANH SÁCH NHÂN VẬT" in dash
    assert "TỪ ĐIỂN HÁN-VIỆT TÊN RIÊNG" in dash

    # 5. Test xóa
    delete_character_from_series(test_s_id, "Hoàng Thượng")
    delete_glossary_term(test_s_id, "皇上")
    check_del = get_series_character_data(test_s_id)
    assert not any(c["name"] == "Hoàng Thượng" for c in check_del.get("characters", [])), "Xóa nhân vật thất bại"
    assert "皇上" not in check_del.get("glossary", {}), "Xóa từ điển thất bại"

    # Dọn dẹp key test
    c_all = load_characters_vault()
    if test_s_id in c_all:
        del c_all[test_s_id]
        from series_manager import save_characters_vault
        save_characters_vault(c_all)

    print("  -> series_characters vault CRUD & prompts: PASS!")


def test_haru_service_discovery(tmp_path, monkeypatch):
    worker = tmp_path / "worker"
    worker.mkdir()
    (worker / "cli.py").touch()
    monkeypatch.setenv("HARUAI_DIR", str(tmp_path))
    assert os.path.normpath(find_haruai_dir()) == str(tmp_path)


def test_srt_metadata_generation():
    print("[4/4] Testing generate_srt_driven_metadata on Vietnamese transcript...")
    from bot import generate_srt_driven_metadata
    sample_srt = """1
00:00:01,000 --> 00:00:03,500
Hoàng thượng, giặc ngoại bang đã áp sát biên cương!

2
00:00:03,800 --> 00:00:06,200
Trẫm tuyệt đối không lùi bước, truyền lệnh toàn quân tử chiến!
"""
    meta = generate_srt_driven_metadata(sample_srt, ep=5, series_name="Phim Cổ Trang")
    assert isinstance(meta, dict), "Kết quả trả về phải là dict"
    assert "episode_hook" in meta, "Phải có trường episode_hook"
    assert len(meta["episode_hook"]) > 0, "episode_hook không được rỗng"
    print(f"  -> Extracted Hook: '{meta.get('episode_hook')}'")
    print(f"  -> Extracted Summary: '{meta.get('summary')}'")
    print("  -> SRT metadata generation: PASS!")


def test_haru_api_config():
    print("[5/5] Testing HaruAI API config & URL resolution...")
    from haru_service import run_haru_pipeline
    import inspect
    sig = inspect.signature(run_haru_pipeline)
    assert "source_path_or_url" in sig.parameters
    assert "progress_callback" in sig.parameters
    api_url = os.environ.get("HARUAI_API_URL", "http://localhost:4000")
    assert "4000" in api_url, "HARUAI_API_URL phải trỏ về port 4000"
    print(f"  -> HaruAI API configured at: {api_url}")
    print("  -> HaruAI API configuration: PASS!")


def test_url_extraction():
    print("[6/10] Testing extract_video_url_from_text & batch links extraction...")
    from bot import extract_video_url_from_text, extract_all_video_urls_from_text
    douyin_share = "7.40 10/18 d@m.pm 09/25 复制打开抖音，看看【短剧热播的作品】... https://v.douyin.com/iabc123/ 精彩不断"
    url = extract_video_url_from_text(douyin_share)
    assert url == "https://v.douyin.com/iabc123/", f"URL extract sai: {url}"
    
    tiktok_share = "Watch this drama on TikTok https://www.tiktok.com/@user/video/1234567890?is_from_webapp=1"
    url_tt = extract_video_url_from_text(tiktok_share)
    assert url_tt == "https://www.tiktok.com/@user/video/1234567890", f"URL TikTok sai: {url_tt}"

    # Kiểm tra trích xuất 1 danh sách nhiều link Douyin trong 1 tin nhắn
    batch_text = """
    Tập 1: 复制打开抖音 https://v.douyin.com/ep01/
    Tập 2: https://v.douyin.com/ep02/?extra=123
    Tập 3: Xem ngay https://v.douyin.com/ep03/ kết thúc kịch tính
    """
    batch_urls = extract_all_video_urls_from_text(batch_text)
    assert len(batch_urls) == 3, f"Số lượng link trích xuất phải là 3, nhận được {len(batch_urls)}"
    assert batch_urls[0] == "https://v.douyin.com/ep01/"
    assert batch_urls[1] == "https://v.douyin.com/ep02/"
    assert batch_urls[2] == "https://v.douyin.com/ep03/"
    print(f"  -> Extracted batch {len(batch_urls)} URLs: {batch_urls}")
    print("  -> URL extraction (single & batch): PASS!")


def test_series_episode_output():
    print("[7/8] Testing save_series_episode_output structured storage...")
    from series_manager import save_series_episode_output, SERIES_DATA_DIR, delete_series
    import tempfile

    test_s_id = "test_struct_series"
    delete_series(test_s_id)

    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f_v:
        f_v.write(b"dummy video content")
        v_path = f_v.name
    with tempfile.NamedTemporaryFile(suffix=".srt", delete=False) as f_s:
        f_s.write(b"1\n00:00:01,000 --> 00:00:03,000\nTest sub\n")
        s_path = f_s.name

    meta = {
        "title": "Tập 1 - Phim Hay - Cú Lừa",
        "episode_hook": "Cú lừa đỉnh cao",
        "reels_caption": "Caption reels viral",
        "tiktok_caption": "Caption tiktok viral",
        "summary": "Tóm tắt tập 1"
    }

    try:
        saved = save_series_episode_output(test_s_id, 1, v_path, s_path, meta)
        assert os.path.isdir(saved["output_dir"]), "Thư mục output tập không tồn tại"
        assert os.path.isfile(saved["video_path"]), "File video không được lưu"
        assert os.path.isfile(saved["srt_path"]), "File srt không được lưu"
        assert os.path.isfile(saved["metadata_path"]), "File metadata.json không được lưu"

        with open(saved["metadata_path"], "r", encoding="utf-8") as mf:
            m_data = json.load(mf)
        assert m_data.get("episode_hook") == "Cú lừa đỉnh cao", "Metadata hook không khớp"
    finally:
        if os.path.exists(v_path):
            os.remove(v_path)
        if os.path.exists(s_path):
            os.remove(s_path)
        delete_series(test_s_id)

    print("  -> save_series_episode_output: PASS!")


def test_streamlined_preview_and_queue():
    print("[8/8] Testing streamlined preview & batch queue dashboard...")
    from bot import format_preview_text, build_preview_markup, format_queue_dashboard, PENDING_POSTS
    import json

    task_id = "test_task_999"
    sample_post = {
        "episode": 1,
        "template_name": "Phim Test",
        "formatted_title": "Tập 1 - Phim Test - Cao Trào Xuất Hiện",
        "ai_hook": "Cao trào kịch tính",
        "raw_data": {
            "episode_hook": "Cao trào kịch tính",
            "pinned_comment": "Bình luận ghim"
        },
        "reels_caption": "Reels caption dài dòng...",
        "tiktok_caption": "TikTok caption dài dòng...",
        "yt_title": "YT title...",
        "video_path": "series_data/test/outputs/tap_01/video.mp4"
    }

    # 1. Preview text không được chứa caption dài dòng gây rối mắt
    prev_text = format_preview_text(sample_post)
    assert "FB Reels Caption:" not in prev_text, "Preview text không được chứa FB Reels Caption dài"
    assert "YouTube Shorts Title:" not in prev_text, "Preview text không được chứa YouTube Shorts Title dài"
    assert "Cao trào kịch tính" in prev_text, "Preview text phải chứa Hook"
    assert "Lưu trữ:" in prev_text, "Preview text phải nhắc đến thư mục lưu trữ tự động"

    # 2. Preview markup phải có nút duyệt 1-click vào queue giờ vàng
    markup = build_preview_markup(task_id)
    btn_callbacks = [b.callback_data for row in markup.inline_keyboard for b in row]
    assert f"vidq_autostagger_{task_id}" in btn_callbacks, "Phải có nút duyệt giờ vàng 1-click"
    assert f"threehooks_{task_id}" in btn_callbacks, "Phải có nút 3 Hook AI"

    # 3. Queue dashboard khi có video chờ duyệt
    PENDING_POSTS[task_id] = sample_post
    try:
        q_text, q_markup = format_queue_dashboard()
        assert "VIDEO ĐANG CHỜ DUYỆT" in q_text, "Dashboard phải có mục video chờ duyệt"
        assert "Cao trào kịch tính" in q_text, "Dashboard phải liệt kê Hook của tập chờ duyệt"

        q_callbacks = [b.callback_data for row in q_markup.inline_keyboard for b in row]
        assert "batch_approve_all_pending" in q_callbacks, "Phải có nút Duyệt tất cả vào hàng đợi Queue"
    finally:
        PENDING_POSTS.pop(task_id, None)

    print("  -> streamlined preview & batch queue: PASS!")


def test_golden_hours_and_modes():
    print("[9/9] Testing 3-videos-per-day golden hours & frequency modes...")
    from queue_manager import (
        SCHEDULE_MODES,
        get_active_schedule_mode,
        set_schedule_mode,
        get_next_available_golden_hour
    )
    from bot import get_golden_hour_labels, format_schedule_mode_dashboard

    # 1. Mặc định phải là 3 video/ngày (11:30, 17:30, 21:30)
    set_schedule_mode("3_per_day")
    mode = get_active_schedule_mode()
    assert mode["key"] == "3_per_day", "Chế độ mặc định phải là 3_per_day"
    assert (11, 30) in mode["slots"], "Thiếu slot 11:30"
    assert (17, 30) in mode["slots"], "Thiếu slot 17:30"
    assert (21, 30) in mode["slots"], "Thiếu slot 21:30"

    # 2. Kiểm tra chuyển sang 2 video/ngày và 1 video/ngày
    set_schedule_mode("2_per_day")
    assert get_active_schedule_mode()["key"] == "2_per_day"

    set_schedule_mode("1_per_day")
    assert get_active_schedule_mode()["key"] == "1_per_day"

    # Reset về 3 video/ngày
    set_schedule_mode("3_per_day")

    # 3. Kiểm tra tính giờ vàng kế tiếp
    auto_ts, auto_label = get_next_available_golden_hour()
    assert auto_ts > 0, "Timestamp giờ vàng không hợp lệ"
    assert len(auto_label) > 0, "Nhãn giờ vàng không được rỗng"
    print(f"  -> Next Golden Slot calculated: {auto_label} (ts={auto_ts})")

    # 4. Kiểm tra 4 nhãn giờ vàng
    labels = get_golden_hour_labels()
    assert len(labels) == 4, "Phải trả về đủ 4 mốc: 11:30, 17:30, 19:30, 21:30"
    assert any("11:30" in l for l in labels), "Thiếu nhãn 11:30"
    assert any("17:30" in l for l in labels), "Thiếu nhãn 17:30"
    assert any("21:30" in l for l in labels), "Thiếu nhãn 21:30"

    # 5. Kiểm tra dashboard tần suất đăng
    txt, markup = format_schedule_mode_dashboard()
    assert "Giãn cách thời gian" in txt or "Giãn cách" in txt, "Dashboard phải chứa quy tắc giãn cách 4-6 tiếng"
    assert "3 giây đầu" in txt or "Hook" in txt, "Dashboard phải chứa quy luật 3 giây đầu"
    assert "Đều đặn quan trọng hơn bộc phát" in txt, "Dashboard phải chứa lời khuyên đều đặn hơn bộc phát"

    print("  -> 3-videos-per-day & golden hour modes: PASS!")


def test_series_warehouse():
    print("[10/10] Testing series warehouse inventory & batch stockpiling...")
    from bot import build_warehouse_markup, build_warehouse_episode_markup

    test_s_id = "test_wh_series"
    # Dọn dẹp nếu có
    delete_series(test_s_id)
    create_series(test_s_id, "Series Kho Test")

    # Tạo 3 file giả lập để lưu vào kho
    tmp_vid = os.path.join(curr_dir, "tmp_wh_vid.mp4")
    tmp_srt = os.path.join(curr_dir, "tmp_wh_sub.srt")
    with open(tmp_vid, "wb") as f:
        f.write(b"wh video content" * 100)
    with open(tmp_srt, "w", encoding="utf-8") as f:
        f.write("1\n00:00:01,000 --> 00:00:02,000\nPhụ đề kho")

    try:
        # 1. Lưu 3 tập vào kho theo thứ tự tập
        for ep in [1, 2, 3]:
            save_series_episode_output(
                series_id=test_s_id,
                episode_num=ep,
                video_path=tmp_vid,
                srt_path=tmp_srt,
                metadata={
                    "title": f"Tập {ep}: Mở Đầu Kịch Tính",
                    "episode_hook": f"Hook tập {ep}",
                    "reels_caption": f"#reels ep {ep}",
                    "tiktok_caption": f"#tiktok ep {ep}",
                    "yt_description": f"#yt ep {ep}"
                }
            )

        # 2. Kiểm tra danh sách kho
        wh_eps = list_series_warehouse(test_s_id)
        assert len(wh_eps) == 3, f"Kho phải có 3 tập, thực tế: {len(wh_eps)}"
        assert [e["episode"] for e in wh_eps] == [1, 2, 3], "Các tập phải sắp xếp tăng dần 1, 2, 3"
        assert wh_eps[0]["title"] == "Tập 1: Mở Đầu Kịch Tính"
        assert wh_eps[1]["hook"] == "Hook tập 2"
        assert wh_eps[0]["has_video"] is True
        assert wh_eps[0]["has_srt"] is True

        # 3. Kiểm tra lấy chi tiết 1 tập
        ep2 = get_warehouse_episode(test_s_id, 2)
        assert ep2 is not None
        assert ep2["episode"] == 2
        assert ep2["hook"] == "Hook tập 2"

        # 4. Kiểm tra dashboard kho
        queued_map = {1: "11:30 - 31/10/2026"}
        dash_txt, eps = format_warehouse_dashboard(test_s_id, queued_map)
        assert "KHO VIDEO SERIES THÀNH PHẨM" in dash_txt
        assert "Số tập trong kho" in dash_txt and "`3` tập" in dash_txt
        assert "Đang Chờ Phát (`11:30 - 31/10/2026`)" in dash_txt
        assert "Trong Kho (Chờ phát sóng)" in dash_txt

        # 5. Kiểm tra bàn phím kho
        wh_markup = build_warehouse_markup(test_s_id, eps, queued_map)
        wh_callbacks = [b.callback_data for row in wh_markup.inline_keyboard for b in row]
        assert f"wh_queue_all_{test_s_id}" in wh_callbacks, "Phải có nút nạp tất cả vào Queue giờ vàng"
        assert f"wh_add_{test_s_id}" in wh_callbacks, "Phải có nút thêm video vào kho"
        assert f"wh_confirm_clear_{test_s_id}" in wh_callbacks, "Phải có nút xóa toàn bộ kho kèm xác nhận"
        assert f"wh_manage_{test_s_id}_1" in wh_callbacks
        assert f"wh_manage_{test_s_id}_2" in wh_callbacks

        # 6. Kiểm tra bàn phím chi tiết tập
        ep_markup_unqueued = build_warehouse_episode_markup(test_s_id, 2, is_queued=False)
        ep_cbs_unq = [b.callback_data for row in ep_markup_unqueued.inline_keyboard for b in row]
        assert f"wh_queue_one_{test_s_id}_2" in ep_cbs_unq, "Tập chưa nạp phải có nút nạp vào queue"
        assert f"wh_edit_{test_s_id}_2" in ep_cbs_unq, "Phải có nút sửa tiêu đề tập trong kho"
        assert f"wh_confirm_del_{test_s_id}_2" in ep_cbs_unq, "Nút xóa tập trong kho phải có xác nhận"

        # 7. Sửa thông tin tập trong kho
        ok_edit = update_warehouse_episode_metadata(test_s_id, 2, title="Tập 2 Đã Sửa Đổi", hook="Hook Tập 2 Mới")
        assert ok_edit is True
        edited_ep = get_warehouse_episode(test_s_id, 2)
        assert edited_ep["title"] == "Tập 2 Đã Sửa Đổi"
        assert edited_ep["hook"] == "Hook Tập 2 Mới"

        # 8. Xóa 1 tập khỏi kho kèm đồng bộ xóa ký ức
        ok_del = delete_warehouse_episode(test_s_id, 3, remove_from_memory=True)
        assert ok_del is True
        wh_eps_after = list_series_warehouse(test_s_id)
        assert len(wh_eps_after) == 2, "Kho phải còn 2 tập sau khi xóa tập 3"
        s_mem = get_series(test_s_id)
        assert "3" not in s_mem["episodes"], "Tập 3 phải bị xóa khỏi ký ức"

        # 9. Xóa toàn bộ kho và reset Ký ức Series
        ok_clear = clear_series_warehouse(test_s_id, wipe_memory=True)
        assert ok_clear is True
        assert len(list_series_warehouse(test_s_id)) == 0, "Kho phải trống sau khi dọn sạch"
        s_mem_cleared = get_series(test_s_id)
        assert s_mem_cleared["episodes"] == {}, "Ký ức phải về rỗng sau khi reset kho"

    finally:
        if os.path.exists(tmp_vid):
            os.remove(tmp_vid)
        if os.path.exists(tmp_srt):
            os.remove(tmp_srt)
        delete_series(test_s_id)

    print("  -> series warehouse inventory & batch stockpiling: PASS!")


def test_queue_video_preview():
    print("[11/11] Testing video preview in queue dashboard & item management...")
    import time
    from bot import format_video_queue_item_dashboard, format_queue_dashboard
    from queue_manager import add_video_to_queue, remove_video_queue_item

    tmp_vid = os.path.join(curr_dir, "tmp_preview_test.mp4")
    with open(tmp_vid, "wb") as f:
        f.write(b"preview video content" * 100)

    try:
        new_item = add_video_to_queue(
            episode=99,
            title="Tập 99 - Test Video Preview",
            video_path=tmp_vid,
            scheduled_time=int(time.time()) + 3600
        )
        qid = new_item["queue_id"]

        # 1. Kiểm tra dashboard chi tiết tập trong queue có nút xem trước video
        dash_txt, item_markup = format_video_queue_item_dashboard(qid)
        assert "QUẢN LÝ VIDEO HÀNG ĐỢI" in dash_txt
        item_cbs = [b.callback_data for row in item_markup.inline_keyboard for b in row]
        assert f"vqpreview_{qid}" in item_cbs, "Phải có nút xem trước video trong chi tiết tập queue!"

        # 2. Kiểm tra dashboard danh sách hàng đợi (Queue Dashboard) có nút xem nhanh
        q_txt, q_markup = format_queue_dashboard()
        q_cbs = [b.callback_data for row in q_markup.inline_keyboard for b in row]
        assert f"vqpreview_{qid}" in q_cbs, "Phải có nút xem nhanh video trực tiếp từ danh sách hàng đợi!"
        assert f"vqmanage_{qid}" in q_cbs, "Phải có nút quản lý tập từ danh sách hàng đợi!"

        # Dọn dẹp
        remove_video_queue_item(qid, delete_file=False)
    finally:
        if os.path.exists(tmp_vid):
            os.remove(tmp_vid)

    print("  -> video preview in queue: PASS!")


def test_progress_dashboard_and_cancellation():
    print("[12/12] Testing step-by-step progress dashboard, AI model logs & cancellation...")
    from bot import render_progress_bar, format_haru_progress_dashboard, build_haru_progress_markup
    from haru_service import cancel_haru_task, ACTIVE_HARU_TASKS
    import asyncio
    import time

    # 1. Test visual progress bar
    b0 = render_progress_bar(0, 10)
    assert b0 == "[░░░░░░░░░░] 0%", f"Unexpected 0% bar: {b0}"
    b50 = render_progress_bar(50, 10)
    assert b50 == "[█████░░░░░] 50%", f"Unexpected 50% bar: {b50}"
    b100 = render_progress_bar(100, 10)
    assert b100 == "[██████████] 100%", f"Unexpected 100% bar: {b100}"

    # 2. Test dashboard formatting and model detection
    dash = format_haru_progress_dashboard(
        series_name="Triều Minh",
        ep=10,
        mode_desc="Hardsub Vietsub",
        pct=50,
        current_step="Đang dịch 53 câu thoại bằng Google Gemini (gemini-3.8-flash)...",
        start_time=time.time() - 15.0
    )
    assert "Triều Minh" in dash
    assert "Tập 10" in dash
    assert "gemini-3.8-flash" in dash, f"Gemini model should be shown: {dash}"
    assert "ETA:" in dash
    assert ("Nhật ký tiến trình 5 bước:" in dash or "Nhật ký tiến trình từng bước:" in dash)
    assert "50%" in dash

    # 3. Test markup buttons (Cancel & Refresh)
    markup = build_haru_progress_markup("task_123")
    cbs = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert "haru_cancel_task_123" in cbs, "Must have cancel button"
    assert "haru_refresh_task_123" in cbs, "Must have refresh button"

    # 4. Test cancel_haru_task functionality
    # a. Nonexistent task
    res_none = asyncio.run(cancel_haru_task("nonexistent_task"))
    assert res_none is False, "Nonexistent task cancellation should return False"

    # b. Active registered task
    evt = asyncio.Event()
    ACTIVE_HARU_TASKS["mock_test_task"] = {
        "type": "cli",
        "process": None,
        "cancel_event": evt
    }
    assert evt.is_set() is False
    res_cancel = asyncio.run(cancel_haru_task("mock_test_task"))
    assert res_cancel is True, "Active task cancellation should return True"
    assert evt.is_set() is True, "Cancel event must be set upon cancel"
    assert "mock_test_task" not in ACTIVE_HARU_TASKS, "Task should be removed from active dict"

    print("  -> step-by-step progress dashboard, AI model logs & cancellation: PASS!")


def test_hybrid_vps_worker_offline_and_health():
    print("[13/13] Testing hybrid VPS-to-Local worker health check & offline error handling...")
    from haru_service import (
        HaruWorkerOfflineError,
        check_haru_worker_health_sync,
        check_haru_worker_health,
        run_haru_pipeline
    )
    import asyncio

    # 1. Test check_haru_worker_health_sync on unreachable port
    dead_url = "http://127.0.0.1:59999"
    res_sync = check_haru_worker_health_sync(dead_url)
    assert res_sync["online"] is False, "Unreachable URL must report online=False"
    assert res_sync["api_url"] == dead_url

    # 2. Test async check_haru_worker_health on unreachable port
    res_async = asyncio.run(check_haru_worker_health(dead_url))
    assert res_async["online"] is False, "Async unreachable URL must report online=False"

    # 3. Test run_haru_pipeline raises HaruWorkerOfflineError when HARUAI_REMOTE_ONLY=true
    old_env = os.environ.get("HARUAI_REMOTE_ONLY")
    old_api = os.environ.get("HARUAI_API_URL")
    try:
        os.environ["HARUAI_REMOTE_ONLY"] = "true"
        os.environ["HARUAI_API_URL"] = dead_url

        raised_offline = False
        try:
            asyncio.run(run_haru_pipeline("https://v.douyin.com/test_dummy/"))
        except HaruWorkerOfflineError as e:
            raised_offline = True
            assert "Máy trạm Render AI" in str(e), f"Unexpected message: {e}"
            assert "chưa phản hồi" in str(e), f"Unexpected message: {e}"
            assert "mở HaruAI" in str(e), f"Unexpected message: {e}"

        assert raised_offline is True, "Must raise HaruWorkerOfflineError when remote worker is offline"
    finally:
        if old_env is not None:
            os.environ["HARUAI_REMOTE_ONLY"] = old_env
        else:
            os.environ.pop("HARUAI_REMOTE_ONLY", None)

        if old_api is not None:
            os.environ["HARUAI_API_URL"] = old_api
        else:
            os.environ.pop("HARUAI_API_URL", None)

    print("  -> hybrid VPS-to-Local worker health check & offline error: PASS!")


if __name__ == "__main__":
    try:
        test_series_manager()
        test_series_characters()
        test_srt_metadata_generation()
        test_haru_api_config()
        test_url_extraction()
        test_series_episode_output()
        test_streamlined_preview_and_queue()
        test_golden_hours_and_modes()
        test_series_warehouse()
        test_queue_video_preview()
        test_progress_dashboard_and_cancellation()
        test_hybrid_vps_worker_offline_and_health()
        print("\n==========================================")
        print("🎉 ALL TESTS PASSED SUCCESSFULLY! (100% OK)")
        print("==========================================")
    except AssertionError as ae:
        import traceback
        traceback.print_exc()
        print(f"\n❌ TEST FAILED: {ae}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ UNEXPECTED ERROR: {e}", file=sys.stderr)
        sys.exit(1)

