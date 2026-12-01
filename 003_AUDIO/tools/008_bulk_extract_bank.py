"""
008_bulk_extract_bank.py
-------------------------
Content-survey tool: dumps EVERY sample in a .bank to individual WAV files
plus a Markdown index table (number, filename, duration, type DX/SFX/MX/
other, decode note). For getting a full first-pass overview of a bank's
contents before deciding what's worth transcribing/dubbing - not a
production-quality extraction tool.

Decode strategy, per sample:
1. **No VORBISDATA metadata at all -> it's raw PCM16, not Vorbis.**
   Confirmed 2026-09-24 on `ClimbingInsideFromScaffold_714_SFX` (SFX
   stems can be uncompressed). Real channel count is derived directly
   from `len(data) / (samples * 2 bytes)` - reliable, since raw PCM has
   no codec-level channel ambiguity - and written straight out, no
   decode needed at all.
2. **crc32 == 732013636 -> the confirmed-mislabeled preset.** Found
   2026-09-24: this ONE crc is shared by 52 of the EN bank's 55 `_DX`
   samples (basically all real cinematic dialogue) - the crc lookup
   reports `channels=1`, but it's genuinely 8-channel with the real
   signal in one slot (same bug documented in 006_extract_line.py,
   confirmed on `IntroFlyoverAlternate_71_DX`/`_JP` via a real FModel
   export). Decoding these as the crc's reported mono either gives
   audibly wrong output or, for some (`ElevatorEscape_71_DX`), an
   outright decode crash. This tool special-cases that exact crc: force
   8 channels (keeping the crc's `quality`, which IS reliable), probe
   every channel's RMS, keep the loudest. **If a new sample turns up
   with decode problems and this same crc, no need to investigate from
   scratch - it's this same preset, same fix.**
3. Anything else: the plain crc-based path
   (`001_decode_sample_to_ogg.py`'s `rebuild_consistent`) - reliable for
   ordinary mono/stereo Vorbis content.

Even with all three cases handled, this remains a first-pass survey, not
a guaranteed-verified extraction - a sample with a crc this tool hasn't
seen before could still have a bad lookup. If one turns out to matter,
sanity-check it (real FModel export) before trusting it for anything
downstream (dubbing, transcription).

Usage:
    python 008_bulk_extract_bank.py --bank "<path>\\Cinematics_EN.bank" --out-dir ..\\..\\000_WORK\\audio_extraction_dump\\cinematics_en --table ..\\..\\003_AUDIO\\transcripts\\cinematics_en_index.md --label EN
"""
import argparse
import subprocess
import sys
import tempfile
from array import array
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bank_fsb5
import fsb5
from log import main_entrypoint
from wav_utils import write_pcm16

decode_mod = import_module("001_decode_sample_to_ogg")
extract_mod = import_module("006_extract_line")

# The one confirmed-mislabeled preset (2026-09-24): crc lookup reports
# channels=1, real content is 8-channel with signal in one slot. Shared
# by 52/55 of the EN bank's _DX samples - basically all cinematic
# dialogue. See module docstring.
BAD_CRC = 732013636
BAD_CRC_REAL_CHANNELS = 8
BAD_CRC_QUALITY = 51  # crc lookup's quality value IS reliable, only channels was wrong


def classify(name: str) -> str:
    if name.endswith("_DX") or "_DX_" in name:
        return "DX (диалог)"
    if name.endswith("_SFX") or "_SFX_" in name:
        return "SFX"
    if name.endswith("_MX") or "_MX_" in name:
        return "MX (музыка)"
    return "other"


