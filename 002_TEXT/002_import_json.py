"""
002_import_json.py
--------------------
Takes strings.json (with "ua" filled in by a translator) and writes every
non-empty "ua" value back into a fresh copy of Dialoc_Base.dloc.

Two modes:

  --target-language <LANGUAGE> (the normal mode - pick whichever existing
      language slot you want to overwrite with Ukrainian text; see
      LANGUAGE_LOCTAG_SUFFIX below for the exact accepted names). This
      project's own releases (0.3, 0.4) used `Polish`, but the choice is
      yours - which slot to sacrifice is a decision only you can make
      (who's actually going to lose that language, whether you care about
      the font-coverage difference below, etc.), this script doesn't
      hardcode an opinion.

      Also force-renames every translatedText block of that language's
      own self-name locTag (e.g. `UI_Language_Polish`, the menu's own
      label like "Polski") to "Українська" - regardless of which slot
      that specific block belongs to, since the label is an endonym shown
      identically no matter what UI language is currently active. This
      makes the in-game language picker show an unambiguous "Українська"
      entry instead of a misleadingly-still-labeled original name.

      IMPORTANT: if you rebuild a release, always confirm the deployed
      dloc's target slot actually has Ukrainian text before shipping - an
      accidental run with a different --target-language silently reverts
      the whole game to that language's real original text for anyone
      using it, with no obvious error (confirmed happened once,
      2026-09-23, caught only because the user was playing with Polish
      selected while this script had been run with a different target).

  --mode add-ua
      Adds a NEW <translatedText><language>Ukrainian</language></translatedText>
      block alongside the existing ones, leaving every other language
      untouched. This is the "real" long-term approach, but the game's
      language selector may not expose "Ukrainian" as a choice yet
      (untested - the language list shown in Options/Text Language is
      itself Dialoc-driven data, see lineID 55 "UI_GameMenu_TextLanguage"
      and its sibling option-list entries - adding a working selector
      entry is a separate task from adding translated line content).

**Font glyph coverage - read before picking --target-language:**
overwriting a language slot with Cyrillic text only actually displays
correctly if that slot's UI font(s) have Cyrillic glyphs. Confirmed from
the game's own font folder layout (Townfall/Content/Townfall/UI/Fonts/):
only Japanese, Korean, TraditionalChinese, SimplifiedChinese, and Russian
have their OWN dedicated font family. Every other Latin-alphabet language
(English, French, German, Spanish, Italian, Polish, LatinAmericanSpanish,
BrazilianPortuguese) shares the same generic Latin-only font pool
(Vollkorn, Merriweather, Newsreader_OS, Cambo_OS, Caveat, CharlesWright,
Roboto_Slab, LinLibertine) which has NO Cyrillic glyphs - text will
render as tofu/missing-glyph boxes unless you also run
004_font_patch.py (built for this exact group - Polish is what it
targets today, but the same 24-file fix applies to any language in this
group, since they all share the identical font pool). Choosing Russian
needs no font patch at all (already has Cyrillic-capable fonts). Choosing
Japanese/Korean/Chinese is UNTESTED for font coverage - those use their
own dedicated font files, which 004_font_patch.py does NOT touch; you'd
need to build a separate patch for that language's specific fonts first.
This script prints a reminder of which case you're in every run.

Untranslated entries (empty "ua") are left completely alone in whichever
mode - only rows a translator actually filled in are touched, UNLESS
--fallback-en is passed: then any entry with empty "ua" but a non-empty
"en" is also written, using the English text as a readable placeholder.
Useful for an "alpha" build while translation is still in progress - the
overwritten slot shows real Ukrainian where translated and plain English
everywhere else, instead of leftover original text.

Usage:
    python 002_import_json.py --target-language Polish
    python 002_import_json.py --target-language Russian --fallback-en
    python 002_import_json.py --mode add-ua
"""
import argparse
import xml.etree.ElementTree as ET
import json
from pathlib import Path

from log import main_entrypoint

HERE = Path(__file__).resolve().parent
SOURCE_DLOC = HERE / "source" / "Dialoc_Base_ORIGINAL.dloc"
INPUT_JSON = HERE / "strings.json"
BUILD_DIR = HERE.parent / "000_WORK" / "build" / "text"
OUTPUT_DLOC = BUILD_DIR / "Dialoc_Base.dloc"

