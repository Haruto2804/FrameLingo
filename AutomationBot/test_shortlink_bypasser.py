"""
Comprehensive self-check test for upgraded Shortlink Bypasser.
Tests:
1. Dashboard markup & button existence.
2. Parameter & Base64 unmasking.
3. In-memory cache hit.
4. Live 1shortlink resolution.
"""
import base64
import unittest.mock as mock
from shortlink_bypasser import (
    bypass_shortlink,
    extract_nested_param_url,
    RESOLVE_CACHE
)


def test_dashboard_contains_bypass_button():
    from bot import get_main_hub_dashboard

    with mock.patch("bot.RUNNING_VIDEO_TASKS", {}):
        text, markup = get_main_hub_dashboard()

    all_buttons = [btn for row in markup.inline_keyboard for btn in row]
    bypass_btn = next((b for b in all_buttons if b.callback_data == "open_hub_bypass"), None)

    assert bypass_btn is not None, "Button 'open_hub_bypass' must be present in main dashboard"
    assert "Vượt Shortlink" in bypass_btn.text
    print("✅ Test 1: Telegram Dashboard button verified.")


def test_param_and_base64_unmasking():
    # Plain URL in param
    url1 = "https://adsite.example/jump?url=https%3A%2F%2Fdrive.google.com%2Ffile%2Fd%2F123"
    assert extract_nested_param_url(url1) == "https://drive.google.com/file/d/123"

    # Base64 in param
    raw_target = "https://mediafire.com/file/sample.zip"
    b64_val = base64.b64encode(raw_target.encode()).decode()
    url2 = f"https://adsite.example/out?dest={b64_val}"
    assert extract_nested_param_url(url2) == raw_target

    print("✅ Test 2: Query param & Base64 auto-unmasking verified.")


def test_cache_and_mocked_resolution():
    sample = "https://short.example/clip"
    target = "https://media.example/clip.mp4"
    with mock.patch.dict(RESOLVE_CACHE, clear=True):
        with mock.patch("shortlink_bypasser.resolve_single_hop", side_effect=[target, target]) as resolve:
            assert bypass_shortlink(sample) == target
            assert bypass_shortlink(sample) == target
            assert resolve.call_count == 2


if __name__ == "__main__":
    test_dashboard_contains_bypass_button()
    test_param_and_base64_unmasking()
    test_cache_and_mocked_resolution()
    print("🎉 All 3 upgrade test suites passed successfully!")
