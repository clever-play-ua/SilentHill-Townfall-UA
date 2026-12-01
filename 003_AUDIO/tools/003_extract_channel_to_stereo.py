"""
003_extract_channel_to_stereo.py
------------------------------
Takes a multichannel WAV (e.g. an 8-channel FModel export of a
Cinematics-style stem where only one channel actually carries signal -
see 004_build_multichannel_wav.py's docstring for why that layout exists) and
pulls one channel out into a normal, guaranteed-to-play-correctly stereo
WAV (same signal duplicated to both L and R).

Why this exists: handing someone a raw 8-channel WAV to "just listen to
it" is unreliable - depending on the player/hardware, an 8-channel file
with signal only in channel index 1 can come out silent, in one ear only,
or routed somewhere unexpected, depending on how that player maps
channels 3-8 (5.1/7.1 conventions vary). This flattens it to plain
stereo so there's no ambiguity when doing an actual listening test.

Pair with 002_detect_channel_slot.py to find which --channel to pass -
don't guess.

Usage:
    python 003_extract_channel_to_stereo.py --source original_8ch_export.wav --out listenable.wav --channel 1
"""
import argparse
from array import array
from pathlib import Path

from log import main_entrypoint
from wav_utils import read_pcm16, write_pcm16, deinterleave_channel


def extract_channel_to_stereo(source_path: Path, out_path: Path, channel: int) -> None:
    """Reads `source_path` (any 16-bit PCM WAV with `channel` as a valid
    zero-based channel index), duplicates that one channel's signal to
    both L and R, and writes a normal 2-channel WAV to `out_path`.
    Raises ValueError with a specific message for the input problems seen
    in practice: missing file, wrong bit depth, out-of-range channel."""
    wav = read_pcm16(source_path)
    live = deinterleave_channel(wav.samples, wav.channels, channel)

    out = array("h", [0]) * (wav.n_frames * 2)
    for i in range(wav.n_frames):
        out[i * 2] = live[i]
        out[i * 2 + 1] = live[i]

    write_pcm16(out_path, out, 2, wav.rate)
    print(f"[ OK ] {out_path}  (channel {channel} of {wav.channels} -> plain stereo, {wav.n_frames} frames @ {wav.rate}Hz)")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", required=True, type=Path, help="Multichannel 16-bit PCM WAV to pull a channel out of")
    parser.add_argument("--out", required=True, type=Path, help="Where to write the plain stereo output WAV")
    parser.add_argument("--channel", type=int, required=True, help="Zero-based channel index to extract (use 002_detect_channel_slot.py to find it, don't guess)")
    args = parser.parse_args()
    extract_channel_to_stereo(args.source, args.out, args.channel)


if __name__ == "__main__":
    main()
