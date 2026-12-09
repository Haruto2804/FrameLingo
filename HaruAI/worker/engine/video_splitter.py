"""
Video Splitting Engine for Long Videos.
Splits long video inputs into balanced, manageable parts without re-encoding
to eliminate RAM overflow, disk saturation, and Telegram file size limits (> 2GB).
Includes ultra-continuous progress streaming during splitting.
"""

import os
import subprocess
import time
from typing import Callable, List, Optional, Tuple


def calculate_split_intervals(
    total_duration: float,
    target_part_duration: float = 2700.0,  # ~45 minutes target per episode
    max_single_duration: float = 3600.0     # 60 minutes tolerance threshold
) -> List[Tuple[float, float]]:
    """
    Calculates balanced time intervals for splitting long videos.
    - If total_duration <= max_single_duration (<= 60 mins): Keep as 1 single video.
    - If total_duration > max_single_duration (> 60 mins):
      Evenly splits into N balanced parts (each roughly 35-50 mins),
      avoiding ugly tiny remainder clips (e.g. 46m -> 1 part, 70m -> 2 parts of 35m).
    """
    if total_duration <= max_single_duration:
        return [(0.0, round(total_duration, 2))]

    num_parts = max(2, round(total_duration / target_part_duration))
    part_duration = total_duration / num_parts
    intervals = []

    for i in range(num_parts):
        start = i * part_duration
        end = total_duration if i == num_parts - 1 else (i + 1) * part_duration
        intervals.append((round(start, 2), round(end, 2)))

    return intervals


def _run_ffmpeg_cut_stream(
    cmd: List[str],
    duration: float,
    progress_callback: Optional[Callable[[int, str], None]] = None,
    phase_label: str = "Đang cắt video"
) -> bool:
    """Runs FFmpeg with real-time stdout progress parsing."""
    last_report_time = 0.0
    current_sec = 0.0
    speed_str = "1x"

    if progress_callback:
        progress_callback(1, f"{phase_label}: 1% (Bắt đầu trích xuất stream)...")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        bufsize=1
    )

    if proc.stdout:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            if line.startswith("out_time_us="):
                try:
                    us = int(line.split("=", 1)[1])
                    current_sec = us / 1_000_000.0
                except (ValueError, IndexError):
                    pass
            elif line.startswith("out_time_ms="):
                try:
                    ms = int(line.split("=", 1)[1])
                    current_sec = ms / 1_000.0
                except (ValueError, IndexError):
                    pass
            elif line.startswith("speed="):
                speed_str = line.split("=", 1)[1].strip()
            elif line == "progress=continue":
                now = time.time()
                if progress_callback and (now - last_report_time >= 0.5):
                    last_report_time = now
                    pct = min(99, max(1, int((current_sec / max(0.1, duration)) * 100)))
                    cur_m = round(current_sec / 60.0, 1)
                    tot_m = round(duration / 60.0, 1)
                    progress_callback(pct, f"{phase_label}: {pct}% ({cur_m}m/{tot_m}m - {speed_str})...")
            elif line == "progress=end":
                if progress_callback:
                    tot_m = round(duration / 60.0, 1)
                    progress_callback(100, f"{phase_label}: 100% (~{tot_m}m hoàn tất)!")

    proc.wait()
    return proc.returncode == 0


def split_video_stream(
    input_video: str,
    start_sec: float,
    end_sec: float,
    output_path: str,
    progress_callback: Optional[Callable[[int, str], None]] = None
) -> bool:
    """
    Splits video slice using FFmpeg native stream copy (-c copy).
    Instantaneous (0% CPU/GPU re-encoding, pure disk I/O).
    Falls back to ultrafast re-encode if stream copy fails.
    """
    duration = max(0.1, end_sec - start_sec)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    # 1. Primary: Fast Stream Copy (0% CPU re-encode)
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(round(start_sec, 2)),
        "-i", input_video,
        "-t", str(round(duration, 2)),
        "-map", "0:v:0", "-map", "0:a?",
        "-c", "copy",
        "-avoid_negative_ts", "make_zero",
        "-progress", "pipe:1",
        "-nostats",
        "-loglevel", "error",
        output_path
    ]

    ok = _run_ffmpeg_cut_stream(
        cmd,
        duration,
        progress_callback=progress_callback,
        phase_label="Đang trích xuất luồng video siêu tốc"
    )
    success = ok and os.path.exists(output_path) and os.path.getsize(output_path) > 100

    # 2. Fallback: Ultrafast decode cut if stream copy produced an empty or corrupted container
    if not success:
        if progress_callback:
            progress_callback(5, "Chuyển sang chế độ cắt chính xác Ultrafast Fallback...")
        cmd_fallback = [
            "ffmpeg", "-y",
            "-ss", str(round(start_sec, 2)),
            "-i", input_video,
            "-t", str(round(duration, 2)),
            "-map", "0:v:0", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
            "-c:a", "copy",
            "-avoid_negative_ts", "make_zero",
            "-progress", "pipe:1",
            "-nostats",
            "-loglevel", "error",
            output_path
        ]
        ok_fb = _run_ffmpeg_cut_stream(
            cmd_fallback,
            duration,
            progress_callback=progress_callback,
            phase_label="Đang cắt chính xác (Ultrafast Fallback)"
        )
        success = ok_fb and os.path.exists(output_path) and os.path.getsize(output_path) > 100

    return success
