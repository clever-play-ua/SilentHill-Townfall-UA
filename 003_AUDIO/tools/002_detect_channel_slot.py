"""
002_detect_channel_slot.py
------------------------
Fast per-channel RMS/peak scan of a decoded PCM WAV, to find which
channel(s) actually carry signal before splicing a replacement into a
multichannel FMOD sample.

Why this exists: some FMOD cinematic dialogue stems aren't real
stereo/surround mixes - they're a mono line sitting in one fixed channel
slot of an N-channel container, everything else silent (confirmed for
Cinematics_EN.bank's IntroFlyover_71_DX and WakeUp_71_DX: 8 channels,
signal only in index 2 - verified directly against the vanilla originals
2026-10-07, see 003_AUDIO/README.md). The FSB5 sample table's own
"channels" field is unreliable for this -
it reported "2" for that sample regardless. The only way to know the real
layout is to decode the sample to PCM and look at each channel's actual
energy. This used to be a one-off manual script written by hand each
time; this is the reusable, fast version of it.

Speed: uses `audioop.rms` (C-implemented) per de-interleaved channel
instead of a Python-level sample loop - a multi-minute 8-channel file
scans in well under a second.

Input must be a decoded PCM WAV (e.g. FModel's audio export/player
"save" output, or 001_decode_sample_to_ogg.py + ffmpeg), NOT the compressed
.bank/.fsb/.ogg directly.

Usage:
    python 002_detect_channel_slot.py --wav IntroFlyover_71_DX_EN.wav
    python 002_detect_channel_slot.py --wav some_dialogue_line.wav --threshold 100
"""
import argparse
import audioop
from array import array
from pathlib import Path

from log import main_entrypoint
from wav_utils import read_pcm16


def per_channel_rms_peak(samples: array, channels: int, sampwidth: int = 2) -> list[tuple[int, int]]:
    """De-interleaves `samples` into `channels` streams and returns a
    list of (rms, peak) per channel, in channel order. Fast: de-interleave
    via array slicing (C-implemented), RMS/peak via `audioop` (C-implemented) -
    no per-sample Python loop.
    """
    if len(samples) % channels != 0:
        raise ValueError(
            f"Sample count ({len(samples)}) isn't evenly divisible by channel count ({channels}) - "
            f"the WAV's declared channel count is probably wrong for this file."
        )
    results = []
    for c in range(channels):
        chan_bytes = samples[c::channels].tobytes()
        rms = audioop.rms(chan_bytes, sampwidth)
        peak = audioop.max(chan_bytes, sampwidth)
        results.append((rms, peak))
    return results


def detect(wav_path: Path, threshold: int) -> dict:
    """Runs the full detection and returns a result dict:
    {"channels": int, "rate": int, "per_channel": [(rms, peak), ...], "live_slots": [int, ...]}
    `live_slots` are channel indices whose RMS is >= threshold.
    """
    wav = read_pcm16(wav_path)
    per_channel = per_channel_rms_peak(wav.samples, wav.channels)
    live_slots = [i for i, (rms, _peak) in enumerate(per_channel) if rms >= threshold]
    return {"channels": wav.channels, "rate": wav.rate, "frames": wav.n_frames,
            "per_channel": per_channel, "live_slots": live_slots}


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wav", required=True, type=Path, help="Decoded PCM WAV to inspect (16-bit)")
    parser.add_argument("--threshold", type=int, default=50,
                         help="RMS below this is considered silence/noise-floor, not real signal (default 50, out of a 0-32767 range - generous enough to ignore lossy-codec cross-talk bleed seen in real samples, e.g. ~1-10 RMS)")
    args = parser.parse_args()

    result = detect(args.wav, args.threshold)

    print(f"{args.wav.name}: {result['channels']} channel(s), {result['rate']}Hz, {result['frames']} frames")
    print(f"{'ch':>3}  {'rms':>7}  {'peak':>7}  live?")
    for i, (rms, peak) in enumerate(result["per_channel"]):
        live = "LIVE" if i in result["live_slots"] else ""
        print(f"{i:>3}  {rms:>7}  {peak:>7}  {live}")

    if not result["live_slots"]:
        print(f"\nNo channel exceeded threshold={args.threshold} - either the whole file is silence "
              f"(wrong export?) or --threshold is too high for this file's actual level.")
    elif len(result["live_slots"]) == 1:
        slot = result["live_slots"][0]
        print(f"\nExactly one live channel: index {slot}. This matches the known "
              f"one-slot-in-N-channels pattern. Use with 004_build_multichannel_wav.py:")
        print(f"    python 004_build_multichannel_wav.py --source your_line.wav --out out.wav "
              f"--channels {result['channels']} --slot {slot}")
    else:
        print(f"\n{len(result['live_slots'])} channels are live: {result['live_slots']}. "
              f"This is NOT the simple one-slot pattern 004_build_multichannel_wav.py assumes - "
              f"this sample might be a real multichannel/surround mix. Investigate before splicing "
              f"(e.g. listen to each channel individually) rather than assuming a single slot.")


if __name__ == "__main__":
    main()
