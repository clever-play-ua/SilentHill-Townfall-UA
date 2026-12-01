# Silent Hill: Townfall — UE5.6 Localization Workflow

> **Status (2026-09-23):** this is a short, accurate overview. It replaces
> an earlier, much longer version written *before* the game's actual text
> format was confirmed — that version spent most of its length exploring
> `.locres`-based extraction, which turned out to be the wrong format
> entirely for this game (the code for that abandoned approach has since
> been deleted - not reusable, the lesson is captured here instead). For
> full technical detail and the day-to-day working notes, read
> [`FINDINGS.md`](FINDINGS.md) (same folder) — this doc
> is the map, that one is the territory.

## The actual architecture

Townfall does **not** use Unreal's standard `.locres` localization system.
Every piece of text in the game — menus, subtitles, dialogue, notes,
collectibles — lives in one proprietary XML file:

```
Townfall/Content/Townfall/Dialoc/Dialoc_Base.dloc
```

driven by an undocumented closed plugin, `DialocPlugin`. It's a flat list
of `<line>` elements, each with a stable `locTag` ID, a `lineID` (hex,
matches the audio filename inside the relevant FMOD bank for voiced
lines), a `sourceText` (English), and one `<translatedText>` block per
language the line already ships with — not every line has every language.

Crucially, the file sits inside the game's **legacy pak**
(`pakchunk1-Windows.pak`), not in the IoStore/`.ucas` container most of
the rest of the game uses — so it can be edited as plain XML text with no
binary asset parsing needed, and re-packed with an ordinary pak tool.

The game exposes 12 languages in its text-language picker (Japanese,
French, German, Russian, Spanish, Italian, Korean, Polish,
TraditionalChinese, LatinAmericanSpanish, SimplifiedChinese,
BrazilianPortuguese) — no Ukrainian slot. Adding a genuinely new
`Ukrainian` language block was investigated and works structurally
(`--mode add-ua` in `002_import_json.py`) but the in-game language
selector's own option list is itself Dialoc-driven data and doesn't
automatically pick up new languages — making it selectable is a separate,
unsolved task. **The approach that actually ships:** overwrite an
existing, already-selectable language slot with Ukrainian text
(`--target-language <any of the 12>`, no hardcoded default - which slot
to sacrifice is a call only the release-builder can make), plus rename
that language's own self-label (e.g. `UI_Language_Polish` → "Українська")
so the picker isn't confusingly still labeled with its original name.
Releases 0.3/0.4 both target Polish. **Before picking a target, read the
font-coverage warning in `002_import_json.py`'s docstring** - only
Japanese/Korean/Chinese/Russian have their own dedicated font family in
this game; every other language (including Polish) shares a Latin-only
font pool with zero Cyrillic glyphs, so most targets need
`004_font_patch.py` too, and Japanese/Korean/Chinese specifically aren't
covered by it at all (untested, would need a separate patch). See
`FINDINGS.md` for the 2026-09-23 incident where a build accidentally
used the wrong slot silently.

## The working pipeline

Lives entirely alongside this file, in `002_TEXT/`:

```
001_export_json.py    Dialoc_Base_ORIGINAL.dloc -> strings.json (name/en/ua per line)
                       ... translator fills in "ua" ...
002_import_json.py    strings.json -> build/Dialoc_Base.dloc (writes "ua" into the Polish slot)
003_build_and_deploy.py  -> packs a `~mods` pak (repak + retoc), deploys straight into the game
run_smoke_tests.py    stdlib-only checks: schema, XML validity, the Polish-slot regression guard, pak file count
```

Font glyph coverage: the game's main body/UI font (`Noto_Sans_OS`) already
has full Cyrillic coverage, so most text needs no font work at all. But a
set of 24 narrow/decorative Latin-only fonts (Vollkorn, Merriweather,
Newsreader, LinLibertine, Cambo, Caveat, CharlesWright, Roboto Slab, the
VP_Type pixel/HUD fonts) do NOT have Cyrillic glyphs and are used for
specific UI elements. `004_font_patch.py` extracts the base game's own
already-Cyrillic-capable Russian fonts (Tinos, fs-pixel-sans-unicode) from
its legacy pak and replaces those 24 files' payload with them byte-for-byte
(same filename/virtual path, just different font bytes inside - no
DataTable or Blueprint reference needs to change). `003_build_and_deploy.py`
calls into this automatically and stages all 24 replacements into the same
combined pak as the dloc - this is real, active work, not a no-op.

## Tooling notes

- **repak** (`001_TOOLS/repak/`) packs the mod pak. Matched empirically
  against the game's own pak: `--version V11 --path-hash-seed 3782250283`,
  mount point `../../../`.
- **retoc** (`001_TOOLS/retoc/`) generates an empty companion `.utoc`/`.ucas`
  pair — confirmed necessary: the game's `~mods` loader won't discover a
  mod folder entry without a `.utoc` present, even though its content is
  irrelevant for this mod (all real data is in the `.pak`).
- **FModel** (`001_TOOLS/FModel/`) is the general-purpose asset browser
  used throughout for confirming file locations, encryption status, and
  package structure.
- **UE4SS** was set up and used for a separate audio-hooking investigation
  (see `003_AUDIO/README.md`) — not part of the text pipeline.

## Legacy (deleted)

An earlier `.locres`-based toolchain (`001_extract.py` … `011_quick_mod.py`,
with its own test suite) was the first attempt at this pipeline, built on
the wrong assumption about the game's text format. It's been deleted
(no reuse value once the real format was confirmed) - this doc and
`002_TEXT/FINDINGS.md` are what's left of the lesson learned.
