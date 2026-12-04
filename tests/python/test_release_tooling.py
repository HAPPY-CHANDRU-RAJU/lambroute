"""Tests for the release pipeline's decision and verification scripts."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / ".github" / "scripts"


def _load(name: str) -> ModuleType:
    path = SCRIPTS / f"{name}.py"
    if not path.exists():
        pytest.skip("release scripts are not part of this checkout")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


plan_mod = _load("release_plan")
dist_mod = _load("verify_dist")

CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n## [0.1.4] - 2026-12-04\n\n## [0.1.3]\n"


def decide(
    version="0.1.4", py=None, tags=("v0.1.0", "v0.1.3"), pypi=False, changelog=CHANGELOG, on_pypi=()
):
    released = {t[1:] for t in tags} | set(on_pypi) | ({version} if pypi else set())
    return plan_mod.decide(version, py or version, changelog, list(tags), released)


# ------------------------------------------------------------------ release plan
def test_new_version_is_released() -> None:
    plan = decide()
    assert plan.release is True
    assert plan.outputs() == {
        "version": "0.1.4",
        "tag": "v0.1.4",
        "release": "true",
        "prerelease": "false",
        "pypi_exists": "false",
    }


def test_already_tagged_is_noop() -> None:
    plan = decide(tags=("v0.1.3", "v0.1.4"))
    assert plan.release is False
    assert "already released" in plan.reason


def test_partial_release_is_resumed() -> None:
    plan = decide(pypi=True)
    assert plan.release is True
    assert plan.pypi_exists is True
    assert any("resuming" in n for n in plan.notes)


def test_first_release_without_tags() -> None:
    assert decide(tags=()).release is True


def test_rebuilding_the_released_version_is_a_noop() -> None:
    assert decide(version="0.1.3", tags=("v0.1.3",), changelog=CHANGELOG).release is False


@pytest.mark.parametrize("version", ["0.1.2", "0.0.9", "0.1.3rc1"])
def test_version_must_increase(version: str) -> None:
    changelog = CHANGELOG + f"\n## [{version}]\n"
    with pytest.raises(plan_mod.PlanError, match="must be greater"):
        decide(version=version, tags=("v0.1.3",), changelog=changelog)


def test_mismatched_versions_fail() -> None:
    with pytest.raises(plan_mod.PlanError, match="mismatch"):
        decide(version="0.1.4", py="0.1.5")


def test_missing_changelog_section_fails() -> None:
    with pytest.raises(plan_mod.PlanError, match="CHANGELOG"):
        decide(version="0.1.5")


@pytest.mark.parametrize("bad", ["0.1", "v0.1.4", "0.1.4.post1", "0.1.4-rc1", "1.0.0dev1"])
def test_invalid_version_format_fails(bad: str) -> None:
    with pytest.raises(plan_mod.PlanError):
        decide(version=bad, changelog=CHANGELOG + f"\n## [{bad}]\n")


def test_prerelease_ordering_and_detection() -> None:
    key = plan_mod.version_key
    assert key("1.0.0a1") < key("1.0.0a2") < key("1.0.0b1") < key("1.0.0rc1") < key("1.0.0")
    assert key("0.9.9") < key("1.0.0rc1")
    changelog = CHANGELOG + "\n## [0.2.0rc1]\n"
    plan = decide(version="0.2.0rc1", changelog=changelog)
    assert plan.release is True
    assert plan.prerelease is True
    # A final release after its own release candidate is allowed...
    changelog += "\n## [0.2.0]\n"
    assert decide(version="0.2.0", tags=("v0.2.0rc1",), changelog=changelog).release is True
    # ...but a release candidate after the final is not.
    with pytest.raises(plan_mod.PlanError):
        decide(version="0.2.0rc2", tags=("v0.2.0",), changelog=changelog + "\n## [0.2.0rc2]\n")


def test_non_version_tags_are_ignored() -> None:
    assert decide(tags=("v0.1.3", "vnext", "v1-docs")).release is True


def test_reads_real_repository_versions() -> None:
    root = Path(__file__).resolve().parents[2]
    cargo_v, py_v = plan_mod.read_versions(root)
    assert cargo_v == py_v


def test_outputs_and_summary_files(tmp_path: Path) -> None:
    plan = decide(pypi=True)
    out, summary = tmp_path / "out", tmp_path / "summary"
    plan_mod.write_kv(str(out), plan.outputs())
    plan_mod.write_summary(str(summary), plan, "pr")
    assert "release=true\n" in out.read_text()
    assert "Merging this PR will **publish `v0.1.4`**" in summary.read_text()


# ------------------------------------------------------------------ dist verification
V = "0.1.4"
GOOD = [
    f"lambroute-{V}-cp310-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
    f"lambroute-{V}-cp310-abi3-manylinux_2_17_aarch64.manylinux2014_aarch64.whl",
    f"lambroute-{V}-cp310-abi3-musllinux_1_2_x86_64.whl",
    f"lambroute-{V}-cp310-abi3-musllinux_1_2_aarch64.whl",
    f"lambroute-{V}-cp310-abi3-macosx_10_12_x86_64.whl",
    f"lambroute-{V}-cp310-abi3-macosx_11_0_arm64.whl",
    f"lambroute-{V}-cp310-abi3-win_amd64.whl",
    f"lambroute-{V}.tar.gz",
]


def test_complete_dist_passes() -> None:
    report = dist_mod.verify(GOOD, V)
    assert len(report) == 8


@pytest.mark.parametrize("missing", range(8))
def test_any_missing_artifact_fails(missing: int) -> None:
    files = [f for i, f in enumerate(GOOD) if i != missing]
    with pytest.raises(dist_mod.DistError):
        dist_mod.verify(files, V)


@pytest.mark.parametrize("extra", ["SHA256SUMS", ".gitignore", "notes.md"])
def test_stray_files_fail(extra: str) -> None:
    with pytest.raises(dist_mod.DistError, match="unexpected files"):
        dist_mod.verify([*GOOD, extra], V)


def test_wrong_version_fails() -> None:
    with pytest.raises(dist_mod.DistError):
        dist_mod.verify([f.replace(V, "0.1.3") for f in GOOD], V)


def test_duplicate_platform_fails() -> None:
    dup = f"lambroute-{V}-cp310-abi3-manylinux_2_28_x86_64.whl"
    with pytest.raises(dist_mod.DistError):
        dist_mod.verify([*GOOD, dup], V)


def test_verify_dist_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in GOOD:
        (tmp_path / name).write_bytes(b"x")
    assert dist_mod.main(["--dist", str(tmp_path), "--version", V]) == 0
    (tmp_path / "SHA256SUMS").write_text("x")
    assert dist_mod.main(["--dist", str(tmp_path), "--version", V]) == 1
    assert "::error" in capsys.readouterr().out


def test_orphaned_pypi_versions_are_reported() -> None:
    plan = decide(version="0.1.5", changelog=CHANGELOG + "\n## [0.1.5]\n", on_pypi=("0.1.4",))
    assert plan.release is True
    assert plan.pypi_exists is False
    assert any("0.1.4 is on PyPI but has no v0.1.4 tag" in n for n in plan.notes)


def test_no_orphans_when_everything_is_tagged() -> None:
    assert decide().notes == []
