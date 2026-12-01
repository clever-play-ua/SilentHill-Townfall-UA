"""
004_font_patch.py
-------------------
Gives Ukrainian (Cyrillic) glyph coverage to the game's generic Latin-only
fonts, using the same principle the Arabic community patch used for adding
a script the game never shipped: a .ufont file is just a raw embedded
font binary (confirmed empirically - it starts with a 4-byte size prefix
immediately followed by a standard TrueType sfnt header, 0x00010000).
There is no per-language font-selection config or DataTable to edit - the
game just loads whatever bytes sit at a given font asset's virtual path.
So instead of finding/patching the selection logic, we replace the PAYLOAD
of the fonts that don't have Cyrillic with the payload of ones that do,
keeping every filename/virtual path identical. No DataTable, Blueprint or
asset reference needs to change.

Investigated via AssetRegistry.bin string-scan (2026-09-22): there is no
dedicated "Polish" font folder (unlike Russian/Japanese/Korean/Chinese-*),
so Polish-slot text falls back to whichever shared Latin font a given
widget style uses - Vollkorn, Merriweather, Newsreader_OS, LinLibertine,
Cambo_OS, Caveat, CharlesWright, Roboto_Slab, or the VP_Type pixel fonts
used for HUD/CRTV-style readouts. None of those have Cyrillic. Noto_Sans_OS
appears to already be broad-coverage (629KB regular weight, consistent with
Google's merged Latin+Cyrillic+Greek Noto Sans) and was left untouched -
it's what's already rendering the Options menu correctly.

This patches ONLY the narrow/decorative Latin fonts, mapping each to the
closest-weight Russian equivalent already in the game (Tinos Bold/Italic/
Regular for body text, fs-pixel-sans-unicode-regular for the VP_Type pixel
HUD fonts, since that file's name literally says "pixel" + "unicode").

Applies to ANY Latin-alphabet --target-language in 002_import_json.py, not
just Polish specifically - confirmed via the game's own font folder layout
(2026-09-24) that English/French/German/Spanish/Italian/Polish/
LatinAmericanSpanish/BrazilianPortuguese all share this exact same
Latin-only font pool (no dedicated per-language folder for any of them),
so this one patch covers whichever of those you pick as your target.
Does NOT cover Japanese/Korean/TraditionalChinese/SimplifiedChinese
(each has its own separate dedicated font family - untested whether those
have Cyrillic glyphs, would need a different patch if you target one of
them) or Russian (already has Cyrillic fonts, doesn't need this at all).
See 002_import_json.py's docstring for the full breakdown.

NOTE: 003_build_and_deploy.py now imports extract_source_fonts() and
FONT_REPLACEMENTS from this file and stages fonts alongside the dloc into
ONE combined mod (Townfall_UA_P) - that's the normal way to build+deploy
now. Run 003, not this file's own --deploy, unless you specifically want
a font-only mod separate from the translation.

Usage:
    _python\\python.exe 004_font_patch.py                # stage only, for 003 to pick up
    _python\\python.exe 004_font_patch.py --deploy        # pack + deploy as ITS OWN separate ~mods pak (not the combined one - see note above)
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
from game_config import GAME_ROOT, GAME_MODS_DIR, check as check_game_config  # noqa: E402
from log import main_entrypoint

SOURCE_PAK = GAME_ROOT / "Townfall" / "Content" / "Paks" / "pakchunk0-Windows.pak"

REPAK_EXE = PROJECT_ROOT / "001_TOOLS" / "repak" / "repak.exe"
RETOC_EXE = PROJECT_ROOT / "001_TOOLS" / "retoc" / "extracted" / "retoc.exe"

BUILD_DIR = PROJECT_ROOT / "000_WORK" / "build" / "text"
FONT_STAGING = BUILD_DIR / "font_pak_staging"
PACKAGED_DIR = BUILD_DIR / "packaged"

MOD_NAME = "Font_UKR_P"
PAK_VERSION = "V11"
PAK_PATH_HASH_SEED = "3782250283"

FONTS_ROOT = Path("Townfall") / "Content" / "Townfall" / "UI" / "Fonts"

# target (relative to FONTS_ROOT) -> source (relative to FONTS_ROOT), both .ufont
FONT_REPLACEMENTS = {
    # body-text serif/script fonts -> Tinos (Cyrillic-capable, already used for Russian)
    "Vollkorn/VollkornRegular-51aXv.ufont": "Russian/Tinos-Regular.ufont",
    "Vollkorn/VollkornItalic-GOKlA.ufont": "Russian/Tinos-Italic.ufont",
    "Vollkorn/VollkornSemibold-6Yay1.ufont": "Russian/Tinos-Bold.ufont",
    "Merriweather/Merriweather-Regular.ufont": "Russian/Tinos-Regular.ufont",
    "Merriweather/Merriweather-Italic.ufont": "Russian/Tinos-Italic.ufont",
    "Merriweather/Merriweather-Bold.ufont": "Russian/Tinos-Bold.ufont",
    "Merriweather/Merriweather-BoldItalic.ufont": "Russian/Tinos-Bold.ufont",
    "Merriweather/Merriweather-Black.ufont": "Russian/Tinos-Bold.ufont",
    "Newsreader_OS/Newsreader_14pt-Regular.ufont": "Russian/Tinos-Regular.ufont",
    "Newsreader_OS/Newsreader_14pt-Italic.ufont": "Russian/Tinos-Italic.ufont",
    "Newsreader_OS/Newsreader_14pt-Bold.ufont": "Russian/Tinos-Bold.ufont",
    "Newsreader_OS/Newsreader_14pt-ExtraBold.ufont": "Russian/Tinos-Bold.ufont",
    "LinLibertine_RZ.ufont": "Russian/Tinos-Regular.ufont",
    "LinLibertine_RZI.ufont": "Russian/Tinos-Italic.ufont",
    "Cambo_OS/Cambo-Regular.ufont": "Russian/Tinos-Regular.ufont",
    "Caveat/Caveat-Regular.ufont": "Russian/Tinos-Regular.ufont",
    "Caveat/Caveat-SemiBold.ufont": "Russian/Tinos-Bold.ufont",
    "CharlesWright/CharlesWright1935.ufont": "Russian/Tinos-Regular.ufont",
    "Roboto_Slab/RobotoSlabLight-7Br0P.ufont": "Russian/Tinos-Regular.ufont",
    "Roboto_Slab/RobotoSlabRegular-w1GE3.ufont": "Russian/Tinos-Regular.ufont",
    "Roboto_Slab/RobotoSlabBold-PKGJr.ufont": "Russian/Tinos-Bold.ufont",
    "Roboto_Slab/RobotoSlabBlack-d9xgK.ufont": "Russian/Tinos-Bold.ufont",
    # pixel/HUD/CRTV-readout fonts -> the pixel font already built for Cyrillic
    "VP_Type_-_VP_Pixel_Hi-Res.ufont": "Russian/fs-pixel-sans-unicode-regular.ufont",
    "VP_Type_-_VP_Pixel_Pro_Medium.ufont": "Russian/fs-pixel-sans-unicode-regular.ufont",
}


def run(cmd: list) -> subprocess.CompletedProcess:
    printable = " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd)
    print(f"RUN: {printable}")
    result = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if result.stdout.strip():
        print(result.stdout)
    if result.returncode != 0:
        print(result.stderr)
        raise RuntimeError(f"Command failed (exit {result.returncode}): {printable}")
    return result


def extract_source_fonts() -> Path:
    """Unpacks the base game's pakchunk0 (legacy pak) so we have the original
    Cyrillic-capable Russian font bytes to copy from."""
    extract_dir = BUILD_DIR / "pak0_source_fonts"
    if extract_dir.exists():
        print(f"[ SKIP ] {extract_dir} already extracted")
        return extract_dir
    extract_dir.mkdir(parents=True, exist_ok=True)
    run([REPAK_EXE, "unpack", SOURCE_PAK, "--output", extract_dir])
    return extract_dir


def stage_replacements(source_root: Path) -> None:
    if FONT_STAGING.exists():
        shutil.rmtree(FONT_STAGING)
    staged = 0
    for target_rel, source_rel in FONT_REPLACEMENTS.items():
        src = source_root / FONTS_ROOT / source_rel
        if not src.exists():
            raise FileNotFoundError(f"Missing source font: {src}")
        dst = FONT_STAGING / FONTS_ROOT / target_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        staged += 1
    print(f"[ OK ] staged {staged} font override(s) -> {FONT_STAGING}")


def build_pak() -> Path:
    PACKAGED_DIR.mkdir(parents=True, exist_ok=True)
    out_pak = PACKAGED_DIR / f"{MOD_NAME}.pak"
    run([
        REPAK_EXE, "pack", str(FONT_STAGING), str(out_pak),
        "--mount-point", "../../../",
        "--version", PAK_VERSION,
        "--path-hash-seed", PAK_PATH_HASH_SEED,
    ])
    print(f"[ OK ] {out_pak} ({out_pak.stat().st_size} bytes)")
    return out_pak


def build_empty_iostore_pair(name: str) -> tuple[Path, Path]:
    empty_dir = BUILD_DIR / "empty_iostore_staging"
    empty_dir.mkdir(parents=True, exist_ok=True)
    out_utoc = PACKAGED_DIR / f"{name}.utoc"
    run([RETOC_EXE, "to-zen", str(empty_dir), str(out_utoc), "--version=UE5_6"])
    out_ucas = out_utoc.with_suffix(".ucas")
    print(f"[ OK ] {out_utoc.name} + {out_ucas.name}")
    return out_utoc, out_ucas


def deploy(files: list[Path]) -> None:
    GAME_MODS_DIR.mkdir(parents=True, exist_ok=True)
    existing = [GAME_MODS_DIR / f.name for f in files if (GAME_MODS_DIR / f.name).exists()]
    if existing:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = BUILD_DIR / "backups" / ts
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
    parser.add_argument("--deploy", action="store_true")
    args = parser.parse_args()

    check_game_config()
    source_root = extract_source_fonts()
    stage_replacements(source_root)

    if args.deploy:
        pak = build_pak()
        utoc, ucas = build_empty_iostore_pair(MOD_NAME)
        deploy([pak, utoc, ucas])
        print("")
        print(f"Deployed to {GAME_MODS_DIR}")
        print("Fully restart the game for the new pak to be read.")
    else:
        print("Staged only (no --deploy). Files ready in:", FONT_STAGING)
        print("Re-run with --deploy to pack and install.")


if __name__ == "__main__":
    main()
