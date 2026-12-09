"""
Test Suite for HaruAI Voice Vault & Telegram Voice Coordination
Tests voice preview synthesis, API payload models, and key pool rotation.
"""
import os
import sys
import json
import asyncio
import tempfile
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haru_service import (
    normalize_api_url,
    get_haru_voices,
    set_haru_active_voice,
    add_haru_voice,
    delete_haru_voice,
    request_haru_voice_preview,
    add_haru_voice_key,
    delete_haru_voice_key
)


def test_normalize_api_url():
    """Kiểm tra hàm chuẩn hóa URL kết nối HaruAI."""
    assert normalize_api_url("100.106.57.115") == "http://100.106.57.115:4000"
    assert normalize_api_url("http://100.106.57.115") == "http://100.106.57.115:4000"
    assert normalize_api_url("http://localhost:4000") == "http://localhost:4000"
    assert normalize_api_url("http://localhost:4000/") == "http://localhost:4000"
    assert normalize_api_url("https://my-vps.com:8080") == "https://my-vps.com:8080"


def test_haruai_voices_json_structure():
    """Kiểm tra cấu trúc file dữ liệu voices.json trong HaruAI."""
    haru_data = os.path.abspath(os.path.join(os.path.dirname(__file__), "data", "voices.json"))
    assert os.path.isfile(haru_data), f"Không tìm thấy voices.json tại {haru_data}"

    with open(haru_data, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert "activeVoiceId" in data
    assert "voices" in data
    assert len(data["voices"]) >= 2

    # Kiểm tra các giọng cơ bản bắt buộc phải có
    voice_ids = [v["voiceId"] for v in data["voices"]]
    assert "vi-VN-HoaiMyNeural" in voice_ids
    assert "vi-VN-NamMinhNeural" in voice_ids


def test_format_haru_keys_status_dashboard():
    """Kiểm tra hàm format bảng theo dõi tình trạng API Keys."""
    from bot import format_haru_keys_status_dashboard
    fake_report = {
        "gemini": {
            "configured": True,
            "valid": True,
            "maskedKey": "AQ.Ab8...Biw",
            "model": "gemini-3.5-flash-lite"
        },
        "elevenlabs": {
            "totalKeys": 2,
            "activeCount": 1,
            "exhaustedCount": 1,
            "invalidCount": 0,
            "keys": [
                {
                    "maskedKey": "sk_...1234",
                    "status": "active",
                    "tier": "free",
                    "used": 1500,
                    "limit": 10000,
                    "remaining": 8500
                },
                {
                    "maskedKey": "sk_...5678",
                    "status": "exhausted",
                    "tier": "free",
                    "used": 10000,
                    "limit": 10000,
                    "remaining": 0,
                    "error": "Đã hết credit"
                }
            ]
        },
        "edgeTts": {
            "status": "online",
            "description": "Miễn phí"
        }
    }
    dashboard = format_haru_keys_status_dashboard(fake_report)
    assert "GOOGLE GEMINI AI" in dashboard
    assert "GOOGLE GEMINI TTS" in dashboard
    assert "🟢 Hoạt động 100%" in dashboard
    assert "ELEVENLABS TTS KEY POOL" in dashboard
    assert "8,500 / 10,000" in dashboard
    assert "MICROSOFT EDGE-TTS" in dashboard


@pytest.mark.asyncio
async def test_all_28_voice_previews_exist_and_resolve():
    """Kiểm tra toàn bộ 28 giọng đọc đều tìm thấy file audio nghe thử và kích thước hợp lệ."""
    v_path = os.path.join(os.path.dirname(__file__), "data", "voices.json")
    with open(v_path, "r", encoding="utf-8") as f:
        v_data = json.load(f)

    voices = v_data.get("voices", [])
    assert len(voices) >= 28, f"Cần ít nhất 28 giọng đọc, thực tế có {len(voices)}"

    for v in voices:
        vid = v.get("id")
        audio_path = await request_haru_voice_preview(vid)
        assert audio_path is not None, f"Không tìm thấy file preview cho voice id: {vid}"
        assert os.path.isfile(audio_path), f"File không tồn tại trên đĩa: {audio_path}"
        assert os.path.getsize(audio_path) > 1000, f"File preview quá nhỏ: {audio_path}"
        try:
            os.remove(audio_path)
        except Exception:
            pass

        # Kiểm tra gọi bằng voiceId
        v_voice_id = v.get("voiceId") or vid
        audio_by_vid = await request_haru_voice_preview(v_voice_id)
        assert audio_by_vid is not None, f"Không tìm thấy file preview khi gọi bằng voiceId: {v_voice_id}"
        assert os.path.isfile(audio_by_vid), f"File không tồn tại trên đĩa: {audio_by_vid}"
        try:
            os.remove(audio_by_vid)
        except Exception:
            pass



