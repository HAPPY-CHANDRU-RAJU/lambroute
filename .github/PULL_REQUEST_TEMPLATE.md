## What and why

<!-- What does this change do, and why is it needed? Link issues: "Fixes #123". -->

## How it was tested

<!-- Commands run, new tests added, manual checks. -->

## Checklist

- [ ] `make check` passes locally (lint, types, Rust checks, tests)
- [ ] Tests added or updated for behaviour changes (both routing engines)
- [ ] `CHANGELOG.md` updated under `## [Unreleased]` for user-visible changes
- [ ] Docs / README updated if behaviour or APIs changed
- [ ] PR title follows Conventional Commits (it becomes the squash commit message)

**Releasing?** Bump the version in `rust/Cargo.toml` and
`python/lambroute/_version.py`, add a `## [X.Y.Z]` changelog section, and check
what the `release-plan` check says merging will publish.
