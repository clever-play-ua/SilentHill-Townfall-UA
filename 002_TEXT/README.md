# 002_TEXT — text/font localization pipeline

**This is a short orientation page — for the real details, read
[`FINDINGS.md`](FINDINGS.md) (confirmed facts about the game's own
localization format) and [`Text_Modding_Guide.md`](Text_Modding_Guide.md)
(the how-to guide). This file just says what belongs where.**

## What's here

- **`001_export_json.py` / `002_import_json.py`** — the two halves of the
  translation round-trip: export the game's own `Dialoc_Base.dloc` (its
  proprietary localization format, NOT a standard `.locres` — see
  `FINDINGS.md`) into `strings.json`, and import a filled-in
  `strings.json` back into a `.dloc` targeting a chosen unused language
  slot.
- **`003_build_and_deploy.py`** — packs the result into a `~mods`
  override pak and deploys it to the live game.
- **`004_font_patch.py`** — patches font glyph coverage for languages
  whose Cyrillic (or other needed script) doesn't render correctly out of
  the box.
- **`004_export_sheets_csv.py`** — exports translation data to the `.csv`
  sheets under `sheets/` for review outside this repo.
- **`game_config.py`** — the ONE place `GAME_ROOT` is set (or override via
  the `TOWNFALL_GAME_ROOT` environment variable) — every script here reads
  from this, never hardcode the game path anywhere else.
- **`strings.json`** — the actual translation data: source of truth for
  every localized line. This IS committed — it's the real work product,
  not regenerable from anything else.
- **`sheets/`** — `.csv` exports of `strings.json` for spreadsheet review.
- **`source/`** — `Dialoc_Base_ORIGINAL.dloc`, the pristine export of the
  game's own localization database, used as the base for every import.
  Extracted game data (see `001_TOOLS/README.md`'s note on `repak` for how
  to pull it fresh from `pakchunk1-Windows.pak` if it's ever missing) —
  committed anyway because re-deriving work against a wrong/stale copy of
  it has caused real problems before; keep it in sync with the live game
  build.
- **`run_smoke_tests.py`** — run this after cloning, before changing
  anything (see the repo-root README's "For new contributors" section).

## What does NOT belong here

Build output (staged pak contents, backups, the working copy of
`Dialoc_Base.dloc`) goes to `000_WORK/build/text/` — that's where
`003_build_and_deploy.py` already writes it, not here.
