# 000_WORK — scratch space, not committed to git

Everything under here is either extracted copyrighted game content,
compiler/build output, or old one-off test backups. All of it is
regenerable from source (the game + the scripts in this repo) or is pure
build output — none of it is handwritten work, so none of it is tracked
in git (see the repo-root `.gitignore`: `000_WORK/` is excluded wholesale).

If this folder is empty or missing after cloning, that's expected — run
the relevant tool/script and it recreates whatever subfolder it needs.

## What's in each subfolder

- **`audio_extraction_dump/`** — decoded WAV dumps of every EN/JP line in
  the game (`008_bulk_extract_bank.py` output). Emptied as of 2026-12-01
  (was 13GB of raw per-line dumps already mined into
  `003_AUDIO/transcripts/`, with no live script reading them back as
  input — confirmed via a repo-wide grep before deleting). Regenerate by
  re-running `008_bulk_extract_bank.py` against the vanilla banks if you
  need the raw audio again. Keeps a `DR_GLENN/` subfolder — a deliberate
  one-off export (mp3 + EN/UK/RU subtitles for every Dr. Glenn line) —
  that one is a real deliverable, not scratch, and was kept on purpose.
- **`audio_misc/`** — early loose reference WAVs/video/logs from the first
  investigation sessions. Emptied as of 2026-12-01 — nothing live
  referenced these (double-checked: `run_smoke_tests.py`'s fixture path
  points at a different, intentionally-nonexistent file, so this folder
  was pure leftover). Normally stays empty; a script would only write
  here for one-off manual reference clips.
- **`audio_bank_backups/`** — `backup_original_bank/` holds the fixture
  files `003_AUDIO/tools/run_smoke_tests.py` needs
  (`Cinematics_EN.bank.original`, `Dialogue_EN.bank.original` — copy them
  from `<GAME_ROOT>\_VANILLA_BACKUP\` if missing). The pile of old
  timestamped safety copies that `007_replace_dub.py` writes before every
  splice run was cleared out as of 2026-12-01 (they're recreated
  automatically on the next splice run, so losing them costs nothing).
- **`audio_splice_build_tmp/`** — intermediate WAVs `007_replace_dub.py`
  builds while fitting/encoding a dub take before splicing. Emptied as of
  2026-12-01; regenerated on the next splice run.
- **`build/text/`** — `002_TEXT/003_build_and_deploy.py`'s build output
  (staged pak contents, timestamped backup paks, extracted
  `Dialoc_Base.dloc`). Emptied as of 2026-12-01; regenerate by re-running
  the build.
- **`build/texexporter/`** — `.NET` build output (`bin/`/`obj/`) for
  `005_TEXTURES/tools/TexExporter`. Emptied as of 2026-12-01; regenerate
  with `dotnet build`.
- **`texture_extracted/`** — texture/mesh exports produced while
  investigating `005_TEXTURES` (the `PLACARDS/` set — both the flattened
  PNGs AND the raw `.uasset`/`.uexp`/`.ubulk` source files needed for the
  repack round-trip, so don't delete this one casually — plus a handful
  of confirmed-good example PNGs for categories 2-4). Regenerate via
  `005_TEXTURES/tools/TexExporter` using the asset paths documented in
  `005_TEXTURES/README.md`, but since the raw source files are the actual
  working material for the still-open repack bug, treat this folder as
  closer to a deliverable than to scratch.

## Disk cleanup log

2026-12-01: cleared `audio_extraction_dump/` (except `DR_GLENN/`),
`audio_misc/`, `audio_splice_build_tmp/`, `build/text/`,
`build/texexporter/`, and the ~14 non-`.original` files in
`audio_bank_backups/backup_original_bank/`. Freed ~19.3GB
(`000_WORK` went from ~20GB to ~728MB). Everything removed is
regenerable per the notes above; nothing deleted was referenced by a
live script.
