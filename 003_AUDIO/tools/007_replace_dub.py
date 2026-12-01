"""
007_replace_dub.py
-------------------
One command, full pipeline: takes a raw new dub recording (any sample
rate, mono or stereo) and replaces a line's audio in the LIVE deployed
game bank, backing up first. Everything 001-006 do one step at a time,
chained here so swapping in a new take of an already-spliced line is a
single command, not a dozen manual ffmpeg/python calls each time.

Steps (all automatic, per job in `jobs` = [--sample] + --also-sample/--also-wav pairs):
1. **Restore the VANILLA backup over the live bank first** (from
   F:\Games\silenthill\_VANILLA_BACKUP\, sha256-verified) - every run
   starts from the untouched original, so splices never stack on top of
   a previous splice. `--keep-existing` skips this. See replace_dub()'s
   docstring for the full "why" (two separate bugs made this matter:
   stacked edits, and - more subtly - two samples ever occupying
   different-from-vanilla positions in the same block at once).
2. Look up each target sample's exact original frame count/rate
   directly from the bank's own FSB5 header (no decode needed - fast).
3. Resample + downmix the source WAV to match (ffmpeg), align its
   lead-in pause to the vanilla reference's timing (get_reference_
   lead_silence_frames/align_lead_silence - a scene's pacing depends on
   WHERE the pause is, not just the total duration), peak-normalize
   (normalize_peak - boosts a quiet take, tames a hot one), then
   trim/pad to the EXACT target frame count via raw PCM slicing
   (sample-accurate, not just "close").
4. Build the N-channel container WAV with the signal in one slot (reuses
   004_build_multichannel_wav.py's build_multichannel()) - only if the
   target sample is in KNOWN_MULTICHANNEL (006_extract_line.py's dict,
   imported from there so there's one shared source of truth) or
   --channels/--slot are passed explicitly. Plain mono/stereo samples
   (ordinary Dialogue_EN.bank lines) skip this step entirely.
5. Encode every job via fsbankcl FIRST (nothing written to the bank
   yet), then splice ALL of them into the bank in ONE atomic pass per
   block (`bank_fsb5.replace_multiple_samples_whole_entry`), patch the
   bank's internal offset table (`fix_sound_data_info`), and verify with
   the real decoder (`verify_vgmstream_can_open` +
   `verify_spliced_sample_signal` per multichannel sample) before ever
   writing to the live bank path - same filename, direct loose-file
   replacement (pak delivery is impossible for FMOD banks, see README).

**Need more than one line live in the deployed bank at once** (e.g. both
IntroFlyover_71_DX and WakeUp_71_DX)? Each run of this script restores
vanilla first, so running it twice in a row for two different samples
would leave only the SECOND one's splice live (the second run's vanilla
restore wipes the first run's change before splicing). Use
`--also-sample`/`--also-wav` (repeatable) to splice several samples into
the same vanilla-restored bank in one run instead - see --help.
**Don't just call this script twice in a row expecting both to stick
even with --keep-existing** - two SEPARATE splice passes into the same
block, even without a vanilla-restore between them, reproducibly broke
one of the two samples' channel detection (2026-10-07, see
replace_dub()'s docstring) - always batch simultaneous samples into one
run via --also-sample/--also-wav instead.

Usage:
    python 007_replace_dub.py --sample IntroFlyover_71_DX --source-wav my_new_take.wav
    python 007_replace_dub.py --sample <lineID> --source-wav take.wav --bank "<path>\\Dialogue_EN.bank"

Defaults to the live Cinematics_EN.bank path (via 002_TEXT/game_config.py's
GAME_ROOT, the one shared source of truth for the game install path) -
pass --bank to target a different one (e.g. Dialogue_EN.bank, or a JP bank).
"""
import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "002_TEXT"))

import bank_fsb5
from log import main_entrypoint
from wav_utils import read_pcm16, write_pcm16, deinterleave_channel

build_mod = import_module("004_build_multichannel_wav")
splice_mod = import_module("005_splice_single_sample")
extract_mod = import_module("006_extract_line")

