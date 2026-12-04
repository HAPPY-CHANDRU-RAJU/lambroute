# Contributing to lambroute

Thanks for helping! This guide covers setup, the checks every change must pass,
and how releases work.

## Setup

Requirements: Python 3.10+, a Rust toolchain (`rustup`), and `make`.

```bash
git clone https://github.com/HAPPY-CHANDRU-RAJU/lambroute
cd lambroute
python -m venv .venv && . .venv/bin/activate
make install          # editable install + dev tools; builds the Rust extension
make check            # everything CI runs: lint, types, Rust checks, tests
```

After changing Rust code, rebuild with `maturin develop --release`.

## Making a change

1. Branch off `main` (`feat/...`, `fix/...`, `docs/...`). Keep branches short-lived.
2. Add or update tests with every behaviour change. Both routing engines (Rust and
   pure Python) run the same tests and must behave identically.
3. Run `make check` before pushing.
4. Open a pull request into `main` and fill in the template.

Pull requests need, before they can merge:

- green required checks: `lint`, `test (3.10)`, `test (3.13)`, `release-plan`;
- an approving review from a code owner;
- a branch that is up to date with `main` (use **Update branch**).

PRs are **squash-merged**, so the PR title becomes the commit message on `main`:
write it in [Conventional Commits](https://www.conventionalcommits.org/) style,
e.g. `fix(routing): reject empty path segments`.

## Code standards

- Python: `ruff` (lint + format), `mypy --strict`, `pylint` 10/10.
- Rust: `cargo fmt`, `cargo clippy -D warnings`.
- The core package has **no runtime dependencies**; optional features go in extras.
- Public APIs are typed and documented; breaking changes need a changelog entry
  and a version bump that signals them.

## Releasing (maintainers)

Releases are automatic and version-driven; see
[docs/release-process.md](docs/release-process.md).

1. In a PR, bump the version in `rust/Cargo.toml` **and**
   `python/lambroute/_version.py`, and move the `Unreleased` changelog entries
   into a new `## [X.Y.Z] - YYYY-MM-DD` section.
2. The `release-plan` check on the PR confirms what merging will publish.
3. Merge, then approve the `pypi` deployment in the Release run.

PRs that don't bump the version never publish anything.

## Reporting bugs and security issues

- Bugs and feature requests: open an issue using the templates.
- Security vulnerabilities: **never** in a public issue; see [SECURITY.md](SECURITY.md).

By participating you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).
