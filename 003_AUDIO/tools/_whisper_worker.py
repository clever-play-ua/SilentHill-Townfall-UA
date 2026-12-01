"""
_whisper_worker.py
-------------------
Internal helper for 009_transcribe_whisper.py - transcribes exactly ONE
file and prints the text to stdout. Run as a genuinely separate process
(subprocess.Popen) so the parent can enforce a hard wall-clock timeout via
Popen.communicate(timeout=...) and kill() on expiry - not meant to be run
directly.
"""
import sys

import whisper

wav_path, model_name, language = sys.argv[1], sys.argv[2], sys.argv[3]
model = whisper.load_model(model_name)
result = model.transcribe(
    wav_path,
    language=language,
    temperature=0.0,
    condition_on_previous_text=False,
    no_speech_threshold=0.4,
    compression_ratio_threshold=2.0,
    fp16=False,
)
sys.stdout.write(result["text"].strip())
