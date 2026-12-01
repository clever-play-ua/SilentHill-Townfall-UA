"""
bank_fsb5.py
-------------
Shared helpers for locating FSB5 blobs inside FMOD Studio .bank files
(RIFF containers) and splicing replacement samples into them. Used by
005_splice_single_sample.py (single-sample case) and directly by
007_replace_dub.py (the real production entry point - multi-sample
atomic splice). Import this rather than re-implementing the SND-chunk
scan or the bit-packed table walk elsewhere.

Background (see 003_AUDIO/README.md "Current status" for the full story,
including all four bugs found and fixed here 2026-10-07):
a .bank file is a RIFF container. Audio data lives in one or more "SND "
sub-chunks, each holding a raw FSB5 blob after a small (bank-specific,
usually 2-24 byte) prefix. A bank can have more than one SND chunk
(Cinematics_EN.bank has two: one with 176 samples, one with 4 unrelated
ones) - always scan, never assume there's exactly one or hardcode an
offset.

**The correct call sequence for any splice, single- or multi-sample**
(007_replace_dub.py already does this - read this if writing a new
caller): `find_sample()` to locate each target -> `replace_sample_
whole_entry()` (one sample) or `replace_multiple_samples_whole_entry()`
(several samples in the SAME block, in ONE call - never loop single-
sample splices into the same block, see that function's docstring for
why that silently breaks one of them) -> `fix_sound_data_info()` on the
result, always, even for a single sample -> `verify_vgmstream_can_open()`
-> `verify_spliced_sample_signal()` for each multichannel sample spliced.
Skipping any step in this chain is how each of the four 2026-10-07 bugs
shipped live despite "looking" fine.

Requires the `fsb5` pip package (parsing/reparsing) - already used
throughout this project's splice scripts.
"""
import struct
from dataclasses import dataclass

import fsb5


def bits(val: int, start: int, length: int) -> int:
    """Extracts `length` bits from `val` starting at bit `start` (0 = LSB).
    Used to read FSB5's bit-packed 8-byte sample header word (next-chunk
    flag / frequency index / channel bit / dataOffset / sample count) and
    its 4-byte metadata chunk headers."""
    stop = start + length
    return (val & ((1 << stop) - 1)) >> start


def bits_set(val: int, start: int, length: int, newval: int) -> int:
    """Returns `val` with the `length`-bit field at bit `start` replaced by
    `newval`, everything else unchanged. The write-side counterpart of
    `bits()` - used to patch a sample's dataOffset field after a splice."""
    mask = ((1 << length) - 1) << start
    return (val & ~mask) | ((newval << start) & mask)


@dataclass
class FSB5Block:
    snd_tag_off: int      # offset of the "SND " tag itself
    body_start: int       # snd_tag_off + 8 (chunk size field is 4 bytes after the tag)
    fsb_start: int        # where the actual "FSB5" magic begins
    chunk_end: int        # body_start + chunk_size (end of this SND chunk)
    fsb: fsb5.FSB5         # parsed handle


def find_fsb5_blocks(bank_bytes: bytes) -> list[FSB5Block]:
    """Scans a whole .bank file for every valid FSB5-containing SND chunk."""
    blocks = []
    start = 0
    while True:
        off = bank_bytes.find(b"SND ", start)
        if off == -1:
            break
        start = off + 1
        if off + 8 > len(bank_bytes):
            continue
        chunk_size = struct.unpack_from("<I", bank_bytes, off + 4)[0]
        body_start = off + 8
        chunk_end = body_start + chunk_size
        if chunk_end > len(bank_bytes):
            continue
        window = bank_bytes[body_start:body_start + 64]
        fpos = window.find(b"FSB5")
        if fpos == -1:
            continue
        fsb_start = body_start + fpos
        try:
            parsed = fsb5.FSB5(bank_bytes[fsb_start:chunk_end])
        except Exception:
            continue
        blocks.append(FSB5Block(off, body_start, fsb_start, chunk_end, parsed))
    return blocks


