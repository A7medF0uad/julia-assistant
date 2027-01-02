import unittest
from unittest.mock import patch

import assistant as a
import julia as j
import reader


class Reading(unittest.TestCase):
    def test_routing(self):
        bot = j.Julia()
        with patch.object(j, "read_aloud") as read, patch.object(j.media, "playing", return_value=False):
            for said in ("Julia read this.", "Julia read the screen", "Julia read selection",
                         "Julia read my clipboard"):
                bot.handle("voice", said)
        self.assertEqual([c.args[0] for c in read.call_args_list],
                         ["window", "window", "selection", "clipboard"])

    def test_chunks_drop_noise_and_stay_short(self):
        parts = reader.chunks("| x\n" + "This is a sentence. " * 40)
        self.assertTrue(all(len(p) <= 250 for p in parts))
        self.assertNotIn("|", " ".join(parts))

    def test_reading_stays_local_and_can_be_stopped(self):
        seen = []

        def speak(part):
            seen.append(a.neural_speak("x"))
            a.stop_count += 1

        original = a.neural_speak
        with (patch.object(reader, "selection", return_value="One sentence here. " * 40),
              patch.object(a, "speak", side_effect=speak), patch.object(a, "set_waves")):
            j.read_aloud("selection")
        self.assertEqual(seen, [False])
        self.assertIs(a.neural_speak, original)


if __name__ == "__main__":
    unittest.main()
