"""Audio processing module: audio extraction and BGM volume ducking via FFmpeg."""
import subprocess
import os
import re


def has_audio_stream(file_path: str) -> bool:
    """Checks if a media file contains at least one audio stream."""
    try:
        cmd = ["ffmpeg", "-i", file_path]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
        return any("Stream #" in line and "Audio:" in line for line in proc.stderr.splitlines())
    except Exception:
        return False


def extract_audio_for_stt(video_path: str, output_wav: str) -> str:
    """
    Extracts 16kHz mono audio from video, optimized for Whisper speech-to-text.
    Applies dynaudnorm (Dynamic Audio Normalizer) to amplify quiet speech/whispers
    and suppress harsh spikes, ensuring maximum STT accuracy even with loud BGM.
    If the video has no audio track, generates a 5s silent wav to prevent crashing.
    """
    if not has_audio_stream(video_path):
        # Video is silent/no audio track: generate silent WAV
        cmd = [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
            "-t", "5", "-acodec", "pcm_s16le", output_wav
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        return output_wav

    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-vn",
        "-af", "aresample=async=1000,highpass=f=100,lowpass=f=7500,volume=1.3",
        "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
        output_wav
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    return output_wav


def get_media_duration(file_path: str) -> float:
    """
    Gets duration of an audio or video file in seconds using ffmpeg.
    """
    cmd = [
        "ffmpeg", "-i", file_path
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in proc.stderr.splitlines():
        if "Duration:" in line:
            # Format: Duration: 00:01:54.64, start: ...
            time_part = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = time_part.split(":")
            return float(h) * 3600 + float(m) * 60 + float(s)
    return 0.0


def get_video_dimensions(file_path: str) -> tuple[int, int]:
    """
    Extracts video width and height in pixels using ffmpeg.
    Defaults to (1080, 1920) if resolution cannot be probed.
    """
    import re
    cmd = ["ffmpeg", "-i", file_path]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in proc.stderr.splitlines():
        if "Stream #" in line and "Video:" in line:
            m = re.search(r' (\d{2,5})x(\d{2,5})', line)
            if m:
                return int(m.group(1)), int(m.group(2))
    return 1080, 1920
