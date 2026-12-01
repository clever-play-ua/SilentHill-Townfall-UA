# Audio reference for dub production

## Current status — read this first (2026-10-07)

This doc is a chronological investigation log (kept below, real diagnostic
value - early sections are superseded in places, left intact for the
"why"). **This top section is the only part you need for day-to-day dub
work** - it reflects the pipeline as it actually stands today, after a
full day of root-causing why spliced lines sometimes played with audible
corruption, silence, wrong timing, or wrong volume despite every earlier
check passing clean.

### The one command you actually run

```
cd 003_AUDIO/tools
python 007_replace_dub.py \
    --sample IntroFlyover_71_DX --source-wav my_ukrainian_take.wav \
    --also-sample WakeUp_71_DX  --also-wav   another_take.wav \
    --channels 8
```

That's it for a Cinematics multichannel line. One command:
1. Backs up the current live bank (`000_WORK/audio_bank_backups/backup_original_bank/`,
   timestamped).
2. **Restores the sha256-verified vanilla original** from
   `F:\Games\silenthill\_VANILLA_BACKUP\` over the live bank first -
   every run starts from a known-clean base, never stacks onto a
   previous edit. `--keep-existing` skips this if you deliberately want
   to splice on top of the current live state.
3. For each `--sample`/`--also-sample`: reads the target's exact frame
   count from the bank, resamples/downmixes the source take, **aligns
   its lead-in pause to match the vanilla original's timing** (not just
   its total duration - see "Pause timing" below), peak-normalizes
   (boosts a quiet take, tames a hot one), trims/pads to the exact frame
   count, and - if the sample needs a multichannel container - builds it
   with the signal in the right channel slot.
4. Encodes every job via `fsbankcl`, then splices **all of them into the
   bank in ONE atomic pass** (critical - see "Splicing two samples at
   once" below), patches the bank's internal offset table, and verifies
   the result with `vgmstream` (not just our own lenient Python reparse)
   before declaring success.
5. Writes the result straight over the live bank - same filename, direct
   loose-file replacement (pak delivery is structurally impossible for
   FMOD audio, confirmed independently, see the historical log below).

An ordinary `Dialogue_EN.bank`/`Dialogue_JP.bank` line needs none of the
multichannel machinery - just drop `--channels`:
```
python 007_replace_dub.py --sample <lineID> --source-wav take.wav --bank "<path>\Dialogue_EN.bank"
```

**Need more than one Cinematics line live at once?** Always batch them
into ONE run via `--also-sample`/`--also-wav`, never two separate runs
back to back - see "Splicing two samples at once" below for exactly why.

### The bugs that made this necessary (2026-10-07, same day, found in order)

Four distinct, independently-confirmed bugs all masqueraded as "random
audio artifacts" before being isolated one at a time. Every fix below is
now automatic in `007_replace_dub.py`/`bank_fsb5.py` - nothing to
remember, but worth understanding so a NEW symptom doesn't get
misdiagnosed as a repeat of one of these.

**1. Stale offset table after a resize (the actual corruption).** A
`.bank` file (RIFF container) has a `LIST` chunk holding a
`SoundDataInfo` table - one `{offset, length}` pair per `SND`/FSB5 block,
as ABSOLUTE file offsets. Nothing was updating this table after a
splice resized a block - the real FMOD runtime didn't refuse to load the
result, it silently read audio from the wrong file offset. `vgmstream`
DOES refuse (`"couldn't load bank N (encrypted?)"` - misleading message,
nothing to do with encryption) - that refusal is what finally surfaced
the bug. Fixed by `bank_fsb5.fix_sound_data_info()`, called after every
resize; `bank_fsb5.verify_vgmstream_can_open()` makes this un-skippable
by actually trying to open the result with the real decoder before
declaring success.

**2. Splicing two samples into the same block breaks one of them.**
Even with bug #1 fixed, splicing `IntroFlyover_71_DX` and `WakeUp_71_DX`
(both live in the same ~176-sample block of `Cinematics_EN.bank`) via
two SEPARATE splice calls - in either order - left whichever one's
absolute file position ended up different from its vanilla original
decoding as 2 silent channels instead of its real 8, even though its
raw bytes were proven byte-identical to its known-good standalone
encode. Isolated down to exactly one variable: did this sample's
position move from where it sat in the original release build. Fixed by
`bank_fsb5.replace_multiple_samples_whole_entry()`, which splices
several samples in one block in a single atomic pass and zero-pads any
SHRINKING replacement back up to its original byte length (dead space
the decoder never reads - a sample's length is derived from where the
NEXT sample starts, not stored on its own entry) so nothing downstream
ever shifts from vanilla. A replacement that's LONGER than the original
is left to grow freely - confirmed fine, since growing only pushes what
comes after it, and nothing in this project's actual use touches two
multichannel-sensitive samples where one would end up downstream of a
growing one. **`007_replace_dub.py` always uses this atomic path - never
call `005_splice_single_sample.py`'s single-sample `splice()` twice in a
row into the same bank and expect both to stick.**

**3. Wrong channel slot.** The old `--slot 1` default was never actually
verified against the real vanilla files. RMS-probing a real vgmstream
decode of both `IntroFlyover_71_DX` and `WakeUp_71_DX` showed the real
signal sits in channel **2**, not 1. Fixed: `--slot` now defaults to 2.
`bank_fsb5.verify_spliced_sample_signal()` now checks this automatically
after every splice (decodes the JUST-spliced sample specifically and
asserts real signal is present in the expected slot) - `verify_vgm
stream_can_open()` alone only proves the bank opens and the TOTAL stream
count matches, never that any particular sample is actually audible.

**4. Pause timing and loudness.** `Cinematics_EN.bank`'s multichannel
cutscene stems are video-locked - the slot's total duration is fixed
regardless of language (EN and JP both use exactly 80.79s for
`IntroFlyover_71_DX`), and the vanilla EN original has an **18-second
pause before the first word** (camera flyover time before anyone
speaks). A dub take recorded with a much shorter lead-in, naively fit to
the slot's total duration, ends up with the whole performance shifted
~13s earlier than the video expects - sounds rushed, with the real pause
dumped as dead air at the very end instead of the start. Fixed:
`007_replace_dub.py::get_reference_lead_silence_frames()` decodes the
vanilla original via vgmstream, measures the pause before content in the
real channel, and `align_lead_silence()` strips the take's own lead-in
and replaces it with one of the reference's length - automatic for every
multichannel sample. Separately, `normalize_peak()` used to only reduce
a take if its peak exceeded the ceiling, never boost a quiet one - fixed
to always normalize to the ceiling in both directions (a transient click
in a quiet take was tripping the "don't touch it" branch while the
actual speech stayed well below the vanilla reference's loudness).

**5. Size-threshold corruption on long Cinematics samples (2026-10-15,
GOG migration deploy).** `MeetingTheMan_71_DX` (135.565s, vanilla
compressed data = 3,196,240 bytes) failed `verify_spliced_sample_signal()`
with clipping-like noise spread across ALL 8 channels (not just the real
slot) - first suspected to be a bad source take from the sound team, but
the user correctly pushed back ("клипинга кстати нет, там такой файл
звукари прислали" — "there's actually no clipping, that's just how the
sound team delivered the file") and a proper re-investigation found a genuine pipeline
bug. Bisected by re-encoding the SAME audio at different `fsbankcl
-quality` levels and splicing each in isolation:
- `-quality 40` → encoded size ≈881,280 bytes → splices clean.
- `-quality 50` → encoded size ≈921,152 bytes → silence in the target slot.
- higher quality / ≈1,043,072+ bytes → clipping-like noise across all 8
  channels.

Ruled out, one at a time: NOT position-shift from a neighboring sample in
the same block (reproduces spliced completely solo); NOT the atomic
multi-sample function specifically (reproduces identically with the older
single-sample `replace_sample_whole_entry()`); NOT content or language
(reproduces identically re-encoding and re-splicing the pure vanilla
English audio back into its own original slot - `test_vanilla_roundtrip.py`
style); NOT the `-write_peak_volume` flag (removing it only changes output
size by 8 bytes). Leading, UNPROVEN hypothesis: the per-entry `VORBISDATA`
extension chunk (type 11, holds a seek table that scales with duration -
1088 bytes for `MeetingTheMan_71_DX` vs 840 for `EnteringRoom204_71_DX` vs
456 for `SaveYourself_71_DX`) encodes something tied to the sample's
absolute byte offset in the bank, and that becomes self-inconsistent once
the compressed payload crosses some size threshold - not confirmed, just
the best remaining explanation after everything else was eliminated.

**Practical fix, not a root-cause fix:** re-encode the oversized sample at
a lower `fsbankcl -quality` (40 instead of the project's usual 75) to stay
under the danger threshold. Verified clean through the full
`007_replace_dub.py` pipeline end to end, though a tiny residual trace
survived even at quality 40 (0.0032% of samples clipped, ~1 in 31,250 -
about 21x less severe than the original failure, still well inside the
project's 0.05% clipping safety ceiling). **If a long/large Cinematics
sample fails verification with noise or silence spread across non-target
channels, try a lower `-quality` before concluding the source take is
bad** - that symptom shape is this bug's signature, not a content defect.
Root cause still open: if anything sounds off specifically in a long
Cinematics cutscene after a future dub pass, come back and dig into the
`VORBISDATA` chunk layout properly instead of re-applying the quality
workaround blind.

### What's actually deployed right now

Check the `SEGMENTxxx/FRAGMENTxxx/` and `SEGMENTxxx/MERGEDxxx/` folders
under the dub-production tree (`C:\Users\UserM\Desktop\SHT_UK\PART001\`
as of this writing - ask if it moved) for the current source-of-truth
list of what's recorded; cross-check against the live bank with
`bank_fsb5.stream_index_of()` + a vgmstream decode (see "Splicing it
in", above) rather than trusting this doc's date-stamped snapshot, which
goes stale fast. This is proof-of-production, growing segment by
segment - not a finished localization.

As of 2026-10-15: segments 1-4 deployed to a fresh GOG install
(`F:\Games\Townfall_GOG` - see "Moving to a new game install" below), 46
samples total spliced across both banks - 7 Cinematics bundles (including
`MeetingTheMan_71_DX` at the quality=40 workaround from bug #5 above) and
39 standalone `Dialogue_EN.bank` lines. Every sample independently
re-verified post-deploy (frame-exact length vs. vanilla target, genuinely
different content from vanilla, clip fraction ≤0.05%). Segment 5 is the
next iteration, not yet started.

Some fragments carry a newer `_v2` take that supersedes the original
delivery (e.g. `SEGMENT004/MERGED_001/..._EnteringRoom204_71_DX_UK_v2.WAV`)
- when building a job list, scan the production folder for `_v2`/`v2`
suffixes FIRST and prefer them over the base filename; nothing in the
tooling does this automatically, it's a manual folder-scan step before
every deploy.

### Moving to a new game install (e.g. Steam → GOG, or a fresh reinstall)

Done once already, 2026-10-15, migrating from `F:\Games\silenthill` to a
clean `F:\Games\Townfall_GOG`. Steps, in order:

1. **Update the two path configs**: `003_AUDIO/tools` reads `GAME_ROOT`
   from `002_TEXT/game_config.py` (also used by text tooling) and from
   `003_AUDIO/tools/tools.env`. Change `GAME_ROOT` in both to the new
   install path. Run `game_config.check()` to confirm the exe is found at
   `Townfall\Binaries\Win64\Townfall-Win64-Shipping.exe`.
2. **Confirm it's actually the same build before trusting any cached
   work.** Don't assume a "clean install" matches byte-for-byte - verify:
   - Re-extract `Dialoc_Base.dloc` from the new install's pak (UE5 IoStore
     - it's inside `Townfall/Content/Townfall/Dialoc/Dialoc_Base.dloc` in
     `pakchunk1-Windows.pak`, NOT `pakchunk0` which only holds DialocPlugin
     config - use `repak.exe list`/`unpack` to locate and pull it).
   - Hash-compare it against the cached `source/Dialoc_Base_ORIGINAL.dloc`
     from the prior install. If they differ, the cached text-extraction
     work may be stale and needs re-deriving against the new file.
   - Hash-compare all 4 live `.bank` files (`Cinematics_EN/JP.bank`,
     `Dialogue_EN/JP.bank`) against the prior install's
     `_VANILLA_BACKUP/MANIFEST_sha256.txt`. Identical hashes mean every
     splice/translation finding from the old install carries over with
     zero compatibility risk - this is what happened for the GOG move
     (all 4 banks and the dloc were byte-identical to the old install).
3. **Recreate `_VANILLA_BACKUP`** in the new install root: copy the 4 live
   `.bank` files there fresh (even if hashes matched step 2 - this backup
   belongs to THIS install going forward) and write a fresh
   `MANIFEST_sha256.txt` alongside them.
4. **Run both smoke-test suites** (`002_TEXT/run_smoke_tests.py`,
   `003_AUDIO/tools/run_smoke_tests.py`) against the new `GAME_ROOT` before
   doing any real deploy, to confirm the path change didn't silently break
   anything.
5. Redeploy text (pak) and audio (bank splices) from scratch against the
   new install - nothing carries over automatically, the old install's
   live `.bank`/pak files are untouched by any of this.

### Dialogue lines bundled inside Cinematics stems - check this BEFORE trusting a standalone splice

**Found 2026-10-08, cost real confusion before it was understood - read
this before assuming a `Dialogue_EN.bank` splice "didn't work."** Some
`Dialogue_EN.bank` lines are not only triggered as standalone samples -
the exact same line is ALSO pre-baked, word for word, into one
continuous multichannel `Cinematics_EN.bank` stem (a whole cutscene's
dialogue mixed into one audio file, same `71_DX`-suffix family as
`IntroFlyover_71_DX`/`WakeUp_71_DX`). During that specific cutscene, the
game plays the bundled Cinematics stem, not the standalone
`Dialogue_EN.bank` sample - so splicing the standalone line alone has
**zero audible effect** in that cutscene, even though it's spliced
correctly and plays fine everywhere else the line is triggered outside
a cutscene. This isn't rare: confirmed so far for pieces of
`St.Amelia_Sign`, the whole `Saving_Yourself` arc (10 lines in one
stem), `Town_Square_Introduction`, `Cold_Open_10` + the whole
`Meeting_the_Wall` arc, and `Entering_Room_204` + `Zoes_Call_To_Simon`.

**How to check whether a new line is bundled**, before assuming a
standalone splice will be audible in every context - decode the
candidate stem's real channel and search
`003_AUDIO/transcripts/Cinematics_EN_transcript.txt` (a full Whisper transcription of
all 180 `Cinematics_EN.bank` samples - keep this at 180/180; if a future
session finds entries missing again, re-transcribe just the gaps with
`009_transcribe_whisper.py --wav-dir <dir> --out <file>` on a mono
real-channel decode of each, see `003_AUDIO/tools/009_transcribe_whisper.py`'s
own docstring, and MERGE the result back into this real repo file, not
just a session scratchpad - that's exactly how the `MeetingTheMan_71_DX`
finding almost got lost between sessions) for the line's exact English
text. A match doesn't always mean the whole surrounding scene is
bundled too (e.g. a short line like "What the hell?" can coincidentally
recur in unrelated cutscenes) - check the words right before/after it in
the transcript actually correspond to neighboring locTags before
concluding a whole arc is bundled. Absence of a match is real signal
too: a thorough multi-speaker-scene check (every line in the sequence,
not just one) that comes up empty everywhere in all 180 stems means the
scene most likely plays as ordinary standalone `Dialogue_EN.bank`
triggers (gameplay-triggered ambient dialogue), not a cutscene - don't
assume bundling just because a scene "feels" cinematic.

**The `MERGEDxxx` folder convention** (lives alongside `FRAGMENTxxx` in
each `SEGMENTxxx/` dub-production folder): one folder per confirmed
Cinematics bundle, containing (a) the full original English reference
decoded from the vanilla bank's real channel (`ffmpeg -af pan=mono|c0=c2`
on a vgmstream decode - verify the real channel per-stem with
`002_detect_channel_slot.py`/an RMS probe first, it's usually but not
always slot 2), (b) a metadata JSON (same shape as an ordinary
`FRAGMENTxxx` JSON - `source_file: "Cinematics_EN.bank"`,
`archive_name`/`audio_id` = the stem name, a `lines` array in the ORDER
THEY'RE ACTUALLY SPOKEN in the stem, which does not always match the
locTags' own Line-number order - get the real order from the transcript,
never assume) and (c), once ready, the finished continuous Ukrainian
take as one file. Deploy a finished `MERGEDxxx` take the exact same way
as `IntroFlyover_71_DX`/`WakeUp_71_DX` - it's just another
`--sample <stem_name> --also-sample ... --channels 8` entry in the same
atomic `007_replace_dub.py` call as everything else currently live in
that bank (see "The one command you actually run" above for why
batching everything into one call matters).

### Where the vanilla reference lives

`F:\Games\silenthill\_VANILLA_BACKUP\{Cinematics_EN,Cinematics_JP,
Dialogue_EN,Dialogue_JP}.bank` + `MANIFEST_sha256.txt`. This is the ONE
source of truth `007_replace_dub.py::restore_vanilla()` reads from - if
the game is reinstalled/moved again, re-copy fresh vanilla banks here
and regenerate the manifest before splicing anything (the script refuses
to run without it rather than silently splicing onto an unknown base).

## What's here

- **`audio_map.csv`** — 814 voiced lines: `lineID` (= the audio filename,
  confirmed by spot-check against FModel's own audio player), `locTag`,
  `speaker`, `directedAt`, `audioLength_ms`, `EN_reference_text`. Built by
  `001_build_audio_map.py` straight from `002_TEXT/source/Dialoc_Base_ORIGINAL.dloc` —
  no audio extraction involved, pure metadata already sitting in that file.

## Extracting the actual audio (you do this step)

FModel already parses `Dialogue_EN.bank` / `Dialogue_JP.bank` natively — no
extra FMOD tooling needed, contrary to what I first assumed. In FModel:

1. Open `Townfall/Content/FMOD/Banks/Desktop/Dialogue_EN.bank` (Archives tab,
   or search "Dialogue_EN")
2. Its audio player/playlist lists every line by `lineID.ogg`/`.wav`
3. Right-click the package → **Export** (or select-all in the playlist →
   export) to dump every stream to disk as individual audio files
4. Do the same for `Dialogue_JP.bank` if Japanese reference is useful too

Once exported, match each file's name (the `lineID`) against `audio_map.csv`
to get its `locTag`, speaker, and English reference text — that's your
dub-session cue sheet.

## Putting a Ukrainian dub back in (once recorded) — SOLVED, 2026-09-22

Earlier version of this doc flagged this as unsolved R&D. It's now a
**verified working pipeline**, using `001_TOOLS/FMODBankTools/` (already
downloaded: `bmsbank.zip` = QuickBMS + a custom `bank.bms` script;
`fsbextbats.zip` = `fsbext.exe`, a dedicated FSB5 extractor/rebuilder).

Internally `Dialogue_EN.bank` is a RIFF (`FEV `) container holding 2
embedded FSB5 blobs (found by scanning for the `FSB5` magic). The larger
one (~39 MB) holds all 814 dialogue samples, Vorbis codec, 48kHz mono,
sample names = `lineID` (matches `audio_map.csv` 1:1).

**Full round-trip tested and confirmed byte-identical to the live game file:**

1. `quickbms.exe -o bank.bms Dialogue_EN.bank out\` — dumps both embedded
   FSB5 blobs as `00000000.fsb` (60416 B) / `00000001.fsb` (39127104 B,
   the real dialogue one).
2. `fsbext.exe -s out\00000001.dat -d out\00000001\ out\00000001.fsb` —
   unpacks all 814 samples to individual `.ogg` files named by `lineID`,
   plus a `.dat` rebuild-spec sidecar (required for step 3).
3. Replace the desired `<lineID>.ogg` file(s) in that folder with the new
   Ukrainian take (**not tested yet**: whether a replacement of a
   *different* size/duration than the original works cleanly — round-trip
   so far only proven with byte-identical content, see caveat below).
4. `fsbext.exe -s out\00000001.dat -d out\00000001\ -r new\00000001.fsb` —
   rebuilds a full FSB5 from the folder + spec. Tested unmodified: output
   was **byte-identical** to the original extracted FSB.
5. `quickbms.exe -o -w -r bank.bms Dialogue_EN.bank in\Dialogue_EN\` (with
   the rebuilt `.fsb` files placed in `in\Dialogue_EN\` under their
   original offset-based names, `00000000.fsb`/`00000001.fsb`) —
   reimports both FSB5 blobs back into a copy of `Dialogue_EN.bank`.
   Tested unmodified: resulting `.bank` was **byte-identical** to the live
   game's own `Dialogue_EN.bank`.

**CORRECTION (later same day) — the round-trip test above was misleading.**
It only proved the container-level copy works when content is *unchanged*.
Two real problems surfaced when trying to actually prepare a replacement:

1. **`fsbext`'s raw dump is not a real .ogg.** Its own `-h` help text says
   so explicitly: *"NOTE: OGG files are dumped as-is and are not
   playable"*. FMOD's FSB5 stores Vorbis samples as a stripped/custom
   packed stream (no standard Ogg page/container, setup header shared
   externally) — `fsbext` just writes those raw bytes with a `.ogg`
   extension, which no player can open.
   - **Fix for listening/reference purposes:** use `vgmstream` instead
     (already present on this machine: `C:\Program Files (x86)\Game
     Extractor\external_bins\vgmstream\vgmstream.exe`, and also bundled
     in the `foo_input_vgmstream` foobar2000 component). It correctly
     decodes "Custom Vorbis" FSB5 streams. Usage: get the FSB5 blob (via
     the `bank.bms`/quickbms extraction above), then
     `vgmstream.exe -m -s <subsong>` to read metadata (sample name =
     `lineID`), `vgmstream.exe -s <subsong> -o out.wav <file.fsb>` to
     decode to a real playable `.wav`. Subsong index ≠ lineID — has to be
     resolved by scanning `-m` output for `stream name: <lineID>`.
2. **`fsbext -r` (rebuild) does not transcode audio at all.** Its own
   help text: *"rebuilding was meant for old versions of FSB (<= 4), may
   work with mp3 files (or with -M), **it just put the raw files in the
   new archive**"*. Confirmed by reading `fsbext.c`'s `rebuild_fsb()` —
   it's a generic byte-copy across FSB header versions 1–5, with no
   codec-aware re-encoding step for Vorbis. This means: **dropping a new
   `.wav`/`.ogg` Ukrainian take into the extracted folder and running
   `fsbext -r` will NOT work** — it needs the replacement already encoded
   as FMOD's raw packed-Vorbis stream, which nothing in this toolset
   produces. My earlier "byte-identical round-trip = solved" claim only
   holds for *unchanged* content; it does not demonstrate real injection.

### UPDATE — generalized beyond dialogue: same result on `Music.bank`

Tested whether the problem is specific to `Dialogue_EN.bank`/the Dialoc
system, or general to all FMOD banks. Built a proper `~mods` pak (not a
loose-file hack this time) that overrides `Content/FMOD/Banks/Desktop/
Music.bank` with a deliberately, obviously different file
(`Dialogue_JP.bank`'s bytes, renamed) — if picked up, the main menu
should play Japanese voice audio instead of the normal menu music, an
unmistakable result either way.

**Result: main menu music was completely unaffected.** Same outcome as
every `Dialogue_EN.bank` test before it.

This is actually a useful, clarifying result: **the problem is not
specific to dialogue, Programmer Sound, or the Sequencer/Dialoc system.**
It's general to the whole `FMOD/Banks/Desktop/` folder — nothing placed
there, via loose file or `~mods` pak, gets read by the running game, for
any bank tested so far (Dialogue_EN, Music). Whatever the real
explanation is, it's a property of how this game loads FMOD banks in
general, not something specific to how dialogue lines are triggered.

### Also explored — UE4SS Lua runtime hooking (partial success, real leads found, no fix yet)

With a working UE4SS install for this exact game (confirmed via a known
Nexus mod for Townfall itself, "No Intro (Skip Startup)", whose
`main.lua` gave the correct working syntax for `RegisterHook` parameter
extraction: positional args, each needing `:get()` then `:ToString()` /
`:GetFullName()`):

- Confirmed `/Script/FMODStudio.FMODBlueprintStatics` and
  `/Script/FMODStudio.FMODAudioComponent` exist and are hookable.
  Captured real, correctly-decoded calls: dozens of `FMODAudioComponent:
  Play` for ambient `FmodSplineAudioEmitter` actors, and exactly one
  `PlayEvent2D` call — for an `FMODSnapshot` (`VignetteSceneTransitions`,
  a mixer-state transition), tied to the `Cold Open` mission, not to any
  specific dialogue line.
- **Confirmed `/Script/DialocPlugin.DialocSubsystem` exists** (found via
  `StaticFindObject` after `FindAllOf('Object')`-based class enumeration
  failed silently — `FindAllOf('Class')` returns nil in this UE4SS
  build for unknown reasons, `FindAllOf('Object')` works). This is the
  real native class behind the Dialoc plugin.
- Tried hooking ~20 guessed method names on `DialocSubsystem`
  (`PlayLine`, `TriggerLine`, `PlayDialogueLine`, etc.) — none matched
  (no UFunction found). The real method name is still unknown; guessing
  blind didn't hit it.
- Inspected `Master.strings.bank` (the FMOD event-path string table,
  never previously opened) — confirms `event:/Cinematics/.../SEQ_*`
  paths exist for cutscene sequences (`Chapter_1..8`, `Vignette/*`,
  `ColdOpen`, etc.), and pak listing (`retoc list --path`, previously
  run without `--path` so it only showed unresolved chunk IDs) confirms
  `Content/FMOD/Events/Dialogue/*.uasset` contains ~26 *generic*
  parametrized dialogue events (`Dialogue_Speaker_2D`,
  `Dialogue_Radio`, `Dialogue_Transmission`, etc.) — not one event per
  line. This is consistent with **FMOD Programmer Sound** (the
  documented, standard FMOD mechanism for exactly this — one generic
  event, actual audio selected by the game at runtime via a string key)
  being the real trigger mechanism, though this is still not directly
  proven, only inferred from the asset structure.
- No embedded/cooked `UFMODBank`-style asset for `Dialogue_EN`
  specifically was found anywhere in any pak (checked with properly
  path-resolved `retoc list --path`, not just the earlier broken
  unresolved-name scan) — so the "bank content is baked into a cooked
  uasset instead of the loose file" theory is **not confirmed** either.

**Current honest state:** we know the real plugin class
(`DialocSubsystem`), we know dialogue almost certainly uses Programmer
Sound (generic event + runtime key), and we've ruled out several
specific theories (process caching, file reversion, pak/IoStore-embedded
bank, dialogue-specific vs. general bank issue). We do not yet know the
actual method DialocSubsystem calls to trigger playback, which would be
needed to log the real programmer-sound key and confirm/deny whether our
FSB5 splice technique would work if delivery could be solved.

**Actual status: still unsolved for real content replacement.** Reading
is fully solved (quickbms + vgmstream). Writing new audio back requires
either: (a) finding/writing a proper FSB5 Vorbis packer (re-encode a WAV
to Ogg Vorbis with `oggenc`/similar, then strip/repack it into FMOD's
custom framing — the hard part is replicating FMOD's setup-header/
codebook scheme), or (b) switching the target sample's declared codec to
plain PCM (FSB5 supports PCM16/PCM8 alongside Vorbis per-sample — if
that's viable, a PCM replacement is a much simpler byte-level swap, no
custom Vorbis packing needed, but changes the sample header's mode field
and possibly breaks assumptions elsewhere), or (c) going through actual
FMOD Studio / fmod's own encoding SDK. Not yet investigated which of
these is realistic — next step before promising anything further.

---

## FINAL SUMMARY (2026-09-23) — what we actually know vs. what's still open

An entire second day was spent on this after the above. Real progress was
made; a full definitive end-to-end proof was not. Summarizing plainly so
a future session doesn't have to re-derive any of it.

### What is fully solved (high confidence)

- **Real encoder found and works:** the free FMOD Engine SDK
  (fmod.com/download → "FMOD Engine") ships `bin\fsbankcl.exe`, the
  official FSB5/Vorbis command-line encoder. `fsbankcl -format vorbis
  -quality 75 -no_loop -write_peak_volume -o out.fsb source.wav` produces
  a valid single-sample FSB5. Source audio must be resampled to match the
  original (this bank: 48000 Hz, mono) or playback will be wrong-speed.
  `-write_peak_volume` matters: the bank's original samples all carry a
  4-byte peak-volume metadata chunk (undocumented chunk type `13`) that a
  default-flags build omits, which would otherwise mismatch the target
  sample's existing header layout.
- **Surgical single-sample splice works and is byte-verified:** wrote a
  binary patcher (session scratchpad `splice_fsb2.py`, not yet moved into
  the repo) using the `fsb5` Python library's parsing logic as a map of
  the format. FSB5 layout: header → per-sample header table (8-byte
  packed word: next-chunk flag / frequency index / channel count /
  `dataOffset` in units of 16 bytes / decoded-sample-count, followed by
  optional chained metadata chunks — confirmed two chunk types exist per
  dialogue sample: `VORBISDATA` (crc32 + setup bytes, selects which of
  FMOD's shared Vorbis codebooks to use) and undocumented type `13`
  (4-byte peak-volume float) → name table → concatenated per-sample
  compressed data addressed by each sample's own explicit `dataOffset`.
  Because offsets are explicit per-sample (not implicit cumulative sums),
  replacing one sample only requires patching that sample's own header
  entry plus shifting every *subsequent* sample's `dataOffset` by the
  size delta (must be a multiple of 16 — both original and `fsbankcl`
  output happened to already be 16-byte aligned in this test, no extra
  padding needed). Verified by re-parsing the patched file with the same
  library: correct sample count (814), target sample's data matches
  exactly, and immediate neighbor samples are byte-identical to the
  originals — the shift didn't corrupt anything adjacent.
- **Mod packaging is solved and reused from the text pipeline:** same
  `repak`/`retoc` recipe as the Dialoc/font mod (mount `../../../`,
  version `V11`, path-hash-seed `3782250283`, empty companion
  `.utoc`/`.ucas`) builds a valid `~mods` pak containing a replacement
  bank at its correct virtual path. Confirmed via `repak info`/`list`
  that the resulting pak is well-formed.
- **Programmer Sound hypothesis (from earlier in this doc) — refuted.**
  Exported `Dialogue_EN.bank` to full structured JSON via FModel
  (`EventNodes`/`InstrumentNodes`/`WavEntries`/`SoundTable`/etc. — this
  is FModel's own FMOD bank parser, not just Unreal-side uasset
  properties). Searched the entire structure for "Programmer" —
  zero matches. The bank has only **27 `EventNodes`** for 814 samples,
  and the `InstrumentNodes` we inspected are `PlaylistBody` type
  (`PlaylistPlayMode_SmartRandom`, weighted `Entries` list of a handful
  of sample GUIDs each) — i.e. small fixed per-event sample pools for
  random-variation playback (footstep-style), not a global
  key-driven Programmer Sound lookup across all 814 samples.
- **Found the real lookup mechanism instead: `SoundTable`.** The bank's
  JSON export has a `SoundTable` section with parallel `Keys` (an array
  of 64-bit hash values — a classic FMOD string-hash scheme) and
  `Indices` (sample position numbers). This is almost certainly how a
  line's `lineID` (e.g. `"119f"`) gets resolved to an actual sample
  index at runtime: hash the key string, look it up in this table, get
  the sample index. This table lives in the same region of the file
  Process Monitor consistently showed being read on every single bank
  open (the `165888`/`231424` offset reads, present in literally every
  captured open/read/close cycle) — meaning it's read fresh from disk
  every time, not cached, which is good news for our splice (a freshly
  re-read table would reflect our shifted `dataOffset` for `119f`
  correctly).
- **Found the real native plugin class:** `/Script/DialocPlugin.
  DialocSubsystem`, confirmed to exist via `StaticFindObject` (UE4SS
  Lua). Its actual playback method name is still unknown — ~20 guessed
  names (`PlayLine`, `TriggerLine`, etc.) all failed to resolve to a
  real UFunction.
- **UE4SS Lua hooking technique confirmed correct**, using a real known-
  working example from a published Nexus mod for this exact game ("No
  Intro (Skip Startup)" for Silent Hill: Townfall): hook callbacks
  receive positional args `function(self, arg1, arg2, ...)`, and each
  arg needs `:get()` then `:ToString()` / `:GetFullName()` to become
  readable. Using this, captured real, correctly-decoded engine calls:
  `FMODAudioComponent:Play` firing constantly for ambient
  `FmodSplineAudioEmitter` actors, and one real `PlayEvent2D` call for
  an `FMODSnapshot` (`VignetteSceneTransitions`, a mixer-state
  transition tied to the `Cold Open` mission) — confirming the technique
  works, but neither of these calls is the dialogue line itself.
  `HookUObjectProcessEvent = 1` is enabled in `UE4SS-settings.ini` by
  default for this game, meaning a global `RegisterProcessEvent` Lua
  hook (logs *every* UFunction call engine-wide, filtered by name
  substring) is available and was set up — not yet run through an actual
  successful capture of the target line.
- **Process Monitor, used correctly (filtered to the game process from
  before launch), confirms real, useful facts:**
  - `Dialogue_EN.bank` genuinely gets opened via raw Win32 `CreateFile`
    directly on the absolute loose path — bypassing Unreal's own
    pak/IoStore virtual filesystem entirely. This is why the earlier
    `~mods`-pak override attempt (targeting the same virtual path) could
    never have worked for FMOD banks: FMOD's own runtime doesn't consult
    UE's file virtualization layer at all for its own file opens.
  - Every observed open/read/close cycle for this bank follows the same
    shape: read offset 0 (header + start of sample table), read the
    tail (near-EOF, length auto-adjusts to match the file's actual
    current size — confirmed reading our patched file correctly when
    deployed), read `165888`/`231424` (likely the `SoundTable` region),
    then two 64KB reads at an offset that **varies per line** — the
    actual targeted sample fetch. This is a real, working, per-line
    seek-based read pattern, not a naive whole-file load.
  - Across 5 separate careful captures (including ones correctly started
    before the main menu, before "New Game"), the two lines consistently
    caught were `IntroCutscene_Line5` ("Let me know, Simon...", the
    *last* line of the phone-call scene) and lines from **entirely
    unrelated scenes** (`Saving_Yourself_Line3/4/8`,
    `Confrontations_Push_Through_Line2/9`, `Answer_Zoes_Phone_Line0`) —
    consistent with some kind of preload/cache-warming behavior, not
    strictly in-order scene playback. `IntroCutscene_Line0` (`119f`,
    "Hey, Simon." — our actual target) was **never once** caught across
    all 5 attempts, including generously-windowed ones.

### What's still genuinely unknown / unresolved

1. **We have never captured, in a single test, the exact moment
   `IntroCutscene_Line0` (`119f`) is triggered while the patched bank
   was in place.** Every test either (a) confirmed the file gets opened
   for *other* lines correctly, or (b) reported an audible result
   ("still English") without a simultaneous capture proving that exact
   sample's read actually happened during that playthrough. These are
   not the same as a clean falsifying test.
2. Whether this specific line is delivered through the same seek-based
   `Dialogue_EN.bank` mechanism confirmed for other lines, or through
   something else entirely (a native Sequencer/cinematic audio track,
   possibly not going through `ProcessEvent` at all and therefore
   invisible to *any* UE4SS Lua hook, global or named) — not resolved.
   Checked `Cinematics_EN.bank` (520 MB, contains long pre-mixed
   cutscene stems like `TownSquareIntroduction_Cine`,
   `SimonAndRichardFinallyTalk`, `IntroFlyover` — full mixed
   dialogue+music+SFX tracks, minutes long) and `Vignettes.bank` (mostly
   short SFX, window smashes, breathing) for anything resembling this
   specific short line — no obvious match in either.
3. Full FMODEvent asset export (3374 `Content/FMOD/Events/*.uasset` +
   matching `.json`) confirmed these Unreal-side wrapper assets carry
   **zero** structural information (just `Type`/`Name`/`Class`/`Package`/
   `AssetGuid`) — the real event graph is compiled into the `.bank`
   files and is opaque without either FMOD Studio itself or continuing
   to reverse-engineer the bank's own binary structure (as done above
   for `Dialogue_EN.bank`'s `SoundTable`/`EventNodes`/`InstrumentNodes`).

### FMOD Studio project structure — what each top-level folder is

Standard FMOD Studio concepts (publicly documented by Firelight
Technologies, not game-specific), noted here since the game's own
`/Game/FMOD/` content tree mirrors this exactly:

- **Banks** — the compiled `.bank` files themselves (what we've spent
  all this time on). A bank is a *build target*: which Events/Buses/
  assets get grouped into one loadable unit. Covered extensively above.
- **Buses** — mixer routing channels. Every Event's output signal flows
  through a Bus (or chain of Buses) before reaching the final mix —
  this is where volume, effects (EQ, compression, limiting), and
  grouping live (e.g. a "Dialogue" bus, "Music" bus, "Ambience" bus).
  Hierarchical, like a submix tree in any DAW. 17 buses in this project.
- **Events** — the actual playable sound objects that game code
  triggers (`PlayEvent2D`, etc.) — what we've been calling "events"
  throughout. An Event references a Timeline of Instruments, which
  reference actual audio (samples in a Bank). Covered extensively above
  (`Content/FMOD/Events/...`, 3374 of them exported).
- **Ports** — external audio I/O hookups, typically for platform/
  hardware-specific output (e.g. routing audio to a controller's
  built-in speaker, VR headset-specific channels). Niche, unlikely to
  be relevant to dialogue playback. 2 in this project.
- **PrivateIntegrationData** — FMOD's own internal bookkeeping for the
  game-engine integration (Unreal plugin config/state), not gameplay-
  meaningful content. 2 entries.
- **Reverbs** — 3D reverb zone definitions, spatial reverb presets tied
  to physical regions of the game world (e.g. "small room", "large
  hall"). 3 in this project.
- **Snapshots** — mixer state presets: temporary overrides of Bus
  volumes/effects, activated/deactivated around specific moments (e.g.
  ducking music during dialogue, changing the mix on entering a room).
  This is what `FMODSnapshot` objects are — see the
  `VignetteSceneTransitions` finding above. Not audio content itself,
  a mixing preset. 2 in this project.
- **VCAs** (Voltage Controlled Amplifiers) — global volume-control
  groups that can scale multiple Buses at once from one fader. This is
  almost always what a game's Settings menu volume sliders
  (Music/SFX/Voice volume) actually control — moving one VCA fader
  scales every Bus routed through it simultaneously, without needing to
  touch each Bus individually. 14 in this project (plausibly one is a
  "Dialogue"/"Voice" VCA, worth checking if the volume-slider angle is
  ever revisited, but not something that helps with the *file
  replacement* problem this doc is about).

None of these (Buses/Ports/PrivateIntegrationData/Reverbs/Snapshots/
VCAs) hold the actual dialogue audio samples or reveal how a specific
line gets triggered — that lives in Banks/Events as covered above. Listed
here for completeness since the user asked what the whole `FMOD/`
top-level structure represents, not because any of them turned out to
be a new lead for the delivery problem.

### FMOD Profiler — tried, cleanly ruled out

The FMOD Engine SDK ships `bin\FMOD Profiler.exe`, the official live
diagnostic tool — connects over the network to a running FMOD
application and shows real-time event/channel/bank activity, which
would have definitively answered "does this line even go through FMOD's
normal event system and which sample does it actually use" without any
more guessing.

Checked whether the game listens for it: `netstat` on the game process
showed **zero TCP listeners** (only two unrelated UDP ports, 9763 and
11111 — not FMOD's protocol, which is TCP). Attempting to connect the
Profiler gave a clean, unambiguous result: *"Target has not enabled
profiling with `FMOD_INIT_PROFILE_ENABLE` in `System::init`."* — the
game's FMOD system was initialized without the profiling flag, which is
normal/expected for a commercial Shipping build (studios strip this for
release). This is a clean negative, not a configuration problem on our
end — no IP/port combination will ever make this connect, because the
game-side capability itself isn't compiled in.

### THE DEFINITIVE TEST — whole-bank silence, 2026-09-23

All previous tests suffered from one unresolved ambiguity: maybe the
patch was correct but we simply never captured the exact moment the
target line played. This test eliminates that ambiguity entirely.

**Method:** replaced *all 814 samples* in `Dialogue_EN.bank` with
silence of the exact matching duration/channel-count/codec (Vorbis,
same per-sample metadata chunks correctly rebuilt — reused and extended
the proven single-sample splice script to loop over every sample:
generated 814 silent WAVs matching each original's `samples`/`channels`
count via a small Python WAV writer, batch-encoded all of them in one
`fsbankcl` call, then spliced each into the bank sequentially with
running cumulative offset-shift tracking. Reparse-validated: 814/814
samples present, spot-checked several against the freshly-encoded
silent data — exact match). Packaged via the same proven `repak`/`retoc`
`~mods` pipeline (mod name `SilenceTest_P`) — not a loose-file hack.

**Result, user's own words: "100% диалогов есть"** ("100% of the dialogue is there") — every single line
of dialogue, across the whole playthrough, played completely normally
(full English voice audio, nothing silenced), despite every single
sample in the bank being replaced with silence.

**This is conclusive, not probabilistic.** There is no longer any "maybe
we missed the moment" — the *entire* bank was neutralized, for the
*entire* played session, and dialogue was unaffected. `Content/FMOD/
Banks/Desktop/Dialogue_EN.bank`, delivered through the exact same
`~mods` pipeline proven to work for the text/font mod, has **zero**
effect on in-game dialogue playback, full stop. Whatever fires dialogue
audio in this game does not read this file, under any tested delivery
mechanism (loose file, `~mods` pak), for any line.

Combined with everything else ruled out today (Music.bank same result,
Cinematics_EN.bank/Vignettes.bank/Master.bank checked with no match,
FMOD Profiler confirmed uninitialized in this build, DialocSubsystem's
real trigger method still unidentified) — the real audio source remains
genuinely unknown. It is not a delivery-mechanism problem on our end;
the content this specific game actually plays from is not the file we
have direct, verified, working write access to.

### Honest bottom line

Every individual capability needed to actually ship a working audio dub —
encode correctly, splice correctly, package correctly — is built,
tested, and verified in isolation. What's missing is a single clean,
uninterrupted end-to-end test: patch in place → cold start → play
specifically to `IntroCutscene_Line0` → capture (Process Monitor filtered
from before launch, or the UE4SS global `RegisterProcessEvent` hook,
already wired up and waiting) → listen to the actual result, all in one
uninterrupted run without losing the moment. That single test has not
yet successfully happened despite multiple attempts — not because any
known technique failed, but because the capture window kept missing the
actual trigger moment (see attempt log above). This is the concrete,
narrow, well-defined next step, not a re-opening of any of the broader
architecture questions above.

Always work on a **copy** of `Dialogue_EN.bank` — `quickbms -w` reimport
modifies the target file in place.

---

## UPDATE 2026-09-22 (evening) — real encoder found, splice works, but game doesn't pick it up

### The missing piece: FMOD's own encoder (`fsbankcl.exe`)

Downloaded the free **FMOD Engine SDK** (fmod.com/download → "FMOD Engine"
→ Windows, account required, this part the user did manually). It ships
`bin\fsbankcl.exe` — the real, official command-line tool that builds
`.fsb` files, including FSB5 + Vorbis (the exact format our bank uses).
This is the encoder piece that was missing all day.

```
fsbankcl.exe -format vorbis -quality 75 -no_loop -write_peak_volume -o out.fsb source.wav
```
`-write_peak_volume` matters — see below, the original bank's samples all
carry a 4-byte peak-volume metadata chunk that a default-flags build omits.

**Before encoding, match the source format to the original:** the game's
dialogue samples are all **48000 Hz, mono**. A take recorded at 44100 Hz
stereo (normal mic/DAW default) must be resampled first
(`ffmpeg -i in.wav -ar 48000 -ac 1 out.wav`) or `fsbankcl` will happily
encode it at the wrong rate/channel count and it'll play back
pitched/mono-summed wrong.

### Surgical single-sample splice — implemented and verified working

Rather than re-encoding all 814 lines through `fsbankcl` (lossy
regeneration of lines that don't need to change, and relies on the
rebuild reproducing the same sample order), wrote a direct binary patcher
using the `fsb5` Python library's parsing logic as reference
(`site-packages/fsb5/__init__.py` documents the exact bit-packed format).

**FSB5 layout that makes this possible:** header → sample-header table
(one packed entry per sample: an 8-byte word encoding `next_chunk` flag /
frequency index / channel count / **dataOffset** (in units of 16 bytes) /
decoded-sample-count, optionally followed by chained metadata chunks like
`VORBISDATA` (crc32 + setup bytes, selects which of FMOD's shared Vorbis
codebooks to use) and an unidentified-but-observed chunk type `13`
(4 bytes, looks like a peak-volume float, matches `-write_peak_volume`
output) → name table → concatenated per-sample compressed data, addressed
by explicit `dataOffset` fields, not implicit cumulative sums. Because
offsets are explicit, replacing one sample only requires patching that
one sample's header entry plus shifting every *subsequent* sample's
`dataOffset` by the size delta (which must be a multiple of 16 — both the
original and `fsbankcl`'s output happened to already be 16-byte aligned,
no extra padding needed in this test).

Script: `splice_fsb2.py` (ad hoc, in the session scratchpad — not yet
moved into the repo; TODO if this technique gets used for real).
Verified on `Dialogue_EN.bank`, sample `119f` (`IntroCutscene_Line0`,
"Hey, Simon."):
- Located sample index 40 of 814.
- Replaced its data (10848 → 16288 bytes, delta +5440) and its two
  metadata chunks (`VORBISDATA` crc32/setup, and chunk-13 peak value)
  with the values from a freshly `fsbankcl`-built replacement.
- Shifted `dataOffset` for samples 41–813.
- Patched `dataSize` in the FSB5 header, the containing RIFF `SND `
  chunk's size, and the outer RIFF container's total size.
- **Re-parsed the patched file with the same `fsb5` library and confirmed:**
  correct sample count (814), target sample's new data matches exactly,
  and immediate neighbor samples (`1180`, `11a4`) are byte-identical to
  the originals (i.e. the shift didn't corrupt anything adjacent).

This is a real, structurally-valid, byte-verified splice — not a
round-trip-with-no-changes test like the earlier (retracted) claim.

### But: swapping the live file did nothing in-game

Backed up the real `Content/FMOD/Banks/Desktop/Dialogue_EN.bank`, dropped
the patched copy in its place (this file is loose, not inside any pak —
see below), fully restarted the game, played through to the
`IntroCutscene_Line0` line. **Result: the original English line played,
unchanged.** Not silence, not corruption — the old content, as if the
file was never touched.

Confirmed this wasn't a "the write didn't actually happen" red herring:
re-checked the live file on disk immediately after — it still matched
our patched copy exactly (`cmp` byte-identical), not the original. So the
modified bytes genuinely were sitting at that path when the game ran;
the game just didn't read them from there.

**Ruled out:**
- Not shipped inside any `.pak`/IoStore container: checked all 5
  pakchunks (`pakchunk0`, `pakchunk0optional`, `pakchunk1`, `pakchunk10`,
  `pakchunk11`) plus `global.utoc`, both via `repak list` (legacy pak
  entries) and `retoc list` (IoStore directory index) — zero hits for
  `.bank` anywhere. So there's no higher-priority packed copy shadowing
  the loose file.
- Not a duplicate loose copy elsewhere: searched the entire game install
  folder for any other `Dialogue_EN.bank` — only one exists, at the path
  we edited.
- Not an engine-level cache under `%LOCALAPPDATA%\Townfall\Saved\` —
  checked, that folder only has crash logs, save games, and a shader
  pipeline cache, nothing FMOD/audio-related.
- Not a wrong-exe issue: only one `Townfall-Win64-Shipping.exe` exists on
  the machine, at the expected path.

**Not yet ruled out / real leading hypotheses:**
1. **The bank file on disk may be vestigial for Shipping builds.** UE+FMOD
   integrations sometimes cook a converted/embedded copy of referenced
   audio into `.uasset`/pak-resident resources at cook time, and the
   loose `.bank` next to the exe is a leftover from the FMOD project
   structure that Shipping doesn't actually open. This would mean the
   *real* audio data lives somewhere we haven't identified yet (not named
   `*.bank`, so our pak scan for `.bank` wouldn't have caught it).
2. Some FMOD-internal integrity/checksum check against `Master.bank` /
   `Master.strings.bank` silently rejects a bank whose content hash
   doesn't match an expected value, falling back to... something. Would
   need to actually observe FMOD's own error/log output to confirm (FMOD
   Studio API can log to a file/console if the game's logging is verbose
   enough — untested whether Townfall's logs capture this).
3. Something else entirely not yet considered.

**Recommended next diagnostic step (not yet done):** Sysinternals
**Process Monitor** (procmon, free from Microsoft, not currently
installed on this machine), filtered to the game's process and to file
reads under `Content/FMOD/` or anywhere else, triggered right as
`IntroCutscene_Line0` plays. This directly observes which file(s) the
process actually opens for that line, which would definitively confirm
or kill hypothesis 1 instead of guessing further.

Original `Dialogue_EN.bank` has been restored (not left in the
uselessly-patched state) — `cmp`-verified identical to the pre-test
backup at `000_WORK/audio_bank_backups/backup_original_bank/Dialogue_EN.bank.original`.

**Status: encoding + splicing pipeline is solved and verified. Getting
the game to actually load a modified bank is the new, still-open
problem — a different problem than the one this doc spent all day on.**

### UPDATE — retested with a confirmed genuine cold start, still no effect

Re-deployed the same patched bank a second time. User confirmed
explicitly that the *original* test (before any of the Process Monitor
detour) was already a genuine cold start — game fully closed via task
manager, relaunched from zero, not just a scene replay. So "maybe it was
cached from a still-running process" is **ruled out**, not just
unverified. The loose-file swap does not work, full stop, regardless of
restart hygiene.

Tried Process Monitor as a way to observe which file the game actually
opens for this line — captured a session, but ran into a dead end:
`Procmon64.exe`'s CLI-based `/SaveAs` (CSV/XML export) does not work in
this automation environment (exits immediately, no output file), most
likely because it needs an interactive GUI session/window station that
isn't available here, not because of a syntax mistake (tried multiple
argument forms). Direct string-extraction from the raw `.pml` binary
gets you the list of file paths the process touched, but **not** which
process/operation each belongs to (PML stores a deduplicated string
table separately from the timestamped per-event records, so
byte-proximity in the raw file is not a reliable proxy for
"same event" — confirmed this the hard way, the strings adjacent to
`Dialogue_EN.bank` matches turned out to be unrelated Windows
networking/registry strings, not game-process file operations).
Cleaned up the capture files (3.4 GB) rather than fight this further.

**Where this leaves us, honestly:**
- The FSB5 encode+splice technique (fsbankcl + `splice_fsb2.py`) is real
  and verified — reusable if a way to deliver it is ever found.
- The delivery mechanism is the actual unsolved problem, and it's a hard
  one: the game provably does not read `Content/FMOD/Banks/Desktop/
  Dialogue_EN.bank` from disk for this line, even on a clean cold start.
  Leading theory is still that Shipping builds get their real audio data
  from somewhere else entirely (cooked into `.uasset`/pak content under
  a name that doesn't contain "bank", so the earlier pak/IoStore scan
  for `.bank` wouldn't have found it) — unconfirmed.
- Automated Process Monitor tracing isn't viable in this tool
  environment. If this gets picked up again, it needs either: the user
  running Procmon interactively themselves (GUI Save-As is trivial,
  just needs a human at the keyboard) with a *filtered* capture (by
  process name, before hitting Record — a system-wide capture is
  multiple GB and impractical), or a completely different
  investigation angle (e.g. checking whether Unreal's own asset registry
  / FModel's `.usmap`-driven package browser shows any audio-typed
  asset referencing these lineIDs inside the paks, as opposed to
  hunting for the literal string "bank").

**Recommendation: park this.** Text localization (the actual deliverable)
is done and working (mod 0.3, 4185/4187 lines). Voice dubbing is a much
bigger, still-unsolved R&D problem with no clear next experiment that
isn't either expensive (deep pak/uasset reverse engineering) or requires
manual interactive tooling this session can't drive. Worth revisiting if
the user wants to invest real time in it, not worth further speculative
digging right now.

### FINAL confirmation — file-reversion theory also killed

One more targeted test, to close every remaining loophole in one shot:
deployed the patched bank, hashed it (MD5) *before* launch, had the user
do a genuine cold start, play through `IntroCutscene_Line0` (still
English), then **without closing the game**, confirmed via `tasklist`
that both `Townfall.exe` and `Townfall-Win64-Shipping.exe` were still
running, and re-hashed the live file on disk **while the process was
still up and had already played the line**.

Hash before launch: `f073eca9f7e214ccd21f874bcb88f979`
Hash while running, post-playback: `f073eca9f7e214ccd21f874bcb88f979`
— **identical.**

This rules out the last remaining theory (some anti-tamper/integrity
layer in the InsaneRamZes repack silently restoring the original file at
launch or on access). The patched bytes were sitting at that exact path
the entire time the game was running and had already played the (still
English) line. The game process, provably, never reads this file for
this content, under any tested condition. This is now a closed question,
not a "maybe try again" — the real audio source is genuinely elsewhere
and unidentified.

### CORRECTION (2026-09-23) — the "never reads this file" conclusion above was WRONG

Everything above this line was written after single-*sample*-splice tests
(one line patched inside an otherwise-original bank). Those tests are now
understood to have been unreliable for a different reason (see below), not
because the loose file path is unused. A cleaner, whole-*bank* test
overturns the conclusion completely.

**What actually happened, in order:**

1. Ran a full **Verify Integrity** (Steam/Epic) to get every FMOD bank
   back to pristine stock state — `Master.bank`, `Music.bank`,
   `Vignettes.bank`, `Cinematics_EN.bank`, `Dialogue_EN.bank`,
   `Dialogue_JP.bank`, etc. This matters: an earlier "100% dialogue
   present" pak test had been confounded by a stale, partially-patched
   loose `Dialogue_EN.bank` left over from earlier splice attempts — a
   clean baseline was required before any test result could be trusted.
2. On the clean install, renamed the real `Dialogue_EN.bank` aside (to
   `_Dialogue_EN.bank`) and put a straight copy of `Dialogue_JP.bank` in
   its place — **same filename, same absolute path**
   (`Content/FMOD/Banks/Desktop/Dialogue_EN.bank`), different (Japanese)
   content. No pak involved at all — direct loose-file substitution,
   confirmed as the only mechanism that can possibly work for FMOD banks
   (Process Monitor already established FMOD opens this path via raw
   Win32 `CreateFile`, completely bypassing Unreal's Pak/IoStore
   virtualization — a `~mods` pak structurally cannot intercept this,
   regardless of pak content).
3. Cold-started the game, played into the target scene.
4. **Result: dialogue played in Japanese.** Confirmed directly by the
   user in-game, not inferred from hashes or logs.

**Conclusion:** the loose `Content/FMOD/Banks/Desktop/Dialogue_EN.bank`
file absolutely *is* read by the running game for real dialogue audio.
The delivery mechanism (direct loose-file substitution, keeping the
original filename) works end-to-end. The earlier "provably never reads
this file" conclusion was testing something narrower than it appeared to
—  most likely the single-*sample* splice technique (patch one FSB5
sample inside an otherwise-untouched bank, `splice_fsb2.py`) has a bug
that makes FMOD's own (non-Python-`fsb5`-library) loader silently reject
or ignore just that one modified entry — passing our own Python reparse
check is not the same as passing FMOD's internal validation. A
whole-file substitution with a fully re-encoded, internally-consistent
bank (like the JP file, or the all-silence bank built by
`splice_all_silence.py`) sidesteps whatever that per-sample issue is.

**Updated status:**
- **Delivery mechanism: solved.** Direct loose-file replacement at
  `Content/FMOD/Banks/Desktop/Dialogue_EN.bank`, same filename, is
  confirmed live in-game. `~mods` pak is **confirmed structurally
  incapable** for FMOD bank content (both by Process Monitor evidence
  and by the fact the JP-swap only worked as a loose substitution) — do
  not attempt pak delivery for audio again.
- **Splicing at the whole-bank level: solved and now validated in-game**
  (the JP-swap is functionally the same operation as
  `splice_all_silence.py`'s output — swap in a complete, consistently
  re-encoded FSB5 bank under the original filename).
- **Splicing at the single-sample level (`splice_fsb2.py`): needs
  re-investigation.** It reparse-validates cleanly with the Python
  `fsb5` library but was never confirmed audible in-game before this
  correction, and given the whole-bank technique works, the leading
  hypothesis is a subtle per-entry validation mismatch (Vorbis setup
  CRC, the undocumented type-`13` peak-volume chunk, or an offset/size
  edge case) that FMOD's native loader is stricter about than the Python
  library. For an actual Ukrainian dub with per-line replacement (not a
  full silent/foreign-language swap), this needs a real retest now that
  we know the delivery path works — build one bank with only the
  Ukrainian sample(s) substituted (reusing the already-proven
  `splice_all_silence.py` machinery, since it processes the whole table
  uniformly rather than patching a single entry in place) and confirm
  in-game before assuming single-sample patching specifically is broken.
- File state after this test: `Dialogue_EN.bank`, `Dialogue_JP.bank`,
  and `Cinematics_EN.bank` were all restored to genuine stock content
  (verified by file size against pre-test backups /
  `000_WORK/audio_bank_backups/backup_original_bank/`). Note: no
  `Cinematics_JP.bank` backup exists and no evidence a separate
  Japanese-language cinematics bank exists in this install at all (the
  `_Cinematics_EN.bank`/`Cinematics_EN.bank` pair used during the test
  differed in size by only ~0.24%, consistent with being two copies of
  the same English content rather than a real language swap) —
  unconfirmed, not investigated further.
- **"Park this" recommendation from the previous section is retracted.**
  The actual blocker (delivery mechanism) is solved. What remains is
  production of real Ukrainian voice lines and re-validating the
  per-line splice technique in-game.

### CONFIRMED (2026-09-23) — single-sample splice works in-game, end to end

The open question from the correction above is now closed. Did a true
surgical single-sample replacement (not a whole-bank swap) on a live,
otherwise-100%-original bank, deployed it, and the user confirmed **it
plays correctly in-game.**

**What was targeted:** `Cinematics_EN.bank` (not `Dialogue_EN.bank`).
Investigating the "Hey, Simon" intro cutscene in FModel showed the line
isn't a discrete per-locTag sample the way normal dialogue is — it's part
of a full continuous audio stem, `IntroFlyover_71_DX.wav`/`.ogg`
(1:20 long, `_DX` = dialogue/dry stem, alongside sibling `_SFX` and `_MX`
stems for the same cutscene), living inside `Cinematics_EN.bank`, not
`Dialogue_EN.bank`. This matches the earlier `SEQ_CRTV_Signal_
BeginAgain_AnswerThePhoneSimon` FMODEvent lead — cinematic dialogue for
this scene is baked into a whole-scene stem, addressed by sample name,
not routed through `Dialogue_EN.bank`'s per-line `SoundTable`.

**Correction to an earlier wrong dismissal:** `Townfall_BonusContent`
was earlier written off in this doc as an unrelated Artbook/OST viewer
with "zero FMOD/Bank/Dialogue references." That was wrong — it contains
a full parallel `Content/FMOD/Events/JP/Cinematics/...` tree, including
a genuine Japanese version of this exact stem,
`IntroFlyoverAlternate_71_DX_JP.ogg`/`IntroFlyover_71_DX_JP.ogg`. That's
where the Japanese reference audio for this test came from (copied into
`000_WORK/audio_misc/` (was dub_test/IntroFlyover_71_DX_EN_JP/ at the time)). The earlier "unrelated" verdict
should not be trusted for other assets either — it was based on a
keyword scan of a pak listing, not an actual export/content check.

**Method (script: `003_AUDIO/tools/005_splice_single_sample.py`):**
1. Back up the target bank first, always (`Cinematics_EN.bank.original`
   in `000_WORK/audio_bank_backups/backup_original_bank/`).
2. Locate the FSB5 blob(s) inside the bank generically — scan for all
   `"SND "` RIFF sub-chunk tags, and for each, search the first ~64
   bytes of its body for the `FSB5` magic word to find the real start
   (there can be more than one `SND` chunk per bank; `Cinematics_EN.bank`
   has two — one with 176 samples including the target, one with 4
   unrelated samples). Don't hardcode offsets like earlier scripts did
   for `Dialogue_EN.bank` — different banks have different layouts.
   (`003_AUDIO/tools/find_fsb5_blocks_in_bank.py`)
3. Encode the replacement audio through the real FMOD encoder:
   `fsbankcl.exe -format vorbis -quality 75 -no_loop -write_peak_volume
   -o single.fsb source.wav` — same settings used throughout this doc.
   Source was `IntroFlyover_71_DX_JP.wav` (FModel's decoded PCM export
   of the Japanese stem), re-encoded fresh rather than reusing the raw
   in-bank Vorbis bytes, so `fsbankcl` builds fully self-consistent
   metadata (Vorbis setup/crc, peak-volume chunk) for the new content —
   no chunk-size mismatches to skip around, unlike the earlier
   whole-bank `splice_all_silence.py` approach.
4. Parse both the original sample's table entry and the freshly-encoded
   replacement's table entry with the low-level bit-packed reader (same
   `bits`/`bits_set` helpers as the other splice scripts). Take the
   entry **wholesale** from the new encode (its own frequency index,
   channel bit, chunk chain, Vorbis crc/setup, peak-volume value) rather
   than trying to patch fields in place — only the `dataOffset` sub-field
   gets overwritten, to point at the correct slot. This is more general
   than the earlier per-field patching in `splice_fsb2.py`/
   `splice_all_silence.py`.
5. Unlike the whole-bank script, this one **allows the replaced entry's
   byte length to differ** from the original (it happened to come out
   byte-identical here — 668 bytes both times — but the code doesn't
   depend on that). Every sample's table entry *after* the target gets
   its `dataOffset` shifted by the resulting data-size delta; entries
   before the target are untouched. Table-level `sampleHeadersSize` and
   `dataSize` header fields get patched to match.
6. Rebuild the data section (`old_data[:target] + new_sample_data +
   old_data[target_end:]`), rebuild the FSB5 blob, rebuild the `SND`
   chunk with its new size, then reassemble the whole bank file (bytes
   before the first `SND` tag unchanged, patched first `SND` chunk, then
   the second `SND` chunk and anything after it copied verbatim — it
   naturally lands at its new correct position since it's just appended
   after the resized first chunk). Patch the outer RIFF size field last.
7. Reparse-validate before deploying: full bank reparses, target sample's
   decoded data matches the new encode exactly, every other spot-checked
   sample (including ones in the *second*, completely untouched `SND`
   chunk) is byte-identical to the original.
8. Deploy as a direct loose-file replacement at
   `Content/FMOD/Banks/Desktop/Cinematics_EN.bank` (same filename —
   pak delivery is still impossible for FMOD content, see above).

**Result: confirmed working in-game by the user.** This resolves the
open question from the previous section — single-sample surgical
splicing, done this way (whole-entry replacement + proper resize
handling + real `fsbankcl` re-encode instead of raw byte copy), *does*
survive FMOD's native loader. The earlier `splice_fsb2.py`'s
never-confirmed-in-game status is now explained: it patched fields
in-place inside a fixed-size entry and skipped metadata chunks on any
size mismatch, silently leaving stale/inconsistent Vorbis setup data
behind for edited samples — likely exactly what made it fail natively
despite reparsing fine in Python. Any future per-line dialogue splicing
should use the `005_splice_single_sample.py` approach (whole-entry
replacement, resize-capable), not the older scripts.

**Status: the entire pipeline is now validated end-to-end** — encode
(`fsbankcl`) → locate → splice (resize-capable, single or multi-sample)
→ deploy (loose-file replacement, correct filename) → confirmed audible
in-game. What remains for a real release is purely content production:
actual Ukrainian voice recordings for each line, then running them
through this same pipeline.

### MILESTONE (2026-09-23) — first real Ukrainian voice line confirmed working in-game

The "Hey, Simon" intro cutscene line now plays in Ukrainian, in the
actual running game, replacing the original English. This is the first
successful end-to-end Ukrainian dub of any line. Source recording:
`000_WORK/audio_misc/ (was dub_test/IntroFlyover_71_DX_EN_JP/IntroUA.WAV at the time)`.

**First attempt was silent — real bug found and fixed:** deploying a
straightforward stereo re-encode of the Ukrainian recording (matched
duration/samplerate to the original, otherwise ordinary 2-channel audio)
played back as complete silence in-game, even though it reparse-validated
fine and structurally matched the successful JP-splice test from
earlier. Root cause, found by de-interleaving the original 8-channel PCM
exports of both `IntroFlyover_71_DX_EN.wav` and `..._JP.wav` and
measuring RMS/peak per channel:

```
EN: ch0 silent, ch1 = real speech (rms 1657), ch2-7 silent
JP: ch0-7 same pattern — speech only in ch1, rest near-silent (minor codec bleed)
```

**This sample is not a spatial/surround mix** — it's a **mono dialogue
signal placed in one fixed channel slot (index 1) of an 8-channel
container**, with the other 7 channels silent. The outer FSB5 table's
1-bit "channels" field reports `2` for this sample regardless (confirmed
true for the original EN/JP samples too, not just re-encodes) — that
field is not meaningful for this kind of multichannel cinematic stem;
the real channel count/layout lives in the Vorbis stream's own
identification header, which `fsbankcl` populates correctly from
however many channels the source WAV actually has. The earlier
successful JP test worked *because* the JP reference file was already a
genuine 8-channel WAV with the same slot-1 layout — an accidental
correct match, not something that was understood at the time.

**Fix:** downmixed the Ukrainian stereo recording to mono
(`(L+R)/2`), built a new 8-channel WAV with that mono signal placed at
channel index 1 and hard silence (zero) on the other 7 channels, then
ran it through the normal pipeline (`fsbankcl` → `005_splice_single_sample.py`
→ deploy). Confirmed working by the user immediately after.

**Practical checklist for any future `Cinematics_EN.bank` stem
replacement** (this does *not* apply to `Dialogue_EN.bank`, which uses
ordinary mono/stereo samples — already exhaustively verified across all
814 lines earlier in this doc):
1. Get/record the line, resample to the *exact* sample rate of the
   original sample (48000 Hz for `IntroFlyover_71_DX`) — don't rely on
   the source recording's native rate.
2. Trim/pad to the *exact* sample count of the original (not just
   "close" — get the frame count to match, or at minimum know the
   original's frame count and target it precisely). Sub-sample-accurate
   matching is achievable and was achieved here (0 sample difference).
3. **Check the original sample's real channel layout before assuming
   stereo or mono is correct** — decode the true original (e.g. via
   FModel's audio export, not just trusting the FSB5 table's channel
   field) and inspect per-channel RMS. If it's a multichannel container
   with content in only one slot, replicate that exact slot, not just
   "same channel count."
4. Encode via `fsbankcl -format vorbis -quality 75 -no_loop
   -write_peak_volume`.
5. Splice with `003_AUDIO/tools/005_splice_single_sample.py` (locate the
   right `SND`/FSB5 block first with `find_fsb5_blocks_in_bank.py` if
   working in an unfamiliar bank).
6. Deploy as a loose-file replacement at the bank's real path, same
   filename. Reminder: pak delivery is impossible for any FMOD bank
   content, this doc has confirmed this multiple times over.

**Open item, not yet done:** loudness/level matching. The Ukrainian
line was only downmixed and slotted correctly — no LUFS/RMS matching
against the original EN line's level was performed. It may sit louder
or quieter than the surrounding SFX/MX stems in the actual mix. Worth
checking once more lines are done and this stops being a one-off test.
