# SILENT HILL: Townfall — FMOD Audio Modding Guide

> **Status (2026-09-23):** merges what used to be two separate files
> (general UE5+FMOD modding theory, and Townfall-specific findings) into
> one. For the full chronological investigation (every dead end, every
> test, exact commands) read
> [`README.md`](README.md) (same folder) — this doc is the summary.
> For the text/subtitle side of the project, see
> [`Text_Modding_Guide.md`](Text_Modding_Guide.md).

## Setup — you need the official FMOD encoder, nothing else will work

**Audio for splicing MUST be encoded through `fsbankcl.exe`, FMOD's own
official command-line encoder.** This was confirmed the hard way this
project: a generic Vorbis/OGG encode (ffmpeg, Audacity export, etc.) will
produce a file that *looks* like valid Vorbis audio, but won't carry the
exact FSB5 metadata chunks (Vorbis setup/crc, peak-volume) that FMOD's
own native bank loader expects — it can reparse fine with the Python
`fsb5` library and still play as silence or garbage in the actual game.
There is no substitute; don't try to skip this by converting with
something you already have installed.

**How to get it:**
1. Go to [fmod.com/download](https://www.fmod.com/download) (free
   account signup required).
2. Download the **"FMOD Engine"** package (NOT "FMOD Studio" — that's the
   full GUI authoring tool, much bigger, not needed here) for your
   platform.
3. Install it. `fsbankcl.exe` ships inside it at
   `bin\fsbankcl.exe` (Windows path shown; adjust for other platforms).
4. It is **not bundled in this repo** (proprietary, not redistributable) —
   every machine that needs to splice audio needs its own install.
5. `005_splice_single_sample.py`'s default lookup path is
   `C:\Program Files (x86)\FMOD SoundSystem\FMOD Studio API Windows\bin\fsbankcl.exe`
   (matches a default Windows install location). If yours installed
   somewhere else, pass `--fsbankcl "<path>"` explicitly.

Also needed: `pip install -r requirements.txt` (just the `fsb5` package,
used for parsing/verification, not for producing game-ready audio).

## How UE5 + FMOD audio works, in general

Games built on Unreal Engine 5 with an FMOD Studio integration don't store
sound the way vanilla Unreal does. Audio isn't `.uasset`-based content
inside Unreal's own paks — it's owned and served by FMOD Studio's own
runtime, as `.bank` files, which the `FMODStudio` Unreal plugin plugs in
as an external layer on top of the engine, not through it.

A `.bank` file is a RIFF (`FEV `) container. The audio payload lives in
one or more `"SND "` sub-chunks, each holding a raw FSB5 blob (compressed
samples, usually Vorbis, plus a sample table) — a bank can have more than
one such chunk.

How a game maps a specific line/cue to a specific sample inside a bank is
an integration-specific choice, not a fixed rule. Models seen or
considered:

1. **Audio Table** — a flat `key → sample` table, sample name = a stable
   line ID.
2. **Whole pre-mixed stem per scene** — not per-line, several
   track-samples (dialogue/music/SFX) mixed together at runtime for one
   cutscene/sequence, addressed by name rather than by line.
3. **Programmer Sound / Instrument** — an Event asks the game for audio
   by key at runtime.
4. **External Audio** — audio outside any bank, as standalone files.

Don't assume which model applies without checking — the same game can
use more than one at once (see below).

### The fact that decides everything about mod delivery

**FMOD Studio, as integrated into UE5, does not read its own `.bank`
files through the engine's file system.** It makes its own direct OS
call (`CreateFile` on Windows) on the absolute disk path, completely
bypassing Unreal's `Pak`/`IoStore` virtualization. This follows directly
from FMOD being a third-party native SDK linked into the game, not
routed through Unreal's `IPlatformFile` — and was confirmed empirically
via Process Monitor tracing on a real game.

**Practical consequence, for any UE5+FMOD game where banks are loose
files on disk:** a `~mods`-style pak can never deliver audio content, no
matter how correct its contents are. The only mechanism that works is a
**direct loose-file replacement** — same filename, same path, no pak
involved.

### The gotcha that's easy to miss

FSB5's sample table encodes channel count in a single bit (1 or 2). For
real multichannel content, this field is **not reliable** — a sample can
report "2 channels" while the real signal, decoded to PCM, is a mono
line sitting in one fixed slot of an N-channel container with everything
else silent. Don't trust the table field; decode and inspect per-channel
energy before assuming a layout.

