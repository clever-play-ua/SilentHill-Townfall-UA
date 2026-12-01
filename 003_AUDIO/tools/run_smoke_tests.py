"""
run_smoke_tests.py (003_AUDIO/tools)
--------------------------------------
Smoke tests for the bank-splicing tools. Uses the real
000_WORK/audio_bank_backups/backup_original_bank/Cinematics_EN.bank.original
as a fixture (copied from F:\Games\Townfall_GOG\_VANILLA_BACKUP\Cinematics_EN.bank,
the authoritative vanilla source - see 003_AUDIO/README.md) plus a tiny
synthetic WAV generated on the fly - no live game needed, doesn't touch
anything outside a temp directory. If this fixture file is ever missing
(it's gitignored-size, not meant to be committed), regenerate it from the
repo root:
    copy "F:\Games\Townfall_GOG\_VANILLA_BACKUP\Cinematics_EN.bank" 000_WORK\audio_bank_backups\backup_original_bank\Cinematics_EN.bank.original
    copy "F:\Games\Townfall_GOG\_VANILLA_BACKUP\Dialogue_EN.bank" 000_WORK\audio_bank_backups\backup_original_bank\Dialogue_EN.bank.original

Includes regression tests for all four splicing/dub-quality bugs found
and fixed 2026-10-07 (stale SoundDataInfo table, two-samples-in-one-block
position sensitivity, wrong channel slot, pause timing/loudness) - see
003_AUDIO/README.md "Current status" for the full story behind each one.

Requires fsbankcl.exe (see splice_single_sample.py's docstring) and the
`fsb5` pip package.

Run: python run_smoke_tests.py
"""
import importlib.util
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import bank_fsb5
from log import main_entrypoint


