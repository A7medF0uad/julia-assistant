"""Offline speech recognition. Runs inside the julia-voice environment.

Reads one WAV path per line and prints the recognized text as one JSON line.
Run once with --download while online to fetch the model.
"""
import json
import signal
import signal
import os
import sys
import wave

import numpy as np
from faster_whisper import WhisperModel

download = "--download" in sys.argv
model = WhisperModel(os.getenv("JULIA_WHISPER", "base.en"), device="cpu",
                     compute_type="int8", local_files_only=not download)
if download:
    print("Model ready.")
    sys.exit()

def load_wav(path: str) -> np.ndarray:
    """Read our 16 kHz mono 16-bit WAV, so faster-whisper needn't decode it with PyAV."""
    with wave.open(path, "rb") as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    return samples.astype(np.float32) / 32768.0


signal.signal(signal.SIGINT, signal.SIG_IGN)  # Julia closes us herself
signal.signal(signal.SIGINT, signal.SIG_IGN)  # Julia closes us herself
for line in sys.stdin:
    try:
        segments, _ = model.transcribe(load_wav(line.strip()), language="en", vad_filter=True,
                                       beam_size=1, initial_prompt="Julia.",
                                       condition_on_previous_text=False)
        text = " ".join(segment.text.strip() for segment in segments)
    except Exception as error:
        print(error, file=sys.stderr)
        text = ""
    print(json.dumps(text), flush=True)