## What's confirmed specifically for Townfall

- Audio lives at `Townfall/Content/FMOD/Banks/Desktop/*.bank` — real,
  loose files: `Dialogue_EN.bank`, `Dialogue_JP.bank`,
  `Cinematics_EN.bank`, `Master.bank`, `Music.bank`, etc.
- `Dialogue_EN.bank`'s 814 lines are a straightforward **Audio Table**:
  ordinary mono/stereo FSB5 samples, sample name = `lineID`, matching
  `003_AUDIO/audio_map.csv` and `Dialoc_Base.dloc`'s `lineID` field 1:1.
- Some `Cinematics_EN.bank` stems are the **whole-scene-stem** model
  instead: a multi-second pre-mixed dialogue track for one cutscene
  (e.g. `IntroFlyover_71_DX`, "DX" = dialogue stem, alongside sibling
  `_SFX`/`_MX` stems), addressed by name, not per-locTag — and these
  specific samples hit the channel-slot gotcha above: FSB5 table says 2
  channels, real signal is mono in channel index **2** of 8 (verified
  2026-10-07 directly against the vanilla originals - see
  `003_AUDIO/README.md` "Current status" for the full, current-as-of-
  today splice recipe and every landmine found along the way; this guide
  stays at the level of general theory/background, not day-to-day specifics).
- **Programmer Sound was investigated and ruled out**: zero "Programmer"
  references anywhere in the bank structure; real Events use small
  `Playlist`-type instruments instead.
- **External Audio was investigated and ruled out** as the mechanism for
  dialogue.
- Pak delivery was tested and confirmed dead — including one early
  false-positive result that turned out to be a stale loose file
  confounding the test, not the pak actually doing anything.
- Direct loose-file replacement is confirmed live in-game twice: a full
  `Dialogue_EN.bank` ↔ `Dialogue_JP.bank` content swap changed the
  in-game language of dialogue, and a surgical single-sample Ukrainian
  splice into `Cinematics_EN.bank` played correctly.

## Working splice technique

