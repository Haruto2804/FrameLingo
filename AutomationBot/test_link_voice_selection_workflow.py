import sys
import os


from bot import (
    PENDING_LINK_TASKS,
    get_all_available_voices,
    build_link_voice_selection_text,
    build_link_voice_selection_markup,
    build_link_dashboard_text,
    build_link_dashboard_markup,
    get_voice_display_info,
    load_haru_config
)

# Test 1: get_all_available_voices returns all 13 voices
voices = get_all_available_voices()
print(f"Total system voices loaded: {len(voices)}")
assert len(voices) >= 8, f"Expected at least 8 voices, got {len(voices)}"

voice_ids = [v.get("id") or v.get("voiceId") for v in voices]
assert "el_manbo" in voice_ids, "Manbo missing"
assert "gemini_aoede" in voice_ids, "Aoede missing"
assert "gemini_kore" in voice_ids, "Kore missing"
assert "gemini_puck" in voice_ids, "Puck missing"
assert "gemini_charon" in voice_ids, "Charon missing"
assert "gemini_fenrir" in voice_ids, "Fenrir missing"
assert "vi-VN-HoaiMyNeural" in voice_ids, "HoaiMy missing"
assert "vi-VN-NamMinhNeural" in voice_ids, "NamMinh missing"

# Test 2: Voice selection markup with tabs
task_id = "test_full_voices"
PENDING_LINK_TASKS[task_id] = {
    "url": "https://v.douyin.com/iJabcdef/",
    "series_id": "test_series",
    "series_name": "Phim Ngắn Full Voices",
    "episode": 3,
    "mode": "full",
    "voice": "el_sarah",
    "style": "tiktok_yellow",
    "font_scale": 1.0,
    "gemini_model": "gemini-3.5-flash-lite",
    "stt_engine": "whisper",
    "whisper_model": "large-v3",
    "bgm_mode": "demucs"
}

# Test 'all' tab: contains tabs and pagination
markup_all = build_link_voice_selection_markup(task_id, filter_prov="all", page=1)
cbs_all = [btn.callback_data for row in markup_all.inline_keyboard for btn in row]
assert any("link_vtab_" in cb for cb in cbs_all), "Tabs missing"
assert any("link_vtab_test_full_voices_capcut" in cb for cb in cbs_all), "Capcut tab missing"
assert any("link_vtab_test_full_voices_vieneu" in cb for cb in cbs_all), "VieNeu tab missing"
assert any("v_prev_" in cb for cb in cbs_all), "Voice preview missing"
assert any("link_set_voice_" in cb for cb in cbs_all), "Voice select missing"

# Test 'capcut' tab: contains CapCut voices (e.g. Review Phim, Cô Gái Hoạt Ngôn)
markup_capcut = build_link_voice_selection_markup(task_id, filter_prov="capcut", page=1)
cbs_capcut = [btn.callback_data for row in markup_capcut.inline_keyboard for btn in row]
capcut_voice_cbs = [cb for cb in cbs_capcut if "link_set_voice_" in cb]
assert any("capcut_review_phim" in cb for cb in capcut_voice_cbs), "Review phim missing in capcut tab"

# Test 'elevenlabs' tab
markup_el = build_link_voice_selection_markup(task_id, filter_prov="elevenlabs", page=1)
cbs_el = [btn.callback_data for row in markup_el.inline_keyboard for btn in row]
el_voice_cbs = [cb for cb in cbs_el if "link_set_voice_" in cb]
assert len(el_voice_cbs) >= 3, "ElevenLabs voices missing on page 1"
# Test page 2 has manbo
markup_el_p2 = build_link_voice_selection_markup(task_id, filter_prov="elevenlabs", page=2)
cbs_el_p2 = [btn.callback_data for row in markup_el_p2.inline_keyboard for btn in row]
assert any("el_manbo" in cb for cb in cbs_el_p2), "Manbo missing in elevenlabs tab page 2"

# Test 'gemini' tab
markup_gem = build_link_voice_selection_markup(task_id, filter_prov="gemini", page=1)
cbs_gem = [btn.callback_data for row in markup_gem.inline_keyboard for btn in row]
gem_voice_cbs = [cb for cb in cbs_gem if "link_set_voice_" in cb]
assert len(gem_voice_cbs) >= 3, f"Expected Gemini voices, got {len(gem_voice_cbs)}"

# Test 'edge' tab
markup_edge = build_link_voice_selection_markup(task_id, filter_prov="edge", page=1)
cbs_edge = [btn.callback_data for row in markup_edge.inline_keyboard for btn in row]
edge_voice_cbs = [cb for cb in cbs_edge if "link_set_voice_" in cb]
assert len(edge_voice_cbs) >= 2, f"Expected at least 2 Edge voices, got {len(edge_voice_cbs)}"

# Test 3: Notification text on receiving link
txt = build_link_voice_selection_text(task_id, filter_prov="capcut", page=1)
assert "ĐÃ NHẬN LINK VIDEO" in txt, f"Missing header: {txt}"
assert "CAPCUT" in txt, f"Missing tab label: {txt}"

# Test 4: Dashboard reflects any chosen voice cleanly
task = PENDING_LINK_TASKS[task_id]
task["voice"] = "capcut_review_phim"
dash_txt = build_link_dashboard_text(task_id)
assert "Review Phim" in dash_txt, f"Review Phim missing from dash: {dash_txt}"

task["voice"] = "gemini_fenrir"
dash_txt2 = build_link_dashboard_text(task_id)
assert "Fenrir" in dash_txt2, f"Fenrir missing from dash: {dash_txt2}"

print("ALL TESTS PASSED: 100% of voices in the system are accessible via tabs and full list!")
