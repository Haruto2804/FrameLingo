"""Sanitize external errors before persistence, logging or Telegram display."""

import os
import re

_SECRET_FIELDS = re.compile(
    r"(?i)(\b(?:access_token|refresh_token|api[_-]?key|client_secret|app_secret|sessionid|bot_token)"
    r"[\"']?\s*[:=]\s*[\"']?)[^\s&#,;\"'<>]+"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[^\s\"'<>]+")
_TELEGRAM_TOKEN = re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{25,}\b")


def safe_error_text(error):
    text = str(error)
    for key, value in os.environ.items():
        if len(value) >= 8 and any(word in key.upper() for word in ("TOKEN", "SECRET", "API_KEY", "GEMINI_KEY", "SESSION_ID", "API_HASH")):
            text = text.replace(value, "[ẩn]")
    text = _SECRET_FIELDS.sub(r"\1[ẩn]", text)
    text = _BEARER.sub("Bearer [ẩn]", text)
    return _TELEGRAM_TOKEN.sub("[ẩn]", text)[:700]
