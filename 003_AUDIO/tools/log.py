"""
log.py
-------
Tiny, dependency-free, consistent console output for this pipeline's
scripts - [ OK ]/[INFO]/[WARN]/[FAIL] everywhere instead of a mix of
bare print() calls and raw exceptions, plus `main_entrypoint`, a
decorator that turns ANY unhandled exception into one consistent,
scannable crash report instead of Python's bare traceback dump.

This exists specifically to make debugging fast for someone who did NOT
write the script: the crash report always names which script failed,
what the exception actually was, and still prints the full traceback
(never hidden - tracebacks are the single most useful piece of debug
info there is, this just bookends it so it's easy to find in a long
scrollback).

Duplicated (not imported across folders) in both 002_TEXT/ and
003_AUDIO/tools/ - this project keeps those two pipelines independently
runnable, so neither should import from the other's folder.

Usage:
    from log import ok, warn, fail, info, main_entrypoint

    @main_entrypoint
    def main():
        ...

    if __name__ == "__main__":
        main()
"""
import functools
import sys
import traceback
from typing import Callable, TypeVar

F = TypeVar("F", bound=Callable)


def ok(msg: str) -> None:
    print(f"[ OK ] {msg}")


def info(msg: str) -> None:
    print(f"[INFO] {msg}")


def warn(msg: str) -> None:
    print(f"[WARN] {msg}", file=sys.stderr)


def fail(msg: str) -> None:
    print(f"[FAIL] {msg}", file=sys.stderr)


def main_entrypoint(func: F) -> F:
    """Decorate a script's main() with this. Any unhandled exception is
    caught and printed as one consistent, scannable crash report (which
    script, the exception type/message up front, then the full
    traceback) instead of Python's bare traceback dump, then exits 1.
    `SystemExit` (e.g. from `sys.exit()` elsewhere in the script) passes
    through unchanged - this only wraps genuinely unhandled errors."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except SystemExit:
            raise
        except Exception as exc:
            bar = "=" * 70
            print(f"\n{bar}", file=sys.stderr)
            print(f"[FAIL] {sys.argv[0]} crashed", file=sys.stderr)
            print(f"       {type(exc).__name__}: {exc}", file=sys.stderr)
            print(bar, file=sys.stderr)
            traceback.print_exc()
            print(bar, file=sys.stderr)
            sys.exit(1)
    return wrapper
