"""
003_build_and_deploy.py
-------------------------
Packages build/Dialoc_Base.dloc (from 002_import_json.py) PLUS the Cyrillic
font overrides (from 004_font_patch.py) into a SINGLE combined mod and drops
it straight into the game's Content/Paks/~mods:

  1. repak (github.com/trumank/repak) packs the loose .dloc + .ufont files
     into one legacy .pak, each at its correct virtual path (dloc at
     Townfall/Content/Townfall/Dialoc/Dialoc_Base.dloc, fonts at
     Townfall/Content/Townfall/UI/Fonts/...) and mount point (../../../) -
     the same version (V11) and path-hash-seed as the game's own
     pakchunk1-Windows.pak, matched empirically. Combined into one pak
     (not one per feature) so the whole mod is 3 files, not 3-per-feature -
     the game doesn't care how many logical features share one pak, only
     that virtual paths don't collide (they don't: dloc vs fonts).
  2. retoc generates an empty companion .utoc/.ucas pair. CONFIRMED
     empirically: the game's ~mods loader requires a .utoc file to be
     present to even discover a mod folder entry - a lone .pak (no .utoc)
     was silently ignored, an identical .pak WITH an empty .utoc/.ucas
     sibling worked. The .utoc/.ucas content itself is empty; only the
     .pak carries real data.
  3. Copies all three files into Content/Paks/~mods/, backing up anything
     already deployed (including old separate-mod names from earlier in
     the project) first.

Usage:
    _python\\python.exe 003_build_and_deploy.py
    _python\\python.exe 003_build_and_deploy.py --launch      # also start the game after
"""
import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent

sys.path.insert(0, str(HERE))
from game_config import GAME_ROOT, GAME_EXE, GAME_MODS_DIR, check as check_game_config  # noqa: E402
from log import main_entrypoint

REPAK_EXE = PROJECT_ROOT / "001_TOOLS" / "repak" / "repak.exe"
RETOC_EXE = PROJECT_ROOT / "001_TOOLS" / "retoc" / "extracted" / "retoc.exe"

WORK_BUILD_DIR = PROJECT_ROOT / "000_WORK" / "build" / "text"
BUILD_DLOC = WORK_BUILD_DIR / "Dialoc_Base.dloc"
PAK_STAGING = WORK_BUILD_DIR / "pak_staging"
PACKAGED_DIR = WORK_BUILD_DIR / "packaged"
EMPTY_IOSTORE_STAGING = WORK_BUILD_DIR / "empty_iostore_staging"

# Bump this for every release. Everything else (MOD_NAME, RETIRED_MOD_NAMES
# entry, 004_RELEASE folder name) derives from it - one place to edit.
VERSION = "0_4"

# Same name as the public release folder/zip (004_RELEASE) - one mod, one name.
MOD_NAME = f"clever_play_ua_silent_hill_townfall_UA_{VERSION}_P"

# Old per-feature/per-version mod names used earlier in the project - cleaned
# up from ~mods on every deploy so stale copies never pile up alongside the new one.
# Add the previous version here every time VERSION is bumped.
RETIRED_MOD_NAMES = [
    "Dialoc_UKR_P", "Font_UKR_P", "Townfall_UA_P",
    "clever_play_ua_silent_hill_townfall_UA_0_1_P",
    "clever_play_ua_silent_hill_townfall_UA_0_2_P",
    "clever_play_ua_silent_hill_townfall_UA_0_3_P",
]

# Which language slot this release overwrites with Ukrainian - must match
# whatever --target-language you ran 002_import_json.py with. Every real
# release so far (0.3, 0.4) used Polish, but that's a per-release choice,
# not hardcoded - change this (and re-run 002_import_json.py with the
# matching --target-language) if you want a different release to target
# a different language.
TARGET_LANGUAGE = "Polish"

