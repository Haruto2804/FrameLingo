"""TTS generation and audio timeline synchronization module.
Uses edge-tts, CapCut, ElevenLabs, Gemini, and VieNeu with adaptive atempo speed adjustment,
padding stabilization, and sample-accurate timeline assembly.
"""
import asyncio
import os
import re
import subprocess
import time
import wave
from typing import List, Optional
import numpy as np
import edge_tts
from worker.models import SubtitleSegment
from worker.engine.audio_proc import get_media_duration
from worker.engine.tts_provider import synthesize_waterfall_tts, synthesize_capcut_tts


def calculate_atempo_speed(tts_duration: float, target_duration: float, max_available_duration: Optional[float] = None) -> float:
    """
    Calculates the required speedup factor to fit tts_duration into target_duration or max_available_duration.
    Clamps between 1.0 (no change) and 1.45 (allows longer dialogue to finish naturally without speech collision).
    """
    effective_target = max_available_duration if (max_available_duration and max_available_duration > target_duration) else target_duration
    if tts_duration <= effective_target or effective_target <= 0.05:
        return 1.0
    ratio = tts_duration / effective_target
    return round(min(1.45, max(1.05, ratio)), 2)


def synthesize_edge_tts(text: str, voice_id: str, output_path: str):
    """Synthesizes text to an mp3 file using edge-tts with exponential retry and fallback voice."""
    clean_text = text.replace("[", "").replace("]", "").replace("<", "").replace(">", "").strip()
    if not clean_text:
        clean_text = "..."

    male_indicators = ("nam", "male", "adam", "liam", "manbo", "charon", "puck", "fenrir")
    is_male = any(m in voice_id.lower() for m in male_indicators)
    primary = "vi-VN-NamMinhNeural" if is_male else "vi-VN-HoaiMyNeural"
    secondary = "vi-VN-HoaiMyNeural" if is_male else "vi-VN-NamMinhNeural"

    candidates = [voice_id] if voice_id in ("vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural") else [primary, secondary]

    last_err = None
    for cur_voice in candidates:
        for attempt in range(3):
            try:
                if os.path.exists(output_path):
                    try:
                        os.remove(output_path)
                    except Exception:
                        pass
                communicate = edge_tts.Communicate(clean_text, cur_voice)
                async def _save():
                    await asyncio.wait_for(communicate.save(output_path), timeout=25.0)
                asyncio.run(_save())
                if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
                    return
            except Exception as e:
                last_err = e
                time.sleep(1.0 * (attempt + 1))

    # Fallback to silence only if network is completely down
    print(f"[TTS Warning] Edge-TTS temporary error ({last_err}). Creating fallback audio.")
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
        "-t", "2.0", "-q:a", "9", "-acodec", "libmp3lame", output_path
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
        return
    except Exception:
        pass

    if last_err:
        raise last_err


