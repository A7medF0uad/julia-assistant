import time
import unittest
from unittest.mock import patch

import assistant as a


class FakeVoice:
    def __init__(self, *args, **kwargs):
        pass

    async def stream(self):
        yield {"type": "audio", "data": b"abc"}
        yield {"type": "WordBoundary"}


class Streaming(unittest.TestCase):
    def setUp(self):
        a._speech_stops = a.stop_count
        a._edge_down_until = 0.0
        patch.object(a, "find_player", return_value=("cat",)).start()
        self.addCleanup(patch.stopall)

    def test_audio_is_streamed_to_the_player(self):
        with patch.object(a, "edge_tts") as edge:
            edge.Communicate = FakeVoice
            self.assertTrue(a.neural_speak("hi"))

    def test_failure_is_not_retried_at_once(self):
        with patch.object(a, "edge_tts") as edge:
            edge.Communicate.side_effect = OSError("offline")
            self.assertFalse(a.neural_speak("hi"))
            self.assertFalse(a.neural_speak("hi"))
        self.assertEqual(edge.Communicate.call_count, 1)
        self.assertGreater(a._edge_down_until, time.monotonic())


if __name__ == "__main__":
    unittest.main()
