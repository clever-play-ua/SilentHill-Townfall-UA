"""
005_splice_single_sample.py
-------------------------
Replaces exactly one named sample inside an FMOD .bank file with a
freshly-encoded replacement, leaving every other sample (and every other
SND/FSB5 block in the bank) byte-for-byte untouched. This is the
confirmed-working (2026-09-23, live in-game) technique for splicing a
single dubbed line into a bank without needing to touch/rebuild the whole
file. See 003_AUDIO/README.md "CONFIRMED" section for why this specific
approach (whole-entry replacement from a real fsbankcl encode, not
in-place field patching) is what actually survives FMOD's native loader.

What this script does NOT do: it does not deploy the result into the
game. It only writes the new .bank to --out. Deploying is a plain file
copy to the game's Content/FMOD/Banks/Desktop/<name>.bank, same filename
- pak delivery is confirmed structurally impossible for FMOD banks (see
README), so this is always a direct loose-file replacement. Always keep
a backup of the original bank before overwriting it in the game folder.

**Do NOT call this script twice in a row to splice two different samples
into the same bank, even with a fresh --out each time, if both samples
live in the same SND/FSB5 block** (e.g. both in Cinematics_EN.bank's
176-sample block). Confirmed 2026-10-07: two sequential single-sample
splices into the same block - in EITHER order - leave whichever sample's
absolute position ends up different from its vanilla original decoding
via vgmstream as silent/wrong-channel, even though its bytes are
provably correct. For more than one sample, use
`007_replace_dub.py --also-sample`/`--also-wav` (production entry point,
wraps this script's `encode_to_fsb()` but splices all targets in one
atomic `bank_fsb5.replace_multiple_samples_whole_entry()` call) or call
that function directly - never loop this module's `splice()`. See
003_AUDIO/README.md "Current status" for the full story.

Requires fsbankcl.exe (FMOD Engine SDK's official command-line encoder -
download the "FMOD Engine" package from fmod.com, it ships in
bin\\fsbankcl.exe). Point --fsbankcl at it, or edit DEFAULT_FSBANKCL
below once for your machine.

If the target sample turns out to need a specific multichannel slot
layout (some Cinematics_EN.bank stems do - see 004_build_multichannel_wav.py
docstring), pre-process your source WAV with that script first and pass
its output as --source-wav here.

Usage:
    python 005_splice_single_sample.py \\
        --bank "C:\\...\\Content\\FMOD\\Banks\\Desktop\\Cinematics_EN.bank" \\
        --target-sample IntroFlyover_71_DX \\
        --source-wav my_ukrainian_line_8ch.wav \\
        --out spliced_Cinematics_EN.bank
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import bank_fsb5
from log import main_entrypoint

DEFAULT_FSBANKCL = Path(r"C:\Program Files (x86)\FMOD SoundSystem\FMOD Studio API Windows\bin\fsbankcl.exe")


def encode_to_fsb(fsbankcl_exe: Path, source_wav: Path, out_fsb: Path, quality: int) -> None:
    """Runs fsbankcl.exe on a single WAV to produce a single-sample FSB5
    file at `out_fsb` (same settings used for every splice in this
    project: Vorbis, -no_loop, -write_peak_volume). Raises RuntimeError
    with fsbankcl's own stderr included if the encode fails, or if it
    exits 0 but somehow doesn't produce the expected output file."""
    cmd = [str(fsbankcl_exe), "-format", "vorbis", "-quality", str(quality),
           "-no_loop", "-write_peak_volume", "-o", str(out_fsb), str(source_wav)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    print(result.stdout)
    if result.returncode != 0:
        raise RuntimeError(
            f"fsbankcl failed (exit {result.returncode}) encoding {source_wav}:\n{result.stderr}"
        )
    if not out_fsb.exists():
        raise RuntimeError(
            f"fsbankcl exited 0 (success) but {out_fsb} doesn't exist - unexpected, check its stdout above."
        )


def splice(bank_path: Path, target_sample: str, source_wav: Path, out_bank: Path,
           fsbankcl_exe: Path, quality: int,
           expected_channels: int | None = None, expected_slot: int | None = None) -> None:
    """Full pipeline: encode `source_wav` via fsbankcl, locate
    `target_sample` inside `bank_path`, splice it in as a whole-entry
    replacement, verify the result (reparse + byte-identity check on
    every untouched sample), and write the spliced bank to `out_bank`.
    Does not touch `bank_path` itself or deploy anything into the game -
    see the module docstring for the manual deploy step.

    Propagates whatever specific error each stage raises (fsbankcl
    failure from encode_to_fsb, "sample not found" from
    bank_fsb5.find_sample, structural mismatches from
    bank_fsb5.replace_sample_whole_entry/verify_splice) rather than
    wrapping them - each of those already has a clear, specific message.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_fsb = Path(tmpdir) / "replacement.fsb"
        print(f"[1/4] Encoding {source_wav.name} via fsbankcl (quality={quality})...")
        encode_to_fsb(fsbankcl_exe, source_wav, tmp_fsb, quality)
        new_fsb_bytes = tmp_fsb.read_bytes()

        print(f"[2/4] Locating {target_sample!r} inside {bank_path.name}...")
        bank_bytes, block, target_idx = bank_fsb5.find_sample(str(bank_path), target_sample)
        original_sample = block.fsb.samples[target_idx]
        print(f"       found at index {target_idx} (orig: {original_sample.channels}ch-field, "
              f"{original_sample.frequency}Hz, {original_sample.samples} samples, "
              f"{len(original_sample.data)} bytes compressed)")

        print("[3/5] Splicing (whole-entry replacement, resize-capable)...")
        new_bank_bytes = bank_fsb5.replace_sample_whole_entry(bytearray(bank_bytes), block, target_idx, new_fsb_bytes)

        print("[4/5] Patching the SoundDataInfo offset/length table (LIST chunk)...")
        new_bank_bytes = bank_fsb5.fix_sound_data_info(bank_bytes, new_bank_bytes)

        print("[5/5] Verifying (reparse + byte-identity check + vgmstream can actually open it)...")
        import fsb5 as fsb5_lib
        new_sample_data = fsb5_lib.FSB5(new_fsb_bytes).samples[0].data
        bank_fsb5.verify_splice(new_bank_bytes, bank_bytes, target_idx, new_sample_data)
        print("       OK - target sample replaced, everything else byte-identical to original.")

    out_bank.parent.mkdir(parents=True, exist_ok=True)
    out_bank.write_bytes(new_bank_bytes)

    orig_stream_count = sum(len(b.fsb.samples) for b in bank_fsb5.find_fsb5_blocks(bank_bytes))
    bank_fsb5.verify_vgmstream_can_open(str(out_bank), orig_stream_count)
    print("       vgmstream confirms the bank opens cleanly with all samples present.")

    if expected_channels is not None or expected_slot is not None:
        print(f"       Checking the spliced sample itself (real channels / slot signal / clipping)...")
        bank_fsb5.verify_spliced_sample_signal(str(out_bank), target_sample, expected_channels, expected_slot)
        print("       OK - real channel count matches, signal present in the expected slot, no clipping.")

    print(f"\nWrote {out_bank} ({len(new_bank_bytes)} bytes, orig was {len(bank_bytes)} bytes)")
    print("Reminder: this is NOT deployed yet. Back up the real bank in the game folder, "
          "then copy this file over it with the SAME filename (loose-file replacement, no pak).")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bank", required=True, type=Path, help="Source .bank file to splice into (read-only, not modified)")
    parser.add_argument("--target-sample", required=True, help="Exact sample name to replace, e.g. IntroFlyover_71_DX")
    parser.add_argument("--source-wav", required=True, type=Path, help="Replacement audio, 16-bit PCM WAV")
    parser.add_argument("--out", required=True, type=Path, help="Where to write the spliced .bank")
    parser.add_argument("--fsbankcl", type=Path, default=DEFAULT_FSBANKCL, help="Path to fsbankcl.exe (FMOD Engine SDK)")
    parser.add_argument("--quality", type=int, default=75, help="Vorbis quality, 0-100 (default 75, matches every splice done in this project so far)")
    args = parser.parse_args()

    if not args.bank.exists():
        raise FileNotFoundError(f"--bank {args.bank} does not exist")
    if not args.source_wav.exists():
        raise FileNotFoundError(f"--source-wav {args.source_wav} does not exist")
    if not args.fsbankcl.exists():
        raise FileNotFoundError(f"fsbankcl.exe not found at {args.fsbankcl} - pass --fsbankcl or install the FMOD Engine SDK")

    splice(args.bank, args.target_sample, args.source_wav, args.out, args.fsbankcl, args.quality)


if __name__ == "__main__":
    main()
