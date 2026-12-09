"""Offline checks: ambiguous TikTok responses must never become upload success."""
import unittest
from unittest.mock import Mock

from uploaders import UploadOutcomeUnknown, _wait_for_tiktok_confirmation


class TikTokConfirmationTests(unittest.TestCase):
    def test_explicit_upload_confirmation_is_accepted(self):
        page = Mock()
        page.evaluate.return_value = "Your video was uploaded. Manage your posts"
        _wait_for_tiktok_confirmation(page, timeout=0)

    def test_existing_content_page_is_not_upload_confirmation(self):
        page = Mock()
        page.evaluate.return_value = "Manage your posts. My previous video"
        with self.assertRaises(UploadOutcomeUnknown):
            _wait_for_tiktok_confirmation(page, timeout=0)

    def test_draft_requires_draft_confirmation(self):
        page = Mock()
        page.evaluate.return_value = "Your video was uploaded"
        with self.assertRaises(UploadOutcomeUnknown):
            _wait_for_tiktok_confirmation(page, is_draft=True, timeout=0)
        page.evaluate.return_value = "Bản nháp đã được lưu"
        _wait_for_tiktok_confirmation(page, is_draft=True, timeout=0)

    def test_closed_page_leaves_outcome_unknown(self):
        page = Mock()
        page.evaluate.side_effect = RuntimeError("page closed")
        with self.assertRaises(UploadOutcomeUnknown):
            _wait_for_tiktok_confirmation(page, timeout=0)


if __name__ == "__main__":
    unittest.main()
