---
name: deep-research
description: Read when a question is too large for one lookup and needs a multi-source investigation that synthesizes a cited answer — an architecture or migration decision, conflicting documentation, a landscape survey, or any high-stakes claim a wrong assumption would make expensive. Covers decomposing the question, diversifying source types, scoring credibility, reconciling conflicting sources, synthesizing with per-claim citations, and naming what stays unresolved. Read at the start of every deep-research brief, and whenever a web-research or docs-research lookup comes back contradictory or thin.
---

# Deep research — multi-source investigation and synthesis

Working method for a question one lookup cannot settle: decompose it into answerable sub-questions, pull evidence from **different kinds** of sources, score each source's credibility, reconcile the sources that disagree, and synthesize a conclusion in which every load-bearing claim carries a citation and every gap is named. The output is a decision-grade answer, not a summary of the first four search hits.

## 0. Where this sits

This skill orchestrates; it does not replace the fetch mechanics. Two skills do the fetching, and every sub-question is routed through one of them:

| The sub-question is about… | Route | Skill |
|---|---|---|
| What a library, framework, SDK, or API's **official** documentation or source says — a signature, a default, a version-specific behavior | Primary-source lookup | **`docs-research`** |
| Current practice, comparisons, known issues, what maintainers said, recent changes | Web search and fetch | **`web-research`** |
| Several of the above that disagree with each other, or a decision that rests on more than one of them | **This skill** — decompose, then route each part | — |

**Do not run a deep investigation when one authoritative artifact settles the question.** A single signature, default, or error message is a `docs-research` lookup. Escalate to this skill when a lookup comes back contradictory, version-dependent in a way that matters, silent on the edge case you need, or when the answer has to hold up under a wrong-assumption cost (rework, data loss, a security hole).

Who runs it: a research angle is delegated through `researcher-web` or `researcher-docs`; a multi-angle synthesis is the parent's L2 work (read **`layer-procedures`**, L2), with the sub-questions released together as separate `--bg` runs. Name this skill in each brief so the returned slices share one shape.

## 1. Decompose the question

A broad question produces shallow summaries. Split it into **2–6 sub-questions**, each answerable on its own evidence, and write each one down before fetching anything.

A good split makes the sub-questions **independent in their evidence** even when the answers interact. Test each one: *could this be answered without answering the others?* If not, split differently.

```
Question: "Should retries move from our hand-rolled loop to library X at the version we pin?"

Q1  Retry semantics of X at <pinned version> — backoff, jitter, which status codes, idempotency
Q2  Open or recently closed bugs in X touching timeouts or streaming bodies
Q3  What our call sites actually pass today — which knobs the hand-rolled loop sets
Q4  Maintenance health — release cadence, last release date, is the repo archived
```

For each sub-question, record three things:

- **What evidence would settle it** — source code, a changelog entry, an issue thread, the spec, a benchmark. Name the artifact type, not "the internet".
- **What is out of bounds** — a version ceiling, a runtime constraint, a non-goal. This is what stops the investigation when the decision is settled instead of wandering.
- **Which route answers it** — `docs-research` (official) or `web-research` (practice). Q1 and Q4 above are official; Q2 and the practice half of Q4 are web.

A question that cannot be split this way is a material gap: report what decision the parent needs to frame.

## 2. Diversify the sources

The failure this skill exists to prevent is **one source paraphrased five times**. Five blog posts that all restate one changelog line are one source, and citing them as five inflates the confidence of a single unverified claim.

For each sub-question, draw from at least **two different rows** of this table:

| Source type | What it is authoritative for | How to reach it |
|---|---|---|
| **Primary** — official docs, the spec, the source repository, the changelog, release notes | What the software *does*: signatures, defaults, breaking changes | `docs-research` §3 |
| **Structured registry data** — PyPI, npm, crates.io, the GitHub API | Versions, release dates, deprecation flags, repo health | `web-research` §4 |
| **Maintainer statements** — issues, PRs, discussions, RFCs | *Why* it behaves that way, known bugs, the roadmap | `web-research` §4.4 |
| **Measured locally** — the project's own lock file, installed version, a ten-line driver | What **this project** actually runs | `docs-research` §2 |
| **Secondary** — blogs, Stack Overflow, conference talks | Community practice, pitfalls, migration war stories | `web-research` §2–§3 |

