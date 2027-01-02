import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import assistant as a
import julia as j
import skills


class Skills(unittest.TestCase):
    def setUp(self):
        patch.object(a, "speak").start()
        patch.object(j.media, "playing", return_value=False).start()
        self.addCleanup(patch.stopall)
        self.bot = j.Julia()

    def test_pause_and_wake(self):
        with patch.object(a, "open_app") as opened:
            self.bot.handle("voice", "Julia pause julia for 2 minutes")
            self.bot.handle("voice", "open firefox")
            opened.assert_not_called()
            self.bot.handle("voice", "Julia wake up")
        self.assertFalse(skills.paused())

    def test_routing(self):
        with (patch.object(skills, "on_selection") as ai,
              patch.object(skills, "dispatch", return_value=True) as dispatch):
            self.bot.handle("voice", "Julia summarize this")
            self.bot.handle("voice", "Julia go to workspace 3")
        ai.assert_called_once()
        self.assertEqual(dispatch.call_args.args[1:], ("workspace", "3"))

    def test_daily_log(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(skills, "LOG_DIR", Path(folder)):
            self.bot.handle("keyboard", "daily log finished the report")
            self.assertIn("finished the report", next(Path(folder).iterdir()).read_text())


if __name__ == "__main__":
    unittest.main()
