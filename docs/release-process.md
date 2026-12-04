# Release process

Every merge to `main` that carries a **new version** is released automatically:
built for every platform, tested, approved, published to PyPI, tagged and
released on GitHub. Merges that don't change the version release nothing.

```mermaid
flowchart LR
    M[merge to main] --> P[plan]
    P -->|version already tagged| X[no-op]
    P -->|new version| CI[ci: lint + tests]
    P --> W[wheels x7<br/>build + smoke test]
    P --> S[sdist<br/>build + install from source]
    CI & W & S --> A{{approval<br/>pypi environment}}
    A --> PY[publish-pypi<br/>verify, upload, attest]
    PY --> GH[github-release<br/>tag, notes, assets, provenance]
    GH --> V[verify-pypi<br/>pip install from PyPI]
```

Files: `.github/workflows/release.yml`, `.github/workflows/ci.yml` (shared quality
gates), `.github/scripts/release_plan.py` (release rules), `verify_dist.py`
(artifact gate), `smoke_test.py` (installed-package check). The scripts are unit
tested in `tests/python/test_release_tooling.py`.

## How to release

1. In a PR, bump the version in **both** `rust/Cargo.toml` and
   `python/lambroute/_version.py`, and add a `## [X.Y.Z] - YYYY-MM-DD` section to
   `CHANGELOG.md`. Pre-releases use `X.Y.ZaN`, `X.Y.ZbN` or `X.Y.ZrcN`.
2. CI's **release-plan** check on the PR says what merging will do
   ("will publish `v0.1.5`") and fails if the metadata is inconsistent.
3. Merge. The release workflow builds everything, then waits at the `pypi`
   environment.
4. In the run, click **Review deployments → pypi → Approve and deploy**.
5. The run publishes to PyPI, creates tag `vX.Y.Z` and the GitHub release, then
   installs the package from PyPI to confirm it works. Done.

## Release rules (`release_plan.py`)

| # | Rule | On violation |
|---|---|---|
| 1 | `Cargo.toml` and `_version.py` versions are equal | fail |
| 2 | Version is `X.Y.Z` or `X.Y.Z(a\|b\|rc)N` | fail |
| 3 | `CHANGELOG.md` has a `## [X.Y.Z]` section | fail |
| 4 | Tag `vX.Y.Z` already exists | no-op (nothing to release) |
| 5 | Version is greater than every existing `v*` tag | fail |
| 6 | Version on PyPI but not tagged | **resume**: skip upload, tag and release |
| 7 | Other versions on PyPI without a tag | warning (orphaned release) |

## Design decisions

**Version-driven, not commit-driven.** A release happens when the version in the
code is new, so docs, dependency and refactor merges are no-ops, and the version
in the code always matches what's on PyPI.

**Build once, publish what was tested.** Wheels are built and smoke-tested once;
the publish job downloads those exact files. `verify_dist.py` refuses to publish
unless there is exactly one wheel per platform (7) plus one sdist, all for the
right version, and nothing else in `dist/`.

**Smoke tests on the real artifact.** Each wheel is installed into a clean
environment on its own platform (Alpine wheels inside an Alpine container) using
Python 3.10, the oldest supported version, and must load the Rust engine and route
a request. The sdist is built from source the way pip would. After release, the
package is installed from PyPI on Python 3.14.

**No single runner pool can block a release.** GitHub's macOS arm64 runners have
capacity outages ("job was not acquired"). The Apple Silicon wheel is therefore
cross-compiled on the macOS Intel runner, and its native library is checked to be
arm64 (`lipo`). A separate `smoke-macos-arm64` job smoke-tests it natively on
Apple Silicon; it reports a failure but never holds up publishing. When the
`macos-15-intel` image retires (Aug 2027), build both macOS wheels on `macos-15`.

**PyPI first, tag last.** The tag means "fully released". If anything fails, there
is no tag, so the next run (or a re-run) finishes the job.

**Idempotent at every step.** The upload uses `skip-existing`; the plan detects
"on PyPI but not tagged" and skips the upload; the GitHub release step completes a
draft left by an interrupted run and never touches a published release (releases
are immutable once published). Any failed run can be fixed with **Re-run failed
jobs**.

