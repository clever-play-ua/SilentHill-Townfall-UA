"""
006_extract_line.py
--------------------
Fast path to pull ONE line's audio back out as a plain, listenable WAV -
either to check what's currently deployed in the live game bank, or to
grab a reference/original line. Two sample types, two different real
subtleties (see KNOWN_MULTICHANNEL below) - this script handles both
without you needing to re-derive either from scratch:

1. **Ordinary `Dialogue_EN.bank`/`Dialogue_JP.bank` lines** - plain mono
   Vorbis, no gotchas. Decodes straight via `001_decode_sample_to_ogg.py`'s
   crc-consistent rebuild, then ffmpeg to WAV.

2. **`Cinematics_EN.bank`/`Cinematics_JP.bank` stems** - these can be a
   mono signal sitting in ONE fixed channel slot of a wider multichannel
   container (see 003_AUDIO/README.md "Current status"). **The crc32
   preset lookup's CHANNEL COUNT can be wrong in two independent ways -
   confirmed 2026-09-24, both real:**
   - For a sample WE re-encoded ourselves (`IntroFlyover_71_DX`), our
     `fsbankcl` output's setup bytes don't match a known preset crc at
     all for non-mono layouts - the lookup can resolve to a WRONG
     preset's channel count.
   - For a GENUINELY ORIGINAL, never-touched-by-us sample
     (`IntroFlyoverAlternate_71_DX` / `_JP`), the crc32 (732013636)
     legitimately matches a real fsb5-library preset entry -
     `(quality=51, channels=1, 48000Hz)` - but that entry's CHANNEL COUNT
     is simply wrong: verified against a real FModel-native export (the
     only fully trustworthy ground truth), the actual content is
     genuinely 8-channel with speech in channel 1, not mono. Decoding as
     the crc-reported mono gives 0 decode errors (!) but audibly wrong,
     garbled output - a bug that produces NO error signal at all, the
     most dangerous kind. **The `quality` value (51) from the crc lookup
     WAS correct in this case** - only `channels` was wrong. So when
     overriding, always pull `quality` from the crc lookup too (this
     script does that automatically) rather than guessing it along with
     channels.

   Fix used here: force the channel count for any sample listed in
   KNOWN_MULTICHANNEL (from known-correct ground truth, e.g. a real
   FModel export - see README's "Practical checklist"), using the
   crc-derived quality, then use ffmpeg's `pan` filter to probe every
   channel's RMS and pick whichever one actually has real signal - don't
   assume a fixed slot index, it can differ between samples even in the
   same bank.

**If a Cinematics sample's decode looks clean (0 errors) but you're not
already CERTAIN the channel count is right, do not trust it - a 0-error
decode with the wrong channel count is exactly the failure mode that bit
us here.** Cross-check against a real FModel export before trusting a new
sample's automatic decode, at least once per sample.

Usage:
    # Fast path - known Cinematics line, auto-detects everything:
    python 006_extract_line.py --bank "<path>\\Cinematics_EN.bank" --sample IntroFlyover_71_DX --out line.wav

    # Ordinary Dialogue_EN.bank line (no multichannel handling needed):
    python 006_extract_line.py --bank "<path>\\Dialogue_EN.bank" --sample 1094 --out line.wav --simple

Add a new Cinematics stem's expected channel COUNT (not slot index - the
script finds the slot itself) to KNOWN_MULTICHANNEL below once you've
confirmed it via a real FModel export (RMS-compare each channel) - not
just an absence of decode errors, per the warning above.
"""
import argparse
import ctypes
import os
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# sample name -> channel count it was built/encoded with (see module
# docstring - this is the ONE fact you can't skip probing for a new line;
# get it via 002_detect_channel_slot.py against a real FModel export, or
# vgmstream-cli.exe -m -s <stream_index_of(...)> <bank>, before adding an
# entry here). **This is the SAME dict 007_replace_dub.py reads
# (`extract_mod.KNOWN_MULTICHANNEL`) to auto-resolve --channels when it's
# not passed explicitly** - a sample missing from here silently falls
# through to the plain-mono path in both scripts, which is exactly how
# the 2026-10-07 channel-collapse bug happened. If you're about to splice
# a NEW Cinematics multichannel sample, add it here first (after
# verifying its real channel count - see above), don't rely on always
# remembering to pass --channels by hand.
KNOWN_MULTICHANNEL = {
    "IntroFlyover_71_DX": 8,
    "IntroFlyover_71_DX_JP": 8,
    "IntroFlyoverAlternate_71_DX": 8,
    "IntroFlyoverAlternate_71_DX_JP": 8,
    "WakeUp_71_DX": 8,       # verified 2026-10-07 via vgmstream -m (real channel count, not the FSB5 field)
    "WakeUp_71_DX_JP": 8,    # verified 2026-10-07 via vgmstream -m
}


def _import_fsb5_vorbis_with_pyogg_dlls():
    import pyogg
    pyogg_dir = Path(pyogg.__file__).resolve().parent
    original_cwd = os.getcwd()
    try:
        os.chdir(pyogg_dir)
        import fsb5.vorbis  # noqa: F401
    finally:
        os.chdir(original_cwd)


_import_fsb5_vorbis_with_pyogg_dlls()

import fsb5
import fsb5.vorbis as V
from fsb5.utils import BinaryReader