**Production entry point: `tools/007_replace_dub.py`, one command** -
see `003_AUDIO/README.md` "Current status" for the exact invocation and
everything it does automatically (vanilla restore, frame fitting, pause
alignment, loudness normalization, multichannel packing, atomic splice,
real-decoder verification). The list below is what it's built FROM, for
when you need a lower-level piece on its own:
- `002_detect_channel_slot.py` — fast per-channel RMS/peak scan of a decoded
  WAV, finds which channel(s) actually carry signal (run this first on
  any new target sample, don't assume).
- `004_build_multichannel_wav.py` — builds an N-channel WAV with real content
  in one slot, silence elsewhere, per what the detector found.
- `006_extract_line.py` — pulls one line back out as a plain WAV (what's
  currently deployed, or a reference original) - its `KNOWN_MULTICHANNEL`
  dict is shared with `007_replace_dub.py`.
- `bank_fsb5.py` — locates any `SND`/FSB5 block in a bank, does
  whole-entry sample replacement (single or atomic multi-sample) with
  correct offset/size math, patches the bank's internal offset table,
  verifies the result against the real decoder.
- `005_splice_single_sample.py` — the single-sample CLI wrapper: encodes
  via `fsbankcl`, locates, splices, verifies, writes. `007` uses its
  `encode_to_fsb()` but does its OWN atomic multi-sample splice directly
  through `bank_fsb5.py` rather than looping this script - see
  `003_AUDIO/README.md` for why that distinction matters.

Key lesson from an earlier failed attempt: replace the *entire* table
entry from a real `fsbankcl` encode (its own Vorbis setup/crc, its own
metadata chunks) rather than patching fields in place inside a
fixed-size entry — in-place field patching reparses fine with the Python
`fsb5` library but silently fails FMOD's own native loader.

## Tools used

- **FMOD Engine SDK** (`fsbankcl.exe`, official CLI Vorbis/FSB5 encoder —
  download separately from fmod.com, not bundled in this repo).
- **FModel** (`001_TOOLS/FModel/`) — parses `.bank` files natively,
  including audio export/preview, no separate FMOD tooling needed for
  browsing.
- **`fsb5` (pip package)** — Python FSB5 parser/reparser, used for
  verification and, via `003_AUDIO/tools/001_decode_sample_to_ogg.py` (which
  fixes a real channel-count bug the plain library has - see "Known
  limits" below), for decoding samples back to real `.ogg` files with no
  FModel needed - confirmed 0-error on ordinary `Dialogue_EN.bank` lines,
  very occasionally imperfect on long Cinematics-style stems.
- **Process Monitor** — the tool that settled the pak-vs-loose-file
  question; must be filtered to the game's process name and started
  *before* launch, or captures are multi-gigabyte and useless.

## Known limits and gotchas (read before trying to go further)

Everything below came up in a real Q&A session (2026-09-23) about extending
the tooling into a full unpack/edit/repack workflow. Recording it so the
same ground doesn't need re-covering from scratch next time.

### `fsb5` (the pip library) cannot decode Vorbis on this machine

`ex.rebuild_sample(sample)` (the library's own decode-to-PCM path) throws:
```
LibraryNotFoundException: Could not load the library 'vorbis'
```
This is a missing **native** `libvorbis` on this system — the pure-Python
`fsb5` package shells out to a real vorbis decoder library via ctypes for
the actual audio decode, it doesn't implement Vorbis decoding itself. No
native libvorbis is installed/available here, so this path is dead on
this machine specifically (not necessarily dead on every machine — a
working libvorbis install would fix it, untested).

**Practical consequence:** there is currently no way to go from "raw
sample bytes inside a `.bank`" to "playable WAV" using pure Python in
this environment. Every WAV used for inspection/reference this entire
project (`002_detect_channel_slot.py`'s inputs, the EN/JP reference files)
came from **FModel's own export**, done manually through its GUI — FModel
has its own (working) decoder, unrelated to the `fsb5` pip package. `fsb5`
is only used here for *parsing structure* (header/table/metadata) and
*byte-level splicing*, never for decoding audio to something listenable.

**SOLVED (2026-09-23).** Two things were tried, in order:

1. First lead: FModel is itself an open-source .NET app (single
   self-contained `FModel.exe`, ~50MB, all dependencies bundled inside).
   Scanning its embedded strings turned up `NVorbisSource`,
   `VorbisReader`, `FModReader`, `FModProvider` — confirming FModel
   decodes Vorbis via **[NVorbis](https://github.com/NVorbis/NVorbis)**, a
   pure managed C#/.NET decoder with no native dependency. This would
   have meant writing a small separate .NET tool.
2. **Simpler fix, used instead:** `pip install pyogg` — a Python package
   that ships **prebuilt native `libvorbis.dll`/`libogg.dll`/
   `libvorbisfile.dll` for Windows**, no compiling anything. `fsb5`'s own
   `load_lib()` (in `utils.py`) already has a fallback: if it can't find
   a named library through the system, it looks for `lib<name>.dll` in
   the **current working directory**. So: copy `libvorbis.dll` and
   `libogg.dll` from pyogg's install folder (`site-packages/pyogg/`) into
   the working directory before calling `fsb5.vorbis.rebuild(sample)`,
   and the previously-failing `LibraryNotFoundException` path just works.

**CORRECTION — first write-up of this was too optimistic, verify by ear,
not just by file-size/exit-code.** Initial test used the `IntroFlyover_71_DX`
sample from `Cinematics_EN.bank` (produced a real `OggS`-magic 258,884-byte
file, ffmpeg "decoded" it to ~80.72s with only ~10 packet warnings logged)
and that got written up here as solved. It wasn't: listening to the
actual output revealed about a second of real audio followed by pure
noise/squeal for the rest. A handful of ffmpeg warnings on a huge sample
is not evidence of a good decode - always listen to the result, don't
trust exit codes or "close enough" durations alone.

**Root cause, confirmed:** `fsb5.vorbis.rebuild()`'s `rebuild_id_header()`
writes the Ogg identification header's channel count from `sample.channels`
— which comes from the same 1-bit FSB5 table field already established
elsewhere in this doc to be **unreliable for multichannel-slot samples**
(reports `2` for `IntroFlyover_71_DX`, whose real encoded data is 8
channels). The reconstructed header lies about channel count relative to
what the actual Vorbis bitstream was encoded as, and the decoder falls
apart shortly after start because of it.

**What's actually confirmed working:** tested the same `rebuild()` path
on an ordinary sample from `Dialogue_EN.bank` (name `1094`, table field
correctly says mono) — ffmpeg decoded it with **zero** errors, and it
was confirmed to sound correct by ear. So: **this pyogg-based decode path
is real and works, but only for ordinary mono/stereo samples** (which is
all ~814 `Dialogue_EN.bank` lines) — **not** for the special
multichannel-slot `Cinematics_EN.bank` stems, where it currently produces
garbage after the first second or so. Don't reach for it on a Cinematics
stem without either fixing `rebuild_id_header()` to use the *real*
channel count (would need decoding that from the raw Vorbis identification
packet inside `sample.data` itself, not the FSB5 table field) or falling
back to FModel's export for those specific samples.

**No separate .NET/NVorbis tool needed for the ordinary-sample case** —
this closes the "unpack half" blocker below using pure Python, for normal
mono/stereo content, once the two DLLs are present alongside the script.
For Cinematics-style multichannel stems, either fix the header-channel-count
bug above or keep using FModel's export; the NVorbis option is still on
the table as a more robust long-term replacement for both cases.

**Confirmed a second time on lines never touched before, to rule out the
first result being a fluke:** picked a random, previously-untouched line
from `audio_map.csv` (`1fc2` / `Inside_Clara_Tower_Line7`, a 28-second
"Exhibit Voice" line, table field mono) and extracted it with zero FModel
involvement - `bank_fsb5.find_sample()` + `fsb5.vorbis.rebuild()` with the
`pyogg` DLLs present, straight from `Dialogue_EN.bank.original`. ffmpeg
decode: zero errors, full 28.06s. Did the same for the same `lineID` in
`Dialogue_JP.bank.original` - also zero errors, 27.38s. Both confirmed
correct by ear (coherent speech in the expected language, not noise).
**This means: for ordinary `Dialogue_EN.bank`/`Dialogue_JP.bank` lines,
FModel is no longer needed at all, for either reading (this) or writing
(already true before today, via `005_splice_single_sample.py`) - full
autonomy on that side.** Only the Cinematics-style multichannel stems
still require FModel for read/inspection (splicing them still works fine
without it, see `005_splice_single_sample.py`).

**Follow-up, same day: the deployed Ukrainian splice itself was never in
doubt.** The noise was specifically a limitation of this new pyogg-based
decode path on the multichannel-slot sample type, not a sign anything was
wrong with the actual splice in the live game. Confirmed two independent
ways: (1) listening to `IntroFlyover_71_DX` through FModel directly
against the live deployed `Cinematics_EN.bank` — sounds correct; (2) a
direct byte comparison between the live deployed bank's sample data and
a fresh `fsbankcl` re-encode of the known-good source WAV
(`IntroUA_8ch.wav`) — `413984` bytes both sides, byte-identical. Lesson
generalized: when a *decode/inspection* tool shows something unexpected,
check whether the tool or the actual content is at fault before
concluding the content is wrong - a byte-identity check against the known
source (or FModel's own already-proven decoder) settles it either way
without guessing.

**Final proof, listened to directly by the user (2026-09-23):** built a
three-way comparison so the EN/JP/UA content for this exact line could be
heard side by side, no ambiguity:
```
000_WORK/audio_bank_backups/honest_3way_test/ (was dub_test/honest_3way_test/ at the time, long since cleaned up)
├── 1_EN_from_backup.wav              (English, from Cinematics_EN.bank.original)
├── 2_JP_from_bank.wav                (Japanese, same backup bank's JP stem)
└── 3_UA_currently_in_live_game.wav   (Ukrainian, byte-proven identical to the live deployed bank's sample)
```
All plain stereo (not the raw 8-channel exports - see the new tool
below for why that matters), all confirmed playing correctly. This is
the actual end-to-end proof the whole `IntroFlyover_71_DX` investigation
was building toward.

**New reusable tool from this exercise:**
`005_AUDIO/tools/003_extract_channel_to_stereo.py` — the companion to
`004_build_multichannel_wav.py`. Pulls one channel out of a multichannel WAV
(e.g. an 8-channel FModel export where only one channel has real signal)
into plain guaranteed-to-play-correctly stereo, for exactly this kind of
side-by-side listening comparison. Handing someone a raw 8-channel file
to "just listen to it" is unreliable - depending on the player, it can
come out silent, one-sided, or routed somewhere unexpected. Covered by
3 smoke tests including a full pack→extract round-trip check against
`004_build_multichannel_wav.py`.

### Chasing the multichannel-stem decode bug to its root cause (2026-09-23)

Picked back up after the correction above, with the explicit goal of full
FModel independence. Found the actual root cause and fixed it as far as
it can be fixed:

**The bug:** `fsb5.vorbis.rebuild()`'s `id_header` is built from
`sample.channels` (the FSB5 table's 1-bit field - only ever 1 or 2,
already established unreliable). Its `setup_header` is built separately,
via a completely different path: the sample's VORBISDATA `crc32` is
looked up in `fsb5.vorbis_headers.lookup`, a table of ~164 known FMOD
Vorbis presets, giving `(quality, channels, rate)` - and for
`IntroFlyover_71_DX`, that lookup returns **`channels=1`**, disagreeing
with the table field's `2`. The reconstructed stream ends up with an
id_header claiming 2 channels and a setup_header built for 1 - two parts
of the same Ogg stream disagreeing with each other. That inconsistency,
not "real channel count is secretly 8" as first assumed, is what corrupts
decoding.

**The fix:** use the crc-derived channel count (from the preset lookup)
consistently for *both* headers, ignoring the table field entirely. This
is exactly what `001_decode_sample_to_ogg.py`'s `rebuild_consistent()` does.
Confirmed by testing which of the two disagreeing values is actually
closer to correct: forcing channels=1 throughout → 4 decode errors (down
from 10 with the original inconsistent code); forcing channels=2
throughout → 14 errors, worse. Channels=1 is the real answer.

**The remaining 4 errors, fully localized:** bisected by re-encoding
increasing packet-count prefixes of the same sample and watching where
ffmpeg's error count jumped from 0 - all 4 are consecutive packets
3903-3906 out of 4036 total, landing exactly where the compressed packet
size collapses to a few dozen bytes (a natural fade-to-near-silence, ~2.6s
before the end of this 80-second file). Ruled out as the cause: block-type
transition (checked - all surrounding packets use the same 2048-sample
long block, no short/long switch there), quality value imprecision (swept
quality 48-54, error count identical at every value), and the forced
stereo-coupling flag in the header-regeneration call (disabled it,
identical result).

**Why it can't go to exactly 0 with this approach:** the VORBISDATA
metadata's `unknown` field (the bytes alongside the crc32) is only **644
bytes** for this sample - too small to be a real Vorbis setup header
(which run to low kilobytes even at modest quality), and its size roughly
matches ~80 entries for an 80-second file, consistent with a coarse
*seek table* (~1 entry/second) rather than codec data. FMOD does not
appear to store the byte-exact original setup per-sample anywhere
accessible - `rebuild()`'s approach of *regenerating* an equivalent
setup from `(quality, channels, rate)` via `vorbisenc` is therefore
necessarily an approximation, not a bit-exact reconstruction. It matches
closely enough for effectively all content, but can occasionally diverge
at extreme low-amplitude edge cases like a fade-to-silence tail.

**How much this actually matters, empirically: barely at all.**
Random-sampled 40 ordinary `Dialogue_EN.bank` lines (typical length, a
few seconds each) through the fixed decode path: **0/40 had any decode
error.** The residual imperfection appears to be specific to unusually
long samples (more packets = more chances to hit a rare edge case), not
a general problem. For the actual practical goal - reading/splicing the
814 real dialogue lines - **this is complete, verified FModel
independence.** For long Cinematics-style stems specifically, spot-check
with ffmpeg (or listen) rather than assuming a perfect decode.

**Tool:** `003_AUDIO/tools/001_decode_sample_to_ogg.py` - `--bank`
`--sample` `--out`, ships the consistency fix, auto-locates and
temporarily `chdir`s into `pyogg`'s install folder so its bundled DLLs
are found regardless of the caller's working directory (confirmed
necessary: neither `os.add_dll_directory` nor `PATH` satisfy `fsb5`'s
loader on Windows - only being in a directory containing the DLLs at
import time works, since `fsb5.utils.load_lib`'s only working fallback
checks `os.getcwd()` specifically). Covered by 2 smoke tests, including
one that codifies the "0/40 random lines" finding as a permanent
regression check.

### `.bank` and `.fsb` are not the same thing, and `fsb5` only understands one of them

`fsb5.FSB5(data)` requires `data` to start with the literal magic bytes
`FSB5`. A `.bank` file starts with `RIFF` — it's a totally different outer
container (FMOD Studio's own format, holding one or more embedded FSB5
blobs inside `"SND "` sub-chunks, each with a small non-zero prefix before
the actual `FSB5` magic starts). Handing a `.bank` file directly to
`fsb5.FSB5()` fails immediately with a magic-header mismatch.

This is exactly why `bank_fsb5.py` exists — `find_fsb5_blocks()` manually
scans for `"SND "` tags, computes each chunk's byte range, and locates
where `FSB5` actually starts within it, *before* handing that slice to
the `fsb5` library. There is no shortcut around this scan; don't assume
future FMOD/`.bank` work can skip it.

### `fsbankcl` builds a fresh `.fsb`, not a fresh `.bank`

`fsbankcl` genuinely builds new FSB5 content from scratch — no existing
FSB5 needed as a base, just source WAV(s) in. This is real "create from
zero" capability and is exactly how every splice in this project got its
replacement audio.

What it does **not** do: build a new `.bank` file with new Events, mixer
routing, buses, or GUIDs. A `.bank`'s outer RIFF container holds FMOD
**Studio project** metadata (`LIST`/`PROJ`/`BNKI` chunks etc.) — Event
definitions, mixer graph, routing — that only **FMOD Studio** (the full
GUI authoring application) generates, from a real Studio project file.
We don't have Townfall's source project, only its already-compiled
`.bank` output.

**This is the real ceiling on what this project's technique can do:**
replacing sample bytes inside an *already-existing, already-wired* Event
(what every successful splice this project did) is solved. Creating a
*brand new* Event/sound that never existed in the shipped game — with its
own mixer routing — is not solved, not attempted, and would need either
the real FMOD Studio + source project, or a from-scratch reverse-engineer
of the `LIST/PROJ/BNKI` chunk format (unexplored territory).

### FMOD's non-desktop SDK packages (HTML5/WASM, mobile, etc.) don't include `fsbankcl`

Checked directly (2026-09-23): the HTML5/WebAssembly FMOD Engine package
contains only the **Core API runtime** (`fmod.js`/`fmodL.js`/`fmodP.js` —
different logging/profiling/size builds of the same playback engine) plus
runtime usage examples (`playsound.js`, `dsp_custom.js`, `3d.js`,
`generate_tone.js`, etc.) — nothing related to encoding, Vorbis, or bank
building. This matches how FMOD is packaged in general: `fsbankcl` is a
build-time content-pipeline tool, bundled only with the native desktop
downloads (Windows/Mac/Linux), because content gets built once on a
developer's machine, never inside a runtime player. Don't go looking for
a browser-based or mobile-package shortcut to the encoder — it isn't
there by design.

### The "drag a `.bank` onto an .exe, get a folder of WAVs, edit, drag back" idea

Discussed as a natural next tool. Splitting it into its two halves:

- **Repack half (folder of edited WAVs → new `.bank`): straightforward,
  basically already solved.** `bank_fsb5.py`'s per-sample whole-entry
  replacement already does the hard part (offset/size math for one
  resized entry, shifting everything after it). Generalizing to "loop
  over every sample that has a matching replacement file in a folder,
  leave the rest alone" is a small extension of existing code, not new
  engineering.
- **Unpack half (`.bank` → folder of playable WAVs, automatically):
  solved.** Use `003_AUDIO/tools/001_decode_sample_to_ogg.py` (`pip install
  pyogg` first) — root-caused and fixed the channel-count inconsistency
  bug that caused garbage output on Cinematics-style samples (see "Chasing
  the multichannel-stem decode bug to its root cause" above). Confirmed
  0/40 error rate on ordinary `Dialogue_EN.bank` lines; long Cinematics
  stems can very occasionally have a handful of isolated packet errors
  at extreme low-amplitude moments (root cause understood: FMOD doesn't
  store byte-exact original codec setup per-sample, only an
  approximately-regeneratable one) - spot-check those with ffmpeg rather
  than assuming perfection, but FModel is no longer *required* for
  either case.
  The *repack* half is unaffected by any of this (it never decodes
  audio, only re-encodes fresh WAV input via `fsbankcl` and splices
  compressed bytes) and remains straightforward to package into a real
  `.exe` now. Both halves solved - a real drag-and-drop tool is now
  purely a packaging exercise (PyInstaller), not a research question.

## Current gaps

Two lines (`IntroFlyover_71_DX`, `WakeUp_71_DX`) have a confirmed working
Ukrainian dub, deployed via `003_AUDIO/tools/007_replace_dub.py` - one
command, with automatic pause-timing alignment and loudness
normalization against the vanilla original (see `003_AUDIO/README.md`
"Current status" for exactly what that does and why). The rest of
`Dialogue_EN.bank`'s ~814 lines and the other `Cinematics_EN.bank` stems
have no dub yet. Audio delivery is still a manual loose-file swap (no
automated deploy-to-players mechanism, unlike the text/font pak) - see
`003_AUDIO/README.md` for the honest current-status summary and open
follow-ups.
