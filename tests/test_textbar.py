import io
import unittest
from unittest.mock import patch

import assistant as a
import julia as j


class Bar:
    def __init__(self, *lines):
        self.stdin, self.returncode = io.StringIO(), 0
        self.stdout = io.StringIO("".join(line + "\n" for line in lines))
        self.stdin.close = lambda: None

    def wait(self, timeout=None):
        return 0


class TextMode(unittest.TestCase):
    def test_stays_open_until_the_bar_closes(self):
        bot, bar = j.Julia(), Bar("open firefox", "open btop")
        with (patch.object(a, "speak"), patch.object(a, "open_app") as opened,
              patch.object(j.media, "playing", return_value=False),
              patch.object(j.time, "sleep"), patch.object(j, "open_textbar", return_value=bar)):
            self.assertTrue(bot.handle("voice", "Julia text mode."))
        self.assertEqual([c.args[0] for c in opened.call_args_list], ["firefox", "btop"])
        self.assertEqual(bar.stdin.getvalue(), "show\nshow\n")


if __name__ == "__main__":
    unittest.main()
