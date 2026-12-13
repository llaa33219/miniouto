---
name: migration-upgrade
description: Read when a task changes a dependency version, a framework or language major version, a runtime, or an internal API that several call sites depend on — before anything is bumped. Covers establishing the current state, researching what changed (through deep-research), enumerating the full blast radius, stepping through the transition one verified stage at a time, updating the lockfile, and keeping a rollback plan that was tested, not assumed. Read at L3 when an upgrade is being planned and at L4 when it is being executed.
---

# Migration and upgrade — a version transition in verified stages

Working method for moving a project across a breaking boundary — a dependency's major version, a framework, a language runtime, or an internal interface many call sites depend on: establish exactly **what is current**, research **what changed**, enumerate **every place it touches**, then cross in **stages, each one verified and each one reversible**, with the lockfile updated at every stage. A migration done in one leap cannot be bisected when it breaks; the staging is what makes a failure attributable.

## 0. Where this sits

An upgrade is an implementation task and walks the style's layers. This skill is the procedure threaded through them:

| Layer | For an upgrade, that means | Skill |
|---|---|---|
| L1–L2 | Map the blast radius: every manifest, lockfile, call site, and test | `layer-procedures` L1–L2; **this skill §2–§3** |
| L3 | Research what changed and decide the stages | **`deep-research`** for the change set; **this skill §1, §4** |
| L4 | Execute stage by stage; one editor per independent site | **this skill §4–§5**; `implementation-craft` |
| L5–L7 | Review the stage diff, validate on the real surface, falsify the rollback | `verification`; **this skill §6** |

Who runs what: the **research** is delegated to `researcher-docs` and `researcher-web` through `deep-research`; the **plan's stages** come from a `plan-architect` (or the parent, for a one-package bump); each **stage** is an `editor` slice; **validation** is a `validator`/`commander`. The rollback rehearsal (§6) is delegated too — an untested rollback is a hope.

**A migration without a target version and a reason is underspecified.** "Upgrade everything" has no stages and no done. Stop and report.

## 1. Establish the current state

Before anything moves, write down what *is* — from the files, never from memory:

```bash
# Python: the constraint in the manifest, the lock, and what is actually installed
rg -n 'httpx' pyproject.toml requirements*.txt          # the declared constraint
rg -n -A1 '^name = "httpx"' uv.lock                     # → name = "httpx" / version = "0.28.1"
uv pip show httpx                                       # version, location — what is importable
python3 -c 'import httpx; print(httpx.__version__)'

# Is the lock consistent with the manifest? (exit 0 = consistent; no file is written)
uv lock --check

# Node / Rust / Go: the same three facts
rg -n '"react"' package.json package-lock.json
rg -n -A1 '^name = "serde"' Cargo.lock
grep -nE '^\s*(require\s+)?[[:alnum:]._/-]+\s+v[0-9]' go.mod        # catches both the inline and the block form of require
```

Record, per dependency in scope: **declared · locked · installed**. When the three disagree, that disagreement is the first finding — it is why "works on my machine" and "fails in CI" are the same bug.

Then the **runtime**: the interpreter or toolchain version the project runs on, and the version the target requires.

```bash
python3 --version            # the runtime
node --version; cargo --version; go version
```

## 2. Research what changed

Do this before writing a single stage. The target's changelog, release notes, migration guide, and breaking-changes list are the primary sources; route each through `deep-research`, which is the skill for exactly this — a multi-source investigation whose answer has to hold up:

