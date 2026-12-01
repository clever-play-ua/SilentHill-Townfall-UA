"""
001_build_audio_map.py
------------------------
Builds a lookup table: lineID (= the audio filename inside Dialogue_EN.bank,
confirmed by direct comparison, e.g. lineID "139f" <-> audio file "139f.ogg")
-> locTag -> speaker -> audioLength(ms) -> EN source text.

This does NOT extract or touch any audio itself - it's pure metadata already
sitting in Dialoc_Base_ORIGINAL.dloc (parsed by 002_TEXT's own
scripts). Purpose: once the audio files are exported (via FModel, by hand -
see README.md in this folder), this table lets a dub director/voice actor
immediately look up which .ogg/.wav file corresponds to which line, its
exact original English text for timing reference, and its length in ms.

Only includes lines with sourceAudioFile/audioLength > 0 (i.e. lines that
actually HAVE recorded voice audio - a plain numeric filter already present
in the data, not a guess).

Usage:
    _python\\python.exe 001_build_audio_map.py
"""
import argparse
import csv
import xml.etree.ElementTree as ET
from pathlib import Path

from log import main_entrypoint

HERE = Path(__file__).resolve().parent
SOURCE_DLOC = HERE.parent / "002_TEXT" / "source" / "Dialoc_Base_ORIGINAL.dloc"
OUTPUT_CSV = HERE / "audio_map.csv"


@main_entrypoint
def main() -> None:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()

    if not SOURCE_DLOC.exists():
        raise FileNotFoundError(f"{SOURCE_DLOC} not found - expected the pristine Dialoc export from 002_TEXT.")

    tree = ET.parse(SOURCE_DLOC)
    root = tree.getroot()
    lines = root.findall(".//line")

    rows = []
    for line in lines:
        line_id = line.find("lineID").text
        loc_tag = line.find("locTag").text
        speaker_el = line.find("speaker")
        speaker = speaker_el.text if speaker_el is not None and speaker_el.text else ""
        directed_at_el = line.find("directedAt")
        directed_at = directed_at_el.text if directed_at_el is not None and directed_at_el.text else ""

        audio_len_el = line.find("sourceAudioFile/audioLength")
        audio_len = int(audio_len_el.text) if audio_len_el is not None and audio_len_el.text else 0
        if audio_len <= 0:
            continue

        en_el = line.find("sourceText/localisedText")
        en_text = en_el.text if en_el is not None and en_el.text else ""

        rows.append({
            "lineID": line_id,
            "locTag": loc_tag,
            "speaker": speaker,
            "directedAt": directed_at,
            "audioLength_ms": audio_len,
            "EN_reference_text": en_text,
        })

    rows.sort(key=lambda r: r["lineID"])

    with open(OUTPUT_CSV, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["lineID", "locTag", "speaker", "directedAt",
                                                "audioLength_ms", "EN_reference_text"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} voiced-line entries -> {OUTPUT_CSV}")
    print("Column 'lineID' IS the audio filename (without extension) inside Dialogue_EN.bank/Dialogue_JP.bank")
    print("(confirmed by direct spot-check: e.g. lineID '139f' <-> file '139f.ogg' shown in FModel's audio player).")


if __name__ == "__main__":
    main()
