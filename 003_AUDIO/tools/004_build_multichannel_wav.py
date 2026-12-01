"""
004_build_multichannel_wav.py
---------------------------
Builds an N-channel PCM WAV with real audio in exactly one channel slot
and hard silence everywhere else.

Why this exists: some FMOD cinematic dialogue stems (confirmed so far:
Cinematics_EN.bank's IntroFlyover_71_DX) are not a real spatial/surround
mix - they're a plain mono line placed in one fixed channel slot of an
8-channel container, with the other 7 channels silent. The outer FSB5
table's 1-bit "channels" field reports 2 for these regardless of the
real channel count; the true layout only shows up if you decode the
sample to PCM and look at each channel's actual signal. Feeding a normal
stereo/mono file to fsbankcl for one of these samples produces something
that reparses fine but plays back as **silence** in-game, because the
target FMOD event's mixer routing is listening to a specific channel
index that your replacement never populated. See Audio_Modding_Guide.md
for the full story of how this was found (2026-09-23).

Before using this for a new sample: run 002_detect_channel_slot.py on the
*original* sample (decoded to WAV) first to find the real --channels/
--slot values - don't assume a fixed slot just because another sample
used it. **Confirmed 2026-10-07 by directly RMS-probing vgmstream decodes
of the real vanilla files**: both IntroFlyover_71_DX and WakeUp_71_DX
actually carry their real signal in channel index 2 of 8, not slot 1 -
the earlier "slot 1" default/example below was never actually verified
against the vanilla originals and silently shipped wrong-slot splices
for a while. 007_replace_dub.py's --slot default is now 2 for this
reason; this module's own default stays caller-specified since it has
no sample-name context to default from.

Usage:
    python 004_build_multichannel_wav.py --source my_ukrainian_line.wav \
        --out my_ukrainian_line_8ch.wav --channels 8 --slot 2
"""
import argparse
from array import array
from pathlib import Path

from log import main_entrypoint
from wav_utils import read_pcm16, write_pcm16, downmix_to_mono


def build_multichannel(source_path: Path, out_path: Path, channels: int, slot: int) -> None:
    """Reads a mono or stereo 16-bit PCM WAV at `source_path`, downmixes to
    mono if needed, and writes a `channels`-channel WAV to `out_path` with
    that mono signal in channel index `slot` and hard silence (0) in every
    other channel. Use `002_detect_channel_slot.py` first to find the right
    --channels/--slot values for a given target sample - don't guess.

    Raises ValueError with a specific, actionable message for every input
    problem seen in practice: missing file, bad --slot, non-WAV/corrupt
    file, unsupported bit depth, unsupported channel count.
    """
    if channels < 1:
        raise ValueError(f"--channels {channels} must be at least 1")
    if not (0 <= slot < channels):
        raise ValueError(f"--slot {slot} must be within [0, {channels}) for --channels {channels}")

    wav = read_pcm16(source_path)
    mono = downmix_to_mono(wav.samples, wav.channels)

    out = array("h", [0]) * (wav.n_frames * channels)
    for i in range(wav.n_frames):
        out[i * channels + slot] = mono[i]

    write_pcm16(out_path, out, channels, wav.rate)
    print(f"[ OK ] {out_path}  ({channels}ch, slot {slot} carries the signal, {wav.n_frames} frames @ {wav.rate}Hz)")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", required=True, type=Path, help="Mono or stereo 16-bit PCM WAV to place into the target slot")
    parser.add_argument("--out", required=True, type=Path, help="Where to write the N-channel output WAV")
    parser.add_argument("--channels", type=int, default=8, help="Total channel count of the output container (default 8, matches both confirmed Cinematics_EN.bank cases so far)")
    parser.add_argument("--slot", type=int, default=2, help="Zero-based channel index that gets the real signal (default 2 - verified 2026-10-07 against the real vanilla IntroFlyover_71_DX/WakeUp_71_DX files by RMS-probing a vgmstream decode; don't assume it holds for a new sample without checking, see module docstring)")
    args = parser.parse_args()
    build_multichannel(args.source, args.out, args.channels, args.slot)


if __name__ == "__main__":
    main()