| Question about the target version | Source | Route |
|---|---|---|
| What was **removed**, **renamed**, or **changed default**? | `CHANGELOG.md`, the migration guide, `BREAKING CHANGES` | `docs-research` §3 |
| When — which release did each change land in? | Release notes, the git tag | `docs-research` §3 |
| Is it safe to jump straight there, or must intermediate versions be crossed first? | The migration guide's own "upgrade from" section | `docs-research` |
| What broke for other people? | Open issues, PRs, the issue tracker of the project itself | `web-research` §4.4 |
| Is the target itself stable, or does it carry a known regression? | Open issues filed after the release date | `web-research` |
| Does it support our runtime? | `requires_python` / `engines` in the registry metadata | `web-research` §4 |

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
# What versions exist, and which is latest — from the registry, not from memory
curl -sL -m 15 -A "$UA" 'https://pypi.org/pypi/httpx/json' -o /tmp/pypi.json
jq -r '.info.version, .info.requires_python' /tmp/pypi.json
# Deprecated in the registry? The flag is on the package, and npm states it outright
npm view <pkg> deprecated                                   # "… has been deprecated, see …" or empty
# What breaks: the changelog between our version and the target, read from the repo
curl -sL -m 30 -A "$UA" 'https://raw.githubusercontent.com/encode/httpx/master/CHANGELOG.md' -o /tmp/changelog.md
grep -n -i -E 'removed|renamed|deprecated|breaking' /tmp/changelog.md | head -30
```

The output of this step is a **change set** — a table of every breaking change between here and the target, each with the release it landed in and whether this project is affected:

| Change | Landed in | Affects us? | Where |
|---|---|---|---|
| `proxies=` argument removed | 0.28.0 | yes | `client.py:88` passes `proxies=` |
| `app=` argument removed | 0.28.0 | no | — |
| `verify=<str>` deprecated → warning | 0.28.0 | yes | `client.py:91` |

An empty "Affects us?" column means §3 has not been done.

## 3. Enumerate the blast radius — all of it

An upgrade breaks in the places nobody looked. Find every place, from several angles:

| Angle | Command |
|---|---|
| Every call site of a changed or removed symbol | `rg -n 'proxies\s*=' src/ tests/` |
| Every import of the package, to catch renamed modules | `rg -n '^(from|import) httpx' src/ tests/` |
| Who **else** depends on it — a transitive dependency may pin the old major | `uv tree --invert --package httpx` · `npm ls httpx` · `cargo tree -i httpx` |
| Every manifest and lockfile that names it — there is often more than one | `rg -l 'httpx' --glob '!**/node_modules/**'` |
| The CI matrix and the Dockerfile — the runtime version lives there | `rg -n 'python-version|FROM python|setup-python' .github/ Dockerfile*` |
| The docs that state the version or the behavior | `rg -n 'httpx' docs/ README.md` |
| Transitive duplicates after the bump | `cargo tree -d`. **Python has no such flag** (`uv tree --duplicates` does not exist) and no such state: one environment holds one version per name, so a conflicting requirement fails at resolve and a bump **replaces** — the `- old / + new` lines of `uv pip install --dry-run '<pkg>==<new>'` are the signal |

Run these before the change and **keep the output**: it is the checklist each stage is verified against. A call site not on this list is a call site that will be missed — and found in production.

## 4. Stage the transition

Cross in the **fewest stages that keep each one verifiable**. Each stage is one thing that can be checked alone:

```
Stage 0  baseline       — the real build, lint, typecheck, tests, all green, on the current version. Recorded.
Stage 1  compatibility  — where the target offers a compat path, take it on the CURRENT version:
                        replace each removed usage with its replacement while both still work.
                        Verified by: tests green, behavior unchanged.
Stage 2  the bump       — change the constraint and the lockfile to the target (§5). Nothing else.
                        Verified by: install succeeds, tests green, typecheck green.
Stage 3  clean-up       — remove the compat shims and any now-dead code; adopt the new API fully.
                        Verified by: tests green, no deprecation warnings.
```

Not every upgrade has a Stage 1 — when nothing works on both versions, Stage 2 **is** the rewrite, and it must be split by call site instead. Say which case it is.

Rules for the stages:

- **One stage, one commit-sized diff, one verification.** Never bump and refactor in one motion — a failure then cannot be attributed to the version or to the refactor.
- **Each stage is independently revertible.** If reverting Stage 2 alone leaves the tree broken, the stages are wrong.
- **Lockfile changes belong to the bump stage**, never to a code stage — so a review of the code stage shows no version movement.
- **Pin exactly.** In the manifest, record the target (`httpx>=0.28,<0.29`) rather than a range that silently takes the next major.
- **Intermediates first when the guide says so.** Some projects require crossing a deprecation release (Django's per-version notes, React 17 before 18). The migration guide's "upgrade from X" section is binding.

## 5. The lockfile

The lockfile is the record of what is actually installed, and it must move **with** the constraint, in the same stage:

```bash
# Python / uv — the constraint is edited by hand; the lock is regenerated by the tool, never by hand
uv lock                                                # re-resolve after the manifest change
uv lock --check                                        # → "Resolved N packages" + exit 0: manifest and lock agree
uv sync --dry-run                                      # what WOULD change in the environment, without changing it
uv sync                                                # apply
git diff --stat -- uv.lock                             # the lock moved — read it; it is part of the review
```

```bash
# Node / Rust
npm install                                            # updates package-lock.json from package.json
cargo update -p <crate> --precise <version>            # moves one crate in Cargo.lock
```

**Read the lock diff, not just the manifest diff.** A one-line manifest change can move twenty transitive packages, and a transitive move is where the surprise lives. A dependency that now appears **twice** at two majors is a real problem — `uv tree --duplicates`, `cargo tree -d`.

A lockfile is never hand-edited. It is regenerated by the tool and reviewed as a diff.

## 6. The rollback plan — written before Stage 1, tested before done

Write the rollback **before** the first stage, as the exact commands to return to the baseline:

```
Rollback:   git revert --no-edit <stage-2-sha> <stage-1-sha>     (newest first)
            uv sync --frozen                                        (restore the environment from the restored lock)
            uv run pytest -q                                        (must be green: the Stage 0 baseline)