**Local measurement outranks everything for the question "what do we run".** A blog post about library X is about the version its author had; the project's lock file is about the version in front of you. Check it first.

```bash
rg -n -A1 '^name = "httpx"' uv.lock                       # → name = "httpx" / version = "0.28.1"
python3 -c 'import httpx; print(httpx.__version__)'       # what is actually importable
```

## 3. Score credibility

Not every source is worth the same. Score each one before it informs a claim:

| Signal | Reads as | Check |
|---|---|---|
| Official domain, or raw markdown in the project's own repository | Primary — highest | The URL's host matches the project |
| The repository's `pushed_at` is recent and it is not archived | Maintained | GitHub API, below |
| A page has a publish date and it is within the version range in question | Current | Reader-proxy `Published Time:`, or `curl -I` → `last-modified` |
| No date anywhere, or a date older than the version being discussed | **Stale — treat as a lead, not a source** | Report it as undated |
| It is an AI-generated summary, an aggregator, or a content farm | **Not a source** | Brave's first `<cite>` reads `AI-generated answer…`; skip it |
| Two pages share near-identical wording | **One source** — find the original | Search a distinctive phrase |

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
# Repo health in one call: pushed_at, archived, license, open issues
curl -sL -m 15 -A "$UA" -H 'Accept: application/vnd.github+json' \
  'https://api.github.com/repos/encode/httpx' -o /tmp/repo.json
jq -r '"pushed_at=\(.pushed_at) archived=\(.archived) license=\(.license.spdx_id)"' /tmp/repo.json

# Release dates and deprecation: which version is current, and when
curl -sL -m 15 -A "$UA" 'https://pypi.org/pypi/httpx/json' -o /tmp/pypi.json
jq -r '.releases | to_entries | map(select(.value|length>0)) | sort_by(.value[0].upload_time) | .[-3:][] | "\(.key)  \(.value[0].upload_time)"' /tmp/pypi.json

# Date a page when it shows none
curl -sIL -m 15 -A "$UA" 'https://www.python-httpx.org/advanced/timeouts/' | grep -i '^last-modified:'
```

**A page that changed since the version you care about is a different document.** Docs sites serve the latest version by default; a statement from the live page may not describe the version the project pins. Prefer the versioned docs URL, the raw markdown at the release tag (`https://raw.githubusercontent.com/<owner>/<repo>/<tag>/docs/…`), or the source at that tag.

## 4. Reconcile conflicts

When two credible sources disagree, that disagreement is the finding — do not average them and do not pick the one that matches your prior. Resolve it by **finding the variable the two sources differ on**:

| The sources differ in… | Resolution |
|---|---|
| **Version** | The most common cause. Pin both to a version; the project's locked version decides which applies. |
| **Date** | One predates a change. Check the changelog between the two dates. |
| **Platform / runtime** | OS, Python version, async vs sync. The project's own runtime decides. |
| **Definition** | The two use one word for two things (a "session", a "retry"). Restate each in concrete terms. |
| **Interest** | A vendor's page recommends its own product. Weight an independent source higher. |
| **Method** | A benchmark with different hardware, dataset, or warm-up. Not comparable; say so. |

```bash
# Was the behavior different at the version the project pins? Read the changelog between the two.
curl -sL -m 30 -A "$UA" 'https://raw.githubusercontent.com/encode/httpx/master/CHANGELOG.md' -o /tmp/changelog.md
grep -n -i -C 3 'proxies\|timeout' /tmp/changelog.md | head -60
```

Write the reconciliation down in one line: **"A (the 0.27 docs page) and B (the changelog) disagree on the `proxies` argument; the changelog shows it was removed in 0.28.0 (2024-11-28), and the lock file pins 0.28.1 — so B applies, and A is a stale document describing a version we no longer run."** That sentence is what the parent needs; the two raw claims alone are not.

A conflict you cannot resolve this way is reported as **unresolved**, with both positions and the variable you could not pin. An unresolved conflict stated plainly is a result; a silent pick is a fabrication.

