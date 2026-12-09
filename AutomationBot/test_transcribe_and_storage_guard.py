import os
import sys
import pytest
from unittest.mock import patch, MagicMock

# Import components from AutomationBot
from bot import (
    check_video_storage_and_disk_capacity,
    format_haru_progress_dashboard,
    build_link_dashboard_text,
    build_link_dashboard_markup,
    PENDING_LINK_TASKS,
    app
)
from haru_service import _run_haru_cli, find_haruai_dir


def test_disk_capacity_assessment(tmp_path):
    """Kiểm tra chức năng đo dung lượng video thực tế so với dung lượng trống VPS/Local."""
    # Tạo video giả lập 5 MB
    dummy_video = tmp_path / "test_ep01.mp4"
    dummy_video.write_bytes(b"0" * (1024 * 1024 * 5)) # 5MB

    # Test 1: Đĩa còn rộng (10 GB) -> Không cảnh báo
    with patch("shutil.disk_usage", return_value=(100 * 1024**3, 90 * 1024**3, 10 * 1024**3)):
        res = check_video_storage_and_disk_capacity(str(dummy_video), str(tmp_path))
        assert not res["is_low_disk"]
        assert res["video_size_mb"] == pytest.approx(5.0, 0.1)
        assert res["free_gb"] == pytest.approx(10.0, 0.1)
        assert res["warning_text"] == ""

    # Test 2: Đĩa sắp hết (0.6 GB < 1.0 GB) -> Báo động đỏ và gợi ý phương án xử lý
    with patch("shutil.disk_usage", return_value=(20 * 1024**3, 19.4 * 1024**3, int(0.6 * 1024**3))), \
         patch("bot.smart_prune", return_value=(3, 0.6)):
        res = check_video_storage_and_disk_capacity(str(dummy_video), str(tmp_path))
        assert res["is_low_disk"]
        assert "CẢNH BÁO DUNG LƯỢNG Ổ CỨNG" in res["warning_text"]
        assert "Phương án xử lý tối ưu" in res["warning_text"]
        assert "Lưu trên Local PC" in res["warning_text"]
        assert "Giải phóng VPS" in res["warning_text"]


def test_format_haru_progress_dashboard_transcribe_mode():
    """Kiểm tra giao diện tiến độ bóc băng phụ đề gốc."""
    txt = format_haru_progress_dashboard(
        series_name="Thiên Long Bát Bộ",
        ep=1,
        mode_desc="📄 Bóc Băng Lấy SRT Gốc",
        pct=55,
        current_step="Đang dịch câu 21-40/80 (50%) qua Gemini...",
        start_time=1000.0,
        detected_model="gemini-3.5-flash-lite"
    )
    assert "Thiên Long Bát Bộ" in txt
    assert "Bóc Băng Lấy SRT Gốc" in txt
    assert "Bóc băng hội thoại qua Faster-Whisper / SenseVoice" in txt
    assert "Xuất file phụ đề SRT gốc & gửi Telegram" in txt
    assert "Đang dịch câu 21-40/80 (50%) qua Gemini..." in txt


def test_link_dashboard_transcribe_mode():
    """Kiểm tra bảng điều khiển link hỗ trợ chế độ transcribe_only."""
    task_id = "test_transcribe_task"
    PENDING_LINK_TASKS[task_id] = {
        "url": "https://v.douyin.com/test/",
        "series_id": "test_s",
        "series_name": "Test Series",
        "episode": 1,
        "mode": "transcribe_only",
        "voice": "el_manbo",
        "style": "tiktok_yellow",
        "font_scale": 1.0,
        "gemini_model": "gemini-3.5-flash-lite",
        "stt_engine": "whisper",
        "bgm_mode": "ducking"
    }

    text = build_link_dashboard_text(task_id)
    assert "Bóc Băng Lấy SRT Gốc" in text

    markup = build_link_dashboard_markup(task_id)
    # Nút bấm đầu tiên phải chuyển thành Bóc băng lấy phụ đề gốc
    top_button = markup.inline_keyboard[0][0]
    assert "BÓC BĂNG LẤY PHỤ ĐỀ GỐC" in top_button.text


@pytest.mark.asyncio
async def test_haru_cli_transcribe_command_construction():
    """Kiểm tra lệnh CLI HaruAI chạy đúng mode transcribe khi mode='transcribe_only'."""
    with patch("asyncio.create_subprocess_exec") as mock_exec, \
         patch("os.path.exists", return_value=True), \
         patch("os.path.getsize", return_value=1234):

        # Mock process stdout
        mock_proc = MagicMock()
        mock_proc.pid = 9999
        mock_proc.wait = MagicMock()
        async def _mock_wait(): return 0
        mock_proc.wait = _mock_wait

        lines = [b"[15%] Dang boc bang...\n", b"[100%] Hoan tat!\n", b""]
        async def _mock_readline():
            if lines: return lines.pop(0)
            return b""
        mock_proc.stdout.readline = _mock_readline

        async def _mock_exec(*args, **kwargs):
            return mock_proc
        mock_exec.side_effect = _mock_exec

        res = await _run_haru_cli(
            source_path_or_url="test.mp4",
            output_path="test_out.mp4",
            mode="transcribe_only",
            whisper_model="large-v3-turbo",
            stt_engine="sensevoice"
        )
        assert res["success"]
        assert res["output_path"].endswith(".srt")
        assert res["mode"] == "transcribe_only"

        # Kiểm tra args passed to subprocess
        called_args = mock_exec.call_args[0]
        assert "--mode" in called_args
        idx = called_args.index("--mode")
        assert called_args[idx + 1] == "transcribe"
        assert "--stt-engine" in called_args
        idx_stt = called_args.index("--stt-engine")
        assert called_args[idx_stt + 1] == "sensevoice"