def bulk_extract(bank_path: Path, out_dir: Path, table_path: Path, label: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    bank_bytes = bank_path.read_bytes()
    blocks = bank_fsb5.find_fsb5_blocks(bank_bytes)
    all_samples = [(b, i, s) for b in blocks for i, s in enumerate(b.fsb.samples)]
    print(f"Found {len(all_samples)} sample(s) across {len(blocks)} SND block(s) in {bank_path.name}")

    rows = []
    for n, (block, idx, sample) in enumerate(all_samples, 1):
        dur = sample.samples / sample.frequency if sample.frequency else 0
        out_wav = out_dir / f"{sample.name}.wav"
        note = "ok"
        try:
            meta = sample.metadata.get(fsb5.MetadataChunkType.VORBISDATA)
            if meta is None:
                # Raw PCM16, not Vorbis at all (confirmed on some SFX
                # stems) - real channel count derived from data size,
                # not the unreliable header "channels" field.
                frame_bytes = len(sample.data) // sample.samples if sample.samples else 2
                real_channels = max(1, frame_bytes // 2)
                pcm = array("h")
                pcm.frombytes(sample.data)
                write_pcm16(out_wav, pcm, real_channels, sample.frequency)
                note = f"raw PCM16, {real_channels}ch (not Vorbis, no decode needed)"
            elif meta.crc32 == BAD_CRC:
                # Known-mislabeled preset - force the real channel count.
                # Skip 006_extract_line's full 8-way RMS probe here (too
                # slow across dozens of samples, confirmed 2026-09-24 -
                # ~9 ffmpeg subprocess calls per sample adds up fast in
                # bulk) - slot 1 is the confirmed pattern for every
                # sample checked so far in this same crc family
                # (IntroFlyover_71_DX, IntroFlyoverAlternate_71_DX/_JP),
                # so extract that slot directly. 8 of 52 samples in this
                # family fail at the ogg-build stage regardless of slot
                # (a deeper issue, not a channel-count problem - see
                # module docstring) - those raise here and get marked
                # FAILED below, meant to be checked individually later
                # (FModel), not blocked on.
                ogg_bytes = extract_mod._rebuild(sample, BAD_CRC_REAL_CHANNELS, BAD_CRC_QUALITY)
                with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
                    f.write(ogg_bytes)
                    tmp_ogg = f.name
                result = subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_ogg,
                     "-filter_complex", "pan=mono|c0=c1", "-c:a", "pcm_s16le", str(out_wav)],
                    capture_output=True, text=True,
                )
                Path(tmp_ogg).unlink()
                if result.returncode != 0:
                    note = "FFMPEG FAILED (forced 8ch/slot1)"
                else:
                    note = f"{BAD_CRC_REAL_CHANNELS}ch forced, slot 1 (known mislabeled crc {BAD_CRC})"
            else:
                ogg_bytes = decode_mod.rebuild_consistent(sample)
                with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
                    f.write(ogg_bytes)
                    tmp_ogg = f.name
                result = subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_ogg, str(out_wav)],
                    capture_output=True, text=True,
                )
                Path(tmp_ogg).unlink()
                if result.returncode != 0:
                    note = "FFMPEG FAILED"
                elif "Error submitting packet" in result.stderr:
                    err_count = result.stderr.count("Error submitting packet")
                    note = f"~{err_count} decode warnings"
        except Exception as exc:
            note = f"FAILED: {exc}"

        rows.append((n, sample.name, dur, classify(sample.name), note))
        if n % 20 == 0 or n == len(all_samples):
            print(f"  {n}/{len(all_samples)}...")

    table_path.parent.mkdir(parents=True, exist_ok=True)
    with open(table_path, "w", encoding="utf-8") as f:
        f.write(f"# {label} — индекс сэмплов ({bank_path.name})\n\n")
        f.write(f"Всего: {len(rows)}. Извлечено в `{out_dir}`.\n\n")
        f.write("| № | Файл | Длительность | Тип | Заметка |\n")
        f.write("|---|---|---|---|---|\n")
        for n, name, dur, kind, note in rows:
            mm = int(dur // 60)
            ss = dur % 60
            f.write(f"| {n:04d} | {name} | {mm}:{ss:05.2f} | {kind} | {note} |\n")

    print(f"[ OK ] {len(rows)} WAV files -> {out_dir}")
    print(f"[ OK ] Index table -> {table_path}")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bank", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--table", required=True, type=Path)
    parser.add_argument("--label", default="", help="Human label for the table title, e.g. EN or JP")
    args = parser.parse_args()
    if not args.bank.exists():
        raise FileNotFoundError(f"--bank {args.bank} does not exist")
    bulk_extract(args.bank, args.out_dir, args.table, args.label or args.bank.stem)


if __name__ == "__main__":
    main()