# Same suffix mapping as 002_import_json.py's LANGUAGE_LOCTAG_SUFFIX
# (duplicated rather than imported - keeps each script runnable on its
# own without a hidden import-order dependency between them).
LANGUAGE_LOCTAG_SUFFIX = {
    "Japanese": "Japanese", "French": "French", "German": "German", "Russian": "Russian",
    "Spanish": "Spanish", "Italian": "Italian", "Korean": "Korean", "Polish": "Polish",
    "TraditionalChinese": "TradChinese", "LatinAmericanSpanish": "LASpanish",
    "SimplifiedChinese": "SimplChinese", "BrazilianPortuguese": "BrPortuguese",
}

# The dloc marker this release must contain in TARGET_LANGUAGE's own
# self-name slot before we'll call the build good - guards against
# silently shipping real original-language text again (happened once,
# 2026-09-23: a rebuild ran with the wrong target by accident, so the
# deployed pak's Polish slot was untouched original Polish and the whole
# game reverted to Polish for anyone using that UI language, with no
# build-time error). The language-picker self-label locTag is the most
# stable choice since 002_import_json.py always force-renames it.
VERIFY_LOCTAG = f"UI_Language_{LANGUAGE_LOCTAG_SUFFIX[TARGET_LANGUAGE]}"
VERIFY_MARKER = "Українська"

# Matched empirically against the game's own pakchunk1-Windows.pak (retoc info):
# version: V11, path hash seed: E1708F2B (hex) = 3782250283 (decimal, what repak's CLI wants).
PAK_VERSION = "V11"
PAK_PATH_HASH_SEED = "3782250283"

# Where inside the pak's virtual filesystem the file must land (confirmed via
# FModel: Townfall/Content/Townfall/Dialoc/Dialoc_Base.dloc, mount ../../../).
VIRTUAL_SUBPATH = Path("Townfall") / "Content" / "Townfall" / "Dialoc" / "Dialoc_Base.dloc"


def run(cmd: list, **kwargs) -> subprocess.CompletedProcess:
    printable = " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd)
    print(f"RUN: {printable}")
    result = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kwargs)
    if result.stdout.strip():
        print(result.stdout)
    if result.returncode != 0:
        print(result.stderr)
        raise RuntimeError(f"Command failed (exit {result.returncode}): {printable}")
    return result


