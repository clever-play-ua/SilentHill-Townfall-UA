# Silent Hill: Townfall — Ukrainian Localization

A fan translation of **SILENT HILL: Townfall** (UE5.6) into Ukrainian: text,
fonts, terminology, a working proof-of-concept voice dub, and in-progress
tooling to repaint in-game textures (signs, posters, notes). Author:
clever_play_ua.

## Repository layout

| Folder | Status | What it is |
|---|---|---|
| [`000_WORK/`](000_WORK/) | Scratch | Disposable, regenerable extraction dumps, build output, and old test backups. Not committed to git - see its own README for what's safe to delete. |
| [`001_TOOLS/`](001_TOOLS/) | Infrastructure | Third-party tool binaries (FModel, repak, retoc, vgmstream, UAssetGUI, ...). Not committed to git either - see its own README for exact download links and where each one has to land. |
| [`002_TEXT/`](002_TEXT/) | **Active** | The real text/font pipeline: `strings.json` -> `.dloc` -> pak. Source of truth: [`FINDINGS.md`](002_TEXT/FINDINGS.md) |
| [`003_AUDIO/`](003_AUDIO/) | **Active** | Voice-dub research and the working production pipeline (FMOD `.bank` splicing). Source of truth: [`README.md`](003_AUDIO/README.md) |
| [`004_RELEASE/`](004_RELEASE/) | **Active** | Finished release builds of the mod (zip + unpacked folder), by version |
| [`005_TEXTURES/`](005_TEXTURES/) | **Active, in progress** | Extracting - and not yet repacking - in-game textures (signs, paper notes, hero props). Source of truth: [`README.md`](005_TEXTURES/README.md) |

**[`TOOLS.md`](TOOLS.md) — an index of every script/binary in the project,
with a one-line description and the exact command to run it** (a lookup
table, not a tutorial: find the right tool in seconds, not minutes of
searching).

**[`tools.env`](tools.env) — exact paths to every external tool** (the
Python interpreter with all needed packages, ffmpeg, fsbankcl, vgmstream,
repak, retoc, ...) — read this before hunting for anything manually via
`which`/`find`.

Two files at the repo root are short overview guides for a first read —
details and confirmed facts live in `FINDINGS.md` and `003_AUDIO/README.md`:
- [`002_TEXT/Text_Modding_Guide.md`](002_TEXT/Text_Modding_Guide.md) — text/localization.
- [`003_AUDIO/Audio_Modding_Guide.md`](003_AUDIO/Audio_Modding_Guide.md) — audio/dubbing (general UE5+FMOD modding theory, plus what specifically turned out to be true for Townfall).

## Setup (before running anything)

1. **Python 3.10+** (tested on 3.10.7). Everything in `002_TEXT/` is pure
   stdlib — nothing to install. `003_AUDIO/` needs two packages:
   `pip install -r 003_AUDIO/requirements.txt` (`fsb5` + `pyogg`).
   `005_TEXTURES/` needs a few more: `pip install texture2ddecoder texfury
   trimesh pygltflib xatlas`.
2. **Path to the game** — set in **one** place:
   [`002_TEXT/game_config.py`](002_TEXT/game_config.py) (`GAME_ROOT`), or the
   `TOWNFALL_GAME_ROOT` environment variable.
3. **Third-party tools** — none of them are committed to this repo (see
   [`001_TOOLS/README.md`](001_TOOLS/README.md) for why, and for exact
   download links): `repak`, `retoc`, `vgmstream`, the official FMOD
   encoder `fsbankcl.exe` (from
   [fmod.com/download](https://www.fmod.com/download) — nothing else works
   for splicing, see
   [`003_AUDIO/Audio_Modding_Guide.md`](003_AUDIO/Audio_Modding_Guide.md#setup--you-need-the-official-fmod-encoder-nothing-else-will-work)),
   and — for texture work only — the **.NET 10 SDK**, plus `FModel`/
   `UAssetGUI` if you ever need their GUIs directly.

## For new contributors — verify the setup is correct

One command per pipeline, worth running right after cloning (before
changing anything) — if they all say "passed" with no FAIL, the
environment is set up correctly:

```
cd 002_TEXT && python run_smoke_tests.py
cd 003_AUDIO/tools && python run_smoke_tests.py
```

The pipelines are **deliberately independent** — you don't need
`003_AUDIO` set up if you're only touching text, and vice versa. That's
why each keeps its own small copy of shared bits (`log.py` for error
output) instead of one shared module for the whole repo — so nobody is
forced to install a sibling pipeline's dependencies just to run one.

If a script fails, it fails the same way everywhere: the first line says
which script and what happened, the rest is a full traceback with the
exact location. No guessing where to start.

## Current status (2026-12-01)

- **Text/fonts: release 0.4.** 4185/4187 lines translated, terminology
  unified across the whole game. Delivered as a `~mods` pak (doesn't touch
  the game's own files).
- **Audio: working production pipeline, segments 1-4 deployed live** (46
  samples across both banks, each independently re-verified against the
  real decoder). One command, `003_AUDIO/tools/007_replace_dub.py`,
  restores the vanilla bank, fits/aligns the pause, normalizes the new
  take's loudness, splices, and verifies the result before deploying.
  Delivered as a direct loose-file `.bank` replacement — a pak is
  technically impossible for FMOD audio, since FMOD reads banks directly,
  bypassing the engine's own pak/IoStore. Full pipeline writeup and every
  bug found along the way — [`003_AUDIO/README.md`](003_AUDIO/README.md)
  "Current status". A full dub of the remaining dialogue lines doesn't
  exist yet.
- **Textures: extraction works, repacking doesn't yet.** Found and
  catalogued four different texture "shapes" in the game (photogrammetry-
  scanned signs, simple flat decals, paper-item art, hero-prop sheets). A
  real edited-texture round-trip into the live game was proven to
  mechanically work (the engine's loader genuinely picks up the override,
  confirmed live), but an actual repaint-and-reinsert still hits one
  specific, understood-but-unfixed parsing bug — see
  [`005_TEXTURES/README.md`](005_TEXTURES/README.md).

## Quick start — text (002_TEXT)

```
cd 002_TEXT
python 002_import_json.py --target-language Polish   # strings.json -> build/Dialoc_Base.dloc
python 003_build_and_deploy.py                       # -> pak, deploy to ~mods
```

`--target-language` is required, deliberately with no default: **which
language slot to sacrifice is the user's call**, not the script's.
Releases 0.3/0.4 used `Polish`, but any of the 12 languages listed in
`002_import_json.py`'s docstring works. **Read the fonts section there
before picking one** — Cyrillic doesn't render correctly for every
language without an extra font patch (`004_font_patch.py`). If you change
the target, also update `TARGET_LANGUAGE` in `003_build_and_deploy.py`
(otherwise the build deliberately fails its own check).

## Quick start — audio (003_AUDIO)

See "Current status — read this first" at the very top of
[`003_AUDIO/README.md`](003_AUDIO/README.md) — the full confirmed working
recipe end to end (encoding via `fsbankcl`, finding the right sample in
the bank, splicing, deploying).

## Quick start — textures (005_TEXTURES)

See [`005_TEXTURES/README.md`](005_TEXTURES/README.md) — how to find any
asset from a screenshot (`tools/search_assets.py`), export it to PNG
(`tools/TexExporter`), and the current state of getting a repaint back
into the game.
