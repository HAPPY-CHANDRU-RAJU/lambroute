#!/usr/bin/env python3
"""Decide whether the current commit should be released, and validate it.

Single source of truth for the release rules, used by:

* the ``release-plan`` job in ``ci.yml`` (``--mode pr``): tells the reviewer what
  merging the PR will do, and fails the PR if the version metadata is broken;
* the ``plan`` job in ``release.yml`` (``--mode release``): decides whether this push
  to ``main`` publishes a release.

Rules
-----
1. ``rust/Cargo.toml`` and ``python/lambroute/_version.py`` hold the same version.
2. The version matches ``X.Y.Z`` or ``X.Y.Z{a|b|rc}N`` (PEP 440 subset).
3. ``CHANGELOG.md`` has a ``## [X.Y.Z]`` section.
4. If tag ``vX.Y.Z`` exists, the version is already released: nothing to do.
5. Otherwise the version must be greater than every existing ``v*`` tag.
6. If PyPI already has the version but the tag is missing, a previous run
   published and then failed: resume (skip the upload, still tag and release).
7. Any *other* version on PyPI without a tag is reported as orphaned (a release that
   was interrupted and then superseded); it is a warning, not a failure.

Only the standard library is used, so it runs on any runner without installs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE = "lambroute"
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?$")
_PRE_ORDER = {"a": 0, "b": 1, "rc": 2}


class PlanError(Exception):
    """Release metadata is invalid; the message is shown as a CI error."""


def version_key(version: str) -> tuple[int, int, int, int, int]:
    """Sort key: final releases sort after their pre-releases (1.0.0rc1 < 1.0.0)."""
    match = VERSION_RE.match(version)
    if not match:
        raise PlanError(f"'{version}' is not X.Y.Z or X.Y.Z(a|b|rc)N")
    major, minor, patch, pre, pre_n = match.groups()
    pre_rank = _PRE_ORDER[pre] if pre else 3
    return int(major), int(minor), int(patch), pre_rank, int(pre_n or 0)


def is_prerelease(version: str) -> bool:
    match = VERSION_RE.match(version)
    return bool(match and match.group(4))


def read_versions(root: Path) -> tuple[str, str]:
    cargo = (root / "rust" / "Cargo.toml").read_text(encoding="utf-8")
    py = (root / "python" / PACKAGE / "_version.py").read_text(encoding="utf-8")
    cargo_m = re.search(r'^version\s*=\s*"([^"]+)"', cargo, re.MULTILINE)
    py_m = re.search(r'^__version__\s*=\s*"([^"]+)"', py, re.MULTILINE)
    if not cargo_m or not py_m:
        raise PlanError("could not read the version from rust/Cargo.toml or _version.py")
    return cargo_m.group(1), py_m.group(1)


@dataclass
class Plan:
    version: str
    tag: str
    release: bool
    prerelease: bool
    pypi_exists: bool
    reason: str
    notes: list[str] = field(default_factory=list)

    def outputs(self) -> dict[str, str]:
        return {
            "version": self.version,
            "tag": self.tag,
            "release": str(self.release).lower(),
            "prerelease": str(self.prerelease).lower(),
            "pypi_exists": str(self.pypi_exists).lower(),
        }


def decide(
    cargo_version: str,
    py_version: str,
    changelog: str,
    existing_tags: list[str],
    pypi_versions: set[str],
) -> Plan:
    """Pure decision function (unit tested)."""
    if cargo_version != py_version:
        raise PlanError(
            f"version mismatch: rust/Cargo.toml={cargo_version} _version.py={py_version}"
        )
    version = cargo_version
    version_key(version)  # validates the format
    if not re.search(rf"^## \[{re.escape(version)}\]", changelog, re.MULTILINE):
        raise PlanError(f"CHANGELOG.md has no '## [{version}]' section")

    tag = f"v{version}"
    pypi_has_version = version in pypi_versions
    orphans = sorted(
        (v for v in pypi_versions if f"v{v}" not in existing_tags and v != version),
        key=lambda v: version_key(v) if VERSION_RE.match(v) else (0, 0, 0, 0, 0),
    )
    orphan_notes = [
        f"{v} is on PyPI but has no v{v} tag (interrupted release?); "
        f"tag it manually or yank it on PyPI"
        for v in orphans
    ]
    if tag in existing_tags:
        return Plan(
            version,
            tag,
            False,
            is_prerelease(version),
            pypi_has_version,
            f"{tag} is already released; nothing to publish",
            orphan_notes,
        )

    released = [t[1:] for t in existing_tags if VERSION_RE.match(t[1:])]
    newest = max(released, key=version_key, default=None)
    if newest is not None and version_key(version) <= version_key(newest):
        raise PlanError(
            f"version {version} must be greater than the latest release v{newest}; "
            "bump it in rust/Cargo.toml and python/lambroute/_version.py"
        )

    plan = Plan(
        version,
        tag,
        True,
        is_prerelease(version),
        pypi_has_version,
        f"{tag} will be published",
        orphan_notes,
    )
    if pypi_has_version:
        plan.notes.append(
            f"{version} is already on PyPI but {tag} is missing: resuming a partial release "
            "(upload skipped, tag and GitHub release will be created)"
        )
    return plan


# --------------------------------------------------------------------------- I/O
def remote_tags(remote: str) -> list[str]:
    out = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["git", "ls-remote", "--tags", "--refs", remote, "refs/tags/v*"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
    return [line.split("refs/tags/", 1)[1] for line in out.splitlines() if "refs/tags/" in line]


def pypi_versions(index_url: str) -> set[str]:
    """Every version of the project on PyPI (empty if the project does not exist)."""
    url = f"{index_url.rstrip('/')}/pypi/{PACKAGE}/json"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return set()
        raise
    return {v for v, files in data.get("releases", {}).items() if files}


def write_kv(path: str | None, values: dict[str, str]) -> None:
    if not path:
        return
    with open(path, "a", encoding="utf-8") as fh:
        for key, value in values.items():
            fh.write(f"{key}={value}\n")


def write_summary(path: str | None, plan: Plan, mode: str) -> None:
    if not path:
        return
    pre = " (pre-release)" if plan.prerelease else ""
    if mode == "pr":
        what = f"**publish `{plan.tag}`**{pre}" if plan.release else "**not publish** anything"
        title = f"Merging this PR will {what}"
    else:
        title = f"`{plan.tag}`{pre} is due for release" if plan.release else "nothing to release"
    lines = [f"### Release plan: {title}", "", f"- {plan.reason}"]
    lines += [f"- {note}" for note in plan.notes]
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mode", choices=["pr", "release"], default="release")
    parser.add_argument("--root", default=".")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--index-url", default="https://pypi.org")
    args = parser.parse_args(argv)

    root = Path(args.root)
    try:
        cargo_v, py_v = read_versions(root)
        changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
        plan = decide(
            cargo_v, py_v, changelog, remote_tags(args.remote), pypi_versions(args.index_url)
        )
    except PlanError as exc:
        print(f"::error title=Release plan::{exc}")
        return 1

    print(f"[release-plan] {plan.reason}")
    for note in plan.notes:
        print(f"::warning title=Release plan::{note}")
    write_kv(os.environ.get("GITHUB_OUTPUT"), plan.outputs())
    write_summary(os.environ.get("GITHUB_STEP_SUMMARY"), plan, args.mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
