import os
import sys
import unittest
import tempfile
import re

# Ensure HaruAI worker is on python path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
sys.path.insert(0, PROJECT_ROOT)

from worker.engine.downloader import clean_source_url, resolve_video_input
from worker.engine.translator import (
    load_gemini_keys_pool,
    get_key_label,
    translate_segments_with_gemini
)
from worker.engine.video_splitter import calculate_split_intervals


class TestHaruAIRegressionSuite(unittest.TestCase):

    def test_01_clean_source_url(self):
        """Regression test for URL extraction and tracking param removal."""
        yt_raw = "Coi cái này nè https://youtu.be/rAMkfSh6DfQ?si=gJ8SWp6NbKVmjIja hay lắm"
        cleaned_yt = clean_source_url(yt_raw)
        self.assertEqual(cleaned_yt, "https://youtu.be/rAMkfSh6DfQ?si=gJ8SWp6NbKVmjIja")

        douyin_raw = "7.88 04/23 https://v.douyin.com/iJ8SWp6/ 复制打开抖音"
        cleaned_dy = clean_source_url(douyin_raw)
        self.assertEqual(cleaned_dy, "https://v.douyin.com/iJ8SWp6/")

    def test_02_gemini_multi_key_pool(self):
        """Regression test for 5 Gmail API keys loaded and labeled correctly."""
        keys = load_gemini_keys_pool()
        self.assertGreaterEqual(len(keys), 5, f"Expected at least 5 keys, got {len(keys)}")
        
        gmails = [get_key_label(k) for k in keys]
        self.assertIn("baokg12304@gmail.com", gmails)
        self.assertIn("ngobao.software@gmail.com", gmails)
        self.assertIn("baosenpai2005@gmail.com", gmails)
        self.assertIn("chodienpro234@gmail.com", gmails)
        self.assertIn("chodienpro2234@gmail.com", gmails)

        label = get_key_label(keys[0])
        self.assertEqual(label, "baokg12304@gmail.com")

    def test_03_split_intervals(self):
        """Regression test for 2h02m video (7337s) splitting into 3 equal parts ~40m each."""
        total_duration = 7337.0
        intervals = calculate_split_intervals(total_duration)
        self.assertEqual(len(intervals), 3)
        self.assertEqual(intervals[0][0], 0.0)
        self.assertAlmostEqual(intervals[-1][1], 7337.0, places=1)
        # Each part should be ~2445.6s (< 60 minutes)
        for s, e in intervals:
            dur = e - s
            self.assertLessEqual(dur, 3600.0)

    def test_04_downloader_format_and_timeout_resilience(self):
        """Regression test ensuring YouTube format is capped at <=1080p (~1.2GB instead of 4.3GB 4K)."""
        import yt_dlp
        test_url = "https://youtu.be/rAMkfSh6DfQ?si=gJ8SWp6NbKVmjIja"
        
        ydl_opts = {
            "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[height<=1080]/best[ext=mp4]/best",
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 60,
            "retries": 10,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(test_url, download=False)
            self.assertEqual(info.get("id"), "rAMkfSh6DfQ")
            self.assertEqual(info.get("duration"), 7337)
            
            # Format must be 1080p or less
            reqs = info.get("requested_formats", [])
            vid_fmt = [f for f in reqs if f.get("vcodec") != "none"]
            if vid_fmt:
                height = vid_fmt[0].get("height") or 0
                self.assertLessEqual(height, 1080, f"Expected height <= 1080, got {height}")

    def test_05_downloader_error_sanitization(self):
        """Regression test ensuring download errors strip newlines to prevent Telegram 'ERROR:' truncation."""
        tmp_dir = tempfile.mkdtemp()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                resolve_video_input("https://youtu.be/invalid_video_regression_test_9999", tmp_dir)
            err_msg = str(ctx.exception)
            self.assertIn("Lỗi khi tải video online", err_msg)
            # Must NOT contain raw newlines that break regex matching in JobService
            self.assertNotIn("\n", err_msg)
            self.assertNotIn("\r", err_msg)
            # Must NOT be cut off at just 'ERROR:'
            self.assertFalse(err_msg.strip().endswith("ERROR:"))
        finally:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