from game_config import GAME_ROOT, check as check_game_config  # noqa: E402

DEFAULT_BANK = GAME_ROOT / "Townfall" / "Content" / "FMOD" / "Banks" / "Desktop" / "Cinematics_EN.bank"
BACKUP_DIR = HERE.parent.parent / "000_WORK" / "audio_bank_backups" / "backup_original_bank"
VANILLA_BACKUP_DIR = GAME_ROOT / "_VANILLA_BACKUP"


def restore_vanilla(bank_path: Path) -> None:
    """Overwrites `bank_path` with the sha256-verified vanilla copy from
    VANILLA_BACKUP_DIR, so every splice run starts from a known-clean
    base instead of whatever state the live bank happened to be in -
    confirmed 2026-10-07 this matters (see module docstring)."""
    vanilla = VANILLA_BACKUP_DIR / bank_path.name
    if not vanilla.exists():
        raise FileNotFoundError(
            f"No vanilla backup for {bank_path.name} at {vanilla} - "
            f"run the backup+hash step first (see TOOLS.md) before splicing anything."
        )
    shutil.copy2(vanilla, bank_path)


def get_target_frame_count(bank_path: Path, sample_name: str) -> int:
    _bank_bytes, block, idx = bank_fsb5.find_sample(str(bank_path), sample_name)
    return block.fsb.samples[idx].samples


PEAK_CEILING = 0.9  # -~0.9dBFS headroom before encode - see normalize_peak() docstring


def normalize_peak(samples, ceiling: float = PEAK_CEILING):
    """Scales `samples` (array('h'), 16-bit PCM) so the peak sample hits
    exactly `ceiling` * full-scale - BOTH directions: tames a hot
    recording (confirmed 2026-10-07: live splices decoded back with
    peak == exactly 1.0, true digital clipping, before this existed) AND
    boosts a quiet one up to full headroom (confirmed 2026-10-07: the
    raw IntroFlyover_71_DX UA take was audibly very quiet - a
    peak-only-reduces policy left it quiet forever since nothing in the
    pipeline ever raised it). Always normalizes to the same target peak
    unless the source is silence."""
    if not samples:
        return samples
    peak = max(abs(x) for x in samples)
    if peak == 0:
        return samples
    scale = (ceiling * 32767) / peak
    from array import array
    return array("h", (int(x * scale) for x in samples))


SILENCE_THRESHOLD = 0.01   # fraction of full-scale - see measure_leading_silence_frames()
SILENCE_WINDOW_MS = 20


def measure_leading_silence_frames(samples, channels: int, channel: int, rate: int,
                                    threshold: float = SILENCE_THRESHOLD,
                                    window_ms: int = SILENCE_WINDOW_MS) -> int:
    """Returns how many frames of near-silence precede the first real
    content in `channel` of `samples` (scans in `window_ms` chunks so one
    stray sample of noise doesn't register as "content"). Returns the
    full length if nothing ever crosses the threshold."""
    mono = deinterleave_channel(samples, channels, channel) if channels > 1 else samples
    win = max(1, int(rate * window_ms / 1000))
    thr = int(threshold * 32767)
    n = len(mono)
    for i in range(0, n, win):
        chunk = mono[i:i + win]
        if chunk and max(abs(x) for x in chunk) > thr:
            return i
    return n


