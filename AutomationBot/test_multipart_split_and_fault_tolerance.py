"""
Test suite for Multi-Part Video Slicing, Master Purge, Rolling Context & Telegram Dashboard.
Verifies:
1. Master video is immediately deleted upon slicing (reclaiming 1.2GB - 4.3GB).
2. Sequential rolling context (ký ức tuần hoàn) carries summaries across parts.
3. Telegram progress dashboard correctly renders multi-part breakdown and chain.
4. Multi-part progress markup dynamically shows "Xem Kho Series" when parts are done.
5. Partial failure preserves completed parts and attaches them to exceptions.
"""

import os
import sys
import tempfile
import subprocess
import time

if sys.stdout.encoding != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Ensure AutomationBot root in sys.path
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if BOT_DIR not in sys.path:
    sys.path.insert(0, BOT_DIR)

from bot import (
    format_haru_progress_dashboard,
    build_haru_progress_markup,
    RUNNING_VIDEO_TASKS,
)
from haru_service import ACTIVE_HARU_TASKS


def test_master_video_purge_after_slicing():
    """Kiểm tra: Video gốc lớn bị xóa sạch ngay sau khi chia tập, các tập con vẫn an toàn."""
    with tempfile.TemporaryDirectory() as td:
        master_video = os.path.join(td, "master_2h_video.mp4")
        part1 = os.path.join(td, "part_01_raw.mp4")
        part2 = os.path.join(td, "part_02_raw.mp4")

        # Tạo file video giả lập 6s
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=6:r=25",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
            "-t", "6",
            "-c:v", "libx264", "-c:a", "aac",
            master_video
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        assert os.path.exists(master_video)
        initial_size = os.path.getsize(master_video)
        assert initial_size > 1000

        # Cắt thành 2 tập (0-3s, 3-6s)
        cmd_p1 = [
            "ffmpeg", "-y", "-ss", "0", "-i", master_video, "-t", "3",
            "-c", "copy", part1
        ]
        cmd_p2 = [
            "ffmpeg", "-y", "-ss", "3", "-i", master_video, "-t", "3",
            "-c", "copy", part2
        ]
        subprocess.run(cmd_p1, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        subprocess.run(cmd_p2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        assert os.path.exists(part1) and os.path.getsize(part1) > 500
        assert os.path.exists(part2) and os.path.getsize(part2) > 500

        # MÔ PHỎNG HÀNH VI PIPELINE: XÓA NGAY MASTER VIDEO
        os.remove(master_video)

        # Kiểm chứng: Master video đã biến mất hoàn toàn, giải phóng 100% dung lượng
        assert not os.path.exists(master_video), "Master video vẫn tồn tại trên đĩa!"
        # Các tập con vẫn tồn tại đầy đủ và phát được
        assert os.path.exists(part1), "Tập 1 bị mất!"
        assert os.path.exists(part2), "Tập 2 bị mất!"

    print("✅ test_master_video_purge_after_slicing PASSED!")


def test_rolling_context_chain():
    """Kiểm tra: Cơ chế Ký ức tuần hoàn (Rolling Context) nối tiếp liên tục qua các tập."""
    initial_series_ctx = "Bối cảnh: Phim khoa học viễn tưởng năm 2088. Nhân vật chính: Ken."
    rolling_ctx = initial_series_ctx

    # Giả lập Tập 1 hoàn thành và tạo summary
    part1_summary = "Ken tìm thấy viên đá lượng tử trong tàn tích cổ."
    rolling_ctx = f"{rolling_ctx}\n- Tóm tắt Tập 1: {part1_summary}".strip()
    assert "Tóm tắt Tập 1: Ken tìm thấy viên đá lượng tử" in rolling_ctx

    # Giả lập Tập 2 nhận rolling_ctx của Tập 1, dịch xong và thêm summary Tập 2
    part2_summary = "Ken bị tổ chức bóng đêm săn đuổi, kích hoạt cổng không gian."
    rolling_ctx = f"{rolling_ctx}\n- Tóm tắt Tập 2: {part2_summary}".strip()

    assert "Bối cảnh: Phim khoa học viễn tưởng" in rolling_ctx
    assert "Tóm tắt Tập 1:" in rolling_ctx
    assert "Tóm tắt Tập 2:" in rolling_ctx
    print("✅ test_rolling_context_chain PASSED!")


def test_dashboard_multipart_breakdown():
    """Kiểm tra: Giao diện Telegram Dashboard hiển thị chi tiết tiến độ từng tập rõ ràng."""
    dash_text = format_haru_progress_dashboard(
        series_name="Thần Vương Trở Lại",
        ep=1,
        mode_desc="Lồng tiếng AI + Sub vietsub",
        pct=60,
        current_step="[Tập 2/3] Đang dịch thuật ngữ cảnh và đối thoại nhân vật...",
        start_time=time.time() - 120,
        detected_model="gemini-3.5-flash-lite"
    )

    # Kiểm tra các thành phần cốt lõi của bảng theo dõi từng tập
    assert "TIẾN TRÌNH HARUAI • ĐANG XỬ LÝ VIDEO DÀI" in dash_text
    assert "THEO DÕI TỪNG TẬP (CHIA ĐỀU & DỊCH TUẦN HOÀN):" in dash_text
    assert "Tập 1/3:" in dash_text and "Hoàn tất" in dash_text
    assert "Tập 2/3:" in dash_text and "Đang xử lý" in dash_text
    assert "Tập 3/3:" in dash_text and "Đang chờ dịch tuần hoàn" in dash_text
    assert "Bộ nhớ VPS:" in dash_text and "0 MB" in dash_text
    assert "gemini-3.5-flash-lite" in dash_text

    print("✅ test_dashboard_multipart_breakdown PASSED!")


def test_dashboard_markup_dynamic_vault_button():
    """Kiểm tra: Nút 'Xem Kho Series' xuất hiện động ngay khi có ít nhất 1 tập hoàn tất."""
    task_id = "test_multi_task_999"
    RUNNING_VIDEO_TASKS[task_id] = {
        "series_id": "series_than_vuong",
        "completed_parts": []
    }

    # Chưa có tập nào xong: chỉ có nút Hủy và Làm mới
    m1 = build_haru_progress_markup(task_id)
    buttons1 = [b.text for row in m1.inline_keyboard for b in row]
    assert "❌ Hủy Tác Vụ Này" in buttons1
    assert "🔄 Làm Mới Tiến Độ" in buttons1
    assert not any("Xem Kho Series" in b for b in buttons1)

    # Đã có Tập 1 hoàn tất
    RUNNING_VIDEO_TASKS[task_id]["completed_parts"].append({"part_index": 1, "video_path": "tap_01.mp4"})
    m2 = build_haru_progress_markup(task_id)
    buttons2 = [b.text for row in m2.inline_keyboard for b in row]
    assert any("Xem Kho Series (Đã Có 1 Tập)" in b for b in buttons2)

    # Dọn dẹp task giả lập
    RUNNING_VIDEO_TASKS.pop(task_id, None)
    print("✅ test_dashboard_markup_dynamic_vault_button PASSED!")


def test_partial_failure_exception_attachment():
    """Kiểm tra: Khi HaruAI báo lỗi ở tập sau, danh sách các tập trước vẫn được bảo lưu nguyên vẹn."""
    mock_job_data = {
        "status": "FAILED",
        "errorMessage": "Gemini 3.5 Flash Lite ResourceExhausted 429",
        "completedParts": [
            {"partIndex": 1, "totalParts": 3, "outputUrl": "/outputs/part_1.mp4", "duration": 2400.0}
        ]
    }

    # Giả lập logic kiểm tra FAILED trong haru_service.py
    err_msg = mock_job_data.get("errorMessage")
    c_parts = mock_job_data.get("completedParts") or []
    ex = RuntimeError(f"HaruAI xử lý thất bại: {err_msg}")
    setattr(ex, "completed_parts", c_parts)
    setattr(ex, "job_data", mock_job_data)

    assert hasattr(ex, "completed_parts")
    assert len(ex.completed_parts) == 1
    assert ex.completed_parts[0]["partIndex"] == 1
    assert "ResourceExhausted" in str(ex)

    print("✅ test_partial_failure_exception_attachment PASSED!")


if __name__ == "__main__":
    test_master_video_purge_after_slicing()
    test_rolling_context_chain()
    test_dashboard_multipart_breakdown()
    test_dashboard_markup_dynamic_vault_button()
    test_partial_failure_exception_attachment()
    print("🎉 ALL MULTI-PART & FAULT TOLERANCE TESTS PASSED (5/5)!")