**One approval gate, before anything irreversible.** Building and testing need no
approval. The `pypi` environment (required reviewer, `main` only, no admin bypass)
guards the only irreversible step.

## Concurrency and in-flight runs

All release runs share the concurrency group `release` with
`cancel-in-progress: true`: **the newest commit on `main` wins**.

| Situation | What happens | Why it's safe |
|---|---|---|
| New merge while an older run is building or testing | Older run is cancelled; new run builds from the newer `main` | Nothing was published; the newer commit contains the older one |
| New merge while an older run waits for approval | Older run is cancelled; approve the new run instead | Approval happens before anything irreversible |
| New merge during the PyPI upload (a ~30 s window) | Upload is cancelled partway; new run sees no tag, uploads the rest (`skip-existing`), tags | Idempotent upload + tag-last |
| New merge after upload, before tagging | New run's plan sees "on PyPI, not tagged" and resumes | Rule 6 |
| Two merges, the second bumps the version during an upload | First version may be left partly on PyPI, untagged; the plan reports it as **orphaned** | Rule 7: tag it manually or yank it on PyPI |

The group name `release` was kept from earlier versions of this workflow on
purpose: the first run of the new pipeline automatically cancels any old run still
queued or waiting for approval.

CI on pull requests uses its own group per PR, so a new push to a PR cancels that
PR's previous CI run only.

## Security controls

| Control | Where |
|---|---|
| No stored secrets: PyPI trusted publishing (OIDC) | `publish-pypi` |
| PyPI accepts uploads only from `release.yml` in environment `pypi` | PyPI → Publishing |
| Human approval before publishing; reviewer can self-approve; admins can't bypass | `pypi` environment |
| Deploys only from `main` | `pypi` environment branch policy |
| `permissions: {}` by default; each job gets only what it needs (`id-token` only in publish; `contents: write` only for the tag/release) | `release.yml` |
| All third-party actions pinned to full commit SHAs (Dependabot keeps them updated) | both workflows |
| `persist-credentials: false` on every checkout | both workflows |
| No build caches in release builds (no cache poisoning); `--locked` Cargo builds | `wheels` |
| PEP 740 attestations on PyPI + GitHub build-provenance attestations on release assets + `SHA256SUMS` | `publish-pypi`, `github-release` |
| `main`: PRs only, required checks, linear history; only the owner may bypass review, via PR | `main-protection` ruleset |
| `v*` tags can't be moved or deleted | `release-tags` ruleset |
| Published GitHub releases (assets and tag) can't be changed | Immutable releases setting |
| Only GitHub-authored and allow-listed actions may run, and only pinned to a full SHA | Actions policy |
| Dependency alerts, Dependabot security updates, CodeQL code scanning, secret scanning with push protection | Advanced Security settings |
| A failed release opens a GitHub issue | `report-failure` |

## Runbook

### Testing pipeline changes without publishing
Actions → Release → **Run workflow**, pick your branch, keep **dry_run** ticked.
Builds and tests everything; never publishes (publishing requires `main` and
dry_run off, and the `pypi` environment only accepts `main` anyway).

### Recovering a failed release
Open the failed run (a `Release vX.Y.Z failed` issue links to it), fix the cause,
then **Re-run failed jobs**. Every step is idempotent. If the fix needs a code
change, merge it; the next run resumes (rule 6).

### A build job fails with "The job was not acquired by Runner"
A GitHub runner capacity problem, not a code problem. Nothing was published;
use **Re-run failed jobs** later.

### A run is stuck "waiting for another serialized run"
Shouldn't happen with `cancel-in-progress: true`. If an old-format run blocks,
cancel it from the Actions page.

### Yanking a bad release
PyPI → lambroute → Releases → version → **Yank** (pip stops picking it, existing
pins keep working). Then release a fixed version with a higher number; never
reuse a version number.

### Branching
Use short-lived branches off `main` and squash-merge. A long-lived `development`
branch diverges after every squash merge (its PRs look out-of-date and show stale
files); if you keep one, reset it to `main` after each release.