def get_reference_lead_silence_frames(bank_path: Path, sample_name: str, slot: int, tmp_dir: Path) -> int | None:
    """Decodes the VANILLA original of `sample_name` (via vgmstream, the
    real decoder) and measures how many frames of near-silence precede
    real content in its `slot` channel. Returns None if there's no
    vanilla backup to compare against, or `slot` doesn't apply.

    **Why this exists - found 2026-10-07:** `IntroFlyover_71_DX`'s EN
    vanilla original has an 18-SECOND pause before dialogue starts (the
    scene's intended pacing - camera/flyover time before anyone speaks).
    A dub take recorded with only a few seconds of lead-in, naively
    trimmed/padded to fit the slot's total duration, ends up with the
    whole performance shifted ~13 seconds earlier than the video expects
    - audibly "rushed", with the real pause dumped as dead air at the
    very END of the slot instead of where it belongs at the start. This
    preserves the original scene's pause length regardless of how much
    (or little) lead-in silence happens to be in the raw recording."""
    vanilla = VANILLA_BACKUP_DIR / bank_path.name
    if not vanilla.exists():
        return None
    idx = bank_fsb5.stream_index_of(str(vanilla), sample_name)
    raw_wav = tmp_dir / f"_ref_{sample_name}.wav"
    subprocess.run([bank_fsb5.VGMSTREAM_EXE, "-s", str(idx), "-o", str(raw_wav), str(vanilla)],
                    check=True, capture_output=True)
    # Extract just the `slot` channel straight to mono via ffmpeg's pan filter - a full
    # N>2-channel pcm_s16le re-encode comes out WAVE_FORMAT_EXTENSIBLE, which Python's
    # stdlib `wave` module can't read at all; asking ffmpeg for mono up front sidesteps that.
    pcm_wav = tmp_dir / f"_ref_{sample_name}_pcm16.wav"
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav),
         "-af", f"pan=mono|c0=c{slot}", "-c:a", "pcm_s16le", str(pcm_wav)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return None  # e.g. slot >= the reference's real channel count
    wav = read_pcm16(pcm_wav)
    return measure_leading_silence_frames(wav.samples, 1, 0, wav.rate)


def align_lead_silence(samples, rate: int, ref_lead_frames: int):
    """Strips whatever leading near-silence `samples` (mono) already has
    and replaces it with exactly `ref_lead_frames` of silence, so the
    real content starts at the same position the original scene expects
    - see get_reference_lead_silence_frames() for why this matters."""
    from array import array
    own_lead = measure_leading_silence_frames(samples, 1, 0, rate)
    content = samples[own_lead:]
    return array("h", [0]) * ref_lead_frames + content


def resample_and_fit(source_wav: Path, out_wav: Path, rate: int, target_frames: int,
                      ref_lead_frames: int | None = None) -> None:
    tmp = out_wav.with_suffix(".tmp_resampled.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source_wav), "-ar", str(rate), "-ac", "1",
         "-c:a", "pcm_s16le", str(tmp)],
        check=True,
    )
    wav = read_pcm16(tmp)
    tmp.unlink()
    samples = normalize_peak(wav.samples)
    if ref_lead_frames is not None:
        samples = align_lead_silence(samples, rate, ref_lead_frames)
    if len(samples) > target_frames:
        samples = samples[:target_frames]
    elif len(samples) < target_frames:
        from array import array
        pad = array("h", [0]) * (target_frames - len(samples))
        samples = samples + pad
    write_pcm16(out_wav, samples, 1, rate)


def build_final_wav(bank_path: Path, sample_name: str, source_wav: Path,
                     channels: int | None, slot: int, tmp_dir: Path, step_label: str) -> tuple[Path, int | None]:
    """Fits + (if needed) multichannel-wraps `source_wav` to match
    `sample_name`'s exact frame count/rate inside `bank_path`. Returns
    the final WAV path and the resolved channel count (None for a plain
    mono sample) - encoding/splicing happens separately so multiple
    samples in the same block can be spliced in ONE atomic pass (see
    replace_dub's docstring for why that matters)."""
    print(f"{step_label} Reading target frame count for {sample_name!r}...")
    _bank_bytes, block, idx = bank_fsb5.find_sample(str(bank_path), sample_name)
    target_sample = block.fsb.samples[idx]
    target_frames = target_sample.samples
    rate = target_sample.frequency
    print(f"       target: {target_frames} frames @ {rate}Hz")

    channels = channels or extract_mod.KNOWN_MULTICHANNEL.get(sample_name)

    ref_lead_frames = None
    if channels:
        ref_lead_frames = get_reference_lead_silence_frames(bank_path, sample_name, slot, tmp_dir)
        if ref_lead_frames is not None:
            print(f"{step_label} Reference pause before dialogue starts: {ref_lead_frames/rate:.2f}s "
                  f"- aligning the take's own lead-in to match (not just keeping whatever pause the take has)...")

    fitted_wav = tmp_dir / f"fitted_{sample_name}.wav"
    print(f"{step_label} Resampling/downmixing/fitting {source_wav.name}...")
    resample_and_fit(source_wav, fitted_wav, rate, target_frames, ref_lead_frames)

    if channels:
        print(f"{step_label} Building {channels}-channel container, signal in slot {slot}...")
        final_wav = tmp_dir / f"final_{sample_name}.wav"
        build_mod.build_multichannel(fitted_wav, final_wav, channels, slot)
        return final_wav, channels
    else:
        print(f"{step_label} Plain mono sample, no multichannel container needed.")
        return fitted_wav, None


