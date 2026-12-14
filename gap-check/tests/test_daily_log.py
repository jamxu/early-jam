"""手動補跑也要寫進 daily.log；排程時 stdout 已導向 daily.log，不可重複寫。"""
import io
import tempfile
import unittest
from pathlib import Path

from daily_watch import record


class FakeTty(io.StringIO):
    def isatty(self) -> bool:
        return True


class TestRecord(unittest.TestCase):
    def test_manual_run_appends_to_log_and_prints(self):
        with tempfile.TemporaryDirectory() as d:
            log, out = Path(d) / "daily.log", FakeTty()
            record("2026-11-19：標記 41 筆", log, out)
            record("重查 0 筆", log, out)
            self.assertEqual(log.read_text(encoding="utf-8"), "2026-11-19：標記 41 筆\n重查 0 筆\n")
            self.assertEqual(out.getvalue(), "2026-11-19：標記 41 筆\n重查 0 筆\n")

    def test_scheduled_run_only_prints(self):
        with tempfile.TemporaryDirectory() as d:
            log, out = Path(d) / "daily.log", io.StringIO()
            record("2026-11-23：標記 146 筆", log, out)
            self.assertFalse(log.exists())
            self.assertEqual(out.getvalue(), "2026-11-23：標記 146 筆\n")


if __name__ == "__main__":
    unittest.main()
