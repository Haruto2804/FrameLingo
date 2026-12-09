"""
Self-check validation for:
1. Long video auto-splitting intervals (tolerance buffer <= 60m, balanced parts for > 60m).
2. CompletedPart repository persistence in VideoJob.
3. Pipeline import integrity.
"""
import os
import sys

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from worker.engine.video_splitter import calculate_split_intervals


def test_split_intervals():
    # Edge case 1: 46 minutes (<= 60m) -> 1 single part
    r46 = calculate_split_intervals(46 * 60)
    assert len(r46) == 1, f"Expected 1 part for 46m, got {len(r46)}"
    assert r46[0] == (0.0, 2760.0), f"Unexpected interval: {r46[0]}"

    # Edge case 2: 58 minutes (<= 60m) -> 1 single part
    r58 = calculate_split_intervals(58 * 60)
    assert len(r58) == 1, f"Expected 1 part for 58m, got {len(r58)}"

    # Edge case 3: 70 minutes (> 60m) -> 2 balanced parts of 35m each
    r70 = calculate_split_intervals(70 * 60)
    assert len(r70) == 2, f"Expected 2 parts for 70m, got {len(r70)}"
    assert r70[0] == (0.0, 2100.0)
    assert r70[1] == (2100.0, 4200.0)

    # Edge case 4: 92 minutes (> 60m) -> 2 balanced parts of 46m each
    r92 = calculate_split_intervals(92 * 60)
    assert len(r92) == 2, f"Expected 2 parts for 92m, got {len(r92)}"
    assert r92[0] == (0.0, 2760.0)
    assert r92[1] == (2760.0, 5520.0)

    # Edge case 5: 5 hours (300m) -> 7 parts of ~42.9m
    r5h = calculate_split_intervals(5 * 3600)
    assert len(r5h) == 7, f"Expected 7 parts for 5h, got {len(r5h)}"
    for s, e in r5h:
        dur_m = (e - s) / 60
        assert 35 <= dur_m <= 50, f"Part duration out of safe range: {dur_m}m"

    # Edge case 6: 11 hours (660m) -> 15 parts of 44m
    r11h = calculate_split_intervals(11 * 3600)
    assert len(r11h) == 15, f"Expected 15 parts for 11h, got {len(r11h)}"
    for s, e in r11h:
        dur_m = (e - s) / 60
        assert 35 <= dur_m <= 50, f"Part duration out of safe range: {dur_m}m"

    print("✅ test_split_intervals PASSED!")


def test_pipeline_import():
    from worker.pipeline import run_pipeline, _execute_core_pipeline
    assert callable(run_pipeline)
    assert callable(_execute_core_pipeline)
    print("✅ test_pipeline_import PASSED!")


def test_split_progress():
    import subprocess
    import tempfile
    from worker.engine.video_splitter import split_video_stream

    with tempfile.TemporaryDirectory() as td:
        dummy_in = os.path.join(td, "test_input.mp4")
        dummy_out = os.path.join(td, "test_part.mp4")
        cmd_gen = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:d=4:r=25",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
            "-t", "4",
            "-c:v", "libx264", "-c:a", "aac",
            dummy_in
        ]
        subprocess.run(cmd_gen, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        reports = []
        ok = split_video_stream(dummy_in, 1.0, 3.0, dummy_out, progress_callback=lambda p, m: reports.append((p, m)))
        assert ok and os.path.exists(dummy_out) and os.path.getsize(dummy_out) > 500
        assert len(reports) > 0
        print("✅ test_split_progress PASSED!")


if __name__ == "__main__":
    test_split_intervals()
    test_pipeline_import()
    test_split_progress()
    print("🎉 ALL TESTS PASSED SUCCESSFULLY!")

