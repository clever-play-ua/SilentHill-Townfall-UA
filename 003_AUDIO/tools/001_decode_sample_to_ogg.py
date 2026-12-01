"""
001_decode_sample_to_ogg.py
-------------------------
Decodes one named sample out of a .bank file straight to a real .ogg
file, with NO FModel involvement - the "unpack half" of this project's
tooling. Requires `pip install pyogg` and its bundled libvorbis.dll/
libogg.dll present next to this script (see Audio_Modding_Guide.md
"Known limits and gotchas" for exactly why/how).

**Fix included here that the plain `fsb5.vorbis.rebuild()` doesn't have:**
that function trusts the FSB5 sample table's 1-bit "channels" field
(`sample.channels`) when reconstructing the Ogg identification header.
That field is a known-unreliable value elsewhere in this project (it can
only ever be 1 or 2, and is sometimes just wrong) - and critically, it
can *disagree* with the channel count implied by the sample's own
VORBISDATA crc32 lookup (`fsb5.vorbis_headers.lookup`), which is a
checksum of the actual encoder setup used. When the two disagree, the
reconstructed id_header and setup_header describe different channel
counts *from each other*, and decoding corrupts immediately. This
module always uses the crc-derived channel count consistently for both,
which is confirmed correct - see the investigation below.

**Confirmed reliability (2026-09-23):**
- 0/40 randomly-sampled ordinary `Dialogue_EN.bank` lines had any decode
  errors with this fix (full autonomy from FModel for reading these).
- The one long (80s) `Cinematics_EN.bank` stem tested
  (`IntroFlyover_71_DX`) had 10 decode errors with the *unfixed* library
  behavior (wrong/disagreeing channel counts), reduced to 4 with this
  fix - all 4 isolated to one ~4-packet run right where the audio fades
  to near-silence, ~2.6s before the end of the file. Root cause: FMOD
  does not store the exact original Vorbis setup bytes per-sample (the
  VORBISDATA metadata's "unknown" field is only 644 bytes for this
  sample - too small to be a real setup header, almost certainly a
  coarse seek table instead, confirmed by size math against packet
  count). Without the byte-exact original codebook, only an
  *approximate* regenerated one is possible (via crc -> quality lookup
  -> fresh vorbisenc setup), which is accurate enough for essentially
  all content but can occasionally diverge at extreme low-amplitude
  edge cases on unusually long samples. Tried and ruled out as the
  cause: quality value off-by-a-few (swept 48-54, no change), stereo
  coupling flag (no change). Not yet tried: recovering FMOD's literal
  original setup bytes some other way (no known source for them).
  **Practical takeaway: treat this as fully autonomous for ordinary
  dialogue lines; for unusually long Cinematics-style stems, spot-check
  the ffmpeg decode (or listen) rather than assuming zero errors.**

**KNOWN BUG (2026-09-24) - do not use this directly on a Cinematics-bank
multichannel stem:** the crc32 lookup above silently decoded
`IntroFlyover_71_DX` (our own `fsbankcl`-re-encoded splice) as mono,
all-zero-RMS silence - no exception, just wrong output. Root cause: the
crc is a hash of the setup bytes, and our own re-encode's setup bytes
don't match a known preset in fsb5's lookup table for this non-stereo
layout, so the "consistent" channel count it derives is simply wrong for
this file (right for the plain mono/stereo `Dialogue_EN.bank` lines this
was validated against - wrong here). Use `006_extract_line.py` instead
for anything from `Cinematics_EN.bank`/`Cinematics_JP.bank` - it forces
the real channel count and probes every channel's RMS instead of trusting
this lookup.

Usage:
    python 001_decode_sample_to_ogg.py --bank "<path>.bank" --sample <name> --out out.ogg
"""
import argparse
import ctypes
import os
from io import BytesIO
from pathlib import Path


def _import_fsb5_vorbis_with_pyogg_dlls() -> None:
    """fsb5's ctypes loader (fsb5.utils.load_lib) tries
    `ctypes.util.find_library(name)` first, which on Windows looks for
    e.g. `vorbis.dll` (no "lib" prefix) and essentially never finds
    anything useful here. Its only working fallback checks
    `os.path.join(os.getcwd(), 'lib%s.dll' % name)` - i.e. it only looks
    in the CURRENT WORKING DIRECTORY, not on PATH, and WITH the "lib"
    prefix. `os.add_dll_directory`/`PATH` do NOT help (confirmed - still
    raises LibraryNotFoundException even with both set). The only
    reliable fix is to actually be in a directory containing
    libvorbis.dll/libogg.dll at the moment `fsb5.vorbis` is imported
    (its native lib loading happens at module import time, not lazily).
    So: temporarily chdir into `pyogg`'s install folder (which ships
    exactly those two files prebuilt for Windows), do the import, then
    chdir back - safe since this only affects this one import."""
    try:
        import pyogg
    except ImportError as exc:
        raise ImportError(
            "The 'pyogg' package is required for local Vorbis decoding (provides "
            "prebuilt libvorbis.dll/libogg.dll) - install it: pip install pyogg"
        ) from exc
    pyogg_dir = Path(pyogg.__file__).resolve().parent
    original_cwd = os.getcwd()
    try:
        os.chdir(pyogg_dir)
        import fsb5.vorbis  # noqa: F401 - native libs loaded here, at import time
    finally:
        os.chdir(original_cwd)


_import_fsb5_vorbis_with_pyogg_dlls()

import fsb5
import fsb5.vorbis as V
from fsb5.utils import BinaryReader
from fsb5.vorbis_headers import lookup as vorbis_header_lookup

import bank_fsb5
from log import main_entrypoint


def rebuild_consistent(sample: fsb5.Sample) -> bytes:
    """Same algorithm as fsb5.vorbis.rebuild(), except id_header and
    setup_header both use the crc-derived channel count consistently,
    instead of id_header trusting the separate (and sometimes wrong,
    sometimes disagreeing) FSB5 table channel field. See module
    docstring for why this matters and what it does/doesn't fix."""
    if fsb5.MetadataChunkType.VORBISDATA not in sample.metadata:
        raise ValueError("Expected sample header to contain a VORBISDATA chunk but none was found")
    crc32 = sample.metadata[fsb5.MetadataChunkType.VORBISDATA].crc32
    try:
        quality, channels, rate = vorbis_header_lookup[crc32]
    except KeyError as e:
        raise ValueError(f"Could not find header info for crc32={crc32} - not one of fsb5's known presets") from e

    blocksize_short, blocksize_long, setup_packet_buff = V.get_header_info(quality, channels, rate)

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


def decode_sample(bank_path: str | Path, sample_name: str, out_path: str | Path) -> None:
    """`bank_path`/`out_path` accept either str or Path - normalized here
    so callers (CLI via argparse, or other scripts importing this
    directly) don't need to remember to wrap plain strings themselves."""
    bank_path = Path(bank_path)
    out_path = Path(out_path)
    _bank_bytes, block, idx = bank_fsb5.find_sample(str(bank_path), sample_name)
    sample = block.fsb.samples[idx]
    ogg_bytes = rebuild_consistent(sample)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(ogg_bytes)
    print(f"[ OK ] {out_path} ({len(ogg_bytes)} bytes)")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bank", required=True, type=Path)
    parser.add_argument("--sample", required=True, help="Exact sample name, e.g. a lineID like '1094'")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not args.bank.exists():
        raise FileNotFoundError(f"--bank {args.bank} does not exist")
    decode_sample(args.bank, args.sample, args.out)


if __name__ == "__main__":
    main()
