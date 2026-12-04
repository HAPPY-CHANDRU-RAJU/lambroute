#!/usr/bin/env python3
"""Verify the release artifacts before anything is published.

Fails unless ``dist/`` contains exactly one sdist and exactly one wheel for every
supported platform, all for the expected version, and nothing else. This is the
last gate before PyPI: a missing platform, a stray file or a wrong version stops
the release instead of shipping an incomplete one.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PACKAGE = "lambroute"

#: Platform tag regex -> human label. One wheel must match each entry.
REQUIRED_PLATFORMS: dict[str, str] = {
    r"manylinux_2_17_x86_64": "Linux x86_64 (glibc, AWS Lambda x86_64)",
    r"manylinux_2_17_aarch64": "Linux arm64 (glibc, AWS Lambda arm64)",
    r"musllinux_1_2_x86_64": "Linux x86_64 (musl, Alpine)",
    r"musllinux_1_2_aarch64": "Linux arm64 (musl, Alpine)",
    r"macosx_\d+_\d+_x86_64": "macOS Intel",
    r"macosx_\d+_\d+_arm64": "macOS Apple Silicon",
    r"win_amd64": "Windows x64",
}


class DistError(Exception):
    pass


def verify(files: list[str], version: str) -> list[str]:
    """Return a description of each verified file; raise DistError on any problem."""
    prefix = f"{PACKAGE}-{version}"
    wheels = [f for f in files if f.endswith(".whl")]
    sdists = [f for f in files if f.endswith(".tar.gz")]
    other = sorted(set(files) - set(wheels) - set(sdists))
    problems: list[str] = []

    if other:
        problems.append(f"unexpected files in dist/: {', '.join(other)}")
    if sdists != [f"{prefix}.tar.gz"]:
        problems.append(f"expected exactly one sdist {prefix}.tar.gz, found {sdists or 'none'}")
    for wheel in wheels:
        if not wheel.startswith(f"{prefix}-cp310-abi3-"):
            problems.append(f"{wheel}: not a {prefix} cp310-abi3 wheel")

    found: list[str] = []
    for pattern, label in REQUIRED_PLATFORMS.items():
        matches = [w for w in wheels if re.search(rf"[-.]{pattern}(\.|$)", w.removesuffix(".whl"))]
        if len(matches) != 1:
            problems.append(f"{label}: expected 1 wheel, found {len(matches)} {matches}")
        else:
            found.append(f"{label}: {matches[0]}")
    if len(wheels) != len(REQUIRED_PLATFORMS):
        problems.append(f"expected {len(REQUIRED_PLATFORMS)} wheels, found {len(wheels)}")

    if problems:
        raise DistError("\n".join(problems))
    return [*found, f"sdist: {prefix}.tar.gz"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", default="dist")
    parser.add_argument("--version", required=True)
    args = parser.parse_args(argv)

    files = sorted(p.name for p in Path(args.dist).iterdir() if p.is_file())
    try:
        report = verify(files, args.version)
    except DistError as exc:
        for line in str(exc).splitlines():
            print(f"::error title=Release artifacts::{line}")
        return 1
    for line in report:
        print(f"ok  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