Verify by:  the Stage 0 command, with the Stage 0 result
```

Then **prove it works** before reporting the migration done: in a throwaway worktree under `/tmp`, check out the migrated state, run the rollback commands, and confirm the baseline checks are green again.

```bash
git worktree add --detach /tmp/rollback-check <migrated-sha>
cd /tmp/rollback-check && git revert --no-edit <stage-2-sha> && uv sync --frozen && uv run pytest -q -p no:randomly
cd - && git worktree remove /tmp/rollback-check
```

An unrehearsed rollback is not a rollback; it is a plan to have a plan. A **data** migration carries an extra burden here — the rollback must also restore the data, and that is verified against a copy of a realistic dataset, never the real one (`verification` §3).

## 7. Traps

- **Bumping without reading the changelog.** The version number went up; the removed argument is now a `TypeError` in production. The change set (§2) comes first.
- **The manifest moved, the lock did not.** `uv lock --check` fails; CI installs something other than what was tested.
- **The lock moved twenty packages and nobody read it.** `git diff --stat -- uv.lock`, then the diff.
- **One giant upgrade commit.** It fails, and nothing can be bisected. Stages (§4).
- **A transitive dependency pinned to the old major.** The top-level bump "succeeded" and the tree now holds both. `uv tree --duplicates`.
- **The runtime was not checked.** The target requires Python ≥ 3.10; CI runs 3.9. `requires_python`, the CI matrix, the Dockerfile (§1, §3).
- **The range that takes the next major.** `>=0.28` silently accepts 0.29. Pin the ceiling.
- **Tests pass, behavior changed.** A default changed, a sort order changed, a timezone handling changed. The real surface (§8) and an output `diff` on real data are the checks — the test suite encodes the old behavior or does not cover it.
- **Deprecation warnings left in place.** Each one is the next upgrade's breaking change, queued. Stage 3 removes them; `-W error::DeprecationWarning` on the test run finds the ones still firing.
- **An assumed rollback.** Rehearse it (§6) before "done".
- **Upgrading to the first patch release.** A `.0` release carries the regressions the changelog has not recorded yet. Check the issues filed after the release date.
- **The drive-by.** "While upgrading, I also cleaned up…" — not in an upgrade diff. One stage, one thing.

## 8. Procedure

1. Read the brief for the **target version** and the **reason**. Missing either → stop and report.
2. Current state: declared · locked · installed, the runtime, `uv lock --check` (§1).
3. Research the change set through `deep-research`; every breaking change with its release and an *Affects us?* (§2).
4. Blast radius: run every angle (§3) and keep the output as the checklist.
5. Write the stages and the rollback plan **before Stage 1** (§4, §6).
6. Record Stage 0 — the baseline checks, green, with their command and output.
7. Execute one stage per `editor` slice; verify each; read the lock diff at the bump (§4–§5).
8. Exercise the **real surface** after the final stage — the CLI invoked, the endpoint called, the library driven (`verification` §3) — and `diff` the output on real input against the baseline where the behavior should be identical.
9. Rehearse the rollback in a `/tmp` worktree (§6).
10. Sync the docs: the version in `setup/dev-environment.md`, the changed behavior in the describing doc, an ADR for a major-version crossing (`documentation-system`).
11. Report: stages, the change set, the lock movement, the real-surface result, the rollback rehearsal.

## 9. Report

The report is the **Output format** of the owning role's body in your system prompt — that template is the contract the parent reads, and it is not repeated here. A migration adds five lines under **Behavior delivered**:

```
From → to:   <dep> <old> → <new>  (declared · locked · installed all agree: uv lock --check exit 0)
Stages:      S1 compatibility <sha> · S2 bump <sha> · S3 clean-up <sha> — each verified by <command>
Blast radius: <n> call sites in <files> — all on the §3 checklist; transitive moves: <k> packages, duplicates: none
Real surface: <what was invoked and what it returned>; output diff on <input>: identical | <what changed, and why>
Rollback:    rehearsed in /tmp/rollback-check — baseline checks green after revert (observed)
```

A **Rollback** line that says "plan written" without "rehearsed" is an unverified claim.

## 10. Rules

The rules that bind each role in the migration — the `editor` is the only writer, no commit without authorization, no fabrication, stay in scope, surface errors verbatim — are the **What you do** and **Hard rules** sections of that role's body in the system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins. Three follow from them and are restated because this skill is where they bite: a commit is made **only when the brief authorizes it** — otherwise each stage is a verified diff the parent is handed, and the rollback plan names diffs rather than SHAs; a lockfile is **regenerated by its tool, never hand-edited**; and no system package manager or `sudo` is used to change a runtime — a version change goes through the project's own toolchain (`uv`, `rustup`, `nvm`, a container).
