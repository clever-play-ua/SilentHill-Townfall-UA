"""
009_transcribe_whisper.py
--------------------------
Batch-transcribes a folder of numbered WAV files (e.g. NN_SampleName.wav,
as produced by 006/008/vgmstream extraction) into ONE text document,
matching the format used across this user's fan-localization projects:

    ===== 01_SomeSample.wav =====
    <transcribed text>

    ===== 02_AnotherSample.wav =====
    <transcribed text>

**Writes incrementally** - one file recognized, immediately appended to
the output doc and flushed to disk, before starting the next. If the
process is interrupted (or one file hangs and gets killed), everything
already transcribed is safely on disk, not lost.

**Anti-hang settings, from OpenAI Whisper's own documented failure mode**
(the reference implementation is known to fall into a repetition loop on
ambiguous/non-speech audio - see openai/whisper discussions #192, #679,
#29 - confirmed hit in this project 2026-09-25 on both SFX/MX content
AND on some dialogue with screaming/non-verbal segments):
- `temperature=0.0` (single fixed pass, not the default 6-step fallback
  ladder that retries at 0/0.2/0.4/0.6/0.8/1.0 - the ladder is what turns
  one bad segment into 6x the worst-case time)
- `condition_on_previous_text=False` (stops one bad window's hallucinated
  text from poisoning every subsequent window)
- `no_speech_threshold=0.4` (down from the 0.6 default - fewer wasted
  decode attempts on near-silent segments)
- `compression_ratio_threshold=2.0` (down from the 2.4 default - flags a
  degenerating/repetitive segment earlier)

**Belt-and-suspenders hard timeout on top of all that** - even with every
documented mitigation applied, a pathological segment can still take a
very long time (confirmed 2026-09-25). Each file runs in its own
subprocess with a real wall-clock budget; if it's exceeded, the process
is forcibly killed and the file gets a placeholder line instead of
blocking the whole batch.

Usage:
    python 009_transcribe_whisper.py --wav-dir <folder of NN_Name.wav files> --out transcript.txt --model small --timeout 120
"""
import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# Windows consoles/redirected-output pipes default to the system codepage
# (e.g. cp1251), which can't encode Japanese/other non-Latin transcribed
# text - confirmed 2026-09-25 this crashed the whole batch on a plain
# print() of Japanese text, not just the worker subprocess (which gets
# its own fix via PYTHONIOENCODING in transcribe_one below). Reconfiguring
# here, not just via env var, so this holds regardless of how the script
# is launched.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
WORKER_SCRIPT = HERE / "_whisper_worker.py"

_ENTRY_RE = re.compile(r"^===== (.+) =====\n(.*?)(?=\n===== |\Z)", re.S | re.M)


def already_done(out_path: Path) -> set[str]:
    """Resume support: parses an existing output doc's entries and
    returns the names that got a REAL result - not [FAILED.../[TIMEOUT...]
    placeholders, which get retried on rerun (confirmed needed 2026-09-25:
    a whole JP run's worth of entries failed from a stdout-encoding bug,
    and those must not be treated as 'done')."""
    if not out_path.exists():
        return set()
    text = out_path.read_text(encoding="utf-8")
    done = set()
    for name, body in _ENTRY_RE.findall(text):
        body = body.strip()
        if body.startswith("[FAILED") or body.startswith("[TIMEOUT"):
            continue
        done.add(name)
    return done


def transcribe_one(wav_path: str, model_name: str, language: str, timeout_s: int) -> str:
    """Runs the actual transcription in a genuinely separate OS process
    (subprocess.Popen, not multiprocessing.Process) - confirmed 2026-09-25
    that multiprocessing.Process.join(timeout) does NOT reliably return on
    time on this Windows setup when the child is stuck in Whisper's
    documented repetition-loop failure mode (see module docstring)."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(WORKER_SCRIPT), wav_path, model_name, language],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout_s)
        text = stdout.strip()
        if text:
            return text
        if proc.returncode != 0:
            return f"[FAILED - worker exited {proc.returncode}: {stderr.strip()[-200:]}]"
        return "[no speech detected]"
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return "[TIMEOUT - decoding took too long, likely non-speech/degenerate audio - needs manual check]"


def run(wav_dir: Path, out_path: Path, model_name: str, language: str, timeout_s: int) -> None:
    wavs = sorted(wav_dir.glob("*.wav"))
    if not wavs:
        raise FileNotFoundError(f"No .wav files found in {wav_dir}")

    skip = already_done(out_path)
    todo = [w for w in wavs if w.name not in skip]
    print(f"Found {len(wavs)} file(s), {len(skip)} already done, {len(todo)} left. Writing to {out_path}", flush=True)

    if out_path.exists():
        # Drop FAILED/TIMEOUT placeholder entries before appending fresh
        # results, so a retried file doesn't end up duplicated in the doc.
        text = out_path.read_text(encoding="utf-8")
        kept = []
        for name, body in _ENTRY_RE.findall(text):
            if name in skip:
                kept.append(f"===== {name} =====\n{body.strip()}\n\n")
        out_path.write_text("".join(kept), encoding="utf-8")

    with open(out_path, "a", encoding="utf-8") as f:
        for wav in todo:
            t0 = time.time()
            print(f"--- {wav.name} ---", flush=True)
            try:
                text = transcribe_one(str(wav), model_name, language, timeout_s)
            except Exception as exc:
                # Never let one file's unexpected error kill the whole
                # batch - user explicitly wants "if whisper falls over,
                # pick it back up and keep going, everything done when
                # I return" (2026-09-25). Each file is already isolated
                # in its own subprocess, so this only catches orchestrator-
                # level issues (e.g. disk/IO), not whisper's own crashes.
                text = f"[FAILED - unexpected error in orchestrator: {exc}]"
            elapsed = time.time() - t0
            print(f"  ({elapsed:.1f}s) {text[:100]!r}", flush=True)

            f.write(f"===== {wav.name} =====\n")
            f.write(text + "\n\n")
            f.flush()

    print(f"[ OK ] {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wav-dir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--model", default="small", help="Whisper model size (default: small)")
    parser.add_argument("--language", default="en", help="Force language (default: en) - use 'ja' for Japanese audio, don't rely on auto-detect")
    parser.add_argument("--timeout", type=int, default=120, help="Hard per-file timeout in seconds (default 120)")
    args = parser.parse_args()
    run(args.wav_dir, args.out, args.model, args.language, args.timeout)