def stage_fonts() -> int:
    """Copies the Cyrillic font overrides (built by 004_font_patch.py) into
    the same PAK_STAGING tree as the dloc, at their real virtual paths, so
    they end up packed into the same single mod .pak. No path collisions
    with the dloc (Fonts/ vs Dialoc/)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("font_patch", HERE / "004_font_patch.py")
    font_patch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(font_patch)

    source_root = font_patch.extract_source_fonts()
    staged = 0
    for target_rel, source_rel in font_patch.FONT_REPLACEMENTS.items():
        src = source_root / font_patch.FONTS_ROOT / source_rel
        if not src.exists():
            raise FileNotFoundError(f"Missing source font: {src}")
        dst = PAK_STAGING / font_patch.FONTS_ROOT / target_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        staged += 1
    print(f"[ OK ] staged {staged} font override(s) into {PAK_STAGING}")
    return staged


def verify_dloc_before_pack() -> None:
    """Refuses to build a pak whose dloc doesn't actually carry the
    Ukrainian marker in the slot this release ships from (TARGET_LANGUAGE).
    Cheap XML parse, no need to unpack anything - catches a
    002_import_json.py run with the wrong --target-language before it
    becomes a silently-broken deployed pak."""
    import xml.etree.ElementTree as ET
    tree = ET.parse(BUILD_DLOC)
    for line in tree.getroot().findall(".//line"):
        if line.find("locTag").text != VERIFY_LOCTAG:
            continue
        for tt in line.findall("translatedText"):
            if tt.find("language").text == TARGET_LANGUAGE and tt.find("localisedText").text == VERIFY_MARKER:
                print(f"[ OK ] verify: {VERIFY_LOCTAG} {TARGET_LANGUAGE} slot = {VERIFY_MARKER!r}")
                return
        raise RuntimeError(
            f"{BUILD_DLOC} does not have {VERIFY_MARKER!r} in {VERIFY_LOCTAG}'s {TARGET_LANGUAGE} slot. "
            f"Did 002_import_json.py run with --target-language {TARGET_LANGUAGE}? Refusing to build a "
            f"pak that would silently ship real {TARGET_LANGUAGE} text again."
        )
    raise RuntimeError(f"locTag {VERIFY_LOCTAG!r} not found in {BUILD_DLOC} at all - dloc looks wrong.")


def build_pak() -> Path:
    if not BUILD_DLOC.exists():
        raise FileNotFoundError(f"{BUILD_DLOC} not found - run 002_import_json.py first.")

    verify_dloc_before_pack()

    staged_file = PAK_STAGING / VIRTUAL_SUBPATH
    staged_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BUILD_DLOC, staged_file)

    stage_fonts()

    PACKAGED_DIR.mkdir(parents=True, exist_ok=True)
    out_pak = PACKAGED_DIR / f"{MOD_NAME}.pak"
    run([
        REPAK_EXE, "pack", str(PAK_STAGING), str(out_pak),
        "--mount-point", "../../../",
        "--version", PAK_VERSION,
        "--path-hash-seed", PAK_PATH_HASH_SEED,
    ])
    if not out_pak.exists():
        raise RuntimeError("repak reported success but no .pak was produced.")
    print(f"[ OK ] {out_pak} ({out_pak.stat().st_size} bytes)")
    return out_pak


def build_empty_iostore_pair(name: str) -> tuple[Path, Path]:
    """CONFIRMED NECESSARY empirically: the ~mods loader needs a .utoc to discover the mod.
    Content is irrelevant - retoc to-zen on an empty directory produces a minimal valid
    empty container, which is all that's needed to satisfy discovery."""
    EMPTY_IOSTORE_STAGING.mkdir(parents=True, exist_ok=True)
    out_utoc = PACKAGED_DIR / f"{name}.utoc"
    run([RETOC_EXE, "to-zen", str(EMPTY_IOSTORE_STAGING), str(out_utoc), "--version=UE5_6"])
    out_ucas = out_utoc.with_suffix(".ucas")
    if not out_utoc.exists() or not out_ucas.exists():
        raise RuntimeError("retoc reported success but .utoc/.ucas were not both produced.")
    print(f"[ OK ] {out_utoc.name} + {out_ucas.name}")
    return out_utoc, out_ucas


def deploy(files: list[Path]) -> None:
    if not GAME_MODS_DIR.exists():
        GAME_MODS_DIR.mkdir(parents=True, exist_ok=True)

    existing = [GAME_MODS_DIR / f.name for f in files if (GAME_MODS_DIR / f.name).exists()]
    for retired in RETIRED_MOD_NAMES:
        for ext in (".pak", ".utoc", ".ucas"):
            p = GAME_MODS_DIR / f"{retired}{ext}"
            if p.exists() and p not in existing:
                existing.append(p)
    if existing:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = WORK_BUILD_DIR / "backups" / ts
        backup_dir.mkdir(parents=True, exist_ok=True)
        for f in existing:
            shutil.move(str(f), str(backup_dir / f.name))
        print(f"Backed up {len(existing)} previously-deployed file(s) -> {backup_dir}")

    for f in files:
        dest = GAME_MODS_DIR / f.name
        shutil.copy2(f, dest)
        print(f"[ OK ] {f.name} -> {dest}")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()

    check_game_config()
    pak = build_pak()
    utoc, ucas = build_empty_iostore_pair(MOD_NAME)
    deploy([pak, utoc, ucas])

    print("")
    print(f"Deployed to {GAME_MODS_DIR}")
    print("Fully restart the game (not just return to menu) for the new pak to be read.")

    if args.launch:
        if not GAME_EXE.exists():
            raise FileNotFoundError(f"Game exe not found: {GAME_EXE}")
        subprocess.Popen([str(GAME_EXE)], cwd=str(GAME_EXE.parent))
        print(f"Launched {GAME_EXE}")


if __name__ == "__main__":
    main()