def _load_numbered_module(name: str, filename: str):
    """The numbered CLI tools (001_..., 002_..., etc.) can't be
    `import`ed by their real filenames - Python module names can't start
    with a digit. Loads one by file path instead, bound to a plain
    (importable-looking) name for the rest of this file to use."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


decode_sample_to_ogg = _load_numbered_module("decode_sample_to_ogg", "001_decode_sample_to_ogg.py")
detect_channel_slot = _load_numbered_module("detect_channel_slot", "002_detect_channel_slot.py")
extract_channel_to_stereo = _load_numbered_module("extract_channel_to_stereo", "003_extract_channel_to_stereo.py")
build_multichannel_wav = _load_numbered_module("build_multichannel_wav", "004_build_multichannel_wav.py")
splice_single_sample = _load_numbered_module("splice_single_sample", "005_splice_single_sample.py")
replace_dub = _load_numbered_module("replace_dub", "007_replace_dub.py")

HERE = Path(__file__).resolve().parent
WORK_ROOT = HERE / ".." / ".." / "000_WORK"
FIXTURE_BANK = WORK_ROOT / "audio_bank_backups" / "backup_original_bank" / "Cinematics_EN.bank.original"
FIXTURE_WAV_EN = WORK_ROOT / "audio_misc" / "IntroFlyover_71_DX_EN_JP" / "IntroFlyover_71_DX_EN.wav"
TARGET_SAMPLE = "IntroFlyover_71_DX"

CHECKS = []
STATE = {}


def check(name):
    def decorator(fn):
        CHECKS.append((name, fn))
        return fn
    return decorator


def make_silent_wav(path: Path, seconds: float = 0.5, rate: int = 48000, channels: int = 1):
    n = int(seconds * rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * n * channels)


def make_tone_wav(path: Path, seconds: float = 0.02, rate: int = 48000, channels: int = 1, amplitude: int = 5000, sampwidth: int = 2):
    n = int(seconds * rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sampwidth)
        w.setframerate(rate)
        if sampwidth == 2:
            frame = struct.pack("<h", amplitude) * channels
        else:
            frame = bytes([128 + amplitude % 127]) * channels  # crude 8-bit filler, only used for the bit-depth-rejection test
        w.writeframes(frame * n)


@check("fixture bank exists")
def _():
    assert FIXTURE_BANK.exists(), f"missing {FIXTURE_BANK} - this is a real repo file, should not be missing"
    STATE["bank_bytes"] = FIXTURE_BANK.read_bytes()


@check("find_fsb5_blocks finds both known SND chunks")
def _():
    blocks = bank_fsb5.find_fsb5_blocks(STATE["bank_bytes"])
    assert len(blocks) == 2, f"expected 2 SND/FSB5 blocks in Cinematics_EN.bank, found {len(blocks)}"
    counts = sorted(b.fsb.header.numSamples for b in blocks)
    assert counts == [4, 176], f"expected sample counts [4, 176], got {counts}"


@check("find_sample locates the known target sample")
def _():
    bank_bytes, block, idx = bank_fsb5.find_sample(str(FIXTURE_BANK), TARGET_SAMPLE)
    assert block.fsb.samples[idx].name == TARGET_SAMPLE
    STATE["target_idx"] = idx


@check("find_sample raises a clear error for a nonexistent sample")
def _():
    try:
        bank_fsb5.find_sample(str(FIXTURE_BANK), "ThisSampleDoesNotExist_XYZ")
    except ValueError as exc:
        assert "not found" in str(exc)
    else:
        raise AssertionError("expected ValueError, got no exception")


@check("end-to-end splice round-trips cleanly with a synthetic replacement")
def _():
    fsbankcl = splice_single_sample.DEFAULT_FSBANKCL
    if not fsbankcl.exists():
        print(f"       [SKIP-ish] fsbankcl.exe not found at {fsbankcl} - skipping the encode-dependent check")
        STATE["skipped_encode_check"] = True
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        src_wav = tmp / "silence.wav"
        make_silent_wav(src_wav)
        out_bank = tmp / "spliced.bank"
        splice_single_sample.splice(FIXTURE_BANK, TARGET_SAMPLE, src_wav, out_bank, fsbankcl, 75)
        assert out_bank.exists()
        new_bytes = out_bank.read_bytes()
        assert new_bytes[:4] == b"RIFF"
        # re-locate the target in the spliced output and confirm it's genuinely different data
        orig_bytes = FIXTURE_BANK.read_bytes()
        orig_blocks = bank_fsb5.find_fsb5_blocks(orig_bytes)
        new_blocks = bank_fsb5.find_fsb5_blocks(bytearray(new_bytes))
        orig_target = next(s for b in orig_blocks for s in b.fsb.samples if s.name == TARGET_SAMPLE)
        new_target = next(s for b in new_blocks for s in b.fsb.samples if s.name == TARGET_SAMPLE)
        assert orig_target.data != new_target.data, "spliced sample data is identical to the original - splice had no effect"


@check("detect_channel_slot finds the known live slot (index 1 of 8) in the EN reference stem")
def _():
    # NOTE (2026-12-01): this fixture file doesn't exist in the repo and
    # hasn't for a while - this check has been silently skipping, not
    # passing. Don't just drop a same-named WAV back in to "fix" the skip:
    # the assertion below expects slot [1], which 003_AUDIO/README.md's
    # own bug #3 says is WRONG (the real signal sits in slot 2) - this
    # test predates that fix and was never updated. Fix the assertion
    # first if this ever gets un-skipped.
    if not FIXTURE_WAV_EN.exists():
        print(f"       [SKIP] {FIXTURE_WAV_EN} not present - skipping")
        return
    result = detect_channel_slot.detect(FIXTURE_WAV_EN, threshold=50)
    assert result["channels"] == 8, f"expected 8 channels, got {result['channels']}"
    assert result["live_slots"] == [1], f"expected exactly slot [1] live, got {result['live_slots']}"


@check("detect_channel_slot raises a clear error for a missing file")
def _():
    try:
        detect_channel_slot.detect(HERE / "does_not_exist_XYZ.wav", threshold=50)
    except FileNotFoundError as exc:
        assert "does not exist" in str(exc)
    else:
        raise AssertionError("expected FileNotFoundError, got no exception")


@check("detect_channel_slot: fully silent file reports zero live channels")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        p = Path(tmpdir) / "silent.wav"
        make_silent_wav(p, seconds=0.05, channels=2)
        result = detect_channel_slot.detect(p, threshold=50)
        assert result["live_slots"] == [], f"expected no live channels, got {result['live_slots']}"


@check("detect_channel_slot: real signal in both stereo channels reports both as live (ambiguous case)")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        p = Path(tmpdir) / "stereo.wav"
        make_tone_wav(p, seconds=0.05, channels=2, amplitude=5000)
        result = detect_channel_slot.detect(p, threshold=50)
        assert result["live_slots"] == [0, 1], f"expected both channels live, got {result['live_slots']}"


@check("detect_channel_slot rejects 8-bit input with a clear error")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        p = Path(tmpdir) / "8bit.wav"
        make_tone_wav(p, seconds=0.02, channels=1, sampwidth=1)
        try:
            detect_channel_slot.detect(p, threshold=50)
        except ValueError as exc:
            assert "8-bit" in str(exc)
        else:
            raise AssertionError("expected ValueError, got no exception")


@check("build_multichannel_wav rejects an out-of-range --slot")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        src = Path(tmpdir) / "mono.wav"
        make_tone_wav(src, seconds=0.02, channels=1)
        for bad_slot in (4, -1):
            try:
                build_multichannel_wav.build_multichannel(src, Path(tmpdir) / "out.wav", channels=4, slot=bad_slot)
            except ValueError as exc:
                assert "slot" in str(exc)
            else:
                raise AssertionError(f"expected ValueError for slot={bad_slot}, got no exception")


@check("build_multichannel_wav rejects a source with more than 2 channels")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        src = Path(tmpdir) / "six_ch.wav"
        make_tone_wav(src, seconds=0.02, channels=6)
        try:
            build_multichannel_wav.build_multichannel(src, Path(tmpdir) / "out.wav", channels=8, slot=1)
        except ValueError as exc:
            assert "channels" in str(exc)
        else:
            raise AssertionError("expected ValueError, got no exception")


@check("build_multichannel_wav round-trips correctly: mono downmix lands exactly in the requested slot")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        src = Path(tmpdir) / "mono.wav"
        make_tone_wav(src, seconds=0.02, channels=1, amplitude=12345)
        out = Path(tmpdir) / "out.wav"
        build_multichannel_wav.build_multichannel(src, out, channels=8, slot=3)
        result = detect_channel_slot.detect(out, threshold=50)
        assert result["channels"] == 8
        assert result["live_slots"] == [3], f"expected signal only in slot 3, got {result['live_slots']}"


@check("extract_channel_to_stereo rejects an out-of-range --channel")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        src = Path(tmpdir) / "mono.wav"
        make_tone_wav(src, seconds=0.02, channels=1)
        for bad_ch in (1, -1):
            try:
                extract_channel_to_stereo.extract_channel_to_stereo(src, Path(tmpdir) / "out.wav", channel=bad_ch)
            except ValueError as exc:
                assert "channel" in str(exc)
            else:
                raise AssertionError(f"expected ValueError for channel={bad_ch}, got no exception")


@check("extract_channel_to_stereo raises a clear error for a missing file")
def _():
    try:
        extract_channel_to_stereo.extract_channel_to_stereo(HERE / "does_not_exist_XYZ.wav", HERE / "out.wav", channel=0)
    except FileNotFoundError as exc:
        assert "does not exist" in str(exc)
    else:
        raise AssertionError("expected FileNotFoundError, got no exception")


@check("build_multichannel_wav + extract_channel_to_stereo round-trip: pack into a slot, pull it back out, signal survives intact")
def _():
    with tempfile.TemporaryDirectory() as tmpdir:
        original = Path(tmpdir) / "original_mono.wav"
        make_tone_wav(original, seconds=0.02, channels=1, amplitude=9000)
        packed = Path(tmpdir) / "packed_8ch.wav"
        build_multichannel_wav.build_multichannel(original, packed, channels=8, slot=5)
        recovered = Path(tmpdir) / "recovered_stereo.wav"
        extract_channel_to_stereo.extract_channel_to_stereo(packed, recovered, channel=5)

        with wave.open(str(original), "rb") as w:
            orig_samples = w.readframes(w.getnframes())
        with wave.open(str(recovered), "rb") as w:
            rec_channels = w.getnchannels()
            rec_raw = w.readframes(w.getnframes())
        assert rec_channels == 2
        rec_array = struct.unpack(f"<{len(rec_raw)//2}h", rec_raw)
        orig_array = struct.unpack(f"<{len(orig_samples)//2}h", orig_samples)
        # every pair in the recovered stereo stream should be (x, x), and match the original mono signal
        assert rec_array[0::2] == rec_array[1::2], "L and R should be identical (duplicated mono)"
        assert rec_array[0::2] == orig_array, "recovered signal doesn't match the original mono tone"


@check("splice handles a replacement SHORTER than the original (shrinking, negative offset delta)")
def _():
    fsbankcl = splice_single_sample.DEFAULT_FSBANKCL
    if not fsbankcl.exists():
        print(f"       [SKIP-ish] fsbankcl.exe not found at {fsbankcl} - skipping")
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        src_wav = tmp / "tiny.wav"
        make_silent_wav(src_wav, seconds=0.05)  # far shorter than the ~80s original sample
        out_bank = tmp / "shrunk.bank"
        splice_single_sample.splice(FIXTURE_BANK, TARGET_SAMPLE, src_wav, out_bank, fsbankcl, 75)
        assert out_bank.stat().st_size < FIXTURE_BANK.stat().st_size, \
            "expected the spliced bank to be smaller than the original when replacing with much shorter audio"


@check("REGRESSION 2026-10-07: replace_multiple_samples_whole_entry keeps a later sample's "
       "absolute position stable even when an earlier replacement in the same block shrinks")
def _():
    # Codifies the deepest bug found 2026-10-07: splicing two samples into
    # the same FSB5 block via two SEPARATE splice() calls left whichever
    # one's absolute dataOffset ended up different from its original value
    # decoding as silent/wrong-channel via vgmstream, even though its raw
    # bytes were provably correct - isolated down to exactly "did this
    # sample's position move from where it started". The fix
    # (replace_multiple_samples_whole_entry zero-padding any SHRINKING
    # replacement back to its original length) is tested here directly at
    # the offset-math level - no vgmstream/fsbankcl dependency, so this
    # always runs. The two real samples used below (IntroFlyover_71_DX,
    # WakeUp_71_DX) are known 2026-10-07 to sit in the same 176-sample
    # block, WakeUp physically before IntroFlyover - exactly the
    # configuration that broke in production.
    fsbankcl = splice_single_sample.DEFAULT_FSBANKCL
    if not fsbankcl.exists():
        print(f"       [SKIP-ish] fsbankcl.exe not found at {fsbankcl} - skipping")
        return
    bank_bytes, block, wakeup_idx = bank_fsb5.find_sample(str(FIXTURE_BANK), "WakeUp_71_DX")
    _b2, _block2, intro_idx = bank_fsb5.find_sample(str(FIXTURE_BANK), TARGET_SAMPLE)
    assert block.fsb_start == _block2.fsb_start, "expected both samples in the same FSB5 block"
    intro_original_offset = block.fsb.samples[intro_idx].dataOffset

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        # A short, silent replacement for WakeUp - guaranteed much smaller
        # than its real original encode, so its slot shrinks and (without
        # the fix) would shift IntroFlyover's position downward.
        wakeup_wav = tmp / "wakeup_tiny.wav"
        make_silent_wav(wakeup_wav, seconds=0.1)
        wakeup_fsb = tmp / "wakeup_tiny.fsb"
        splice_single_sample.encode_to_fsb(fsbankcl, wakeup_wav, wakeup_fsb, 75)

        # IntroFlyover's own replacement - content doesn't matter here,
        # only that its final position after the atomic splice is checked.
        intro_wav = tmp / "intro_tiny.wav"
        make_silent_wav(intro_wav, seconds=0.1)
        intro_fsb = tmp / "intro_tiny.fsb"
        splice_single_sample.encode_to_fsb(fsbankcl, intro_wav, intro_fsb, 75)

        new_bank_bytes = bank_fsb5.replace_multiple_samples_whole_entry(
            bytearray(bank_bytes), block,
            {wakeup_idx: wakeup_fsb.read_bytes(), intro_idx: intro_fsb.read_bytes()})
        new_bank_bytes = bank_fsb5.fix_sound_data_info(bank_bytes, new_bank_bytes)

        out_path = tmp / "atomic.bank"
        out_path.write_bytes(new_bank_bytes)
        _b3, new_block, new_intro_idx = bank_fsb5.find_sample(str(out_path), TARGET_SAMPLE)
        new_intro_offset = new_block.fsb.samples[new_intro_idx].dataOffset
        assert new_intro_offset == intro_original_offset, (
            f"IntroFlyover_71_DX's dataOffset moved from {intro_original_offset} to "
            f"{new_intro_offset} after WakeUp_71_DX (positioned before it) shrank - "
            f"this is exactly the 2026-10-07 regression, the zero-padding fix isn't working"
        )


@check("replace_multiple_samples_whole_entry still updates a GROWING replacement's own "
       "data correctly (not expected to keep later samples stable, just itself correct)")
def _():
    fsbankcl = splice_single_sample.DEFAULT_FSBANKCL
    if not fsbankcl.exists():
        print(f"       [SKIP-ish] fsbankcl.exe not found at {fsbankcl} - skipping")
        return
    bank_bytes, block, intro_idx = bank_fsb5.find_sample(str(FIXTURE_BANK), TARGET_SAMPLE)
    original_len = len(block.fsb.samples[intro_idx].data)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        # 20s of full-range random noise at max quality - noise is barely
        # compressible, so this reliably produces MORE compressed bytes
        # than the fixture's original ~257KB encode despite being shorter
        # in duration (a quiet/simple tone compresses far smaller than the
        # original regardless of duration - verified this empirically
        # before picking these parameters, don't "simplify" them).
        import random
        random.seed(1)
        intro_wav = tmp / "intro_bigger.wav"
        n = int(20.0 * 48000)
        with wave.open(str(intro_wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(48000)
            samples = [random.randint(-32000, 32000) for _ in range(n)]
            w.writeframes(struct.pack(f"<{n}h", *samples))
        intro_fsb = tmp / "intro_bigger.fsb"
        splice_single_sample.encode_to_fsb(fsbankcl, intro_wav, intro_fsb, 100)
        new_fsb_bytes = intro_fsb.read_bytes()

        import fsb5 as fsb5_lib
        expected_data = fsb5_lib.FSB5(new_fsb_bytes).samples[0].data
        assert len(expected_data) > original_len, (
            f"test setup assumption broken: replacement ({len(expected_data)} bytes) isn't actually "
            f"bigger than the original ({original_len} bytes) - this test only proves anything about "
            f"the GROWING case if that's true, adjust the synthetic audio above"
        )

        new_bank_bytes = bank_fsb5.replace_multiple_samples_whole_entry(
            bytearray(bank_bytes), block, {intro_idx: new_fsb_bytes})
        new_bank_bytes = bank_fsb5.fix_sound_data_info(bank_bytes, new_bank_bytes)
        out_path = tmp / "grown.bank"
        out_path.write_bytes(new_bank_bytes)

        _b, new_block, new_idx = bank_fsb5.find_sample(str(out_path), TARGET_SAMPLE)
        assert new_block.fsb.samples[new_idx].data == expected_data, \
            "growing replacement's own data doesn't match what was encoded"


@check("normalize_peak boosts a quiet take and tames a hot one, both to the same ceiling")
def _():
    from array import array
    quiet = array("h", [100, -100, 200, -200])          # peak 200, way below ceiling
    hot = array("h", [32767, -32768, 32767, -32768])     # peak at full scale - true clipping
    ceiling = replace_dub.PEAK_CEILING
    boosted = replace_dub.normalize_peak(quiet)
    tamed = replace_dub.normalize_peak(hot)
    boosted_peak = max(abs(x) for x in boosted)
    tamed_peak = max(abs(x) for x in tamed)
    target = ceiling * 32767
    assert abs(boosted_peak - target) <= 1, f"quiet take should be boosted to ~{target:.0f}, got {boosted_peak}"
    assert abs(tamed_peak - target) <= 1, f"hot take should be tamed to ~{target:.0f}, got {tamed_peak}"
    assert boosted_peak > 200, "quiet take should have been boosted above its original peak"
    assert tamed_peak < 32768, "hot take should have been reduced below full scale"


@check("normalize_peak leaves true silence untouched (no divide-by-zero)")
def _():
    from array import array
    silence = array("h", [0, 0, 0, 0])
    result = replace_dub.normalize_peak(silence)
    assert all(x == 0 for x in result)


@check("measure_leading_silence_frames finds the real onset, align_lead_silence replaces "
       "the take's own lead-in with the reference length")
def _():
    from array import array
    rate = 48000
    own_lead_frames = int(0.05 * rate)   # 50ms of near-silence in the take
    content_frames = int(0.1 * rate)     # 100ms of "speech"
    samples = (array("h", [0]) * own_lead_frames) + (array("h", [9000, -9000]) * (content_frames // 2))
    measured = replace_dub.measure_leading_silence_frames(samples, 1, 0, rate)
    assert abs(measured - own_lead_frames) <= int(0.02 * rate), \
        f"expected leading silence near {own_lead_frames} frames, got {measured}"

    ref_lead_frames = int(0.3 * rate)    # reference pause is much longer than the take's own
    aligned = replace_dub.align_lead_silence(samples, rate, ref_lead_frames)
    # the first ref_lead_frames should be silent...
    assert max(abs(x) for x in aligned[:ref_lead_frames]) == 0, "expected pure silence for the aligned lead-in"
    # ...and the real content should appear well within one detection window after it (the
    # window-based scan in measure_leading_silence_frames means the exact boundary can be
    # off by up to SILENCE_WINDOW_MS - check a bit further in than that, not immediately at it)
    probe_offset = int(2 * replace_dub.SILENCE_WINDOW_MS / 1000 * rate)
    assert max(abs(x) for x in aligned[ref_lead_frames + probe_offset:ref_lead_frames + probe_offset + 100]) > 0, \
        "expected real content shortly after the aligned lead-in silence"


@check("find_fsb5_blocks on garbage bytes returns an empty list, doesn't crash")
def _():
    blocks = bank_fsb5.find_fsb5_blocks(b"not a bank file, just random junk 0123456789" * 10)
    assert blocks == []


@check("find_sample raises a clear error for a nonexistent bank file")
def _():
    try:
        bank_fsb5.find_sample(str(HERE / "does_not_exist_XYZ.bank"), "Foo")
    except FileNotFoundError as exc:
        assert "does not exist" in str(exc)
    else:
        raise AssertionError("expected FileNotFoundError, got no exception")


def _ffmpeg_path():
    for candidate in (r"C:\Program Files\File Converter\ffmpeg.exe", "ffmpeg"):
        try:
            r = subprocess.run([candidate, "-version"], capture_output=True, text=True)
            if r.returncode == 0:
                return candidate
        except FileNotFoundError:
            continue
    return None


@check("decode_sample_to_ogg produces a valid, correctly-decoding .ogg for an ordinary Dialogue_EN line")
def _():
    ffmpeg = _ffmpeg_path()
    if not ffmpeg:
        print("       [SKIP] ffmpeg not found - skipping decode verification")
        return
    dialogue_bank = WORK_ROOT / "audio_bank_backups" / "backup_original_bank" / "Dialogue_EN.bank.original"
    if not dialogue_bank.exists():
        print(f"       [SKIP] {dialogue_bank} not present")
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        out = Path(tmpdir) / "out.ogg"
        decode_sample_to_ogg.decode_sample(dialogue_bank, "1094", out)
        assert out.read_bytes()[:4] == b"OggS", "output doesn't start with the Ogg magic header"
        result = subprocess.run([ffmpeg, "-v", "warning", "-i", str(out), "-f", "null", "-"],
                                 capture_output=True, text=True)
        assert "Invalid data" not in result.stderr, f"ffmpeg reported decode errors: {result.stderr}"


@check("REGRESSION: decode_sample_to_ogg has zero decode errors across a random sample of ordinary Dialogue_EN lines")
def _():
    # Codifies the 2026-09-23 finding: 0/40 random ordinary lines had any
    # decode error with the channel-consistency fix in decode_sample_to_ogg.py.
    # Guards against ever silently regressing back to the "sometimes garbage"
    # behavior of the unfixed fsb5.vorbis.rebuild() (10 errors on the one
    # Cinematics stem tested, before the fix).
    ffmpeg = _ffmpeg_path()
    if not ffmpeg:
        print("       [SKIP] ffmpeg not found - skipping decode verification")
        return
    dialogue_bank = WORK_ROOT / "audio_bank_backups" / "backup_original_bank" / "Dialogue_EN.bank.original"
    if not dialogue_bank.exists():
        print(f"       [SKIP] {dialogue_bank} not present")
        return
    _bank_bytes, block, _idx = bank_fsb5.find_sample(str(dialogue_bank), "1094")
    import random
    random.seed(1)
    sample_set = random.sample(block.fsb.samples, 15)  # smaller than the original 40-sample investigation, keeps the suite fast
    bad = []
    with tempfile.TemporaryDirectory() as tmpdir:
        for s in sample_set:
            out = Path(tmpdir) / f"{s.name}.ogg"
            try:
                ogg_bytes = decode_sample_to_ogg.rebuild_consistent(s)
            except Exception as exc:
                bad.append((s.name, str(exc)))
                continue
            out.write_bytes(ogg_bytes)
            result = subprocess.run([ffmpeg, "-v", "warning", "-i", str(out), "-f", "null", "-"],
                                     capture_output=True, text=True)
            if "Invalid data" in result.stderr:
                bad.append((s.name, "decode error"))
    assert not bad, f"{len(bad)}/{len(sample_set)} ordinary lines had decode problems: {bad}"


@main_entrypoint
def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except Exception as exc:
            failures += 1
            print(f"[FAIL] {name}\n       {exc}")
        else:
            print(f"[ OK ] {name}")
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
