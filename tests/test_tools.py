import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import assistant as a
import julia as j
import tools


class Tools(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.speak = patch.object(a, "speak").start()
        patch.object(j.media, "playing", return_value=False).start()
        patch.object(tools, "TODOS", self.dir / "todo").start()
        patch.object(tools, "VOICE_NOTES", self.dir / "voice").start()
        self.addCleanup(patch.stopall)
        self.addCleanup(tools._jobs.clear)
        self.bot = j.Julia()

    def test_reminders_understand_words(self):
        self.assertEqual(tools.parse_reminder("set a timer for five minutes")[0], 300)
        self.assertEqual(tools.parse_reminder("remind me in 2 hours to sleep"),
                         (7200, "Reminder: sleep."))
        self.assertEqual(tools.parse_reminder("focus")[0], 1500)
        self.assertIsNone(tools.parse_reminder("remind me someday"))

    def test_calculator_is_safe(self):
        self.assertEqual(tools.calculate("12 times 3 plus 4"), 40)
        self.assertEqual(tools.calculate("20 percent of 50"), 10)
        for bad in ("__import__('os')", "9**9**9", "1/0", "python"):
            self.assertIsNone(tools.calculate(bad), bad)

    def test_todo_list(self):
        self.bot.handle("voice", "Julia add task study statistics")
        self.assertEqual(tools.todos(), ["study statistics"])
        self.bot.handle("voice", "Julia done task one")
        self.assertEqual(tools.todos(), [])

    def test_routing(self):
        with (patch.object(tools, "screenshot") as shot, patch.object(tools, "start_screen") as rec,
              patch.object(tools, "start_voice") as voice):
            for said in ("Julia screenshot", "Julia take a screenshot of the window",
                         "Julia record the screen with mic", "Julia take a voice note"):
                self.bot.handle("voice", said)
        self.assertEqual([c.args[0] for c in shot.call_args_list], ["screen", "window"])
        rec.assert_called_once_with(with_mic=True)
        voice.assert_called_once_with()

    def test_voice_note_records_and_ignores_commands(self):
        def spawn(cmd):
            Path(cmd[-1]).touch()
            return tools.subprocess.Popen(["sleep", "30"])

        with patch.object(tools, "_spawn", spawn), patch.object(a, "open_app") as opened:
            self.bot.handle("voice", "Julia record a voice note")
            self.bot.handle("voice", "open firefox")
            self.assertTrue(tools.recording_voice())
            self.bot.handle("voice", "stop recording")
        opened.assert_not_called()
        self.assertFalse(tools.recording_voice())
        self.assertEqual(len(list((self.dir / "voice").iterdir())), 1)

    def test_long_command_is_really_stopped(self):
        start = time.monotonic()
        with patch.object(j, "COMMAND_LIMIT", 1):
            j.run_shell_command("sleep 20; echo done")
        self.assertLess(time.monotonic() - start, 5)


if __name__ == "__main__":
    unittest.main()
