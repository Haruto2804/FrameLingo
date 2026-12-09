"""Hardsub generator: ASS subtitle creation with 9:16 Safe Zone and FFmpeg NVENC burning."""
import os
import sys
import re
import shutil
import subprocess
from typing import List, Tuple, Dict, Any, Optional, Callable
from worker.models import SubtitleSegment, collapse_consecutive_repetitions
from worker.engine.audio_proc import get_video_dimensions, has_audio_stream


SUBTITLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "tiktok_yellow": {
        "name": "TikTok Vàng Cháy",
        "font_name": "Be Vietnam Pro Black",
        "font_size": 96,
        "primary_color": "&H0000E6FF",  # Bright TikTok yellow
        "outline_color": "&H00000000",  # Black
        "back_color": "&H80000000",
        "border_style": 1,
        "outline": 4.5,
        "shadow": 2.2,
        "margin_v": 320,
        "text_transform": "none",
    },
    "capcut_white": {
        "name": "CapCut Trắng Tinh Tế",
        "font_name": "Be Vietnam Pro",
        "font_size": 96,
        "primary_color": "&H00FFFFFF",  # Pure white
        "outline_color": "&H00000000",  # Black
        "back_color": "&H80000000",
        "border_style": 1,
        "outline": 3.8,
        "shadow": 1.8,
        "margin_v": 320,
        "text_transform": "none",
    },
    "hormozi_box": {
        "name": "Alex Hormozi Viral Box",
        "font_name": "Anton",
        "font_size": 96,
        "primary_color": "&H0000E6FF",  # TikTok Gold Yellow
        "outline_color": "&H26000000",  # 85% opaque black box
        "back_color": "&H26000000",
        "border_style": 3,              # ASS Opaque bounding box
        "outline": 3.5,
        "shadow": 0.0,
        "margin_v": 340,
        "text_transform": "uppercase",
    },
    "douyin_neon": {
        "name": "Douyin Cyber Neon",
        "font_name": "Kanit ExtraBold",
        "font_size": 96,
        "primary_color": "&H0066FF00",  # Neon Lime Green (#00FF66)
        "outline_color": "&H00100820",  # Dark outline
        "back_color": "&H80000000",
        "border_style": 1,
        "outline": 4.5,
        "shadow": 2.5,
        "margin_v": 320,
        "text_transform": "uppercase",
    },
}


def format_ass_timestamp(seconds: float) -> str:
    """Formats seconds to ASS timestamp format: H:MM:SS.cs"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds - int(seconds)) * 100))
    if cs >= 100:
        s += 1
        cs = 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def calculate_adaptive_style(
    preset: Dict[str, Any],
    video_width: int,
    video_height: int,
    font_scale: float = 1.0,
) -> Dict[str, Any]:
    """
    Dynamically scales font size, margins, outline, and shadow based on:
    - Actual video resolution (e.g. 720p, 1080p, 2K, 4K)
    - Aspect ratio (vertical 9:16 vs landscape 16:9 vs square 1:1)
    - Optional user font scale factor (default 1.0)
    """
    is_vertical = video_height > video_width
    is_square = abs(video_width - video_height) <= 60

    base_fs = preset.get("font_size", 96)
    base_outline = preset.get("outline", 3.8)
    base_shadow = preset.get("shadow", 2.2)
    base_mv = preset.get("margin_v", 320)

    if is_vertical:
        # Reference height: 1920 (Standard 9:16 full-screen mobile short)
        scale = video_height / 1920.0
        font_size = round(base_fs * scale * font_scale)
        # MarginV: safe zone above TikTok/Reels/Douyin UI (~16.6% of height)
        margin_v = round(base_mv * scale)
        outline = round(max(1.5, base_outline * scale), 1)
        shadow = round(max(0.0, base_shadow * scale), 1)
    elif is_square:
        # Reference height: 1080 (1:1 square video)
        scale = video_height / 1080.0
        font_size = round((base_fs * 0.88) * scale * font_scale)
        margin_v = round(110 * scale)
        outline = round(max(1.5, (base_outline * 0.85) * scale), 1)
        shadow = round(max(0.0, (base_shadow * 0.85) * scale), 1)
    else:
        # Reference height: 1080 (16:9 landscape video)
        # Widescreen cinematic typography: subtitles should occupy ~4.5% of height (~48px at 1080p).
        # When user applies high mobile scales (e.g. 1.5x - 1.7x intended for vertical 9:16 shorts),
        # gracefully normalize it for widescreen so it stays elegant and never overwhelms the screen.
        # Tôn trọng 100% tỷ lệ font_scale và kích thước người dùng lựa chọn (không ép trần thu nhỏ)
        scale = video_height / 1080.0
        font_size = round(base_fs * scale * font_scale)
        # MarginV: khoảng cách cân đối mép dưới cho khung hình ngang (~75px chuẩn ở 1080p)
        margin_v = round(75 * scale)
        outline = round(max(1.5, base_outline * scale), 1)
        shadow = round(max(0.0, base_shadow * scale), 1)

    return {
        "font_size": max(16, font_size),
        "margin_v": max(20, margin_v),
        "outline": outline,
        "shadow": shadow,
    }


def hex_to_ass_color(hex_val: str, alpha_hex: str = "00") -> str:
    """Converts #RRGGBB or #RGB to ASS &HAABBGGRR color format."""
    if not hex_val:
        return "&H00FFFFFF"
    hex_clean = hex_val.strip().lstrip("#")
    if len(hex_clean) == 3:
        hex_clean = "".join(c * 2 for c in hex_clean)
    if len(hex_clean) == 6:
        r, g, b = hex_clean[0:2], hex_clean[2:4], hex_clean[4:6]
        return f"&H{alpha_hex}{b}{g}{r}".upper()
    elif hex_val.startswith("&H"):
        return hex_val
    return "&H00FFFFFF"