# translatedText <language> value -> UI_Language_<suffix> locTag suffix.
# The suffix isn't always the same string as the language name (the
# compound ones are abbreviated in the locTag) - confirmed by reading
# every UI_Language_* locTag straight out of the source dloc.
LANGUAGE_LOCTAG_SUFFIX = {
    "Japanese": "Japanese",
    "French": "French",
    "German": "German",
    "Russian": "Russian",
    "Spanish": "Spanish",
    "Italian": "Italian",
    "Korean": "Korean",
    "Polish": "Polish",
    "TraditionalChinese": "TradChinese",
    "LatinAmericanSpanish": "LASpanish",
    "SimplifiedChinese": "SimplChinese",
    "BrazilianPortuguese": "BrPortuguese",
}

# Confirmed from the game's actual UI/Fonts/ folder layout (2026-09-24):
# only these five languages have their own dedicated font family. Every
# other language in LANGUAGE_LOCTAG_SUFFIX shares the generic Latin-only
# pool (Vollkorn/Merriweather/Newsreader_OS/Cambo_OS/Caveat/CharlesWright/
# Roboto_Slab/LinLibertine), which 004_font_patch.py is built to fix.
LANGUAGES_WITH_OWN_FONT = {"Japanese", "Korean", "TraditionalChinese", "SimplifiedChinese"}
LANGUAGES_ALREADY_CYRILLIC_CAPABLE = {"Russian"}


def font_coverage_note(target_language: str) -> str:
    if target_language in LANGUAGES_ALREADY_CYRILLIC_CAPABLE:
        return (f"Font: {target_language}'s own font family already has Cyrillic glyphs "
                f"(Tinos, fs-pixel-sans-unicode) - no font patch needed.")
    if target_language in LANGUAGES_WITH_OWN_FONT:
        return (f"Font: {target_language} uses its OWN dedicated font family (not the shared Latin "
                f"pool) - 004_font_patch.py does NOT cover this and it's UNTESTED. Text will likely "
                f"render as missing-glyph boxes until you build a separate font patch for "
                f"{target_language}'s specific font files.")
    return (f"Font: {target_language} shares the generic Latin-only font pool (no Cyrillic glyphs) - "
            f"you need 004_font_patch.py too (built for exactly this case; Polish is its current "
            f"default but the same fix applies to any language in this group).")


