import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import assistant as a
import julia as j
import media


class Media(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        for name in ("Music/cliamp/Amr Diab/01 - Tamally Maak.mp3", "Music/cliamp/Numb.flac",
                     ".config/hypr/x.conf", "Projects/julia_assistant/a.py"):
            (home / name).parent.mkdir(parents=True, exist_ok=True)
            (home / name).touch()
        patch.object(media.Path, "home", return_value=home).start()
        patch.object(media, "MUSIC_DIR", home / "Music/cliamp").start()
        patch.object(media, "playing", return_value=False).start()
        self.addCleanup(patch.stopall)

    def test_find_songs(self):
        self.assertEqual(len(media.find_songs("music")), 2)
        self.assertEqual(media.find_songs("tamally maak")[0].name, "01 - Tamally Maak.mp3")
        self.assertEqual(media.find_songs("amr diab")[0].name, "01 - Tamally Maak.mp3")
        self.assertEqual(media.find_songs("zzzz"), [])

    def test_find_hidden_and_underscored_folders(self):
        self.assertEqual(media.find_paths("config")[0].name, ".config")
        self.assertEqual(media.find_paths("julia assistant")[0].name, "julia_assistant")

    def test_own_folders_beat_library_files(self):
        home = media.Path.home()
        for name in ("Downloads", "anaconda3/lib/download"):
            (home / name).mkdir(parents=True)
        self.assertEqual(media.find_paths("download")[0], home / "Downloads")

    def test_paused_cliamp_does_not_count_as_playing(self):
        patch.stopall()
        with (patch.object(media, "running", return_value=True),
              patch.object(media.shutil, "which", return_value="/usr/bin/cliamp"),
              patch.object(media.subprocess, "run") as run):
            run.return_value.stdout = '{"state": "paused"}'
            self.assertFalse(media.playing())
            run.return_value.stdout = '{"state": "playing"}'
            self.assertTrue(media.playing())

    def test_speed_command(self):
        with (patch.object(media.shutil, "which", return_value="/usr/bin/cliamp"),
              patch.object(media.subprocess, "run") as run):
            run.return_value.returncode = 0
            self.assertTrue(media.control(media.CONTROLS["normal speed"]))
        self.assertEqual(run.call_args.args[0], ["cliamp", "speed", "1"])

    def test_routing(self):
        bot = j.Julia()
        with (patch.object(j, "play_music") as play, patch.object(j, "open_path") as opened,
              patch.object(a, "speak")):
            bot.handle("voice", "Julia play Numb.")
            bot.handle("voice", "Julia open the config folder")
            bot.handle("voice", "Julia open hidden folder hypr")
        play.assert_called_once_with("Numb", shuffle=False)
        self.assertEqual([c.args[0] for c in opened.call_args_list], ["config", "hypr"])

    def test_lyrics_ignored_while_playing(self):
        bot = j.Julia()
        with patch.object(media, "playing", return_value=True), patch.object(j, "play_music") as play:
            bot.handle("voice", "play with my heart")
        play.assert_not_called()


if __name__ == "__main__":
    unittest.main()