def find_sample(bank_path: str, sample_name: str) -> tuple[bytes, FSB5Block, int]:
    """Reads a bank file and locates which SND/FSB5 block + sample index
    holds `sample_name`. Raises ValueError if it isn't found anywhere in
    the bank (checks every SND chunk, not just the first), or
    FileNotFoundError with an explicit message if `bank_path` itself
    doesn't exist."""
    import os
    if not os.path.exists(bank_path):
        raise FileNotFoundError(f"Bank file does not exist: {bank_path}")
    with open(bank_path, "rb") as f:
        bank_bytes = f.read()
    blocks = find_fsb5_blocks(bank_bytes)
    if not blocks:
        raise ValueError(f"No FSB5 blocks found in {bank_path} at all - is this really an FMOD .bank file?")
    for block in blocks:
        names = [s.name for s in block.fsb.samples]
        if sample_name in names:
            return bank_bytes, block, names.index(sample_name)
    all_names = [s.name for b in blocks for s in b.fsb.samples]
    raise ValueError(
        f"Sample {sample_name!r} not found in any of the {len(blocks)} FSB5 block(s) in {bank_path}. "
        f"{len(all_names)} sample(s) total across the bank."
    )


def replace_sample_whole_entry(bank_bytes: bytearray, block: FSB5Block, target_idx: int,
                                new_fsb_bytes: bytes) -> bytes:
    """Rebuilds `bank_bytes` with the sample at `target_idx` inside `block`
    replaced by the single sample encoded in `new_fsb_bytes` (the direct
    output of fsbankcl on one source file). Takes the replacement's table
    entry wholesale (own frequency/channel bits, own Vorbis setup/crc,
    own peak-volume chunk) rather than patching fields in place - this is
    what made the single-sample splice actually work in FMOD's native
    loader (see 003_AUDIO/README.md "CONFIRMED" section for why the
    earlier field-patching approach didn't). Handles the replacement
    entry being a different byte length than the original; every sample
    after the target gets its dataOffset shifted accordingly. Every other
    SND chunk in the bank (and everything else in the RIFF container) is
    copied verbatim.

    Returns the full new bank as bytes. Does not write to disk or touch
    the game install - caller's job.
    """
    ex = block.fsb
    header_size = ex.header.size
    table_size = ex.header.sampleHeadersSize
    nameTableSize = ex.header.nameTableSize
    dataSize = ex.header.dataSize

    fsb_bytes = bytes(bank_bytes[block.fsb_start:block.chunk_end])
    table_bytes = bytes(fsb_bytes[header_size:header_size + table_size])

    pos = 0
    entry_spans = []
    for _ in range(ex.header.numSamples):
        entry_start = pos
        raw = struct.unpack_from("<Q", table_bytes, pos)[0]
        pos += 8
        next_chunk = bits(raw, 0, 1)
        while next_chunk:
            craw = struct.unpack_from("<I", table_bytes, pos)[0]
            next_chunk = bits(craw, 0, 1)
            chunk_size = bits(craw, 1, 24)
            pos += 4 + chunk_size
        entry_spans.append((entry_start, pos))
    assert pos == table_size, (
        f"table walk ended at byte {pos} but the FSB5 header says the table is {table_size} bytes - "
        f"the bit-packed entry parser is out of sync with this bank's actual layout (corrupt file, "
        f"or an FSB5 variant this parser doesn't handle)."
    )

    t_start, t_end = entry_spans[target_idx]
    old_off = ex.samples[target_idx].dataOffset
    old_len = len(ex.samples[target_idx].data)

    new_ex = fsb5.FSB5(new_fsb_bytes)
    if new_ex.header.numSamples != 1:
        raise ValueError(f"Replacement FSB must have exactly 1 sample, got {new_ex.header.numSamples}")
    new_sample = new_ex.samples[0]
    if len(new_sample.data) % 16 != 0:
        raise ValueError("Replacement sample data length must be a multiple of 16 bytes (fsbankcl should guarantee this)")

    new_entry_bytes = bytearray(new_fsb_bytes[new_ex.header.size:new_ex.header.size + new_ex.header.sampleHeadersSize])
    raw0 = struct.unpack_from("<Q", new_entry_bytes, 0)[0]
    if old_off % 16 != 0:
        raise ValueError(f"Original sample's dataOffset ({old_off}) isn't 16-byte aligned - unexpected bank layout")
    raw0 = bits_set(raw0, 1 + 4 + 1, 28, old_off // 16)
    struct.pack_into("<Q", new_entry_bytes, 0, raw0)

    data_len_delta = len(new_sample.data) - old_len
    if data_len_delta % 16 != 0:
        raise ValueError(f"Data length delta ({data_len_delta}) isn't a multiple of 16")

    data_section = fsb_bytes[header_size + table_size + nameTableSize:]

    new_table_bytes = bytearray()
    new_table_bytes += table_bytes[0:t_start]
    new_table_bytes += new_entry_bytes
    tail_bytes = bytearray(table_bytes[t_end:])

    pos2 = 0
    data_delta16 = data_len_delta // 16
    n_after = ex.header.numSamples - (target_idx + 1)
    for _ in range(n_after):
        raw = struct.unpack_from("<Q", tail_bytes, pos2)[0]
        old_off16 = bits(raw, 1 + 4 + 1, 28)
        raw = bits_set(raw, 1 + 4 + 1, 28, old_off16 + data_delta16)
        struct.pack_into("<Q", tail_bytes, pos2, raw)
        pos2 += 8
        next_chunk = bits(raw, 0, 1)
        while next_chunk:
            craw = struct.unpack_from("<I", tail_bytes, pos2)[0]
            next_chunk = bits(craw, 0, 1)
            chunk_size = bits(craw, 1, 24)
            pos2 += 4 + chunk_size
    assert pos2 == len(tail_bytes), (
        f"tail-entry walk ended at byte {pos2} but the tail region is {len(tail_bytes)} bytes - "
        f"same class of desync as the main table walk (see replace_sample_whole_entry's other assert)."
    )
    new_table_bytes += tail_bytes

    new_data_section = data_section[0:old_off] + new_sample.data + data_section[old_off + old_len:]
    new_dataSize = len(new_data_section)

    nametable_bytes = fsb_bytes[header_size + table_size: header_size + table_size + nameTableSize]

    header_bytes = bytearray(fsb_bytes[0:header_size])
    struct.pack_into("<I", header_bytes, 12, len(new_table_bytes))  # sampleHeadersSize
    struct.pack_into("<I", header_bytes, 20, new_dataSize)          # dataSize

    new_fsb_full = bytes(header_bytes) + bytes(new_table_bytes) + bytes(nametable_bytes) + new_data_section

    prefix_bytes = bank_bytes[block.body_start:block.fsb_start]
    new_snd_body = bytes(prefix_bytes) + new_fsb_full
    new_snd_chunk_size = len(new_snd_body)

    new_bank = bytearray()
    new_bank += bank_bytes[0:4]                       # "RIFF"
    new_bank += b"\x00\x00\x00\x00"                   # total size placeholder, patched below
    new_bank += bank_bytes[8:block.snd_tag_off]        # everything up to this SND tag, unchanged
    new_bank += b"SND "
    new_bank += struct.pack("<I", new_snd_chunk_size)
    new_bank += new_snd_body
    new_bank += bank_bytes[block.chunk_end:]           # rest of the file (other SND chunks etc), unchanged

    total_riff_size = len(new_bank) - 8
    struct.pack_into("<I", new_bank, 4, total_riff_size)
    return bytes(new_bank)


def replace_multiple_samples_whole_entry(bank_bytes: bytearray, block: FSB5Block,
                                          replacements: dict[int, bytes]) -> bytes:
    """Like `replace_sample_whole_entry`, but replaces several samples in
    the SAME block in one atomic pass instead of calling the single-
    sample version once per sample in sequence.

    **Why this exists - found and fully root-caused 2026-10-07.** Splicing
    two samples into the same block (in either order, via two separate
    `replace_sample_whole_entry()` calls OR one atomic pass through this
    function) left one of them - whichever sample's absolute file
    position ended up different from its ORIGINAL VANILLA position -
    decoding via vgmstream as 2 silent channels instead of its real 8,
    even though its raw `.data` bytes were proven byte-identical to its
    known-good standalone encode in every case. Isolated by testing every
    combination (both operation orders, atomic vs sequential, with/
    without the `-write_peak_volume` chunk, touching a sample before vs.
    after the sensitive one): the ONLY variable that correlated with
    breakage was "did this sample's dataOffset change from vanilla's
    original value" - touching a DIFFERENT sample positioned AFTER it
    (no shift) left it fine; touching one positioned BEFORE it (shifting
    it) broke it, regardless of which splice ran first or whether it was
    one atomic rebuild. Conclusion: FMOD's "Custom Vorbis" channel
    detection for at least some samples depends on something tied to the
    sample's ORIGINAL absolute position (not re-derivable from the
    sample's own bytes alone, and not anything this project's tooling
    can patch at the table-entry level - every table/data byte involved
    was already verified correct).

    **The fix**: never let a SHRINKING replacement move anything after
    it. When a replacement's encoded data is shorter than the original
    it's replacing, this function zero-pads it back up to the original
    length (dead space after the real data - a sample's length is
    derived from where the NEXT sample starts, not stored on the entry
    itself, so this is invisible to the decoder) so every later sample's
    offset stays identical to vanilla's. A replacement that's LONGER
    than the original (e.g. IntroFlyover_71_DX's real 8-channel data vs.
    its tiny original encode) is left to grow normally - unavoidable,
    and confirmed fine in practice as long as nothing downstream that
    you care about is itself multichannel-sensitive.

    `replacements` maps sample index (within this block) -> that
    replacement's single-sample FSB bytes (fsbankcl's direct output,
    same as `replace_sample_whole_entry`'s `new_fsb_bytes`). Returns the
    full new bank as bytes."""
    ex = block.fsb
    header_size = ex.header.size
    table_size = ex.header.sampleHeadersSize
    nameTableSize = ex.header.nameTableSize

    fsb_bytes = bytes(bank_bytes[block.fsb_start:block.chunk_end])
    table_bytes = bytes(fsb_bytes[header_size:header_size + table_size])
    data_section = fsb_bytes[header_size + table_size + nameTableSize:]
    nametable_bytes = fsb_bytes[header_size + table_size: header_size + table_size + nameTableSize]

    pos = 0
    entry_spans = []
    for _ in range(ex.header.numSamples):
        entry_start = pos
        raw = struct.unpack_from("<Q", table_bytes, pos)[0]
        pos += 8
        next_chunk = bits(raw, 0, 1)
        while next_chunk:
            craw = struct.unpack_from("<I", table_bytes, pos)[0]
            next_chunk = bits(craw, 0, 1)
            chunk_size = bits(craw, 1, 24)
            pos += 4 + chunk_size
        entry_spans.append((entry_start, pos))
    assert pos == table_size, (
        f"table walk ended at byte {pos} but the FSB5 header says the table is {table_size} bytes - "
        f"the bit-packed entry parser is out of sync with this bank's actual layout."
    )

    new_entries_for = {}
    new_data_for = {}
    for target_idx, new_fsb_bytes in replacements.items():
        new_ex = fsb5.FSB5(new_fsb_bytes)
        if new_ex.header.numSamples != 1:
            raise ValueError(f"Replacement FSB for index {target_idx} must have exactly 1 sample, got {new_ex.header.numSamples}")
        new_sample = new_ex.samples[0]
        if len(new_sample.data) % 16 != 0:
            raise ValueError(f"Replacement sample data length for index {target_idx} must be a multiple of 16 bytes")

        original_len = len(ex.samples[target_idx].data)
        # If the replacement is SHORTER, zero-pad it back up to the original length -
        # dead space the decoder never reads (sample length is derived from the NEXT
        # sample's dataOffset, not stored here), it just keeps every LATER sample's
        # absolute offset identical to vanilla's (see docstring). If the replacement is
        # LONGER (expected for a sample like IntroFlyover_71_DX, whose real 8-channel
        # data is naturally bigger than the tiny original encode), there's no way to
        # avoid growing - accepted, since growing only pushes samples AFTER this one,
        # and so far only genuinely multichannel "Custom Vorbis" samples have shown any
        # position-sensitivity; ordinary mono/stereo lines read their channel count the
        # simple, position-independent way and have resized freely all project long.
        pad_len = max(0, original_len - len(new_sample.data))
        new_entries_for[target_idx] = bytearray(
            new_fsb_bytes[new_ex.header.size:new_ex.header.size + new_ex.header.sampleHeadersSize])
        new_data_for[target_idx] = new_sample.data + b"\x00" * pad_len

    new_table_bytes = bytearray()
    new_data_section = bytearray()
    cumulative_off16 = 0
    for i in range(ex.header.numSamples):
        e_start, e_end = entry_spans[i]
        if i in replacements:
            entry_bytes = bytearray(new_entries_for[i])
            data_bytes = new_data_for[i]
        else:
            entry_bytes = bytearray(table_bytes[e_start:e_end])
            old_off = ex.samples[i].dataOffset
            old_len = len(ex.samples[i].data)
            data_bytes = data_section[old_off:old_off + old_len]

        if len(data_bytes) % 16 != 0:
            raise ValueError(f"Sample {i} data length {len(data_bytes)} isn't a multiple of 16 - unexpected")
        raw0 = struct.unpack_from("<Q", entry_bytes, 0)[0]
        raw0 = bits_set(raw0, 1 + 4 + 1, 28, cumulative_off16)
        struct.pack_into("<Q", entry_bytes, 0, raw0)

        new_table_bytes += entry_bytes
        new_data_section += data_bytes
        cumulative_off16 += len(data_bytes) // 16

    new_dataSize = len(new_data_section)
    header_bytes = bytearray(fsb_bytes[0:header_size])
    struct.pack_into("<I", header_bytes, 12, len(new_table_bytes))  # sampleHeadersSize
    struct.pack_into("<I", header_bytes, 20, new_dataSize)          # dataSize

    new_fsb_full = bytes(header_bytes) + bytes(new_table_bytes) + bytes(nametable_bytes) + bytes(new_data_section)

    prefix_bytes = bank_bytes[block.body_start:block.fsb_start]
    new_snd_body = bytes(prefix_bytes) + new_fsb_full
    new_snd_chunk_size = len(new_snd_body)

    new_bank = bytearray()
    new_bank += bank_bytes[0:4]
    new_bank += b"\x00\x00\x00\x00"
    new_bank += bank_bytes[8:block.snd_tag_off]
    new_bank += b"SND "
    new_bank += struct.pack("<I", new_snd_chunk_size)
    new_bank += new_snd_body
    new_bank += bank_bytes[block.chunk_end:]

    total_riff_size = len(new_bank) - 8
    struct.pack_into("<I", new_bank, 4, total_riff_size)
    return bytes(new_bank)


def fix_sound_data_info(orig_bank_bytes: bytes, new_bank_bytes: bytes) -> bytes:
    """**Critical, previously-missing step - found 2026-10-07 after a long
    debugging session ending in genuine audible artifacts in-game.** A
    `LIST` chunk near the start of the `.bank` RIFF container (before the
    `SND ` chunks) holds a "SoundDataInfo" table: one
    `{uint32 FSBOffset, uint32 Length}` pair per SND/FSB5 block, giving
    ABSOLUTE FILE OFFSETS. Neither this module's own
    `replace_sample_whole_entry()` nor an independent `fsbext`-based
    rebuild were updating this table - so after any resize, it goes
    stale. vgmstream refuses to open the result outright
    ("FSB: couldn't load bank N (encrypted?)" - a deeply misleading error
    message, nothing to do with encryption). The real FMOD runtime does
    NOT refuse outright, but silently reads from the wrong offsets for
    content past the resize point - this is what produced the "artifacts"
    reported in-game even though every other check (reparse, byte-
    identity of untouched samples, decode in our own tooling) passed.

    Call this on the output of `replace_sample_whole_entry()` (or any
    other bank rebuild) before writing/deploying it. `orig_bank_bytes`
    must be the bank `new_bank_bytes` was derived from (used to find each
    block's CURRENT stored table entry by its old offset+length, so the
    right table slot gets patched even though the bytes have moved)."""
    header_size = struct.unpack_from("<I", orig_bank_bytes, 32)[0]
    list_start, list_end = 28, 28 + 8 + header_size
    orig_blocks = find_fsb5_blocks(orig_bank_bytes)
    new_bank = bytearray(new_bank_bytes)
    new_blocks = find_fsb5_blocks(bytes(new_bank))
    assert len(orig_blocks) == len(new_blocks), \
        f"block count changed ({len(orig_blocks)} -> {len(new_blocks)}) - fix_sound_data_info assumes a 1:1 block correspondence"

    for ob, nb in zip(orig_blocks, new_blocks):
        old_len = ob.chunk_end - ob.fsb_start
        needle = struct.pack("<II", ob.fsb_start, old_len)
        table_pos = orig_bank_bytes.find(needle, list_start, list_end)
        assert table_pos != -1, (
            f"SoundDataInfo entry not found for block at {ob.fsb_start} (len {old_len}) "
            f"inside the LIST chunk ({list_start}-{list_end}) - bank layout may have changed, re-verify this function"
        )
        new_off = nb.fsb_start
        new_len = nb.chunk_end - nb.fsb_start
        struct.pack_into("<II", new_bank, table_pos, new_off, new_len)
    return bytes(new_bank)


def verify_splice(new_bank_bytes: bytes, orig_bank_bytes: bytes, target_idx: int, expected_new_data: bytes) -> None:
    """Reparses the spliced bank and asserts: (1) it still parses at all,
    (2) the target sample's decoded data matches what we intended to put
    there, (3) every other sample in every SND chunk of the bank is
    byte-identical to the original. Raises AssertionError on any failure.
    Call this before ever deploying a spliced bank."""
    orig_blocks = find_fsb5_blocks(orig_bank_bytes)
    new_blocks = find_fsb5_blocks(bytearray(new_bank_bytes))
    assert len(orig_blocks) == len(new_blocks), \
        f"SND chunk count changed: {len(orig_blocks)} -> {len(new_blocks)}"

    for ob, nb in zip(orig_blocks, new_blocks):
        onames = [s.name for s in ob.fsb.samples]
        nnames = [s.name for s in nb.fsb.samples]
        assert onames == nnames, "sample name order changed in one of the SND chunks"

    # Find whichever sample(s) actually changed bytes - should be at most
    # one (the target), everything else in every SND chunk untouched. Zero
    # changed is also valid - fsbankcl is deterministic, so re-splicing the
    # exact same source content that's already deployed legitimately
    # produces byte-identical output (a real no-op, not a bug; confirmed
    # 2026-09-24 re-running 007_replace_dub.py with an already-deployed
    # source file). More than one changed sample IS always a bug.
    changed_samples = []
    for bi, (ob, nb) in enumerate(zip(orig_blocks, new_blocks)):
        for i, (os_, ns_) in enumerate(zip(ob.fsb.samples, nb.fsb.samples)):
            if os_.data != ns_.data:
                changed_samples.append((bi, i, os_.name, ns_.data))
    assert len(changed_samples) <= 1, f"expected at most 1 changed sample, got {len(changed_samples)}: {changed_samples}"
    if not changed_samples:
        target_name = orig_blocks[0].fsb.samples[target_idx].name if orig_blocks else "?"
        assert expected_new_data == [s.data for b in orig_blocks for s in b.fsb.samples if s.name == target_name][0], \
            "no sample changed, but the new data doesn't match the target's existing data either - unexpected"
        print(f"       (note: target sample's encoded bytes are identical to what's already there - no-op, not an error)")
        return
    changed_block_idx, changed_sample_idx, changed_name, changed_data = changed_samples[0]
    assert changed_sample_idx == target_idx, \
        f"the sample that changed ({changed_name!r}, index {changed_sample_idx}) isn't the one we targeted (index {target_idx})"
    assert changed_data == expected_new_data, f"target sample {changed_name!r}'s data doesn't match the intended replacement"


VGMSTREAM_EXE = r"C:\Users\UserM\Documents\GitHub\SilentHill-Townfall-UA\001_TOOLS\vgmstream\vgmstream-cli.exe"


def verify_vgmstream_can_open(bank_path: str, sample_count_expected: int) -> None:
    """**The real, authoritative check - run this on every splice output
    before deploying, not just verify_splice().** Our own Python `fsb5`
    reparse (used by verify_splice) is lenient and will happily accept a
    bank with a stale SoundDataInfo table (see fix_sound_data_info) -
    confirmed 2026-10-07 this let a genuinely broken bank pass every
    check we had and produce audible in-game artifacts. vgmstream uses
    the real FSB5/bank-reading logic (the same one FModel is built on)
    and refuses outright on structural problems instead of silently
    reading garbage - the closest thing to "does FMOD actually accept
    this file" we can check without launching the game itself.

    Raises RuntimeError with vgmstream's own message if the bank won't
    open, or if the reported stream count doesn't match what's expected
    (a cheap sanity check that nothing got dropped)."""
    import subprocess
    result = subprocess.run(
        [VGMSTREAM_EXE, "-m", "-s", "1", bank_path],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"vgmstream could not open {bank_path} - the bank is structurally broken "
            f"(this is the exact failure mode fix_sound_data_info() exists to prevent - "
            f"did you call it?). vgmstream's own output:\n{result.stdout}\n{result.stderr}"
        )
    for line in result.stdout.splitlines():
        if line.strip().startswith("stream count:"):
            actual = int(line.split(":")[1].strip())
            if actual != sample_count_expected:
                raise RuntimeError(
                    f"vgmstream opened {bank_path} but reports {actual} streams, "
                    f"expected {sample_count_expected} - samples went missing somewhere"
                )
            return
    raise RuntimeError(f"vgmstream output didn't include a 'stream count:' line - unexpected:\n{result.stdout}")


def stream_index_of(bank_path: str, sample_name: str) -> int:
    """Returns the 1-based vgmstream `-s` stream index for `sample_name`
    inside `bank_path` - counts samples across every SND/FSB5 block in
    bank order. vgmstream's own index has no relation to our internal
    (block, idx) pair, and guessing/reusing a stale index from an earlier
    bank snapshot is exactly the mistake that cost real time 2026-10-07
    (indices shift whenever the bank is rebuilt) - always recompute this
    fresh against the actual file you're about to check."""
    blocks = find_fsb5_blocks(open(bank_path, "rb").read())
    n = 0
    for block in blocks:
        for s in block.fsb.samples:
            n += 1
            if s.name == sample_name:
                return n
    raise ValueError(f"{sample_name!r} not found in {bank_path}")


def verify_spliced_sample_signal(bank_path: str, sample_name: str,
                                  expected_channels: int | None, expected_slot: int | None,
                                  silent_rms_threshold: float = 0.001,
                                  clip_fraction_threshold: float = 0.0005) -> None:
    """**Catches exactly the bug class that got past every other check on
    2026-10-07**: `verify_vgmstream_can_open()` only confirms the bank
    opens and has the right TOTAL stream count - it never looks at the
    sample we actually just spliced. That let a real regression ship live
    twice: `IntroFlyover_71_DX` got re-encoded by fsbankcl as a genuinely
    2-channel stream (not just a mislabeled header - vgmstream really
    only decoded 2 channels) when the vanilla original is a real
    8-channel container, and separately `WakeUp_71_DX` kept the right
    channel COUNT (8) but had its real signal sitting in channel index 1
    while vanilla's real content is in channel index 2 (confirmed by
    RMS-probing the vanilla original directly - this project's
    `--slot 1` default documented in 004_build_multichannel_wav.py was
    simply wrong for both samples actually in use). Either bug reparses
    clean, byte-diffs clean on untouched samples, and opens fine in
    vgmstream's bank-level check - only actually decoding the target
    sample and looking at its channels catches them.

    Decodes `sample_name` out of `bank_path` via vgmstream (the real
    FSB5/Vorbis decoder - same reasoning as verify_vgmstream_can_open)
    and checks:
    - real channel count == `expected_channels` (skip if None - plain
      mono/stereo samples with no multichannel container don't need this)
    - the `expected_slot` channel actually carries signal (RMS above
      `silent_rms_threshold`) - catches wrong-slot and totally-silent
      splices
    - no channel is clipping (fraction of |sample| >= 0.999 above
      `clip_fraction_threshold`) - catches a too-hot source recording or
      a bad gain step surviving into the deployed file

    Raises RuntimeError with the specific measured numbers on any
    failure. Call this AFTER verify_vgmstream_can_open(), on the final
    deployed-or-about-to-be-deployed bank."""
    import subprocess
    import tempfile
    import wave

    idx = stream_index_of(bank_path, sample_name)
    with tempfile.TemporaryDirectory() as td:
        out_wav = f"{td}\\probe.wav"
        result = subprocess.run(
            [VGMSTREAM_EXE, "-s", str(idx), "-o", out_wav, bank_path],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"vgmstream could not decode {sample_name!r} (stream {idx}) from {bank_path}:\n"
                f"{result.stdout}\n{result.stderr}"
            )
        w = wave.open(out_wav, "rb")
        channels = w.getnchannels()
        width = w.getsampwidth()
        n_frames = w.getnframes()
        raw = w.readframes(n_frames)
        w.close()

    if expected_channels is not None and channels != expected_channels:
        raise RuntimeError(
            f"{sample_name!r}: spliced sample decodes to {channels} real channels, "
            f"expected {expected_channels} (vanilla's real layout) - fsbankcl silently "
            f"collapsed the multichannel container. Re-check the WAV fed to fsbankcl was "
            f"really {expected_channels}-channel right before encoding."
        )

    if width != 2:
        return  # float/other formats not analyzed further here, channel-count check above already ran

    import array
    samples = array.array("h")
    samples.frombytes(raw)
    n = len(samples) // channels
    for ch in range(channels):
        col = samples[ch::channels][:n]
        if not col:
            continue
        peak = max(abs(x) for x in col) / 32768.0
        clipped = sum(1 for x in col if abs(x) >= 32767) / len(col)
        rms = (sum(x * x for x in col) / len(col)) ** 0.5 / 32768.0
        if clipped > clip_fraction_threshold:
            raise RuntimeError(
                f"{sample_name!r} channel {ch}: {clipped:.4%} of samples are clipped "
                f"(peak={peak:.4f}) - source recording or fitting step is too hot, "
                f"re-normalize with headroom before encoding."
            )
        if expected_slot is not None and ch == expected_slot and rms < silent_rms_threshold:
            raise RuntimeError(
                f"{sample_name!r}: expected real signal in channel {expected_slot} (the "
                f"documented slot for this sample), but measured rms={rms:.6f} there - "
                f"looks silent. Wrong --slot, or the multichannel build step didn't run."
            )


def sha256_file(path: str) -> str:
    """Used for the vanilla-backup integrity manifest (see
    F:\\Games\\silenthill\\_VANILLA_BACKUP\\MANIFEST_sha256.txt) and for
    spot-checking that a bank wasn't touched when it shouldn't have been."""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()
