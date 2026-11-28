"""Tests for safe GitHub issue-report log sanitization."""

import unittest

from bridge_manager.wizard import sanitize_report_text


class ReportSanitizationTests(unittest.TestCase):
    def test_redacts_common_secret_formats(self):
        source = (
            "api_key=runtime-secret-value\n"
            "Authorization: Bearer abc.def.ghi\n"
            "token: another-secret-value\n"
            "sk-1234567890abcdefghijkl"
        )
        sanitized = sanitize_report_text(source)
        self.assertNotIn("runtime-secret-value", sanitized)
        self.assertNotIn("abc.def.ghi", sanitized)
        self.assertNotIn("another-secret-value", sanitized)
        self.assertNotIn("sk-1234567890abcdefghijkl", sanitized)
        self.assertGreaterEqual(sanitized.count("[REDACTED"), 4)


if __name__ == "__main__":
    unittest.main()
