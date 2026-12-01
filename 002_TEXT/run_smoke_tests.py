"""
run_smoke_tests.py
--------------------
Stdlib-only smoke tests for the text/font pipeline. No pytest dependency
(matches the rest of this pipeline - plain scripts, `_python\\python.exe`
compatible). Does NOT touch the live game's ~mods folder - builds land in
build/packaged/ only, same as a normal 002+003 run, but this script never
calls deploy().

Checks run in order (later ones depend on earlier ones having run, e.g.
the dloc-content checks need 002_import_json.py to have already run) -
this is a smoke test script, not a general test framework, so it's a
straight top-to-bottom list, not auto-discovered/reorderable.

Run: python run_smoke_tests.py
Exit code 0 = all passed, 1 = at least one failure (prints which).
"""
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from log import main_entrypoint

HERE = Path(__file__).resolve().parent
WORK_BUILD_DIR = HERE.parent / "000_WORK" / "build" / "text"
PYTHON = sys.executable

CHECKS = []           # list of (name, callable)
STATE = {}            # shared state between checks that depend on order


def check(name):
    def decorator(fn):
        CHECKS.append((name, fn))
        return fn
    return decorator


def run_script(*args):
    return subprocess.run([PYTHON, *args], cwd=HERE, capture_output=True, text=True)


@check("strings.json is valid JSON")
def _():
    with open(HERE / "strings.json", encoding="utf-8") as f:
        entries = json.load(f)
    assert isinstance(entries, list), "expected a top-level JSON list"
    assert len(entries) > 0, "strings.json is empty"
    STATE["entries"] = entries


@check("strings.json entries have the expected schema")
def _():
    required = {"name", "en", "ua"}
    for e in STATE["entries"][:200]:  # sample, not all 4000+, this is a smoke test
        missing = required - e.keys()
        assert not missing, f"entry {e.get('name', '?')!r} missing keys: {missing}"


@check("strings.json has no duplicate 'name' keys")
def _():
    names = [e["name"] for e in STATE["entries"]]
    dupes = {n for n in names if names.count(n) > 1}
    assert not dupes, f"duplicate names: {list(dupes)[:5]}"


@check("every translated strings.json entry matches a real locTag (no silently-dropped translations)")
def _():
    # 002_import_json.py only ever iterates the DLOC's own lines and looks
    # up strings.json by name - a strings.json entry whose "name" matches
    # nothing gets silently skipped, not errored. This check catches that
    # class of typo/stale-locTag bug from this side (schema/content), the
    # import script itself now also warns about it live.
    tree = ET.parse(HERE / "source" / "Dialoc_Base_ORIGINAL.dloc")
    dloc_names = {line.find("locTag").text for line in tree.getroot().findall(".//line")}
    translated_names = {e["name"] for e in STATE["entries"] if e.get("ua", "").strip()}
    orphans = translated_names - dloc_names
    assert not orphans, f"{len(orphans)} translated entries match no locTag: {sorted(orphans)[:10]}"


@check("source/Dialoc_Base_ORIGINAL.dloc exists and is valid XML")
def _():
    path = HERE / "source" / "Dialoc_Base_ORIGINAL.dloc"
    assert path.exists(), f"missing {path}"
    tree = ET.parse(path)
    lines = tree.getroot().findall(".//line")
    assert len(lines) > 1000, f"expected thousands of <line> entries, got {len(lines)}"


@check("002_import_json.py --target-language Polish runs clean")
def _():
    result = run_script("002_import_json.py", "--target-language", "Polish")
    assert result.returncode == 0, f"exit {result.returncode}: {result.stderr}"
    assert "Applied" in result.stdout, result.stdout


@check("import output dloc is valid XML with real line count")
def _():
    out = WORK_BUILD_DIR / "Dialoc_Base.dloc"
    assert out.exists()
    tree = ET.parse(out)
    lines = tree.getroot().findall(".//line")
    assert len(lines) > 1000, f"got {len(lines)} lines"


@check("REGRESSION: --target-language Polish actually lands Ukrainian in the Polish slot")
def _():
    # Guards the exact bug that shipped mod 0.4 with real Polish text once
    # (2026-09-23): a rebuild silently used the wrong slot with no error.
    tree = ET.parse(WORK_BUILD_DIR / "Dialoc_Base.dloc")
    for line in tree.getroot().findall(".//line"):
        if line.find("locTag").text != "UI_Language_Polish":
            continue
        for tt in line.findall("translatedText"):
            if tt.find("language").text == "Polish":
                assert tt.find("localisedText").text == "Українська", \
                    f"Polish slot for UI_Language_Polish = {tt.find('localisedText').text!r}, expected 'Українська'"
                return
        raise AssertionError("UI_Language_Polish has no Polish translatedText slot at all")
    raise AssertionError("UI_Language_Polish locTag not found in built dloc")


@check("REGRESSION: --target-language Russian does NOT touch the Polish slot (targets stay isolated)")
def _():
    result = run_script("002_import_json.py", "--target-language", "Russian")
    assert result.returncode == 0, result.stderr
    tree = ET.parse(WORK_BUILD_DIR / "Dialoc_Base.dloc")
    touched = False
    for line in tree.getroot().findall(".//line"):
        if line.find("locTag").text != "UI_Language_Polish":
            continue
        for tt in line.findall("translatedText"):
            if tt.find("language").text == "Polish":
                touched = tt.find("localisedText").text == "Українська"
    assert not touched, "--target-language Russian touched the Polish slot - targets are supposed to be isolated"
    # leave the working tree in the real release state afterwards
    result = run_script("002_import_json.py", "--target-language", "Polish")
    assert result.returncode == 0, result.stderr


@check("build_pak() produces a pak with the expected file count")
def _():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_and_deploy", HERE / "003_build_and_deploy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pak_path = mod.build_pak()
    assert pak_path.exists(), pak_path
    result = subprocess.run([str(mod.REPAK_EXE), "list", str(pak_path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    file_list = [l for l in result.stdout.splitlines() if l.strip()]
    assert len(file_list) == 25, f"expected 25 files in the pak, got {len(file_list)}: {file_list}"
    assert any("Dialoc_Base.dloc" in l for l in file_list), "dloc missing from pak listing"
    assert sum(1 for l in file_list if l.endswith(".ufont")) == 24, "expected 24 font files"


@main_entrypoint
def main():
    failures = 0
    for name, fn in CHECKS:
        try:
            fn()
        except Exception as exc:
            failures += 1
            print(f"[FAIL] {name}\n       {exc}")
        else:
            print(f"[ OK ] {name}")
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
