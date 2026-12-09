"""Data models for HaruAI Video Dubbing & Hardsub Worker."""
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional


def collapse_consecutive_repetitions(text: str, max_repeat: int = 3) -> str:
    """
    Prevents subtitle flooding by collapsing consecutive repeated characters, words, or phrases.
    E.g.: '哎' * 165 -> '哎哎哎'
          'chà chà chà chà...' -> 'chà chà chà'
          'ái chà ái chà ái chà...' -> 'ái chà ái chà ái chà'
    """
    if not text:
        return text or ""
    # 1. Single character + optional trailing punctuation repeating (e.g. '哎，' * 30 or '啊！' * 20)
    unit_pat = r'((?:[\w\u4e00-\u9fff])[，,、!！?？.\s]*)(?:\1){' + str(max_repeat) + r',}'
    text = re.sub(unit_pat, lambda m: m.group(1).strip() * max_repeat, text)

    # 2. Plain single character repetition without punctuation ('哎' * 165)
    text = re.sub(r'(.)\1{' + str(max_repeat) + r',}', r'\1' * max_repeat, text)

    # 3. 1-to-3-word phrase repetition with whitespace
    for n in (3, 2, 1):
        if n == 1:
            pat = r'(?i)\b([^\s,!.?]+)(?:\s+\1){' + str(max_repeat) + r',}'
        else:
            pat = r'(?i)\b([^\s,!.?]+(?:\s+[^\s,!.?]+){' + str(n - 1) + r'})(?:\s+\1){' + str(max_repeat) + r',}'
        text = re.sub(pat, lambda m: ' '.join([m.group(1)] * max_repeat), text)

    return text.strip()


@dataclass
class SubtitleSegment:
    """Represents a single timed dialogue segment."""
    id: int
    start: float  # in seconds
    end: float    # in seconds
    original_text: str
    translated_text: str = ""
    audio_path: Optional[str] = None
    audio_duration: float = 0.0
    adjusted_speed: float = 1.0  # calculated atempo factor
    bbox: Optional[dict] = None  # individual bounding box: {'x': int, 'y': int, 'w': int, 'h': int}
    orientation: str = "horizontal"  # 'horizontal' (w >= h) or 'vertical' (h > w)
    is_speech: bool = True  # True for character dialogue subtitles, False for in-scene text / boxes / title cards

    @property
    def target_duration(self) -> float:
        """Target time window for the segment in seconds."""
        return max(0.1, self.end - self.start)


@dataclass
class JobConfig:
    """Configuration for a video processing job."""
    video_source: str  # URL or local file path
    voice_id: str = "vi-VN-HoaiMyNeural"  # or vi-VN-NamMinhNeural
    bgm_mode: str = "ducking"  # 'ducking' or 'demucs'
    sub_style: str = "tiktok_yellow"  # 'tiktok_yellow', 'capcut_white', 'hormozi_box', 'douyin_neon'
    font_scale: float = 1.0  # Multiplier: 1.0 (auto), 1.2 (large), 0.85 (compact)
    custom_sub_style: Optional[dict] = None
    custom_segments: Optional[list] = None
    gemini_api_key: Optional[str] = None
    enable_gemini: bool = True  # Enable/disable Gemini translation step
    output_path: Optional[str] = None
    original_volume: float = 0.2  # 0.0 (mute original) to 1.0 (keep 100% original volume)
    force_translate: bool = False
    render_mode: str = "full"  # 'full' (both), 'sub_only' (text only), 'voice_only' (audio only)
    include_voice: bool = True
    include_subtitles: bool = True
    enable_ocr: bool = True  # Prioritize Video OCR over Whisper
    blur_original_sub: bool = True  # Automatically blur detected subtitle zone
    blur_box: Optional[dict] = None  # Explicit or pre-detected bounding box
    auto_font_size: bool = True  # Automatically match font size to OCR-scanned text height
    whisper_model: Optional[str] = None  # Faster-Whisper model: defaults to WHISPER_MODEL env or 'large-v3-turbo'
    gemini_model: Optional[str] = None  # Google Gemini model: defaults to GEMINI_MODEL env or 'gemini-3.5-flash-lite'
    stt_engine: str = 'hybrid'  # 'hybrid' (SenseVoice + Whisper fallback), 'sensevoice', 'whisper'
    series_context: Optional[str] = None  # Context/summary from previous episodes
    force_restt: bool = False  # True → bỏ qua STT checkpoint cache, bóc băng lại từ đầu

    def __post_init__(self):
        if not self.whisper_model:
            self.whisper_model = os.environ.get("WHISPER_MODEL", "large-v3-turbo")
        if not self.gemini_model:
            self.gemini_model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        if not getattr(self, 'stt_engine', None):
            self.stt_engine = os.environ.get("STT_ENGINE", "hybrid")
        if self.render_mode == "sub_only":
            self.include_voice = False
            self.include_subtitles = True
        elif self.render_mode == "voice_only":
            self.include_voice = True
            self.include_subtitles = False
        elif self.render_mode == "full":
            self.include_voice = True
            self.include_subtitles = True


@dataclass
class JobResult:
    """Result returned after processing a video job."""
    success: bool
    output_path: Optional[str] = None
    srt_path: Optional[str] = None
    original_srt_path: Optional[str] = None
    duration: float = 0.0
    segment_count: int = 0
    segments: Optional[list] = None
    blur_box: Optional[dict] = None
    ocr_detected: bool = False
    parts: Optional[list] = None
    error: Optional[str] = None

