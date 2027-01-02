import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import assistant as a
import extras
import personality as p


class Personality(unittest.TestCase):
    def test_only_fixed_replies_change(self):
        with patch.object(p, "mode", "rick"):
            self.assertIn(p.humanize("Done."), p.VARIATIONS["rick"]["Done."])
            self.assertEqual(p.humanize("Run ls? Say Julia confirm."), "Run ls? Say Julia confirm.")


class Extras(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patch.object(extras, "REMINDERS", Path(temp.name, "r.json")).start()
        patch.object(a, "speak").start()
        self.timer = patch.object(extras.threading, "Timer").start()
        self.addCleanup(patch.stopall)
        self.addCleanup(extras.tools._timers.clear)

    def test_reminder_is_saved_and_cancelled(self):
        extras.add_reminder(600, "Reminder: stretch.")
        saved = extras._load(extras.REMINDERS, [])
        self.assertGreater(saved[0][0], time.time())
        extras.cancel_reminders()
        self.assertEqual(extras._load(extras.REMINDERS, []), [])

    def test_routine_cannot_approve_or_run_commands(self):
        class Bot:
            ran = []

            def handle(self, source, step):
                self.ran.append(step)

        extras.run_routine(Bot(), ["open firefox", "run rm x", "yes", "Julia confirm", "send"])
        self.assertEqual(Bot.ran, ["open firefox"])


if __name__ == "__main__":
    unittest.main()
