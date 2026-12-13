---
name: migration-upgrade
description: Read when migrating or upgrading a dependency, API, framework, or runtime version — surveying current state, researching breaking changes, mapping usage, stepping through the transition with verification, and planning rollback.
---

# Migration and upgrade — a staged, verified, reversible transition

Working method for moving a project across a version boundary — a dependency major, a deprecated API, a framework or runtime upgrade, or a storage format change: establish exactly what is used today, research the target version's breaking changes, map every affected site, migrate in verifiable stages behind a compatibility layer, and keep a rollback path until the last stage lands.

## 1. Survey the current state

Before reading a single changelog, know what the project actually has and uses. An upgrade plan built on an assumed version is wrong from the first line.

```bash
# Python / uv — the resolved versions, including transitive ones
uv pip list                              # or: uv tree
grep -n -A3 '^\[project\]' pyproject.toml
grep -n -A2 'name = "<pkg>"' uv.lock     # the pinned version, not the constraint

# Node
node --version; npm --version
node -p "require('./package.json').dependencies"
npm ls <pkg>                             # who else depends on it

# Rust
cargo tree -i <crate>                    # inverse: what depends on the crate
# Go
go list -m all | grep <module>
go mod why <module>
```

Record:
- **Current version** of the thing being upgraded — the *resolved* one from the lock file, not the constraint range.
- **Who depends on it** — direct and transitive. A transitive dependent can pin the old major and silently block the upgrade.
- **Runtime constraints** — interpreter / compiler / OS versions, because the target release may raise the floor.
- **The baseline health** — run the project's real test command *before* starting. Pre-existing failures must be known now, or they will be misread as migration breakage later.

## 2. Research the target version's changes

Read the primary sources before planning. Use the `web-research` skill for each lookup (registry JSON for versions and `requires_python`, the changelog at the tag, the raw source for a changed signature); when the change set is large, spans several releases, or its impact on this project is unclear, use the `deep-research` skill to decompose and reconcile it.

- **Changelog / release notes** for *every* release between current and target — not only the major. Breaking changes hide in minors.
- **The official migration guide**, if one exists. It is the maintainer's intended path and usually has a codemod.
- **`requires_python` / `engines` / MSRV** of the target — raise the floor before installing, not after.
- **The deprecation timeline** — what is already removed versus merely warned about.
- **Downstream ecosystem** — plugins, linters, type stubs that must move in step.

Build a change ledger in `/tmp/migration-<topic>/ledger.md`:

| Item | Current usage | Target requirement | Severity (break / warn / none) | Affected sites | Stage |
|---|---|---|---|---|---|
| `Client(verify=False)` | 14 call sites | renamed to `verify_ssl` | break | `src/a.py:12`, … | 1 |
| `Model.parse_obj` | 3 sites | deprecated, removal in next major | warn | … | 2 |

Every row is traceable to a fetched changelog line or migration-guide section. No row from memory.

## 3. Map the blast radius — every usage

Grep the entire repository for each deprecated or changed symbol, not just the files you happen to know. An unmigrated call site fails only at runtime, often on the error path.

```bash
# Every usage of the symbols in the ledger — include tests, scripts, docs, config
rg -n 'parse_obj|\.copy\(|Config class' --glob '!*.lock' .
rg -n 'from <old_pkg>|import <old_pkg>' .
# Call sites of a function whose signature changed
rg -n '\bconnect\(' src/ tests/
# Deprecation warnings surface the rest at runtime — run the suite with them as errors
uv run pytest -q -p no:randomly -W error::DeprecationWarning 2>&1 | tail -40
python3 -W error::DeprecationWarning -m pytest -q
```

Treat the deprecation-warning run as a **detector, not a test**: it lists usages you did not think to grep for. Re-run it after each stage until it is clean.

Separate what the migration **must** change (breaks at the target version) from what it **may** change (style, new idioms). Only the first is in scope; the second goes in the report as a follow-up, not into the diff.

## 4. Migrate in stages

One large-bang switch turns every failure into a mystery: with hundreds of changed lines, a bug could come from any of them. Stages keep each failure attributable.

A typical sequence — adapt to the project, but keep it ordered:

| Stage | What lands | Why this order |
|---|---|---|
| **0. Pin the baseline** | Tag or branch the known-good state; record the passing test output | The rollback point and the comparison reference |
| **1. Raise prerequisites** | Interpreter/compiler floor, `requires_python`, pinned transitive deps | The target may refuse to install otherwise |
| **2. Add a compatibility layer** | A thin internal wrapper exposing one name, delegating to old *or* new API | Lets call sites migrate independently of the version bump |
| **3. Migrate call sites** | Each usage moves to the wrapper / new API, one module or vertical slice at a time, tests with each slice | Every slice is independently verifiable; failures are local |
| **4. Bump the version** | Change the constraint and regenerate the lock file | Now the new code paths are live and the old ones are dead |
| **5. Remove the compatibility layer** | Delete the old branch of each wrapper, inline where sensible | Only after a full clean run on the target version |

Rules:
- **One stage, one verification.** Never combine the version bump with a batch of unrelated edits.
- **Update the lock file with the manifest** — every time. `uv lock` (then `uv sync`), `npm install` (writes `package-lock.json`), `cargo update -p <crate>`, `go mod tidy`. A manifest edited without its lock file leaves every other machine and CI resolving a different graph.
- **Run the real checks after every stage** (§5) — not only at the end.
- **Commit-sized stages** when the project uses commits as checkpoints, so `git bisect` stays meaningful. (Committing is a separate authorization — it is not granted by this skill.)
- **Data and schema migrations are separate from code migrations**: apply them against a scratch database first (`verification` skill, layer 3), and prefer expand → migrate → contract over an in-place rewrite when the data is live.

## 5. Verify each stage

- **Layers 1–3 of the `verification` skill** after every stage: build / lint / typecheck exit 0 → the focused tests for the migrated slice → the suite the project runs → the real surface (the CLI invocation, the endpoint, the library call) — including the failure path.
- **Types are a migration map.** A typechecker (`mypy`, `pyright`, `tsc`, `cargo check`) reads every call site; after a signature change its error list *is* the list of remaining sites. Drive it to zero.
- **The deprecation-warning run (§3) must be clean** before the final stage.
- **Behavior comparison** where output can be captured: run the same input through the pre-migration state (stage 0 tag in a scratch worktree: `git worktree add /tmp/pre-migration <tag>`) and the migrated tree, and diff the outputs. Same input should give the same output unless the changelog says it should not — then the difference must be explained row by row.
- **Dependency conflicts** show up as resolver errors — read them verbatim; a resolver refusing the graph is telling you which transitive dependent pins the old version (back to §1's `uv tree` / `cargo tree -i`).

## 6. Plan the rollback

Write the rollback plan **before** stage 1, while the current state is still known-good.

- **Code**: the stage-0 tag or branch. `git revert <merge>` for a committed set of stages; `git worktree` or the tag for a hard reset to the pre-migration tree. Never `git reset --` or `git checkout --` over uncommitted work — revert on a clean tree instead.
- **Lock file**: the committed lock file at the stage-0 tag — restoring it restores the whole dependency graph.
- **Data**: a backup or a forward-only migration with a tested down-path. A migration that cannot be reversed needs a backup taken before it starts, and the backup's restore verified.
- **Config / environment**: environment variables, feature flags, or service versions the new release requires; record how to unset them.

State the rollback trigger up front too — which failing check, which metric, which error signature means "roll back now" rather than "debug forward". Rollback is a planned action, not an admission of failure.

## 7. Pitfalls

- **Skipping the changelog between majors.** A breaking change in a minor release is still a breaking change.
- **Big-bang switch.** Changing the version and every call site in one commit makes every failure unattributable — the "debugging hell" that staged migration exists to prevent.
- **Editing the manifest without regenerating the lock file.** CI and other machines then resolve a different graph than the one tested.
- **Grepping only the known call sites.** Tests, scripts, docs, and config files call the old API too; the deprecation-warning run finds what the grep missed.
- **Migrating style along with the break.** Rewriting to the new idiom everywhere is a follow-up; mixing it in doubles the diff and hides the breaking changes.
- **Discovering pre-existing failures mid-migration.** Without a stage-0 baseline, an old failure looks like breakage.
- **No rollback plan.** Discovering at 2 a.m. that the data migration has no down-path is the failure this section exists to prevent.

## Quick reference

| Step | Concrete output |
|---|---|
| Current state | Resolved version from the lock file, dependents (`uv tree` / `cargo tree -i`), baseline test run |
| Target changes | Ledger table, every row traced to a fetched changelog or migration guide |
| Blast radius | `rg` per symbol + a `-W error::DeprecationWarning` run listing every usage |
| Stages | Prereqs → compat layer → call sites per slice → version bump + lock file → remove the layer |
| Verification | Layers 1–3 per stage, typechecker error list → 0, output diff vs. the stage-0 worktree |
| Rollback | Stage-0 tag, lock file, data backup / down-path, named trigger — written before stage 1 |