@main_entrypoint
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--target-language", choices=sorted(LANGUAGE_LOCTAG_SUFFIX),
                             help="Which existing language slot to overwrite with Ukrainian text. "
                                  "No default - you choose which language to sacrifice.")
    mode_group.add_argument("--mode", choices=["add-ua"],
                             help="Use --mode add-ua to add a new Ukrainian block instead of overwriting a slot.")
    parser.add_argument("--fallback-en", action="store_true",
                         help="For entries with no \"ua\" yet, use \"en\" instead of leaving the slot untouched.")
    args = parser.parse_args()

    if not args.target_language and args.mode != "add-ua":
        parser.error("Pass either --target-language <LANGUAGE> or --mode add-ua. "
                     f"Valid languages: {', '.join(sorted(LANGUAGE_LOCTAG_SUFFIX))}")

    if not SOURCE_DLOC.exists():
        raise FileNotFoundError(f"Missing pristine source: {SOURCE_DLOC}")
    if not INPUT_JSON.exists():
        raise FileNotFoundError(f"Missing {INPUT_JSON} - run 001_export_json.py first, then fill in \"ua\".")

    if args.target_language:
        print(font_coverage_note(args.target_language))

    with open(INPUT_JSON, "r", encoding="utf-8") as f:
        entries = json.load(f)
    ua_by_name = {e["name"]: e["ua"] for e in entries if e.get("ua", "").strip()}
    fallback_count = 0
    if args.fallback_en:
        for e in entries:
            if e.get("ua", "").strip():
                continue
            en_text = e.get("en", "")
            if en_text.strip():
                ua_by_name[e["name"]] = en_text
                fallback_count += 1

    if not ua_by_name:
        print("No entries have \"ua\" filled in yet - nothing to do. Edit strings.json first.")
        return

    tree = ET.parse(SOURCE_DLOC)
    root = tree.getroot()
    lines = root.findall(".//line")

    changed = 0
    # Counts how many target-language slots actually ended up with different
    # text than they had before the overwrite. If this stays 0 while
    # `changed` is large, the target slot was silently a no-op (e.g. wrong
    # --target-language pointed at a slot whose text happened not to need
    # touching, or some other write path failed quietly) - exactly the
    # failure mode that shipped mod 0.4 with real Polish text instead of
    # Ukrainian on 2026-09-23.
    slot_actually_changed = 0
    matched_names = set()
    for line in lines:
        name = line.find("locTag").text
        if name not in ua_by_name:
            continue
        matched_names.add(name)
        ua_text = ua_by_name[name]

        if args.target_language:
            existing = None
            for tt in line.findall("translatedText"):
                if tt.find("language").text == args.target_language:
                    existing = tt
                    break
            if existing is not None:
                prior_text = existing.find("localisedText").text
                existing.find("localisedText").text = ua_text
                if prior_text != ua_text:
                    slot_actually_changed += 1
            else:
                # Not every line has every language slot in the pristine dloc
                # (e.g. combat grunts only shipped with DE/JA/RU) - create the
                # slot instead of silently dropping the translation.
                tt = ET.SubElement(line, "translatedText")
                ET.SubElement(tt, "language").text = args.target_language
                ET.SubElement(tt, "localisedText").text = ua_text
                ET.SubElement(tt, "revisionNumber").text = "0"
                ET.SubElement(tt, "fromSourceRevision").text = "-1"
                slot_actually_changed += 1
            changed += 1
        else:  # add-ua
            existing = None
            for tt in line.findall("translatedText"):
                if tt.find("language").text == "Ukrainian":
                    existing = tt
                    break
            if existing is not None:
                existing.find("localisedText").text = ua_text
            else:
                tt = ET.SubElement(line, "translatedText")
                ET.SubElement(tt, "language").text = "Ukrainian"
                ET.SubElement(tt, "localisedText").text = ua_text
                ET.SubElement(tt, "revisionNumber").text = "0"
                ET.SubElement(tt, "fromSourceRevision").text = "-1"
            changed += 1

    renamed_label = 0
    if args.target_language:
        target_loctag = f"UI_Language_{LANGUAGE_LOCTAG_SUFFIX[args.target_language]}"
        for line in lines:
            if line.find("locTag").text != target_loctag:
                continue
            src = line.find("sourceText")
            if src is not None and src.find("localisedText") is not None:
                src.find("localisedText").text = "Українська"
            for tt in line.findall("translatedText"):
                tt.find("localisedText").text = "Українська"
                renamed_label += 1
            break

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    tree.write(OUTPUT_DLOC, encoding="utf-8", xml_declaration=True)

    orphans = sorted(set(ua_by_name) - matched_names)
    if orphans:
        entry_word = "entry has" if len(orphans) == 1 else "entries have"
        print(f"WARNING: {len(orphans)} {entry_word} a "
              f"\"name\" that matches NO locTag in the source dloc - these translations are being SILENTLY "
              f"DROPPED, not written anywhere. Likely a typo in \"name\", or a locTag the game removed/renamed "
              f"in an update. First few: {orphans[:10]}")

    mode_label = f"target-language={args.target_language}" if args.target_language else "mode=add-ua"
    print(f"Applied {changed} translation(s) ({mode_label}) -> {OUTPUT_DLOC}")
    if args.target_language:
        print(f"  {slot_actually_changed}/{changed} target-slot value(s) actually differ from what was there before.")
        if changed > 0 and slot_actually_changed == 0:
            print("  WARNING: every target slot was already identical to the new text - this is the exact "
                  "silent-failure signature that shipped a broken 0.4 build once already. Double-check "
                  "--target-language matches what this release is actually supposed to ship.")
    if args.fallback_en:
        print(f"  of which {fallback_count} used English as a fallback (no \"ua\" yet).")
    if args.target_language:
        print(f"Renamed UI_Language_{LANGUAGE_LOCTAG_SUFFIX[args.target_language]} label to 'Українська' "
              f"in {renamed_label} language slot(s).")
    if args.mode == "add-ua":
        print("NOTE: 'Ukrainian' is a NEW language block - untested whether the game's language "
              "selector will list/accept it. If it doesn't show up as an option, fall back to "
              "--target-language (proven working) while investigating the language-list source "
              "(lineID 55 area / DT_Options_Text.uasset's language ValueID list).")
    print("Next: 003_build_and_deploy.py")


if __name__ == "__main__":
    main()
