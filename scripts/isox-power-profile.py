#!/usr/bin/env python3
"""Control Debian power-profiles-daemon from the ISO-X desktop."""
from __future__ import annotations

import argparse
import shutil
import subprocess


ALLOWED = {"power-saver", "balanced", "performance"}


def run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=20, check=False)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("get", "set"))
    parser.add_argument("profile", nargs="?", choices=sorted(ALLOWED))
    args = parser.parse_args()
    executable = shutil.which("powerprofilesctl")
    if not executable:
        print("power-profiles-daemon is unavailable")
        return 1
    if args.action == "get":
        result = run([executable, "get"])
        print((result.stdout or result.stderr).strip())
        return 0 if result.returncode == 0 else 1
    if args.profile not in ALLOWED:
        print("profile must be power-saver, balanced, or performance")
        return 2
    result = run([executable, "set", args.profile])
    message = (result.stdout or result.stderr).strip()
    if message:
        print(message)
    return 0 if result.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
