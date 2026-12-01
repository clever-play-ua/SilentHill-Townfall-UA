"""
004_export_sheets_csv.py
--------------------------
Splits strings.json into category CSVs matching the Google Sheets workflow
already used for the RE9 project (one CSV per category -> import each as a
separate tab in one spreadsheet). Columns match that layout:

    Type | Variable | ENG | UKR | RUS | JPN | FRA | DEU | ITA | ESP | KOR | POL | ZH-TW | ES419 | ZH-CN | PTBR

Categorization is derived from the Dialoc locTag prefix and the presence of
an assigned <speaker> (the game's own dialogueActor system) - the .dloc
file's own category/group/supergroup fields turned out to be unused (empty)
for every single line, so prefix+speaker is the best signal actually
available, not a guess pulled from nowhere:

  Dialogue                      locTag NOT starting with "UI_" or a
                                 Collectables/Disks/CloseUps/Documents/
                                 ClosedCaption prefix, AND has a non-empty
                                 <speaker> (real spoken lines)             (~817 lines)
  Interface_Collectables_Other  everything else - UI_* menus, collectibles/
                                 disks/documents/closed captions, and any
                                 remaining unspoken lines (mission text,
                                 system labels, etc.)                      (~3370 lines)

Re-running this after 001_export_json.py refreshes strings.json keeps
whatever "ua" values are already in strings.json - it only re-splits into
CSVs, it never invents or clears translations.

Usage:
    _python\\python.exe 004_export_sheets_csv.py
"""
import argparse
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from log import main_entrypoint

HERE = Path(__file__).resolve().parent
INPUT_JSON = HERE / "strings.json"
SOURCE_DLOC = HERE / "source" / "Dialoc_Base_ORIGINAL.dloc"
OUT_DIR = HERE / "sheets"

DOC_PREFIXES = ("Collectables", "Disks", "Disk", "CloseUps", "Documents", "ClosedCaption")

# Column order requested: Type, Variable, ENG, UKR, then every other language.
LANG_COLUMN_ORDER = ["ru", "ja", "fr", "de", "it", "es", "ko", "pl", "zh-TW", "es-419", "zh-CN", "pt-BR"]
LANG_HEADER_NAMES = {
    "ru": "RUS", "ja": "JPN", "fr": "FRA", "de": "DEU", "it": "ITA", "es": "ESP",
    "ko": "KOR", "pl": "POL", "zh-TW": "ZH-TW", "es-419": "ES419", "zh-CN": "ZH-CN", "pt-BR": "PTBR",
}


def categorize(loctag: str, has_speaker: bool) -> str:
    if has_speaker and not loctag.startswith("UI_") and not loctag.startswith(DOC_PREFIXES):
        return "Dialogue"
    return "Interface_Collectables_Other"


def load_speaker_map() -> dict:
    """locTag -> bool(has a non-empty <speaker>), read straight from the source .dloc."""
    tree = ET.parse(SOURCE_DLOC)
    root = tree.getroot()
    result = {}
    for line in root.findall(".//line"):
        tag = line.find("locTag").text
        sp = line.find("speaker")
        result[tag] = bool(sp is not None and sp.text and sp.text.strip())
    return result


@main_entrypoint
def main() -> None:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()

    if not INPUT_JSON.exists():
        raise FileNotFoundError(f"{INPUT_JSON} not found - run 001_export_json.py first.")
    if not SOURCE_DLOC.exists():
        raise FileNotFoundError(f"{SOURCE_DLOC} not found.")

    with open(INPUT_JSON, "r", encoding="utf-8") as f:
        entries = json.load(f)

    speaker_map = load_speaker_map()

    buckets = {"Dialogue": [], "Interface_Collectables_Other": []}
    for e in entries:
        cat = categorize(e["name"], speaker_map.get(e["name"], False))
        buckets[cat].append(e)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    header = ["Type", "Variable", "ENG", "UKR"] + [LANG_HEADER_NAMES[c] for c in LANG_COLUMN_ORDER]

    for cat, rows in buckets.items():
        out_path = OUT_DIR / f"{cat}.csv"
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            for e in rows:
                row = [cat, e["name"], e.get("en", ""), e.get("ua", "")]
                row += [e.get(c, "") for c in LANG_COLUMN_ORDER]
                writer.writerow(row)
        print(f"[ OK ] {cat}.csv: {len(rows)} rows -> {out_path}")

    print(f"\nTotal: {len(entries)} rows across {len(buckets)} sheets in {OUT_DIR}")
    print("Import each .csv into Google Sheets as a separate tab (File > Import > Insert new sheet),")
    print("same workflow as the RE9 spreadsheet.")


if __name__ == "__main__":
    main()
