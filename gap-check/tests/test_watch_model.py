import json
import unittest
from unittest import mock

import daily_watch
from gapcheck.nrdscore import score


class TestLoadModel(unittest.TestCase):
    def test_committed_model_reproduces_its_samples(self):
        """NAS 沒有訓練用的新註冊網域檔，改讀已提交的權重；分數要和匯出時一致。"""
        model = daily_watch.load_model()
        samples = json.loads(daily_watch.MODEL.read_text(encoding="utf-8"))["samples"]
        self.assertGreater(len(samples), 100)
        for domain, expected in samples:
            self.assertAlmostEqual(score(domain, model), expected, places=9, msg=domain)


class TestMainChecksIspDns(unittest.TestCase):
    @mock.patch.object(daily_watch, "fetch_nrd")
    @mock.patch.object(daily_watch, "require_isp_dns", side_effect=OSError("ISP DNS 不通"))
    def test_stops_before_download_when_isp_dns_unreachable(self, _, fetch):
        with mock.patch("sys.argv", ["daily_watch.py", "--date", "2026-11-30"]), self.assertRaises(SystemExit) as e:
            daily_watch.main()
        self.assertIn("ISP DNS 不通", str(e.exception.code))
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