def format_srt_timestamp(seconds: float) -> str:
    """Formats seconds to SRT timestamp format: HH:MM:SS,mmm"""
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms >= 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def generate_srt_file(segments: List[SubtitleSegment], output_srt_path: str, use_original: bool = False) -> str:
    """Generates standard .srt subtitle file from subtitle segments.
    If use_original is True, outputs the original audio speech text.
    If False, outputs the translated text (with original text fallback).
    """
    blocks = []
    for idx, seg in enumerate(segments, 1):
        if use_original:
            text = (seg.original_text or seg.translated_text or "").strip()
        else:
            text = (seg.translated_text or seg.original_text or "").strip()
        text = collapse_consecutive_repetitions(text)
        start_ts = format_srt_timestamp(seg.start)
        end_ts = format_srt_timestamp(seg.end)
        blocks.append(f"{idx}\n{start_ts} --> {end_ts}\n{text}\n")
    content = "\n".join(blocks)
    out_dir = os.path.dirname(os.path.abspath(output_srt_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(output_srt_path, "w", encoding="utf-8") as f:
        f.write(content)
    return output_srt_path


def parse_srt_text(content: str) -> List[SubtitleSegment]:
    """Robustly parses raw SRT text content into a list of SubtitleSegment."""
    segs = []
    if not content:
        return segs
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", content.strip())
    for block in blocks:
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        if not lines:
            continue
        time_line = ""
        text_lines = []
        for i, line in enumerate(lines):
            if "-->" in line:
                time_line = line
                text_lines = lines[i+1:]
                break
        if not time_line:
            continue
        time_match = re.search(r"(\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3})", time_line)
        if not time_match:
            continue
        def parse_ts(ts_str):
            ts_str = ts_str.replace(",", ".")
            parts = ts_str.split(":")
            h = float(parts[0])
            m = float(parts[1])
            s = float(parts[2])
            return round(h * 3600 + m * 60 + s, 2)
        start = parse_ts(time_match.group(1))
        end = parse_ts(time_match.group(2))
        text = collapse_consecutive_repetitions(" ".join(text_lines).strip())
        if text:
            segs.append(SubtitleSegment(
                id=len(segs) + 1,
                start=start,
                end=end,
                original_text=text,
                translated_text="",
            ))
    return segs


def generate_ass_subtitles(
    segments: List[SubtitleSegment],
    output_ass_path: str,
    video_width: int = 1080,
    video_height: int = 1920,
    style_id: str = "tiktok_yellow",
    font_scale: float = 1.0,
    custom_style: Optional[Dict[str, Any]] = None,
    blur_box: Optional[Dict[str, int]] = None,
    auto_font_size: bool = True,
) -> str:
    """
    Generates an Advanced SubStation Alpha (.ass) subtitle file.
    Adaptively sizes typography and margins according to resolution and allows custom styling.
    If blur_box is provided, aligns vertical margin to center of the blurred zone.
    If auto_font_size is True and blur_box has text_height, scales font size to match OCR text size!
    """
    preset = SUBTITLE_PRESETS.get(style_id) or SUBTITLE_PRESETS.get("tiktok_yellow")
    font_name = preset["font_name"]
    primary_col = preset["primary_color"]
    outline_col = preset["outline_color"]
    back_col = preset["back_color"]
    border_style = preset["border_style"]

    # Calculate resolution-adaptive font size, outline, shadow, and vertical margin
    adaptive = calculate_adaptive_style(preset, video_width, video_height, font_scale=font_scale)
    font_size = adaptive["font_size"]
    outline = adaptive["outline"]
    shadow = adaptive["shadow"]
    margin_v = adaptive["margin_v"]
    alignment = 2
    spacing = 0

    # Reference resolution PlayRes
    h_ref = 1920 if video_height > video_width else 1080

    if custom_style and "auto_font_size" in custom_style:
        auto_font_size = bool(custom_style["auto_font_size"])

    # Manual font size control: respects user style or preset default (96px for 9:16)
    if custom_style and custom_style.get("font_size"):
        font_size = round(custom_style["font_size"])

    # Override with custom visual style properties if provided
    has_custom_mv = False
    if custom_style:
        if custom_style.get("font_name"):
            font_name = custom_style["font_name"]
        if custom_style.get("primary_color"):
            primary_col = hex_to_ass_color(custom_style["primary_color"])
        if custom_style.get("outline_color"):
            outline_col = hex_to_ass_color(custom_style["outline_color"])
        if "outline_width" in custom_style:
            outline = round(custom_style["outline_width"], 1)
        if "shadow_depth" in custom_style:
            shadow = round(custom_style["shadow_depth"], 1)
        if custom_style.get("letter_spacing"):
            spacing = round(custom_style["letter_spacing"])
        if custom_style.get("text_align"):
            ta = str(custom_style["text_align"]).lower()
            if ta == "left":
                alignment = 1
            elif ta == "right":
                alignment = 3
            else:
                alignment = 2
        if custom_style.get("box_enabled"):
            border_style = 3  # ASS Opaque bounding box
            box_col = custom_style.get("box_color", "#000000")
            opacity = custom_style.get("box_opacity", 0.8)
            alpha_int = int(round((1.0 - float(opacity)) * 255))
            alpha_hex = f"{alpha_int:02X}"
            outline_col = hex_to_ass_color(box_col, alpha_hex)
            back_col = outline_col
            outline = max(3.0, outline)
        if "margin_v" in custom_style and custom_style["margin_v"] is not None:
            raw_mv = custom_style["margin_v"]
            if video_height <= video_width and raw_mv > 150:
                margin_v = 75
            elif video_height > video_width and raw_mv < 160:
                margin_v = 320
            else:
                margin_v = round(raw_mv)
            # Check if user explicitly set a non-standard margin
            if raw_mv not in (320, 75):
                has_custom_mv = True

        # Use the style's fixed reference resolution for ASS coordinates.
        video_width_playres = 1080 if video_height > video_width else 1920
        video_height_playres = h_ref
    else:
        video_width_playres = 1080 if video_height > video_width else 1920
        video_height_playres = h_ref

    # Calculate PlayRes coordinates for exact subtitle centering
    target_center_y = None
    target_center_x = round(video_width_playres / 2.0)

    # Master Lock to Blur: Always auto-lock subtitle position dead-center onto blur box!
    if blur_box:
        box_y = blur_box.get("y", 0)
        box_h = blur_box.get("h", 40)
        box_center_y = box_y + (box_h / 2.0)
        scale_y = video_height_playres / float(max(1, video_height))
        target_center_y = round(box_center_y * scale_y)
        margin_v = max(20, round(video_height_playres - target_center_y))
        if blur_box.get("x") is not None and blur_box.get("w"):
            scale_x = video_width_playres / float(max(1, video_width))
            target_center_x = round((blur_box["x"] + blur_box["w"] / 2.0) * scale_x)
    elif has_custom_mv:
        target_center_y = round(video_height_playres - margin_v)

    scene_fs = max(28, round(font_size * 0.65))
    ass_header = f"""[Script Info]
Title: HaruAI Dubbing Subtitles
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
PlayResX: {video_width_playres}
PlayResY: {video_height_playres}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary_col},&H000000FF,{outline_col},{back_col},-1,0,0,0,100,100,{spacing},0,{border_style},{outline},{shadow},{alignment},40,40,{margin_v},1
Style: SceneText,Be Vietnam Pro Bold,{scene_fs},&H00FFFFFF,&H000000FF,&H00000000,&HB0000000,-1,0,0,0,100,100,0,0,3,4,0,5,20,20,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    dialogue_lines = []
    text_transform = "none"
    if custom_style and custom_style.get("text_transform") and custom_style["text_transform"] != "none":
        text_transform = custom_style["text_transform"]
    elif preset and preset.get("text_transform"):
        text_transform = preset.get("text_transform")

    for idx_seg, seg in enumerate(segments):
        raw_text = (seg.translated_text or seg.original_text or "").strip()
        text = collapse_consecutive_repetitions(raw_text)
        if len(text) > 140:
            text = text[:137].rsplit(" ", 1)[0] + "..."
        if text_transform == "uppercase":
            text = text.upper()
        elif text_transform == "lowercase":
            text = text.lower()
        elif text_transform == "capitalize":
            text = text.title()

        # Dynamic Lip-Sync: Đồng bộ thời gian hiển thị subtitle theo đúng độ dài audio thực tế
        actual_end = seg.end
        if getattr(seg, "audio_duration", None) and getattr(seg, "adjusted_speed", None) and seg.adjusted_speed > 0:
            spoken_dur = seg.audio_duration / seg.adjusted_speed
            actual_end = max(seg.end, round(seg.start + spoken_dur, 2))
        elif getattr(seg, "audio_path", None) and os.path.isfile(seg.audio_path):
            try:
                import wave
                with wave.open(seg.audio_path, "rb") as wf:
                    spoken_dur = wf.getnframes() / float(wf.getframerate())
                    actual_end = max(seg.end, round(seg.start + spoken_dur, 2))
            except Exception:
                pass

        # Đảm bảo không đè lên thời gian xuất hiện của câu tiếp theo (khoảng đệm an toàn 50ms)
        if idx_seg < len(segments) - 1:
            next_start = segments[idx_seg + 1].start
            if actual_end >= next_start:
                actual_end = max(seg.start + 0.3, round(next_start - 0.05, 2))

        start_ts = format_ass_timestamp(seg.start)
        end_ts = format_ass_timestamp(actual_end)

        formatted_text = text.replace("\n", "\\N")
        is_speech = getattr(seg, "is_speech", True)
        bbox = getattr(seg, "bbox", None)

        if not is_speech and bbox:
            # Scene Text / Graphic Text: render with SceneText style at its exact bbox center
            b_cx = round((bbox.get("x", 0) + bbox.get("w", 100) / 2.0) * (video_width_playres / float(max(1, video_width))))
            b_cy = round((bbox.get("y", 0) + bbox.get("h", 40) / 2.0) * (video_height_playres / float(max(1, video_height))))
            pos_tag = f"{{\\an5\\pos({b_cx},{b_cy})}}"
            dialogue_lines.append(f"Dialogue: 1,{start_ts},{end_ts},SceneText,,0,0,0,,{pos_tag}{formatted_text}")
        else:
            fade_tag = "{\\fad(80,80)}"
            words = formatted_text.split()
            has_tts_audio = bool(getattr(seg, "audio_duration", None) or getattr(seg, "audio_path", None))
            seg_dur = actual_end - seg.start
            if not has_tts_audio and len(words) >= 14 and seg_dur >= 3.2 and "\\N" not in formatted_text:
                mid_idx = len(words) // 2
                for k in range(max(4, mid_idx - 3), min(len(words) - 4, mid_idx + 4)):
                    if words[k].endswith((",", ";", ":", "-", "—")):
                        mid_idx = k + 1
                        break
                part1 = " ".join(words[:mid_idx]).rstrip(",;:")
                part2 = " ".join(words[mid_idx:])
                mid_t = round(seg.start + seg_dur * (len(part1) / max(1, len(formatted_text))), 2)
                if seg.start + 0.8 <= mid_t <= actual_end - 0.8:
                    mid_ts = format_ass_timestamp(mid_t)
                    dialogue_lines.append(f"Dialogue: 0,{start_ts},{mid_ts},Default,,0,0,0,,{fade_tag}{part1}")
                    dialogue_lines.append(f"Dialogue: 0,{mid_ts},{end_ts},Default,,0,0,0,,{fade_tag}{part2}")
                    continue
            dialogue_lines.append(f"Dialogue: 0,{start_ts},{end_ts},Default,,0,0,0,,{fade_tag}{formatted_text}")

    full_ass_content = ass_header + "\n".join(dialogue_lines) + "\n"
    with open(output_ass_path, "w", encoding="utf-8") as f:
        f.write(full_ass_content)

    return output_ass_path


def merge_blur_intervals(
    segments: List[SubtitleSegment],
    lead_in: float = 0.25,
    lead_out: float = 0.25,
    max_gap: float = 1.0,
) -> List[Tuple[float, float]]:
    """
    Computes smooth, anti-flicker blur intervals:
    1. Expands each dialogue start earlier by lead_in (0.25s) so blur is already active
       BEFORE the on-screen Chinese text renders.
    2. Extends each dialogue end later by lead_out (0.25s) so blur stays until Chinese text
       has completely disappeared.
    3. Merges any intervals separated by less than max_gap (1.0s) to eliminate rapid
       on-and-off strobe light flickering between sentences.
    """
    raw_intervals = []
    for s in segments:
        if not getattr(s, "is_speech", True):
            continue
        if s.end <= s.start:
            continue
        st = max(0.0, round(s.start - lead_in, 2))
        en = round(s.end + lead_out, 2)
        raw_intervals.append((st, en))

    if not raw_intervals:
        return []

    # Sort chronologically by start time
    raw_intervals.sort(key=lambda x: x[0])

    merged = [raw_intervals[0]]
    for cur_st, cur_en in raw_intervals[1:]:
        prev_st, prev_en = merged[-1]
        # If current interval overlaps or gap between them is <= max_gap, merge into a continuous band
        if cur_st <= (prev_en + max_gap):
            merged[-1] = (prev_st, max(prev_en, cur_en))
        else:
            merged.append((cur_st, cur_en))

    return merged


_BEST_HARDWARE_ENCODER: Optional[str] = None
_HARDWARE_CHECKED: bool = False


def get_best_video_encoder(prefer_hardware: bool = True) -> str:
    """
    Detects and returns the fastest available H.264 video encoder on this system.
    Priority:
    1. h264_nvenc (NVIDIA GPU hardware - fastest, preset p3)
    2. h264_mf (Windows Media Foundation GPU - uses DirectX 11/12 on NVIDIA/Intel/AMD, 3-5x faster than CPU)
    3. libx264 (CPU fallback - preset veryfast, crf 21)
    """
    if not prefer_hardware:
        return "libx264"

    global _BEST_HARDWARE_ENCODER, _HARDWARE_CHECKED
    if _HARDWARE_CHECKED:
        return _BEST_HARDWARE_ENCODER or "libx264"

    _HARDWARE_CHECKED = True

    # 1. Try NVIDIA NVENC
    try:
        res = subprocess.run(
            ["ffmpeg", "-f", "lavfi", "-i", "color=black:s=256x256", "-c:v", "h264_nvenc", "-frames:v", "1", "-f", "null", "-"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8
        )
        if res.returncode == 0:
            _BEST_HARDWARE_ENCODER = "h264_nvenc"
            return _BEST_HARDWARE_ENCODER
    except Exception:
        pass

    # 2. Try Windows Media Foundation (Hardware acceleration on Windows without strict driver version locks)
    if sys.platform == "win32":
        try:
            res = subprocess.run(
                ["ffmpeg", "-f", "lavfi", "-i", "color=black:s=256x256", "-c:v", "h264_mf", "-frames:v", "1", "-f", "null", "-"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8
            )
            if res.returncode == 0:
                _BEST_HARDWARE_ENCODER = "h264_mf"
                return _BEST_HARDWARE_ENCODER
        except Exception:
            pass

    _BEST_HARDWARE_ENCODER = None
    return "libx264"


def is_nvenc_available() -> bool:
    """Backward compatibility wrapper checking if any hardware encoder is available."""
    return get_best_video_encoder(prefer_hardware=True) in ("h264_nvenc", "h264_mf")


def render_dubbed_video(
    video_path: str,
    dubbed_audio_path: Optional[str],
    ass_subtitle_path: Optional[str],
    output_video_path: str,
    ducking_volume: float = 0.15,
    include_voice: bool = True,
    include_subtitles: bool = True,
    use_nvenc: bool = True,
    blur_box: Optional[Dict[str, int]] = None,
    blur_original: bool = True,
    segments: Optional[List[SubtitleSegment]] = None,
    total_duration: float = 0.0,
    progress_callback: Optional[Callable[[int, str], None]] = None,
    isolated_bgm_path: Optional[str] = None,
) -> str:
    """
    Renders the final video:
    - Blurs ONLY the main dialogue subtitle area at the bottom of the video.
    - No secondary text/choice box/vertical column blur.
    - Full: Burns normal .ass subtitles + mixes dubbed audio with ducked background.
    - Subtitles Only (no voice): Burns .ass subtitles + retains original audio.
    - Voice Only (no text): Mixes dubbed audio with ducked background + leaves video frame clean.
    """
    if ass_subtitle_path and os.path.exists(ass_subtitle_path):
        work_dir = os.path.dirname(os.path.abspath(ass_subtitle_path))
        ass_filename = os.path.basename(ass_subtitle_path)
    else:
        work_dir = os.path.dirname(os.path.abspath(output_video_path))
        ass_filename = ""

    video_width, video_height = get_video_dimensions(video_path)

    # Ensure fonts are accessible in work_dir/fonts when burning subtitles
    if include_subtitles and ass_filename:
        work_fonts_dir = os.path.join(work_dir, "fonts")
        if not os.path.exists(work_fonts_dir):
            os.makedirs(work_fonts_dir, exist_ok=True)
            src_fonts_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "fonts"))
            if os.path.exists(src_fonts_dir):
                for f in os.listdir(src_fonts_dir):
                    if f.endswith(".ttf"):
                        shutil.copy(os.path.join(src_fonts_dir, f), work_fonts_dir)

    vcodec = get_best_video_encoder(prefer_hardware=use_nvenc)
    actual_use_nvenc = bool(use_nvenc and vcodec in ("h264_nvenc", "h264_mf"))
    preset = "p5" if vcodec == "h264_nvenc" else "veryfast"

    # Build video filter chain: ONLY blur the main bottom subtitle area
    has_subs = bool(include_subtitles and ass_filename)

    # Fallback blur box calculation if blur_original is True but blur_box is missing
    # Only blur when OCR actually detected an original subtitle box (no fake synthetic fallback)
    effective_blur_box = blur_box if (blur_box and blur_box.get("w") and blur_box.get("h")) else None

    v_filter = None
    if blur_original and effective_blur_box and effective_blur_box.get("w", 0) > 0 and effective_blur_box.get("h", 0) > 0:
        bx = effective_blur_box["x"]
        by = effective_blur_box["y"]
        bw = effective_blur_box["w"]
        bh = effective_blur_box["h"]

        # Only apply bottom clamp if no OCR detection was made (i.e. synthetic fallback blur box)
        if video_height > 0 and not effective_blur_box.get("text_height"):
            max_allowed_h = int(video_height * 0.18)
            min_allowed_y = int(video_height * 0.65 if video_height > video_width else video_height * 0.70)
            if bh > max_allowed_h or by < min_allowed_y:
                by = max(min_allowed_y, by)
                bh = min(max_allowed_h, video_height - by)

        bx = max(0, min(video_width - 2, bx - (bx % 2)))
        by = max(0, min(video_height - 2, by - (by % 2)))
        bw = max(2, min(video_width - bx, bw - (bw % 2)))
        bh = max(2, min(video_height - by, bh - (bh % 2)))

        time_conditions = ""
        speech_segs = [s for s in (segments or []) if getattr(s, "is_speech", True)] or (segments or [])
        if speech_segs:
            merged_times = merge_blur_intervals(speech_segs, lead_in=0.25, lead_out=0.25, max_gap=1.0)
            # FFmpeg's libavutil/eval expression parser has a strict depth buffer limit (~35-40 conditions).
            # For longer videos (>35 intervals), dynamic toggling causes FFmpeg expression truncation/parse errors
            # and visual flickering. When speech is frequent or video is long, apply clean continuous blur.
            if merged_times and len(merged_times) <= 35:
                raw_cond = "+".join(f"between(t,{st},{en})" for st, en in merged_times)
                if len(raw_cond) < 1000:
                    time_conditions = f":enable='{raw_cond}'"

        # avgblur: fast, resolution-independent blur that never fails on small/odd crop boxes (unlike boxblur chroma limits)
        blur_filter_param = "avgblur=sizeX=16:sizeY=16"

        if has_subs:
            v_filter = (
                f"[0:v]split[base][blur_src];"
                f"[blur_src]crop={bw}:{bh}:{bx}:{by},{blur_filter_param}[blurred];"
                f"[base][blurred]overlay={bx}:{by}{time_conditions}[vblurred];"
                f"[vblurred]subtitles='{ass_filename}':fontsdir='fonts'[vout]"
            )
        else:
            v_filter = (
                f"[0:v]split[base][blur_src];"
                f"[blur_src]crop={bw}:{bh}:{bx}:{by},{blur_filter_param}[blurred];"
                f"[base][blurred]overlay={bx}:{by}{time_conditions}[vout]"
            )
    elif has_subs:
        v_filter = f"[0:v]subtitles='{ass_filename}':fontsdir='fonts'[vout]"

    # Build audio filter chain safely (detect if video has audio or isolated BGM)
    if not include_voice:
        isolated_bgm_path = None
    video_has_audio = has_audio_stream(video_path)
    has_voice = bool(include_voice and dubbed_audio_path and os.path.exists(dubbed_audio_path))
    has_isolated_bgm = bool(isolated_bgm_path and os.path.exists(isolated_bgm_path))

    if has_voice and has_isolated_bgm:
        # Input 0: video, Input 1: dubbed audio, Input 2: isolated pure BGM
        a_filter = (
            f"[2:a]volume=0.90[bgm_in];"
            f"[bgm_in][1:a]sidechaincompress=threshold=0.030:ratio=3.5:attack=35:release=450[bgm];"
            f"[1:a]volume=1.6[dub];"
            f"[bgm][dub]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
        )
    elif has_voice and video_has_audio:
        if ducking_volume <= 0.05:
            # Tắt âm gốc theo yêu cầu người dùng (bgm_mode='none' hoặc original_volume=0)
            a_filter = f"[1:a]volume=1.4[aout]"
        else:
            # Dynamic Sidechain Ducking dịu nhẹ (3.5:1 ratio thay vì 16:1 dập tắt âm)
            # Nhạc nền & hiệu ứng cháy nổ, tiếng động hành động vẫn nghe rõ ràng sống động!
            bgm_gain = round(max(0.3, min(1.0, ducking_volume * 1.5 if ducking_volume < 0.5 else ducking_volume)), 2)
            comp_ratio = 2.5 if ducking_volume >= 0.7 else 3.5
            a_filter = (
                f"[0:a]volume={bgm_gain}[bgm_in];"
                f"[bgm_in][1:a]sidechaincompress=threshold=0.030:ratio={comp_ratio}:attack=35:release=500[bgm];"
                f"[1:a]volume=1.6[dub];"
                f"[bgm][dub]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
            )
    elif not has_voice and has_isolated_bgm:
        # Input 0: video, Input 1: isolated pure BGM
        a_filter = f"[1:a]volume=1.0[aout]"
    elif has_voice and not video_has_audio:
        # Video has no audio track, use dubbed voice directly
        a_filter = f"[1:a]volume=1.0[aout]"
    elif not has_voice and video_has_audio:
        # Subtitles-only mode: retain original video audio 100% intact with zero attenuation
        a_filter = f"[0:a]volume=1.0[aout]"
    else:
        # Neither has voice nor audio track: generate silent audio stream
        a_filter = f"anullsrc=r=44100:cl=stereo[aout]"

    # Assemble FFmpeg command
    progress_args = ["-progress", "pipe:1", "-nostats", "-loglevel", "error"] if progress_callback else []

    if v_filter:
        filter_complex = f"{v_filter};{a_filter}"
        safe_v_kbps = max(1200, min(8000, int((1650 * 8192) / max(1.0, total_duration)) - 192))
        safe_max_kbps = int(safe_v_kbps * 1.25)
        safe_buf_kbps = int(safe_v_kbps * 1.8)
        cmd = [
            "ffmpeg", "-y",
            *progress_args,
            *(["-hwaccel", "auto"] if (actual_use_nvenc and vcodec == "h264_nvenc") else []),
            "-i", os.path.abspath(video_path),
        ]
        if has_voice:
            cmd.extend(["-i", os.path.abspath(dubbed_audio_path)])
        if has_isolated_bgm:
            cmd.extend(["-i", os.path.abspath(isolated_bgm_path)])
        cmd.extend([
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-map", "[aout]",
            "-c:v", vcodec,
            *(["-preset", preset] if vcodec != "h264_mf" else []),
            *(["-rc", "vbr", "-cq", "23", "-spatial-aq", "1", "-temporal-aq", "1", "-b:v", f"{safe_v_kbps}k", "-maxrate", f"{safe_max_kbps}k", "-bufsize", f"{safe_buf_kbps}k"] if vcodec == "h264_nvenc" else (["-crf", "21", "-maxrate", f"{safe_max_kbps}k", "-bufsize", f"{safe_buf_kbps}k"] if vcodec == "libx264" else ["-b:v", f"{safe_v_kbps}k"])),
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            os.path.abspath(output_video_path)
        ])
    elif has_voice or has_isolated_bgm:
        cmd = [
            "ffmpeg", "-y",
            *progress_args,
            "-i", os.path.abspath(video_path),
        ]
        if has_voice:
            cmd.extend(["-i", os.path.abspath(dubbed_audio_path)])
        if has_isolated_bgm:
            cmd.extend(["-i", os.path.abspath(isolated_bgm_path)])
        cmd.extend([
            "-filter_complex", a_filter,
            "-map", "0:v",
            "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "192k",
            os.path.abspath(output_video_path)
        ])
    else:
        cmd = [
            "ffmpeg", "-y",
            *progress_args,
            "-i", os.path.abspath(video_path),
            "-c", "copy",
            os.path.abspath(output_video_path)
        ]

    try:
        if progress_callback:
            # Combine stdout and stderr into one stream to prevent pipe deadlock
            proc = subprocess.Popen(
                cmd,
                cwd=work_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                encoding="utf-8",
                errors="ignore"
            )
            ffmpeg_logs = []
            _prog_prefixes = (
                "frame=", "fps=", "stream_", "bitrate=", "total_size=",
                "out_time", "dup_frames=", "drop_frames=", "speed=", "progress="
            )
            if proc.stdout:
                for line in proc.stdout:
                    line = line.strip()
                    if line and not line.startswith(_prog_prefixes):
                        ffmpeg_logs.append(line)
                        if len(ffmpeg_logs) > 50:
                            ffmpeg_logs.pop(0)
                    if line.startswith("out_time_us="):
                        try:
                            us = int(line.split("=")[1])
                            cur_sec = us / 1_000_000.0
                            if total_duration > 0:
                                ratio = min(1.0, max(0.0, cur_sec / total_duration))
                                render_pct = 88 + int(ratio * 11)
                                progress_callback(render_pct, f"Đang render và encode video FFmpeg ({int(ratio * 100)}%)...")
                        except Exception:
                            pass
            proc.wait()
            if proc.returncode != 0:
                err_text = "\n".join(ffmpeg_logs[-20:])
                raise subprocess.CalledProcessError(proc.returncode, cmd, stderr=err_text.encode("utf-8"))
        else:
            subprocess.run(cmd, cwd=work_dir, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    except subprocess.CalledProcessError as e:
        err_msg = (e.stderr or b"").decode("utf-8", errors="ignore") if isinstance(e.stderr, bytes) else str(e.stderr or "")
        print(f"[FFmpeg Warning] Render ({vcodec}) failed: {err_msg[:200]}")
        # Fallback to software encoding if hardware encoder fails (strictly non-recursive if already in software mode)
        if use_nvenc and actual_use_nvenc:
            print("[FFmpeg Fallback] Chuyển đổi an toàn sang CPU encoding (libx264)...")
            return render_dubbed_video(
                video_path, dubbed_audio_path, ass_subtitle_path, output_video_path,
                ducking_volume=ducking_volume,
                include_voice=include_voice,
                include_subtitles=include_subtitles,
                use_nvenc=False,
                blur_box=blur_box,
                blur_original=blur_original,
                segments=segments,
                total_duration=total_duration,
                progress_callback=progress_callback,
                isolated_bgm_path=isolated_bgm_path
            )
        raise RuntimeError(f"FFmpeg rendering failed: {err_msg[-400:]}")

    return output_video_path

def render_subtitle_preview_frame(
    video_path: str,
    output_image_path: str,
    timestamp: float = 15.0,
    sample_text: str = "Đây là phụ đề tiếng Việt mẫu xem trước",
    style_id: str = "tiktok_yellow",
    font_scale: float = 1.0,
    custom_style: Optional[Dict[str, Any]] = None,
    blur_box: Optional[Dict[str, int]] = None,
) -> str:
    """
    Renders a fast 1-frame JPEG snapshot (~0.5s) showing the exact subtitle typography,
    size, and position on the real video frame, so users can preview before rendering!
    """
    import tempfile
    video_w, video_h = get_video_dimensions(video_path)
    seg = SubtitleSegment(id=1, start=0.0, end=999.0, original_text=sample_text, translated_text=sample_text)

    with tempfile.TemporaryDirectory() as tmp_dir:
        ass_path = os.path.join(tmp_dir, "preview.ass")
        generate_ass_subtitles(
            [seg],
            ass_path,
            video_width=video_w,
            video_height=video_h,
            style_id=style_id,
            font_scale=font_scale,
            custom_style=custom_style,
            blur_box=blur_box,
            auto_font_size=False,
        )
        ass_escaped = ass_path.replace("\\", "/").replace(":", "\\:")
        cmd = [
            "ffmpeg", "-y",
            "-i", os.path.abspath(video_path),
            "-vf", f"subtitles='{ass_escaped}'",
            "-ss", str(max(1.0, timestamp)),
            "-vframes", "1",
            "-q:v", "2",
            os.path.abspath(output_image_path)
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)

    return output_image_path

