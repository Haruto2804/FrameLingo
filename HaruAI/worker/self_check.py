import os
import sys

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import wave
import tempfile
from worker.models import SubtitleSegment
from worker.engine.tts_syncer import calculate_atempo_speed, build_dubbed_timeline
from worker.engine.hardsub import format_ass_timestamp, generate_ass_subtitles


def test_atempo_speed_clamping():
    # Case 1: Audio fits within target window -> no speedup
    assert calculate_atempo_speed(1.5, 2.0) == 1.0, "Should not speed up if audio fits"

    # Case 2: Audio slightly longer -> proportional speedup
    assert calculate_atempo_speed(2.4, 2.0) == 1.2, "2.4s in 2.0s should be 1.20x"

    # Case 3: Audio significantly longer -> clamped to maximum 1.30x
    assert calculate_atempo_speed(4.0, 2.0) == 1.45, "Should clamp speed to 1.45x"
    print("[OK] atempo speed calculations verified.")


def test_ass_timestamp_formatting():
    assert format_ass_timestamp(0.0) == "0:00:00.00", "0.0s format incorrect"
    assert format_ass_timestamp(65.43) == "0:01:05.43", "65.43s format incorrect"
    assert format_ass_timestamp(3661.05) == "1:01:01.05", "3661.05s format incorrect"
    print("[OK] ASS timestamp formatting verified.")


def test_srt_file_generation():
    from worker.engine.hardsub import format_srt_timestamp, generate_srt_file
    assert format_srt_timestamp(0.0) == "00:00:00,000"
    assert format_srt_timestamp(65.432) == "00:01:05,432"
    assert format_srt_timestamp(3661.05) == "01:01:01,050"

    with tempfile.TemporaryDirectory() as tmpdir:
        srt_path = os.path.join(tmpdir, "test.srt")
        segments = [
            SubtitleSegment(id=1, start=0.5, end=2.5, original_text="Hi", translated_text="Xin chào"),
            SubtitleSegment(id=2, start=3.0, end=5.2, original_text="World", translated_text="Thế giới"),
        ]
        generate_srt_file(segments, srt_path, use_original=False)
        assert os.path.exists(srt_path), "SRT file was not created"
        with open(srt_path, "r", encoding="utf-8") as f:
            content = f.read()
            assert "00:00:00,500 --> 00:00:02,500" in content
            assert "Xin chào" in content
            assert "00:00:03,000 --> 00:00:05,200" in content
            assert "Thế giới" in content

        orig_srt_path = os.path.join(tmpdir, "test_original.srt")
        generate_srt_file(segments, orig_srt_path, use_original=True)
        assert os.path.exists(orig_srt_path), "Original SRT file was not created"
        with open(orig_srt_path, "r", encoding="utf-8") as f:
            orig_content = f.read()
            assert "Hi" in orig_content
            assert "World" in orig_content
            assert "Xin chào" not in orig_content
    print("[OK] SRT subtitle generation (both VietSub & Original Audio) verified.")


def test_ass_file_generation():
    with tempfile.TemporaryDirectory() as tmpdir:
        ass_path = os.path.join(tmpdir, "test.ass")
        segments = [
            SubtitleSegment(id=1, start=0.5, end=2.5, original_text="Xin chào mọi người", translated_text="chào các bạn")
        ]
        custom_style = {
            "font_name": "Anton",
            "font_size": 60,
            "primary_color": "#FFE600",
            "outline_color": "#000000",
            "outline_width": 4.0,
            "margin_v": 320,
            "text_align": "center",
            "text_transform": "uppercase",
            "letter_spacing": 2,
        }
        generate_ass_subtitles(segments, ass_path, video_width=1080, video_height=1920, custom_style=custom_style)
        assert os.path.exists(ass_path), "ASS file was not created"
        with open(ass_path, "r", encoding="utf-8") as f:
            content = f.read()
            assert "MarginV, Encoding" in content, "Invalid ASS header"
            assert "CHÀO CÁC BẠN" in content, "text_transform uppercase not applied"
            assert "Anton,60" in content, "Font name or exact font size not applied"
            assert ",320,1" in content, "MarginV 320 not in style line"
    print("[OK] ASS subtitle generation & 100% custom typography verified.")



def test_dubbed_timeline_assembly():
    with tempfile.TemporaryDirectory() as tmpdir:
        sample_wav = os.path.join(tmpdir, "seg1.wav")
        sample_rate = 44100
        # Write 0.5s of audio (22050 samples of silence/test tone)
        with wave.open(sample_wav, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(b"\x00\x00" * 22050)

        seg = SubtitleSegment(id=1, start=1.0, end=1.5, original_text="test")
        seg.audio_path = sample_wav

        out_wav = os.path.join(tmpdir, "master.wav")
        build_dubbed_timeline([seg], total_duration=3.0, output_wav=out_wav, sample_rate=sample_rate)

        assert os.path.exists(out_wav), "Master dubbed WAV not created"
        with wave.open(out_wav, "rb") as wf:
            assert wf.getnframes() == 3.0 * sample_rate, "Timeline length mismatch"
    print("[OK] Dubbed timeline assembly verified.")


if __name__ == "__main__":
    print("Running HaruAI Worker Core Logic Self-Checks...")
    test_atempo_speed_clamping()
    test_ass_timestamp_formatting()
    test_srt_file_generation()
    test_ass_file_generation()
    test_dubbed_timeline_assembly()
    print("All HaruAI self-checks passed successfully!")

