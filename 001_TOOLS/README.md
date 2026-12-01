# 001_TOOLS — third-party binaries (none of them committed to git)

**Nothing in this folder is ours.** Every tool here is a third-party
download, redistributable or not — so none of it is tracked in git (see
`.gitignore` at the repo root: `001_TOOLS/*` is excluded except
`FModel/Townfall.usmap`, which IS ours — see below). After cloning this
repo, `001_TOOLS/` will be empty except that one file until you fetch the
tools below.

## What you actually need (the real pipeline depends on these 5)

| Tool | Where to get it | Goes where | Used by |
|---|---|---|---|
| **repak** | [github.com/trumank/repak](https://github.com/trumank/repak) — grab the latest `repak-cli-*-x86_64-pc-windows-msvc.zip` from Releases | `001_TOOLS/repak/repak.exe` | `002_TEXT/003_build_and_deploy.py` (packs the `~mods` pak), used throughout `005_TEXTURES` to read/extract from the classic (non-IoStore) pak |
| **retoc** | [github.com/trumank/retoc](https://github.com/trumank/retoc) — latest `retoc_cli-windows.zip` from Releases | `001_TOOLS/retoc/extracted/retoc.exe` (+ `oo2core_9_win64.dll` from the same zip, sits right next to it) | `002_TEXT/004_font_patch.py`, `003_build_and_deploy.py` (empty IoStore pairs); `005_TEXTURES` texture repacking (`to-legacy`/`to-zen`) |
| **vgmstream** | [github.com/vgmstream/vgmstream](https://github.com/vgmstream/vgmstream) — latest `vgmstream-win64.zip` from Releases | `001_TOOLS/vgmstream/vgmstream-cli.exe` (+ the DLLs from the same zip) | The ONLY reliable decoder for FMOD's "Custom Vorbis" codec directly from a live `.bank` — every verification step in `003_AUDIO` uses it, never trust a Python re-parse for the final check |
| **FModel** | [fmodel.app](https://fmodel.app) or [github.com/4sval/FModel](https://github.com/4sval/FModel) | `001_TOOLS/FModel/extracted/FModel.exe` if you want the GUI itself (NOT committed, re-download if needed) | Manual asset browsing/export when the automated tools don't cope — GUI only, no CLI, confirmed (see `005_TEXTURES/README.md`) |
| **UAssetGUI** | [github.com/atenfyr/UAssetGUI](https://github.com/atenfyr/UAssetGUI) | `001_TOOLS/UAssetGUI/UAssetGUI.exe` (+ its 2 DLLs) | Occasional manual `.uasset` structure inspection — GUI only, no CLI (confirmed) |

**`001_TOOLS/FModel/Townfall.usmap` is the one file in this entire folder
that IS committed.** It's not a generic tool download — it's a type-
mapping file FModel generated specifically against this game's build, and
`005_TEXTURES/tools/TexExporter` needs it to deserialize anything (UE5's
"unversioned properties" can't be read without it). Regenerating it
requires FModel correctly configured against your own copy of the game —
not a 2-minute re-download like everything else here, so don't delete it.

**`fsbankcl.exe` is NOT in this folder at all** — it's the official Vorbis
encoder from FMOD Engine SDK, and FMOD's license doesn't allow
redistributing it, so it's never going into this repo under any
circumstances. Download the SDK yourself from
[fmod.com/download](https://www.fmod.com/download) (free account
required); the tools default to
`C:\Program Files (x86)\FMOD SoundSystem\FMOD Studio API Windows\bin\fsbankcl.exe`.

## What used to be here and was removed (2026-12-01)

Six tool folders were explored early in the project, found to be either
unnecessary (superseded by our own Python code) or simply never ended up
load-bearing, and were deleted outright rather than carried forward as
dead weight (~150MB). If you genuinely need one of these again, they're
all public downloads — nothing here was ever modified, so there is no
lost work in deleting them:

- **`FMODBankTools`** (quickbms + `bank.bms`, and `fsbext`) — used very
  early to dump FSB5 blobs out of `.bank` files. `bank_fsb5.py` (this
  repo's own code) now does the exact same job in pure Python and is what
  every current script actually calls — quickbms was never load-bearing
  once that existed. (quickbms itself, if you ever want it for something
  else, is at [aluigi.altervista.org/quickbms.htm](https://aluigi.altervista.org/quickbms.htm).)
- **`IOStorePackager`** (a cloned "UE-Modding-Tools-2" reference repo) —
  general-purpose IoStore/mod-loader reference material, never actually
  used in any script in this repo.
- **`UE4SS`** — explored as a possible Lua runtime-hooking approach to the
  dub problem (see `003_AUDIO/README.md` "Also explored — UE4SS Lua
  runtime hooking"). Real leads were found but no working fix came out of
  it, and the project moved on to the `.bank`-splicing approach that
  actually works. [UE4SS-RE/RE-UE4SS](https://github.com/UE4SS-RE/RE-UE4SS)
  on GitHub if this gets revisited.
- **`UEExtractor`**, **`UnrealMappingsDumper`** — general UE asset-
  exploration utilities tried once each early on, neither ended up in any
  actual pipeline step.
- **`ProcessMonitor`** (Microsoft Sysinternals Procmon) — used exactly
  once, to confirm FMOD reads `.bank` files directly and bypasses the
  engine's own pak/IoStore layer entirely. That finding is already
  recorded in `003_AUDIO/README.md`; the tool itself added nothing further
  after that one check. Official download if ever needed again:
  [learn.microsoft.com/sysinternals/downloads/procmon](https://learn.microsoft.com/en-us/sysinternals/downloads/procmon).

## A note on `FModel/extracted/`

Running FModel's GUI against the live game writes its own export dump
under `FModel/extracted/Output/` (audio/texture exports, logs). That
folder got deleted along with `FModel.exe` itself in the same cleanup —
it was pure scratch output from past manual browsing sessions, not source
material, and running FModel again regenerates whatever you actually need
from it. If you reinstall FModel and use it, expect this folder to
reappear locally — it's gitignored, so that's expected and fine.
