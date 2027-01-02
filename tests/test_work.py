import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import assistant as a
import modes
import work


class Work(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        patch.object(a, "speak").start()
        patch.object(a, "open_app").start()
        patch.object(modes, "_run", return_value="").start()
        patch.object(work, "ENGAGEMENTS", self.dir / "pt").start()
        patch.dict(os.environ, {}).start()
        os.environ.pop("JULIA_STT", None)
        self.addCleanup(patch.stopall)

    def test_pentest_mode_keeps_speech_local_until_ended(self):
        modes.handle("pentest mode")
        self.assertEqual(os.environ["JULIA_STT"], "offline")
        modes.handle("end mode")
        self.assertNotIn("JULIA_STT", os.environ)

    def test_engagement_and_finding(self):
        modes.handle("new engagement home lab")
        modes.handle("finding Default password on router")
        self.assertIn("Default password", (self.dir / "pt/home-lab/findings.md").read_text())

    def test_describe_counts_missing(self):
        data = self.dir / "a.csv"
        data.write_text("x,y\n1,\n2,3\n")
        self.assertIn("2 rows, 2 columns. Missing values: y 1", work.describe(data))


if __name__ == "__main__":
    unittest.main()
