# Project tool index

The goal of this file is to find the right script/binary in seconds,
without reading docstrings or re-googling the repo every time. If you
(or a future session of me) can't find something in 10 seconds — this
file is out of date, go fix it.

**Paths to ALL external tools (Python, ffmpeg, fsbankcl, vgmstream,
repak, etc.) — in `tools.env` at the repo root, read that first, don't
look them up again via `which`/`find`.** Especially important for
`python` — a bare `python` command in a Bash session doesn't always
resolve to the interpreter with all the needed packages (`fsb5`,
`pyogg`, `numpy`, `whisper`); the exact path is `PYTHON_EXE` in
`tools.env`.

Details/history of decisions — in `002_TEXT/FINDINGS.md` and
`003_AUDIO/README.md`. This file is only "what to run," not "why."

## Quick task lookup

| I want to... | Command |
|---|---|
| Build and deploy the text mod (dloc + fonts, pak into `~mods`) | `002_TEXT/002_import_json.py --target-language <language>` then `002_TEXT/003_build_and_deploy.py` |
| Export all the game's text to JSON for translation | `002_TEXT/001_export_json.py` |
| Split strings.json into CSV for Google Sheets | `002_TEXT/004_export_sheets_csv.py` |
| Patch fonts (Cyrillic) separately from the text | `002_TEXT/004_font_patch.py --deploy` |
| Check that the environment is set up (text) | `002_TEXT/run_smoke_tests.py` |
| Pull ONE line/sample out of a `.bank` file as WAV (fast, seconds) | `003_AUDIO/tools/006_extract_line.py --bank <path> --sample <name> --out line.wav` |
| **Reliably decode ANY sample from a `.bank` directly (no Python reconstruction, no guessing channels)** | `001_TOOLS/vgmstream/vgmstream-cli.exe -s <number> -o out.wav <path to .bank>` (number is the 1-based index of the sample in the bank; to find the name/number: `-m` instead of `-o`; to get the number from a name in Python — `bank_fsb5.stream_index_of(bank_path, sample_name)`) |
| **Insert/replace dub in a live bank (the whole pipeline, 1 command — the ONLY correct entry point for production)** | `003_AUDIO/tools/007_replace_dub.py --sample <name> --source-wav <file> [--also-sample <name2> --also-wav <file2> ...] --channels 8` — see `003_AUDIO/README.md` "Current status" for a full explanation of every step |
| Build an N-channel WAV with the signal in one slot (for Cinematics stems) | `003_AUDIO/tools/004_build_multichannel_wav.py --channels 8 --slot 1` |
| Find out which channel of a decoded WAV actually carries the signal | `003_AUDIO/tools/002_detect_channel_slot.py --wav <file>` |
| Check the environment (audio) | `003_AUDIO/tools/run_smoke_tests.py` |
| Build a lineID -> locTag/speaker/text map for all 814 dialogue lines | `003_AUDIO/001_build_audio_map.py` (already done, see `003_AUDIO/audio_map.csv`) |
| Unpack/inspect a `.pak` (Arabic/Thai patches etc.) | `001_TOOLS/repak/repak.exe list/get/unpack <pak>` |
| Browse/export game assets (fonts, textures, etc.) in a GUI | `001_TOOLS/FModel/extracted/FModel.exe` |
| Inspect/unpack a `.uasset` by hand | `001_TOOLS/UAssetGUI/UAssetGUI.exe` |

## `002_TEXT/` — text and fonts

