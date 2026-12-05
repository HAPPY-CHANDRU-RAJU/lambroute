# Repository rulesets

These JSON files mirror the rulesets configured in **Settings → Rules → Rulesets**.
GitHub does **not** apply them automatically: they are the reviewed source of truth
and the way to restore the configuration (Rulesets → New ruleset → Import a ruleset).
Change the live ruleset and this file in the same pull request.

| File | Applies to | Enforces |
|---|---|---|
| `main-protection.json` | `main` | Pull request with 1 code-owner approval (stale approvals dismissed, conversations resolved), squash merges only, required checks `lint`, `test (3.10)`, `test (3.13)`, `release-plan` (accepted only from the GitHub Actions app, `integration_id` 15368) on an up-to-date branch, linear history, no force-push or deletion. Bypass: the owner only, and only through a pull request. |
| `tag-protection.json` | `v*` tags | Release tags can be created by the release workflow but never moved or deleted. |