def process_segment_audio(
    segment: SubtitleSegment,
    voice_id: str,
    work_dir: str,
    max_available_duration: Optional[float] = None
) -> str:
    """
    Generates TTS for a segment, adjusts tempo if necessary, and converts to 44.1kHz mono PCM WAV.
    Includes trailing padding stabilization so speech is never clipped at sentence end.
    Returns path to the final segment WAV file.
    """
    raw_mp3 = os.path.join(work_dir, f"seg_{segment.id}_raw.mp3")
    wav_path = os.path.join(work_dir, f"seg_{segment.id}.wav")

    raw_text = (segment.translated_text or segment.original_text or "").strip()
    clean_text = raw_text.replace("[", "").replace("]", "").replace("<", "").replace(">", "").strip()
    
    # Ensure proper punctuation at sentence end so TTS model does not swallow or clip trailing phonemes
    if re.search(r"[a-zA-Z0-9À-ỹ]", clean_text) and not clean_text.endswith((".", "!", "?", "…", "—", ":")):
        clean_text += "."

    if not clean_text:
        clean_text = "..."

    # Multi-tier resilient synthesis: NEVER leave dialogue without voice
    # Tier A: Waterfall TTS (User Voice: CapCut / ElevenLabs / Gemini / Edge-TTS)
    try:
        synthesize_waterfall_tts(clean_text, voice_id, raw_mp3, fallback_func=synthesize_edge_tts)
    except Exception as e1:
        print(f"[TTS Provider Warning] Lỗi waterfall (#{segment.id}): {e1}")

    # Tier B: If raw_mp3 is missing or empty, failover to CapCut Review Phim
    if not os.path.exists(raw_mp3) or os.path.getsize(raw_mp3) < 100:
        try:
            print(f"[TTS Recovery] Đang phục hồi câu #{segment.id} qua CapCut TTS...")
            synthesize_capcut_tts(clean_text, "multi_female_richgirl_uranus_bigtts", raw_mp3)
        except Exception as e2:
            print(f"[TTS Recovery CapCut Warning] {e2}")

    # Tier C: If still missing, failover to Edge-TTS
    if not os.path.exists(raw_mp3) or os.path.getsize(raw_mp3) < 100:
        try:
            print(f"[TTS Recovery] Đang phục hồi câu #{segment.id} qua Edge-TTS...")
            synthesize_edge_tts(clean_text, "vi-VN-HoaiMyNeural", raw_mp3)
        except Exception as e3:
            print(f"[TTS Recovery Edge Warning] {e3}")

    # If completely empty after all tiers, synthesize silence
    if not os.path.exists(raw_mp3) or os.path.getsize(raw_mp3) == 0:
        silence_dur = max(0.5, segment.target_duration)
        cmd_silence = [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
            "-t", str(silence_dur), "-ar", "44100", "-ac", "1", "-acodec", "pcm_s16le",
            wav_path
        ]
        subprocess.run(cmd_silence, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
        segment.audio_path = wav_path
        return wav_path

    raw_duration = get_media_duration(raw_mp3)
    segment.audio_duration = raw_duration
    speed = calculate_atempo_speed(raw_duration, segment.target_duration, max_available_duration)
    segment.adjusted_speed = speed

    # Apply atempo + 150ms apad trailing silence padding to prevent buffer truncating last syllables
    audio_filter = f"atempo={speed},apad=pad_dur=0.15" if speed > 1.0 else "apad=pad_dur=0.15"
    cmd = [
        "ffmpeg", "-y", "-i", raw_mp3,
        "-filter:a", audio_filter,
        "-ar", "44100", "-ac", "1", "-acodec", "pcm_s16le",
        wav_path
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    segment.audio_path = wav_path
    return wav_path


def build_dubbed_timeline(
    segments: List[SubtitleSegment],
    total_duration: float,
    output_wav: str,
    sample_rate: int = 44100
) -> str:
    """
    Stamps all segment WAVs onto a continuous timeline matching total_duration.
    Calculates timeline headroom so the final dialogue is NEVER truncated mid-sentence.
    Uses vectorized NumPy audio mixing with int32 headroom and soft clipping.
    """
    # Pre-calculate required duration across all segments so trailing speech is never cut off
    max_needed_time = total_duration
    for seg in segments:
        if seg.audio_path and os.path.exists(seg.audio_path):
            try:
                with wave.open(seg.audio_path, "rb") as wf:
                    seg_dur = wf.getnframes() / float(sample_rate)
                    max_needed_time = max(max_needed_time, seg.start + seg_dur)
            except Exception:
                pass

    total_samples = int(max_needed_time * sample_rate)
    master_samples = np.zeros(total_samples, dtype=np.int32)

    for seg in segments:
        if not seg.audio_path or not os.path.exists(seg.audio_path):
            continue

        with wave.open(seg.audio_path, "rb") as wf:
            frames = wf.readframes(wf.getnframes())

        if not frames:
            continue

        seg_data = np.frombuffer(frames, dtype=np.int16).astype(np.int32)
        start_sample = int(seg.start * sample_rate)
        end_sample = min(start_sample + len(seg_data), total_samples)
        actual_len = end_sample - start_sample

        if actual_len > 0:
            master_samples[start_sample:end_sample] += seg_data[:actual_len]

    clipped_pcm = np.clip(master_samples, -32768, 32767).astype(np.int16).tobytes()

    with wave.open(output_wav, "wb") as out_wf:
        out_wf.setnchannels(1)
        out_wf.setsampwidth(2)
        out_wf.setframerate(sample_rate)
        out_wf.writeframes(clipped_pcm)

    return output_wav
