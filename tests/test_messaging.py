import unittest
from unittest.mock import patch

import assistant as a
import julia as j
import messaging


class Messages(unittest.TestCase):
    def setUp(self):
        patch.object(a, "speak").start()
        patch.object(j.media, "playing", return_value=False).start()
        patch.object(j.phone, "contacts", return_value=[("Amro", "01012345678")]).start()
        self.draft = patch.object(messaging, "open_draft", return_value=True).start()
        self.send = patch.object(messaging, "press_send", return_value=None).start()
        self.addCleanup(patch.stopall)
        self.bot = j.Julia()

    def test_link(self):
        self.assertEqual(messaging.link("01012345678", "see you & bye"),
                         "whatsapp://send?phone=201012345678&text=see%20you%20%26%20bye")

    def test_draft_is_only_sent_with_her_name(self):
        self.bot.handle("voice", "Julia send a WhatsApp message to Amro saying I'm on my way.")
        self.assertEqual(self.draft.call_args.args[:2], ("01012345678", "I'm on my way."))
        self.bot.handle("voice", "send")
        self.send.assert_not_called()
        self.bot.handle("voice", "Julia send")
        self.send.assert_called_once_with()
        self.bot.handle("voice", "Julia send")
        self.send.assert_called_once_with()


class Live(unittest.TestCase):
    def test_microphone_copy_and_loudness(self):
        class Stream:
            def read(self, size):
                return (3000).to_bytes(2, "little", signed=True) * size

            def close(self):
                return "closed"

        tee = a.Tee(Stream())
        tee.read(10)
        self.assertEqual(len(tee.chunks), 0)
        tee.start()
        tee.read(10)
        self.assertTrue(a.loud(tee.chunks[0], 300))
        self.assertFalse(a.loud(bytes(20), 300))
        self.assertEqual(tee.close(), "closed")


if __name__ == "__main__":
    unittest.main()
