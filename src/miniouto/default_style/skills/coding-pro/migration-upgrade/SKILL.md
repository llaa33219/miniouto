---
name: migration-upgrade
description: Read this when moving code across a boundary — upgrading a dependency or language version, migrating a deprecated API, replacing a library, or changing a storage/schema format. Covers establishing the current state, researching the change (changelog, breaking changes — with `deep-research`), enumerating the full blast radius, a staged transition verified one stage at a time, updating the lockfile, and a rollback plan per stage.
---

# Migration and upgrade

Working method for moving code across a version, API, or dependency boundary: **know exactly where you are, research what changed, list everything it touches, then move in stages — each stage small enough to verify and to undo.** A migration is not one big edit; it is a sequence of verified steps, each leaving the tree in a working state.

The two failure modes this method exists to prevent: the **big-bang rewrite** (everything changes, nothing can be verified in isolation, and when it breaks nobody knows which change did it) and the **partial upgrade** (the manifest says one version, the lock says another, the environment says a third). Both are prevented by measuring the current state first and by ending every stage with a real check.

## 1. Establish the current state

Before deciding anything, write down what is actually there — not what the manifest claims.

```bash
# the manifest's declared constraint vs the locked resolution vs the installed version
grep -n -A2 'dependencies' pyproject.toml            # or package.json / Cargo.toml / go.mod
grep -n -A1 '^name = "<package>"' uv.lock           # what the lock pins
uv run python -c 'import importlib.metadata as m; print(m.version("<package>"))'   # what will really run
uv run python -c 'import sys; print(sys.version)'   # the interpreter itself
uv lock --check                                      # is the lock up to date with the manifest at all?
```

The three numbers can differ, and the **installed** one is the only one that affects behavior. Record them as the baseline: the lock file before the change is the artifact a rollback restores.

```bash
# every usage of the thing being migrated — the raw blast radius, before you trust your memory of it
grep -rnI --include='*.py' '<old_symbol_or_module>' src/ tests/
git log --oneline -5 -- uv.lock pyproject.toml      # recent dependency churn: who moved it last, and why
```

**Name the target precisely.** "Upgrade to the latest" is not a target — the latest release may be a major version with its own migration. Decide the exact version or API set this migration lands on, and whether it is one jump or several.

## 2. Research the change — what actually broke

Read the `deep-research` skill for the full procedure; for a migration the question decomposes into:

1. **The changelog and release notes** for every version between current and target — not only the target's. Breaking changes hide in intermediate minors.
2. **The deprecation notices already in the code you run.** They are the most precise source: they name your exact call sites.

```bash
uv run python -W error::DeprecationWarning -m pytest tests/ -q -p no:randomly 2>&1 | tail -20   # turn warnings into failures, read the first
```

3. **The migration guide**, when the project ships one — read it, but verify each claim against the installed version's source when a step is unclear (docs can lag a release).
4. **Behavioral changes that are not labeled breaking** — changed defaults, stricter validation, different ordering. These are what the issue tracker reveals and the changelog omits; `deep-research` §3 covers querying it.

Write the result as a table before touching code: **old form → new form → why → where it is used**. A breaking change with zero occurrences in the codebase is recorded and closed; one with forty is the bulk of the work.

## 3. Enumerate the blast radius — all of it

A migration that misses a call site ships a latent error. Count before you edit.

```bash
grep -rnI --include='*.py' '\bold_symbol\b' src/ tests/ | wc -l     # the count you must drive to zero
grep -rnI --include='*.py' '\bold_symbol\b' src/ tests/              # the list itself
```

Cover every surface, not only the obvious ones:

- **Source and tests** — the visible usages.
- **Transitive dependents** — a library you depend on may itself call the API you are removing (`uv tree` to see who depends on what).
- **Configuration, scripts, and CI** — flags, pinned versions in workflow files, `tox.ini`, `Makefile`, Dockerfiles.
- **Generated or serialized artifacts** — a schema change reaches stored data, caches, and saved files, which the test suite often does not exercise.
- **Documentation and comments** that quote the old API — stale docs are a defect too, but they are a separate pass from the functional change.

State the radius as a number in the plan: "47 call sites across 9 files, plus 2 in CI config, plus a stored-data migration."

## 4. Move in stages — verify each one

Order the stages so the tree is **working after each one**. A stage is right-sized when it can be verified with the real command in a minute and reverted without touching the next stage.

A typical order for a dependency or API migration:

