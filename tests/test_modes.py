import unittest
from unittest.mock import patch

import assistant as a
import julia as j
import modes


class Modes(unittest.TestCase):
    def setUp(self):
        patch.object(a, "speak").start()
        patch.object(j.media, "playing", return_value=False).start()
        self.run = patch.object(modes, "_run", return_value="Volume: 0.80").start()
        self.addCleanup(patch.stopall)
        self.addCleanup(setattr, modes, "_current", "")
        self.bot = j.Julia()

    def test_meeting_mode_needs_name_until_ended(self):
        with patch.object(a, "open_app") as opened:
            self.bot.handle("voice", "Julia meeting mode")
            self.bot.handle("voice", "open firefox")
            opened.assert_not_called()
            self.assertTrue(modes.neural_speak("hi"))
            self.bot.handle("voice", "Julia end mode")
            self.bot.handle("voice", "open firefox")
        opened.assert_called_once()

    def test_night_mode_restores_volume(self):
        self.bot.handle("keyboard", "night mode")
        self.bot.handle("keyboard", "end mode")
        self.assertEqual(self.run.call_args_list[-1].args,
                         ("wpctl", "set-volume", modes.SINK, "0.80"))


if __name__ == "__main__":
    unittest.main()