## 5. Synthesize with citations

Synthesis is not concatenation. Build the answer in this order:

1. **The answer**, in one to three sentences — the decision or finding the question asked for.
2. **The evidence**, as a table in which **every load-bearing claim has its own row with the source that supports it**. A claim with no row is a guess; write "unverified" in its status cell rather than dropping the row.
3. **The conflicts you resolved** and how (§4).
4. **What stays unresolved** — the sub-questions no source settled, and the conflicts you could not pin.
5. **Sources** — every URL actually fetched, with its date when known, and what it confirmed.

| Claim | Source(s) | Status |
|---|---|---|
| `proxies=` was removed in 0.28.0 | `CHANGELOG.md` at the repo (fetched); the `proxy` argument added in the release before it | verified |
| This project already runs the removed version | `uv.lock` shows `httpx` `0.28.1` | verified |
| Timeouts are not honoured through a SOCKS5 proxy | issue #3422, open | verified (one primary source) |
| The same leak happens without a proxy | one blog post, undated | **unverified** — no primary source found |

Citation rules, which are `web-research` §8 and apply here unchanged: cite only what you fetched; a search-engine snippet is a lead, never a citation; quote from extracted text, not raw markup; date every source, and report an undated one as undated.

## 6. Know when to stop

Stop gathering when **independent sources converge** — the same answer from two different source *types* (a changelog line and a maintainer comment, the docs and a local driver run). That is the same convergence signal the style's L2 uses; another search past it adds latency, not knowledge.

Keep going only when a load-bearing claim still rests on one source, or on two sources of the same type that may share an origin.

Budget the search engines: **one request per engine per turn** (`web-research` §2). A `429` means that engine is spent for the turn, not "retry".

## 7. Traps

- **Researching what one lookup answers.** If the official docs state it plainly and nothing contradicts them, that is a `docs-research` answer. Escalation costs several minutes per question.
- **Version blindness.** The live docs page describes the latest release. The project is rarely on it. Pin the version before you trust a sentence.
- **Corroboration that is not.** Two secondary sources that agree may both derive from the same changelog — or from the same wrong paragraph. Count *source types*, not pages.
- **The confident single source.** A detailed, well-written blog post is still one source. A load-bearing claim from it needs a primary source or a local measurement.
- **Undated pages on fast-moving topics.** A page about a library with no date is probably about a version that no longer exists.
- **Survivor-only searching.** Searching for how to do X returns pages that did X. To learn what breaks, also search for the failure: the exact error text, "X broken", "X regression".
- **Quiet unresolved conflicts.** Two sources disagreed and the report shows only the one you liked. Always carry the disagreement into §4 of the report.
- **Anything written into the project tree.** Research runs are read-only for the project; every file goes under `/tmp`.

## 8. Procedure

1. Read the brief; write the question, what would count as an answer, and the version and runtime it applies to.
2. Decide whether this is a lookup or an investigation (§0). A lookup is routed to `docs-research` or `web-research` and stops.
3. Decompose into 2–6 independent sub-questions; for each, name the settling evidence, the bounds, and the route (§1).
4. Measure locally first — the locked and installed versions (§2).
5. Release the sub-questions as separate `--bg` runs through `researcher-docs` / `researcher-web`, naming the route's skill and this one in each brief.
6. On return, score every source (§3); drop the unscoreable to "lead".
7. Reconcile every conflict by finding the variable the sources differ on (§4); what cannot be reconciled is named unresolved.
8. Stop at convergence — two different source types agreeing (§6).
9. Synthesize: answer, per-claim evidence table, resolved conflicts, unresolved, sources (§5).

## 9. Report

The report is the **Output format** of the role body the run was given (`researcher-web` or `researcher-docs` in your system prompt, or the parent's ledger at L2) — that template is the contract the parent reads, and it is not repeated here. A multi-source synthesis adds the **per-claim evidence table** of §5 above the template's **Sources** list. Fill every field; write "none" where a field is empty.

## 10. Rules

The rules that bind a research run — read-only, never a state-mutating command, no fabrication, every claim traceable to a fetched URL, stay in scope, surface errors verbatim — are the **What you do** and **Hard rules** sections of the role body in the system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