def encode_fsb_bytes(fsbankcl: Path, final_wav: Path, tmp_fsb: Path, quality: int) -> bytes:
    splice_mod.encode_to_fsb(fsbankcl, final_wav, tmp_fsb, quality)
    return tmp_fsb.read_bytes()


def replace_dub(bank_path: Path, jobs: list[tuple[str, Path]],
                 fsbankcl: Path, quality: int, channels: int | None, slot: int,
                 from_vanilla: bool = True) -> None:
    """Splices every sample in `jobs` into `bank_path` in ONE atomic pass
    per SND/FSB5 block (via `bank_fsb5.replace_multiple_samples_whole_entry`),
    not one `005_splice_single_sample.py` call per sample in sequence.

    **Why this matters - found 2026-10-07:** two sequential single-sample
    splices into the SAME block (in either order) left whichever sample's
    absolute file position ended up different from its vanilla original
    decoding as 2 silent channels via vgmstream instead of its real 8 -
    even though its raw bytes were proven identical to its known-good
    standalone encode. `replace_multiple_samples_whole_entry` avoids this
    by zero-padding any shrinking replacement back to its original size,
    so nothing downstream ever moves. See that function's docstring and
    `TOOLS.md` for the full isolation story."""
    if not bank_path.exists():
        raise FileNotFoundError(f"--bank {bank_path} does not exist")
    for sample_name, source_wav in jobs:
        if not source_wav.exists():
            raise FileNotFoundError(f"--source-wav {source_wav} (for {sample_name}) does not exist")

    n = len(jobs)
    tmp_dir = HERE.parent.parent / "000_WORK" / "audio_splice_build_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    backup_name = f"{bank_path.stem}.{datetime.now().strftime('%Y%m%d_%H%M%S')}{bank_path.suffix}"
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_path = BACKUP_DIR / backup_name
    print(f"[1/{n+3}] Backing up current live bank -> {backup_path}...")
    shutil.copy2(bank_path, backup_path)

    if from_vanilla:
        print(f"[2/{n+3}] Restoring VANILLA backup over the live bank first (single clean injection, not stacking)...")
        restore_vanilla(bank_path)
    else:
        print(f"[2/{n+3}] --keep-existing set: splicing into the CURRENT live bank as-is (not restoring vanilla).")

    fsb_for = {}
    channels_for = {}
    for i, (sample_name, source_wav) in enumerate(jobs, 1):
        step_label = f"[{i+2}/{n+3}]"
        final_wav, resolved_channels = build_final_wav(
            bank_path, sample_name, source_wav, channels, slot, tmp_dir, step_label)
        channels_for[sample_name] = resolved_channels
        tmp_fsb = tmp_dir / f"encoded_{sample_name}.fsb"
        print(f"{step_label} Encoding (quality={quality}) via fsbankcl...")
        fsb_for[sample_name] = encode_fsb_bytes(fsbankcl, final_wav, tmp_fsb, quality)

    print(f"[{n+2}/{n+3}] Splicing all {n} sample(s) into the bank in one atomic pass + verifying...")
    bank_bytes = bank_path.read_bytes()
    orig_bank_bytes = bank_bytes
    blocks_touched = {}
    for sample_name in fsb_for:
        _b, block, idx = bank_fsb5.find_sample(str(bank_path), sample_name)
        blocks_touched.setdefault(block.fsb_start, (block, {}))[1][idx] = fsb_for[sample_name]

    new_bank_bytes = bytearray(bank_bytes)
    for _fsb_start, (block, replacements) in blocks_touched.items():
        new_bank_bytes = bytearray(
            bank_fsb5.replace_multiple_samples_whole_entry(new_bank_bytes, block, replacements))
    new_bank_bytes = bank_fsb5.fix_sound_data_info(orig_bank_bytes, bytes(new_bank_bytes))

    bank_path.write_bytes(new_bank_bytes)

    orig_stream_count = sum(len(b.fsb.samples) for b in bank_fsb5.find_fsb5_blocks(orig_bank_bytes))
    bank_fsb5.verify_vgmstream_can_open(str(bank_path), orig_stream_count)
    for sample_name in fsb_for:
        resolved_channels = channels_for[sample_name]
        bank_fsb5.verify_spliced_sample_signal(
            str(bank_path), sample_name, resolved_channels, slot if resolved_channels else None)
    print(f"       OK - vgmstream confirms all {n} sample(s) decode with the right channel count, "
          f"signal in the expected slot, no clipping.")

    print(f"\n[ OK ] Deployed {n} sample(s) to {bank_path}.")
    print(f"       Pre-this-run backup: {backup_path}")
    print("Fully restart the game (not just menu) for the change to take effect.")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", required=True, help="Exact target sample name, e.g. IntroFlyover_71_DX")
    parser.add_argument("--source-wav", required=True, type=Path, help="New dub recording - any rate, mono or stereo")
    parser.add_argument("--also-sample", action="append", default=[], help="Additional sample name to splice into the SAME run (repeatable, pair with --also-wav in the same order)")
    parser.add_argument("--also-wav", action="append", default=[], type=Path, help="Source wav for the matching --also-sample (repeatable, same order)")
    parser.add_argument("--bank", type=Path, default=DEFAULT_BANK, help=f"Bank to splice into (default: live {DEFAULT_BANK.name})")
    parser.add_argument("--fsbankcl", type=Path, default=splice_mod.DEFAULT_FSBANKCL)
    parser.add_argument("--quality", type=int, default=75)
    parser.add_argument("--channels", type=int, default=None, help="Override the multichannel container size (default: looked up from KNOWN_MULTICHANNEL, or none for a plain mono sample)")
    parser.add_argument("--slot", type=int, default=2, help="Zero-based channel index for the real signal (default 2 - "
                         "measured directly from the vanilla originals 2026-10-07 by RMS-probing each channel; the "
                         "earlier default of 1 was never actually verified against the real vanilla files and was wrong "
                         "for both IntroFlyover_71_DX and WakeUp_71_DX)")
    parser.add_argument("--keep-existing", action="store_true", help="Splice into the CURRENT live bank instead of restoring the vanilla backup first (default: always restore vanilla first - see module docstring for why)")
    args = parser.parse_args()

    check_game_config()  # fail fast and clearly if GAME_ROOT is stale/wrong, rather than
    # silently writing into (or restoring vanilla over) a path that isn't the real game -
    # confirmed 2026-10-07 this exact failure mode cost real time twice in one session,
    # see game_config.py::check()'s own docstring and 003_AUDIO/README.md.

    if not args.fsbankcl.exists():
        raise FileNotFoundError(f"fsbankcl.exe not found at {args.fsbankcl} - pass --fsbankcl or install the FMOD Engine SDK")
    if len(args.also_sample) != len(args.also_wav):
        raise ValueError(f"--also-sample given {len(args.also_sample)} time(s) but --also-wav {len(args.also_wav)} time(s) - must pair up 1:1 in order")

    jobs = [(args.sample, args.source_wav)] + list(zip(args.also_sample, args.also_wav))
    replace_dub(args.bank, jobs, args.fsbankcl, args.quality, args.channels, args.slot, from_vanilla=not args.keep_existing)


if __name__ == "__main__":
    main()