import bank_fsb5
from log import main_entrypoint


def _rebuild(sample, channels: int, quality: int = 75) -> bytes:
    blocksize_short, blocksize_long, setup_packet_buff = V.get_header_info(quality, channels, sample.frequency)
    info = V.VorbisInfo()
    comment = V.VorbisComment()
    state = V.OggStreamState(1)
    outbuf = BytesIO()

    id_header = V.rebuild_id_header(channels, sample.frequency, blocksize_short, blocksize_long)
    comment_header = V.rebuild_comment_header()
    setup_header = V.rebuild_setup_header(setup_packet_buff)

    V.vorbis.vorbis_synthesis_headerin(info, comment, id_header)
    V.vorbis.vorbis_synthesis_headerin(info, comment, comment_header)
    V.vorbis.vorbis_synthesis_headerin(info, comment, setup_header)

    V.ogg.ogg_stream_packetin(state, id_header)
    V.write_packets(state, outbuf)
    V.ogg.ogg_stream_packetin(state, comment_header)
    V.write_packets(state, outbuf)
    V.ogg.ogg_stream_packetin(state, setup_header)
    V.write_packets(state, outbuf)
    V.write_packets(state, outbuf, func=V.ogg.ogg_stream_flush)

    packetno = setup_header.packetno
    granulepos = 0
    prev_blocksize = 0
    inbuf = BinaryReader(BytesIO(sample.data))
    packet_size = inbuf.read_type("H")
    while packet_size:
        packetno += 1
        packet = V.OggPacket()
        buf = ctypes.create_string_buffer(inbuf.read(packet_size), packet_size)
        packet.packet = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
        packet.bytes = packet_size
        packet.packetno = packetno
        try:
            packet_size = inbuf.read_type("H")
        except ValueError:
            packet_size = 0
        packet.e_o_s = 1 if not packet_size else 0
        blocksize = V.vorbis.vorbis_packet_blocksize(info, packet)
        assert blocksize
        granulepos = int(granulepos + (blocksize + prev_blocksize) / 4) if prev_blocksize else 0
        packet.granulepos = granulepos
        prev_blocksize = blocksize
        V.ogg.ogg_stream_packetin(state, packet)
        V.write_packets(state, outbuf)

    return bytes(outbuf.getbuffer())


def _crc_quality(sample) -> int | None:
    """Looks up the crc-derived quality for this sample's Vorbis setup, if
    known - this value has been reliable even in the one confirmed case
    where the SAME lookup's channel count was wrong (see module
    docstring), so always prefer it over a guessed/default quality."""
    from fsb5.vorbis_headers import lookup as vorbis_header_lookup
    if fsb5.MetadataChunkType.VORBISDATA not in sample.metadata:
        return None
    crc32 = sample.metadata[fsb5.MetadataChunkType.VORBISDATA].crc32
    entry = vorbis_header_lookup.get(crc32)
    return entry[0] if entry else None


def extract_line(bank_path: str, sample_name: str, out_path: Path, simple: bool, channels_override: int | None) -> None:
    _bank_bytes, block, idx = bank_fsb5.find_sample(bank_path, sample_name)
    sample = block.fsb.samples[idx]

    channels = channels_override or KNOWN_MULTICHANNEL.get(sample_name)
    if simple or channels is None:
        from importlib import import_module
        decode_mod = import_module("001_decode_sample_to_ogg")
        ogg_bytes = decode_mod.rebuild_consistent(sample)
        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
            f.write(ogg_bytes)
            tmp_ogg = f.name
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_ogg, str(out_path)], check=True)
        os.unlink(tmp_ogg)
        print(f"[ OK ] {out_path} (simple mono/stereo decode)")
        return

    quality = _crc_quality(sample) or 75
    ogg_bytes = _rebuild(sample, channels, quality)
    with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
        f.write(ogg_bytes)
        tmp_ogg = f.name

    try:
        best_c, best_rms = None, -1
        for c in range(channels):
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f2:
                tmp_wav = f2.name
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_ogg,
                 "-filter_complex", f"pan=mono|c0=c{c}", "-c:a", "pcm_s16le", tmp_wav],
                check=True,
            )
            import wave
            import audioop
            with wave.open(tmp_wav, "rb") as w:
                data = w.readframes(w.getnframes())
            rms = audioop.rms(data, 2)
            if rms > best_rms:
                best_rms, best_c = rms, c
                out_path.write_bytes(Path(tmp_wav).read_bytes())
            os.unlink(tmp_wav)
        if best_rms <= 0:
            raise RuntimeError(f"All {channels} channels came out silent (RMS 0) - something's wrong, don't trust this output")
        print(f"[ OK ] {out_path} (channel {best_c}/{channels}, RMS {best_rms})")
    finally:
        os.unlink(tmp_ogg)


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bank", required=True, help="Path to the .bank file (the LIVE deployed game one, or any other)")
    parser.add_argument("--sample", required=True, help="Exact sample/line name")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--simple", action="store_true", help="Force the plain mono/stereo decode path (ordinary Dialogue_EN.bank lines)")
    parser.add_argument("--channels", type=int, default=None, help="Override/add the known channel count for a Cinematics stem not yet in KNOWN_MULTICHANNEL")
    args = parser.parse_args()
    extract_line(args.bank, args.sample, args.out, args.simple, args.channels)


if __name__ == "__main__":
    main()
