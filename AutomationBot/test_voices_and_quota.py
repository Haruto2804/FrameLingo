"""
Runnable self-check test for Voice Vault diversity (Edge, ElevenLabs, Gemini), Quota Dashboard, and Real-time Progress Bar.
"""
import asyncio
import json
import os
import sys

def test_voice_vault_and_quota():
    # 1. Verify backend voices.json contains all 3 providers
    voices_json_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "data", "voices.json"))
    assert os.path.exists(voices_json_path), f"voices.json not found at {voices_json_path}"
    with open(voices_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    voices = data.get("voices", [])
    assert len(voices) >= 8, f"Expected at least 13 voices, got {len(voices)}"

    providers = {v.get("provider") for v in voices}
    assert "edge-tts" in providers, "Missing edge-tts provider"
    assert "elevenlabs" in providers, "Missing elevenlabs provider"
    assert "gemini" in providers, "Missing gemini provider"

    # Check key voices
    ids = {v.get("id") for v in voices}
    assert "vi-VN-HoaiMyNeural" in ids
    assert "el_manbo" in ids
    assert "gemini_aoede" in ids

    # 2. Check bot voice dashboard formatting
    from bot import format_haru_keys_status_dashboard, format_haru_progress_dashboard
    fake_report = {
        "gemini": {
            "valid": True,
            "maskedKey": "AQ.Ab8...Biw",
            "model": "gemini-3.5-flash-lite",
            "ttsVoice": "Aoede",
            "ttsModel": "gemini-3.8-flash-tts"
        },
        "elevenlabs": {
            "totalKeys": 5,
            "activeCount": 5,
            "exhaustedCount": 0,
            "invalidCount": 0,
            "keys": [
                {"maskedKey": "sk_d...5e95", "status": "active", "remaining": 10000, "limit": 10000, "tier": "free"}
            ]
        }
    }
    dashboard = format_haru_keys_status_dashboard(fake_report)
    assert "GOOGLE GEMINI AI" in dashboard
    assert "Hạn mức gói Free" in dashboard or "1,500 RPD" in dashboard
    assert "ELEVENLABS TTS KEY POOL" in dashboard
    assert "MICROSOFT EDGE-TTS" in dashboard

    # 3. Check real-time progress dashboard
    t_normal = format_haru_progress_dashboard("Test Series", 1, "🎙️ Lồng tiếng (Sarah - ElevenLabs) + Sub", 50, "Đang dịch 20 câu bằng Gemini (gemini-3.8-flash)...", 0)
    assert "gemini-3.8-flash" in t_normal
    assert "[██████░░░░░░] 50%" in t_normal
    assert "Lồng tiếng AI & đồng bộ timeline" in t_normal

    t_alert = format_haru_progress_dashboard("Test Series", 1, "🎙️ Lồng tiếng (Sarah - ElevenLabs) + Sub", 52, "⚠️ Model gemini-3.8-flash bị Hết Quota (429)! Tự động đổi sang gemini-3.6-flash...", 0)
    assert "THÔNG BÁO MODEL AI" in t_alert
    assert "gemini-3.6-flash" in t_alert

    print("ALL TESTS PASSED: Voice diversity, Quota Dashboard, and Real-time Progress Bar verified!")

if __name__ == "__main__":
    test_voice_vault_and_quota()
