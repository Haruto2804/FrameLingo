"""Test the public quota dashboard without reading either project's live configuration."""


def test_quota_dashboard_default_model():
    from bot import GEMINI_TRANSLATION_MODELS

    assert GEMINI_TRANSLATION_MODELS[0]["id"] == "gemini-3.5-flash-lite"
    assert GEMINI_TRANSLATION_MODELS[0]["rpd"] == 500
