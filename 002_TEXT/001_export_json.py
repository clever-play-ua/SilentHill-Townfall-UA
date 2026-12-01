"""
001_export_json.py
--------------------
Exports Townfall's REAL localization database (Dialoc_Base.dloc, the
proprietary XML format used by the "DialocPlugin" from No Code / Screen Burn
Interactive - this game does NOT use standard Unreal .locres, see
Text_Modding_Guide.md) into one simple, flat JSON file, in exactly this
shape per entry:

    {
      "name": "UI_MainMenu_NewGame",   <- the Dialoc locTag (stable identifier, never edit)
      "en": "New Game",                 <- English source text
      "ua": "",                         <- empty, fill this in with the Ukrainian translation
      "ja": "...", "fr": "...", "de": "...", "ru": "...", "es": "...",
      "it": "...", "ko": "...", "pl": "...", "zh-TW": "...", "es-419": "...",
      "zh-CN": "...", "pt-BR": "..."    <- every OTHER language currently in the game, in the
                                            order the game's own database lists them
    }

Field order is: name, en, ua, then every other language found - matching
exactly what was asked for.

Merge-safe: if strings.json already exists, every "ua" you've already typed
is preserved by matching on "name" (the locTag). Re-run this any time
after a game patch changes Dialoc_Base.dloc.

Usage:
    python 001_export_json.py
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from log import main_entrypoint

HERE = Path(__file__).resolve().parent
SOURCE_DLOC = HERE / "source" / "Dialoc_Base_ORIGINAL.dloc"
OUTPUT_JSON = HERE / "strings.json"

# Maps the game's internal language names (as they appear in Dialoc_Base.dloc)
# to short codes for the JSON field names. "English" is handled separately as "en".
LANGUAGE_CODES = {
    "Japanese": "ja",
    "French": "fr",
    "German": "de",
    "Russian": "ru",
    "Spanish": "es",
    "Italian": "it",
    "Korean": "ko",
    "Polish": "pl",
    "TraditionalChinese": "zh-TW",
    "LatinAmericanSpanish": "es-419",
    "SimplifiedChinese": "zh-CN",
    "BrazilianPortuguese": "pt-BR",
}


def load_existing_ua(path: Path) -> dict:
    """Returns {name: ua_text} from a previous export, for merge-safety. Empty if none exists."""
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {e["name"]: e.get("ua", "") for e in data}


@main_entrypoint
def main() -> None:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()

    if not SOURCE_DLOC.exists():
        print(f"ERROR: source file not found: {SOURCE_DLOC}")
        print("  -> This should be a copy of the game's real Townfall/Content/Townfall/Dialoc/Dialoc_Base.dloc")
        print("     (extracted via FModel's raw export, since it's not a standard UE asset).")
        sys.exit(1)

    existing_ua = load_existing_ua(OUTPUT_JSON)

    tree = ET.parse(SOURCE_DLOC)
    root = tree.getroot()

    # Discover which languages actually appear as <translatedTextLanguage> entries,
    # in the order the game's own database lists them - don't hardcode/guess.
    declared_languages = [el.text for el in root.findall("translatedTextLanguage")]
    unknown = [l for l in declared_languages if l not in LANGUAGE_CODES]
    if unknown:
        print(f"!! WARNING: unrecognized language name(s) in the database: {unknown}")
        print("   Add them to LANGUAGE_CODES in this script before trusting the export.")

    lines = root.findall(".//line")
    entries = []
    dup_check = {}
    for line in lines:
        name = line.find("locTag").text
        if name in dup_check:
            print(f"!! WARNING: duplicate locTag '{name}' (lines {dup_check[name]} and this one) - "
                  f"only the first is kept. Investigate before trusting this key.")
            continue
        dup_check[name] = line.find("lineID").text

        source_el = line.find("sourceText/localisedText")
        en_text = source_el.text if source_el is not None and source_el.text else ""

        entry = {"name": name, "en": en_text, "ua": existing_ua.get(name, "")}

        translations = {}
        for tt in line.findall("translatedText"):
            lang_name = tt.find("language").text
            code = LANGUAGE_CODES.get(lang_name, lang_name)
            lt = tt.find("localisedText")
            translations[code] = lt.text if lt is not None and lt.text else ""

        # emit in declared-language order (falls back to any leftover unknown languages at the end)
        for lang_name in declared_languages:
            code = LANGUAGE_CODES.get(lang_name, lang_name)
            if code in translations:
                entry[code] = translations.pop(code)
        for code, text in translations.items():
            entry[code] = text

        entries.append(entry)

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)
        f.write("\n")

    carried = sum(1 for e in entries if e["ua"])
    print(f"Exported {len(entries)} strings -> {OUTPUT_JSON}")
    print(f"Languages: en, ua, {', '.join(LANGUAGE_CODES.get(l, l) for l in declared_languages)}")
    print(f"'ua' already filled in for {carried}/{len(entries)} entries (carried forward from previous export)")


if __name__ == "__main__":
    main()