| File | What it does |
|---|---|
| `001_export_json.py` | Exports `Dialoc_Base.dloc` (the game's proprietary localization XML format, NOT `.locres`) into a flat `strings.json` |
| `002_import_json.py` | Writes the filled-in `"ua"` fields from `strings.json` back into `Dialoc_Base.dloc`. `--target-language <language>` is required (which of the 12 slots to sacrifice) |
| `003_build_and_deploy.py` | Packs the `.dloc` + patched fonts into one pak and drops it in `~mods` |
| `004_export_sheets_csv.py` | Splits `strings.json` into CSV by category for Google Sheets (same format as the RE9 project) |
| `004_font_patch.py` | Patches "narrow" Latin fonts with Cyrillic (copies `.ufont` bytes from `Russian/Tinos*`/`fs-pixel-sans-unicode-regular`). See `--deploy` for a standalone pak |
| `game_config.py` | The ONE place with the path to the game (`GAME_ROOT`). Edit here or via `TOWNFALL_GAME_ROOT` |
| `run_smoke_tests.py` | Smoke tests for the text pipeline, no external dependencies |

**Important thing to remember, don't re-derive it:** of the 24 files in
`FONT_REPLACEMENTS`, only 10 actually lack Cyrillic (Cambo,
CharlesWright, Newsreader_OS x4, VP_Type pixel x2) — the other 14 are
patched needlessly (doesn't break anything, just redundant). Details —
`FINDINGS.md` section 3.2.

## `003_AUDIO/` — dubbing (FMOD `.bank` splicing)

**There's exactly one production entry point: `tools/007_replace_dub.py`.**
A full explanation of every step and all 4 bugs found on 2026-10-07
(with details on why and how each was verified) — in
`003_AUDIO/README.md`, section "Current status — read this first". The
table below is just "what exists / what to run."

| File | What it does |
|---|---|
| `001_build_audio_map.py` | Builds `audio_map.csv`: lineID -> locTag/speaker/EN text, from `Dialoc_Base_ORIGINAL.dloc` (pure metadata, no audio extraction) |
| `tools/001_decode_sample_to_ogg.py` | Decodes ONE sample from a `.bank` to `.ogg` using crc-matched Vorbis parameters. Reliable for normal `Dialogue_EN/JP.bank` lines. **Do NOT use directly for `Cinematics_*.bank` stems** — see `006_extract_line.py` |
| `tools/002_detect_channel_slot.py` | RMS/peak scan across channels of a decoded WAV — which channel actually carries the signal |
| `tools/003_extract_channel_to_stereo.py` | Pulls one channel out of a multichannel WAV into plain stereo for listening |
| `tools/004_build_multichannel_wav.py` | Builds an N-channel WAV with the signal in one slot (for Cinematics stems) |
| `tools/005_splice_single_sample.py` | Low-level SINGLE splice (encodes via `fsbankcl.exe`, inserts one sample). **Do not call it twice in a row for different samples in the same block** — breaks one of them (see README.md). `007_replace_dub.py` does not use it for multi-sample runs — only for the single-sample case, inside its own atomic logic |
| `tools/006_extract_line.py` | **Fast extraction path** — 1 command, figures it out itself: a normal line or a Cinematics stem, picks the channel count/quality itself and tries every channel by RMS. `KNOWN_MULTICHANNEL` in the file — add a new Cinematics sample there once you've verified it against a real FModel/vgmstream export |
| `tools/007_replace_dub.py` | **The only correct production entry point.** 1 command for N samples: backup -> restore vanilla bank -> resample/fit/align pause/loudness-normalize -> multichannel packing -> encode -> **atomic** splice of all samples at once -> verify via vgmstream -> deploy |
| `tools/bank_fsb5.py` | Shared helpers: `find_sample()`, `find_fsb5_blocks()`, `replace_sample_whole_entry()` (single splice), `replace_multiple_samples_whole_entry()` (atomic multi-splice, see README.md), `fix_sound_data_info()`, `verify_vgmstream_can_open()`, `verify_spliced_sample_signal()`, `stream_index_of()`. Imported by the others, not run directly |
| `tools/wav_utils.py` | Shared read/write/downmix/deinterleave helpers for 16-bit PCM WAV |
| `tools/run_smoke_tests.py` | Splicing smoke tests against the real `Cinematics_EN.bank.original` fixture |

**If the dub sounds "wrong" after splicing** (artifacts, silence, wrong
channel, pause doesn't match, too quiet) — four classes of this bug have
already been found and fixed AUTOMATICALLY inside
`007_replace_dub.py`/`bank_fsb5.py` on 2026-10-07. A full description of
each (symptoms, how it was diagnosed, the exact fix) — `003_AUDIO/README.md`.
Don't re-diagnose from scratch — read README.md first, then the
`git log`/docstrings of these two files, before hypothesizing.

**Fifth class (2026-10-15, NOT automatic — manual workaround)**: a
long/large Cinematics sample (`MeetingTheMan_71_DX`, 135.6s) breaks when
spliced at the standard `-quality 75` — silence or noise-like clipping
immediately in ALL 8 channels, not just the target slot. This is a
pipeline bug (reproducible even with pure vanilla content respliced back
into its own place), NOT a defect in the source from the voice team —
root cause not found (working hypothesis: the `VORBISDATA` seek-table
chunk, see README.md), but there is a workaround: re-encode the sample
via `fsbankcl` at `-quality 40` instead of 75, which keeps the encoded
size under the threshold (~881KB is safe / ~921KB+ breaks for this
specific sample — the threshold differs per duration, re-bisect for each
newly-broken sample). The full bisection and what's been ruled out —
`003_AUDIO/README.md`, "The bugs that made this necessary", item 5.

**If a line is spliced correctly but the cutscene still plays English
anyway** — that's not a splicing bug, it's a different phenomenon: the
line may be ALSO duplicated separately inside a merged Cinematics stem
(a whole cutscene as one audio file). See `003_AUDIO/README.md` section
"Dialogue lines bundled inside Cinematics stems" — that section also
covers how to check (`003_AUDIO/transcripts/Cinematics_EN_transcript.txt`,
keep it at 180/180) and the `MERGEDxxx` folder convention in
`SHT_UK/PART001/SEGMENTxxx/`.

**The game path can change again on reinstall.** `GAME_ROOT`
(`002_TEXT/game_config.py`) is the ONE place that needs fixing. If edits
"don't take" with no visible error, the first thing to check is whether
`GAME_ROOT` points to the same place the game is actually launched from
(the old path can silently "exist" as an incomplete leftover after a
reinstall).

**vgmstream is a real decoder, not a Python reconstruction.**
`vgmstream-cli.exe -s N -o out.wav <bank>` reads the `.bank` directly,
knows FMOD's real "Custom Vorbis" codebook (not an approximation), and
always reports the correct channel count. Use it for ANY check of "what
is actually in the bank right now" — don't trust your own Python reparse
(`fsb5` lib) as the final check, it's lenient and will pass things that
`vgmstream`/real FMOD would not. Known gotchas of the Python path
(`006_extract_line.py`, the crc32 table can lie about channel count even
with 0 decode errors) are written up in `006_extract_line.py`'s own
docstring — don't re-derive them.

**WAV-header bug that breaks the waveform preview in CapCut (but not the
sound itself):** ffmpeg always writes a `LIST/INFO` chunk between `fmt`
and `data`, even with `-map_metadata -1`. CapCut can't skip it when
building the preview — the sound plays fine but the waveform on the
timeline is empty. Fixed by re-saving through Python's `wave` module
instead of raw ffmpeg output.

## `005_TEXTURES/` — extracting and repacking textures (2026-12-01, in progress)

**The on-disk format is `PF_BC7` (compressed), not `PF_R8G8B8A8`** — that
was a mistake in session 1's notes (`CTexture.PixelFormat` turned out to
be the format AFTER decode, not what's actually in the file). Check
`PlatformData.PixelFormat` BEFORE calling `Decode()` if you need to go
through CUE4Parse again.

**Goal — autonomy from .NET**, progress so far:
- Finding an asset from a screenshot — `005_TEXTURES/tools/search_assets.py
  <keyword>` against the committed `005_TEXTURES/AssetRegistry.bin`
  (pure Python, no .NET, done).
- Decoding BC7 -> PNG — `pip install texture2ddecoder` genuinely decodes
  the real on-disk bytes (text lands exactly where it should), but the
  color channels come out swapped — a small unresolved bug, not a
  structural one.
- Encoding PNG -> BC7 — `pip install texfury`, produces byte-for-byte the
  same size as the original. Done.
- Repacking back into the game — **the mechanism is confirmed live**:
  `retoc.exe to-legacy` -> edit bytes -> `retoc.exe to-zen` -> copy the
  three files (`.pak`/`.ucas`/`.utoc`) into `~mods` is genuinely picked up
  by the engine instead of the original (verified by corrupting bytes and
  visually confirming the glitch in the decode). A real edit via texfury
  currently breaks mip parsing — the known cause (the `SizeX/SizeY/SizeZ`
  fields AFTER the bulk payload, the byte offset needs to be recomputed
  more precisely) is written up as the next step.

`FModel.exe`/`UAssetGUI.exe` are GUI-only, no CLI (confirmed). CUE4Parse
via .NET remains a cross-check tool (exact field offsets), but not the
main path for routine decoding.

4 different "shapes" of textures were found — only some of them are
actually flat and paintable in Photoshop; some (crumpled-cardboard scans,
`ProtestScans`) are an unreadable UV atlas. The full history, exact byte
offsets, and what to do next — `005_TEXTURES/README.md`.

## `001_TOOLS/` — third-party binaries

| Path | What it is | Used in the project? |
|---|---|---|
| `vgmstream/vgmstream-cli.exe` | **Reliable decoder for FMOD's FSB5/"Custom Vorbis" directly from `.bank`** — what FModel itself actually uses under the hood. Reads the live bank without extraction, knows the real codebook (not an approximation), reports the correct channel count on its own | Yes, the main way to decode any problematic/new Cinematics sample — see "SOLVED 2026-09-24" above |
| `repak/repak.exe` | Pak tool (list/get/unpack/pack) for `~mods` | Yes, the main deployment tool for text/fonts |
| `retoc/extracted/retoc.exe` | Generates empty IoStore pairs (`.utoc`/`.ucas`) | Yes, `004_font_patch.py`/`003_build_and_deploy.py` |
| `FModel/extracted/FModel.exe` | GUI browser/exporter for the game's assets (textures, fonts, audio) | Yes, used by hand for cross-checking/exporting when automation falls short (see gotchas above) |
| `UAssetGUI/UAssetGUI.exe` | GUI `.uasset` editor | Used once, for exploring the structure |
| `FMODBankTools/extracted_bms/bmsbank/quickbms.exe` + `bank.bms` | Script for dumping FSB5 blobs out of a `.bank` (RIFF) | Used early on; `bank_fsb5.py` now does the same thing in pure Python — quickbms is no longer required |
| `FMODBankTools/extracted_fsbext/fsbext/fsbext.exe` | FSB5 extractor/rebuilder (raw Vorbis packets + `.dat` spec) | Only for a faithful round-trip re-import; does NOT directly produce a playable `.ogg` (no Ogg framing) |
| `ProcessMonitor/Procmon*.exe` | Windows file-operation tracer | Used once, to confirm that FMOD reads `.bank` directly, bypassing pak/IoStore |
| `IOStorePackager/`, `UE4SS/`, `UEExtractor/`, `UnrealMappingsDumper/` | Various IoStore/mod-loader tools | Not used in the current working pipeline, kept around just in case |

## fsbankcl.exe (external, not in the repo)

The official Vorbis encoder from the FMOD Engine SDK. Default path in
`005_splice_single_sample.py`:
`C:\Program Files (x86)\FMOD SoundSystem\FMOD Studio API Windows\bin\fsbankcl.exe`
— downloaded separately from fmod.com, not redistributable.

## The game and backups

- Game path: `002_TEXT/game_config.py::GAME_ROOT` (currently
  `F:\Games\Townfall_GOG` — changed on 2026-10-15 when switching to a
  clean GOG install; before that it changed twice on 2026-10-07 after
  reinstalls. Check it's current first thing if something "isn't taking
  effect" with no visible error).
- Live banks: `<GAME_ROOT>\Townfall\Content\FMOD\Banks\Desktop\*.bank`
- **Reference (sha256-verified) vanilla copy of the banks:**
  `F:\Games\Townfall_GOG\_VANILLA_BACKUP\{Cinematics_EN,Cinematics_JP,
  Dialogue_EN,Dialogue_JP}.bank` + `MANIFEST_sha256.txt`. This is the ONE
  source of truth that `007_replace_dub.py::restore_vanilla()` reads
  before every splice. If the game moves/gets reinstalled again — copy
  fresh clean banks here and recompute the manifest BEFORE the next
  splice (the script refuses to run without this folder). On a reinstall,
  first hash-compare the new banks + `Dialoc_Base.dloc` against the old
  manifest/cache — if they're identical (as happened when moving to GOG),
  all the previous translation/dub work carries over with no redo
  needed; the full procedure is in `003_AUDIO/README.md`, section "Moving
  to a new game install".
- One-off backups of the live bank "right before this particular run"
  (not the reference copy, just a safety net) —
  `000_WORK/audio_bank_backups/backup_original_bank/`, created
  automatically on every run of `007_replace_dub.py`.
  **Cleared out on 2026-10-07** (~13GB of duplicate vanilla-bank snapshots
  from a day of debugging, already fully covered by `_VANILLA_BACKUP`
  above) — this folder will start accumulating again from scratch on
  future runs, it's fine to clean it out periodically the same way,
  nothing in it is the sole copy of anything.
