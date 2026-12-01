"""
search_assets.py
-----------------
Finds real in-game asset paths by keyword, straight from AssetRegistry.bin
(the cooked asset path index - every asset in the game). This is the fast
path to "I see X on screen, what's its real /Game/... path" - no need to
open FModel or re-extract anything.

Why this exists instead of `retoc asset-registry` (the "proper" structured
parser): that command fails on this file with `Invalid Store end magic` -
a real version-mismatch in retoc's parser for whatever serialization
variant UE5.6 uses, not worth chasing. The file is still full of plain,
readable path strings even unparsed, so a byte-offset regex search with
context is enough - see 006_TEXTURES/README.md "Where the real asset
paths live" for the full story.

Usage:
    python search_assets.py <keyword> [keyword2 ...] [--context N] [--max N]
    python search_assets.py --names-only <keyword>   # just unique asset names, no context

Examples:
    python search_assets.py Clinic_Door
    python search_assets.py --names-only T_UI_Paper_
    python search_assets.py ProtestScans --max 100

Notes:
- Case-insensitive.
- Each hit prints ~N bytes of sanitized context around the match (non-printable
  bytes shown as '.') so you can read the surrounding path/class name. Adjacent
  packed strings run together with NO separator in this file, so don't try to
  "extract all printable runs" globally - that merges unrelated strings into
  multi-megabyte garbage. Searching FOR a specific keyword with a bounded
  context window (what this script does) is the part that actually works.
- `--names-only` extracts just the identifier-looking token right after the
  match (handles the common case where the file repeats
  `<Name><Name><Name>_C` back to back for a Blueprint's package/object/class
  name) - much shorter output when you just want "does X exist, what's it
  actually called."
"""
import argparse
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_REGISTRY = HERE.parent / "AssetRegistry.bin"


def sanitize(b: bytes) -> str:
    return "".join(chr(c) if 0x20 <= c < 0x7F else "." for c in b)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("keywords", nargs="+", help="one or more substrings to search for (case-insensitive)")
    p.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="path to AssetRegistry.bin")
    p.add_argument("--context", type=int, default=60, help="bytes of context before/after each match")
    p.add_argument("--max", type=int, default=25, help="max hits to print per keyword")
    p.add_argument("--names-only", action="store_true", help="print only the leading identifier token, deduped")
    args = p.parse_args()

    data = Path(args.registry).read_bytes()
    print(f"[loaded {args.registry}, {len(data):,} bytes]\n")

    for kw in args.keywords:
        pat = re.escape(kw).encode()
        print(f"=== {kw!r} ===")
        count = 0
        seen = set()
        for m in re.finditer(pat, data, re.IGNORECASE):
            if args.names_only:
                tail = data[m.start():m.start() + 200]
                tok = re.match(rb"[A-Za-z0-9_]+", tail)
                name = tok.group().decode() if tok else sanitize(tail[:40])
            else:
                start = max(0, m.start() - args.context)
                end = min(len(data), m.end() + args.context)
                name = sanitize(data[start:end])
            if name in seen:
                continue
            seen.add(name)
            print(" ", name)
            count += 1
            if count >= args.max:
                print(f"  ... (stopped at --max {args.max}, more may exist)")
                break
        if count == 0:
            print("  (no hits)")
        print()


if __name__ == "__main__":
    main()