1. **Introduce the new alongside the old** — a wrapper, a compatibility shim, or the new version as an additive dependency — with nothing switched over yet. Verify: the full test command passes, unchanged.
2. **Migrate one call-site group** (one module, one feature) per stage. Verify after each: that module's tests, then the full suite.
3. **Remove the old path** only when the count from §3 is zero. Verify: `grep` finds nothing, the full suite passes, lint is clean.
4. **Update the lock and manifest to the final state** (§5). Verify: the installed version is the target.
5. **Clean up the shim** the compatibility layer introduced, if any — its own stage, its own verification.

```bash
# the per-stage check: the count must be lower than the last stage's, and the suite green
grep -rnI --include='*.py' '\bold_symbol\b' src/ tests/ | wc -l
uv run pytest -q -p no:randomly
```

**One stage per commit-sized unit of work.** Do not start stage N+1 while stage N is unverified. Read `verification` for how to prove each stage on the real surface; for a change whose behavior is uncertain, probe it in an isolated environment first (`experimentation`).

## 5. Update the lockfile — deliberately

The lock file is the record of exactly what resolves; it changes **only** as a deliberate result of the migration.

```bash
uv add '<package>>=<new-minor>'     # edits the manifest constraint AND the lock together, then syncs
uv lock --upgrade-package <package> # bump one package within the manifest's constraints, leaving the rest alone
uv sync                              # make the environment match the lock
uv lock --check                      # confirm: the lock is up to date with the manifest
```

**A pinned package does not move on its own.** If the manifest says `==0.12.5`, `--upgrade-package` has no room to resolve anything newer and the lock stays put — loosen the constraint in the manifest first, then bump. Confirm the target actually landed rather than trusting the command's exit code:

```bash
grep -n -A1 '^name = "<package>"' uv.lock                              # the pinned resolution
uv run python -c 'import importlib.metadata as m; print(m.version("<package>"))'   # what is installed
```

Avoid the blanket upgrade. `uv lock --upgrade` re-resolves **every** package, mixing unrelated version jumps into the migration's diff — each one an untested change. Upgrade what the migration needs; leave the rest for its own task.

**Review the lock diff as code.** `git diff uv.lock` shows every version that moved; read it and confirm each change is one you intended. An unrelated package that moved is a finding, not noise.

## 6. Keep a rollback plan — per stage

Every stage is reversible, and the way back is written down **before** the stage runs, not improvised during an incident.

| Stage kind | Rollback |
|---|---|
| A code change not yet committed | the diff is the artifact: `git diff > /tmp/stage-N.patch`, re-apply the inverse to undo |
| A committed stage | `git revert <sha>` — one command, one stage, history preserved |
| A dependency bump | restore the manifest **and** the lock together, then re-sync: `git checkout -- pyproject.toml uv.lock && uv sync` — only when those files hold no uncommitted work of the user's |
| A stored-data / schema change | a forward fix or a pre-written down-migration; a `git checkout` does not undo data |

The two hard constraints on rollback:

- **Never destroy uncommitted work to get there.** `git checkout -- <file>` and `git reset --` against changes that are not yours is a hard block in the style body. The dependency rollback above is safe **only** for files whose only change is the stage you are undoing. When in doubt, copy the files aside first (`cp uv.lock /tmp/uv.lock.stage-N`) and restore from the copy.
- **A data migration needs its own undo.** Code and locks revert; a database, a written file, or a cache does not. Write the down-path before the up-path runs, or make the change additive so the old code can still read the new data.

**Verify the rollback works before you need it** for any stage that is hard to redo: perform the stage, roll it back, confirm the baseline check passes again, then redo the stage.

## 7. Common traps

- **Trusting the manifest over the installed version.** `pyproject.toml` says what is allowed; `uv.lock` says what resolved; the environment says what runs. Check the third one.
- **The big-bang migration.** Everything at once cannot be verified per stage, and a failure cannot be attributed.
- **Skipping the intermediate changelogs.** Going 1.2 → 2.4 means reading every breaking change in 1.3 through 2.4.
- **A blanket `--upgrade` inside a migration.** It folds unrelated version jumps into the diff, and each is an untested change wearing the migration's name.
- **Forgetting transitive dependents and CI.** The call site you did not grep for is the one that breaks in production.
- **A data change without a down-path.** The code reverts; the data does not.
- **Declaring done on a green suite alone.** Exercise the real surface (`verification`): a migrated library function through a driver, a CLI through its real command.
- **Leaving the half-migrated state.** A shim that was "temporary" six stages ago is now permanent. Track the removal as its own stage and close it.
