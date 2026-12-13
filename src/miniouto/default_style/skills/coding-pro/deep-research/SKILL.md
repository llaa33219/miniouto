---
name: deep-research
description: Read this when a single search cannot settle the question — when comparing libraries, evaluating an unfamiliar architecture, investigating a multi-version breaking change, reconciling conflicting documentation, or synthesizing evidence across primary sources, source code, issues, papers, and community reports. Covers single-search vs deep-research triage, question decomposition, source diversification, credibility ranking, cross-verification and conflict resolution, evidence-cited synthesis, and explicit unresolved gaps. Delegates raw search and fetching mechanics to `web-research`.
---

# Deep research

Working method for multi-source investigation and synthesis: decompose a complex question, gather independent primary and secondary sources, score credibility, resolve contradictions with evidence, synthesize into an actionable answer, and declare what remains unresolved.

This skill covers **research architecture and synthesis**. The mechanics of querying search engines, handling bot challenges, fetching HTML, reading dynamic pages, and citing URLs live in `web-research` — read `web-research` SKILL.md alongside this skill before running the first query. Do not duplicate or improvise fetch procedures.

A deep-research pass ends in a **grounded, cited verdict** — never a link dump and never an unsourced summary.

## 1. Single search vs deep research — triage first

Deep research costs time and context. Escalate only when a single lookup will mislead or under-inform.

| Question shape | Route | Why |
|---|---|---|
| One factual lookup ("What flag enables X in tool Y 2.4?") | `web-research` alone | One primary doc page settles it |
| One exact error string with a known library | `web-research` alone | One issue or doc passage settles it |
| Comparing 2+ tools, libraries, or architectures | **`deep-research`** | Vendor docs disagree; tradeoffs live in source, benchmarks, and issue trackers |
| Investigating a multi-version migration or deprecation | **`deep-research`** | Changelogs miss behavioral edge cases that issues and PRs reveal |
| Conflicting answers across docs, Stack Overflow, and runtime | **`deep-research`** | Needs source triangulation and primary-artifact verification |
| High-blast-radius decision (security, concurrency, storage, pricing) | **`deep-research`** | A single stale or marketing source is a high-cost trap |
| Unfamiliar domain or specification with multiple interacting rules | **`deep-research`** | Must decompose into sub-questions so nothing load-bearing is skipped |

If a `web-research` lookup turns up contradictory primary sources or reveals hidden constraints, stop stretching the single lookup and promote the task to `deep-research`.

## 2. Decompose the question

Never run a broad query on an ambiguous topic. Break the main question into **3–6 answerable sub-questions** before searching, and record the decision criteria up front.

```
Main question: Should we replace library A with library B for async HTTP streaming?
Criteria:      (1) streaming cancellation safety, (2) Python 3.12+ support, (3) maintenance health

Sub-questions:
  Q1. Exact streaming API and cancellation semantics in B's current release
  Q2. Known bugs or memory leaks in B's streaming path (open/closed issues)
  Q3. Performance or overhead evidence vs A under comparable workloads
  Q4. Maintenance cadence, release history, bus factor, license compatibility
  Q5. Migration blockers: missing features in B that our codebase uses from A
```

1. **Make every sub-question falsifiable.** "Is B good?" cannot be verified; "Does B release sockets on `asyncio.CancelledError` during chunked reads?" can.
2. **Anchor versions and dates.** Pin the target OS, language version, and library release series before querying — an undated finding is ambiguous.
3. **Track sub-questions as a checklist.** For tier-M/L investigations, record the matrix and checkpoints in `./.miniouto/plans/<name>/CHECKPOINTS.md` (and decisions in `DECISIONS.md`) so findings survive context compaction.

## 3. Diversify sources across tiers

One source type has one blind spot: official docs omit bugs; issues over-represent failures; blog posts drift out of date. Cover **at least three distinct source classes** for any load-bearing conclusion.

| Class | What it tells you | How to query (`web-research` for curl/engine rules) |
|---|---|---|
| **Official docs & specs** | Intended API, contracts, version boundaries, guarantees | `site:docs.<project>` or `sitemap.xml` |
| **Source code & release artifacts** | Actual implementation, defaults, undocumented edge cases | GitHub API / raw files (`raw.githubusercontent.com`), tag diffs |
| **Issue tracker & PRs** | Real bugs, workarounds, maintainer intent, unfixed regressions | `api.github.com/search/issues?q=repo:owner/repo+...` |
| **Papers, RFCs, standards** | Formal guarantees, failure models, complexity bounds | `arxiv.org/abs/<id>`, `datatracker.ietf.org/doc/html/rfc<N>` |
| **Community & field reports** | Production pain points, migration war stories, ecosystem adoption | Stack Exchange API, Marginalia, engineering postmortems |

Concrete API probes for primary technical artifacts (add `-A "$UA"` per `web-research`; check `api.github.com/rate_limit` before bursts):

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'

# Release history and recent breaking changes
curl -sL -A "$UA" 'https://api.github.com/repos/OWNER/REPO/releases?per_page=10' \
  | python3 -c 'import json,sys; [print(r["tag_name"], r["published_at"][:10], r["name"]) for r in json.load(sys.stdin)]'

# Open and closed issues on a specific failure mode
curl -sL -A "$UA" 'https://api.github.com/search/issues?q=repo:OWNER/REPO+streaming+leak&per_page=10' \
  | python3 -c 'import json,sys; [print(i["state"], i["number"], i["updated_at"][:10], i["title"], i["html_url"]) for i in json.load(sys.stdin).get("items",[])]'

# Verify directly in the repository source at a pinned tag
curl -sL -A "$UA" 'https://raw.githubusercontent.com/OWNER/REPO/vX.Y.Z/path/to/file.py' -o /tmp/src_file.py
grep -n -C3 'target_symbol' /tmp/src_file.py
```

When a local copy of the dependency is already installed in the project environment, inspect it directly instead of guessing from web docs:

```bash
uv run python -c 'import inspect, <pkg>; print(inspect.getfile(<pkg>))'
```

## 4. Evaluate source credibility

Score every fetched source before letting it weigh on the conclusion.

| Tier | Source type | Weight | Typical failure mode |
|---|---|---|---|
| **T1 — Primary artifact** | Code at target version, RFC/spec, release tag, reproducible local run | Highest — settles implementation facts | Reflects one version only; check tag/branch |
| **T2 — Authoritative prose** | Official reference docs, maintainer PR comments, vendor security advisories | High — settles intended contract | Can lag behind the newest release or omit regressions |
| **T3 — Verified field evidence** | Reproducible bug reports with minimal repros, dated engineering postmortems with numbers, peer-reviewed papers | Medium — exposes real-world behavior | Hardware/workload-specific; may be fixed in later release |
| **T4 — Secondary commentary** | Blog tutorials, Q&A answers without citations, AI-generated summaries, marketing pages | Lead only — never load-bearing alone | Stale, paraphrased, cherry-picked, or wrong |

Rules for scoring:

1. **Check the date against the version.** A T2 doc for v1 does not govern v2. A T3 issue closed in 2022 may already be shipped — check the linked PR and release tag.
2. **Count origins, not mirrors.** Five blog posts quoting one GitHub comment are **one** source (T4), not five independent confirmations.
3. **Separate measurement from opinion.** A benchmark without hardware, version, workload, and methodology is an opinion, not evidence.
4. **Watch for bias.** Vendor comparison tables test their own happy path; issue trackers have selection bias toward broken setups.

## 5. Cross-verify and resolve conflicts

Every load-bearing claim requires **at least two independent sources** (e.g., official docs + source code, or changelog + closed PR).

When two sources disagree, do not average them or pick the more articulate one. Run this resolution ladder:

1. **Check version scope first.** Most "contradictions" disappear once you compare versions: source A describes 2.x, source B describes 3.x.
2. **Prefer the higher credibility tier.** T1 source code beats T2 docs; T2 docs beat T4 tutorials.
3. **Trace to the primary commit or spec clause.** If a doc says "default is 30s" and a blog says "default is 60s", fetch the actual source file at the target tag and read the default value.
4. **Test locally when runnable.** If a behavioral question can be settled in seconds in an isolated scratch environment, hand it to `experimentation` rather than searching three more pages.
5. **Preserve unresolved contradictions explicitly.** If two authoritative sources still disagree and you cannot test locally, report **both** claims with their URLs, dates, and versions, and mark the point as unresolved.

**Convergence rule:** Stop investigating a sub-question once two independent high-tier sources agree and no counter-evidence appears in the issue tracker. Extra searches after convergence add latency, not certainty.

## 6. Synthesize with inline evidence

Organize the synthesis by **sub-question and decision criteria**, never by the chronological order in which you opened URLs.

1. **Lead with the verdict.** State the answer or recommendation up front, tied to the criteria from §2.
2. **Build a comparison or evidence matrix** when comparing options or summarizing multi-factor findings:

```markdown
| Criterion | Option A | Option B | Evidence |
|---|---|---|---|
| Cancellation safety | Closes socket in `finally` | Leaks unless `aclose()` called | A: `a/stream.py:142` (v1.8); B: `owner/b#412` (open) |
| Python 3.12+ | Supported (CI matrix) | Supported | A: `pyproject.toml`; B: release `v2.4.0` |
| Maintenance | 12 releases / 12 mo | 1 release / 18 mo | GitHub releases API (fetched YYYY-MM-DD) |
```

3. **Bind every claim to a fetched source.** Cite URL (or `repo@tag:path:line`) plus the specific quoted phrase, number, or commit that supports it. Never attach a bare URL list at the bottom detached from the claims.
4. **Distinguish verified facts from inferences.** Explicitly tag statements like *"Inference from `b#412` + `stream.py:88`: under our retry loop this will exhaust FDs"* so the reader sees where observation ends and judgment begins.
5. **State source coverage and fetch failures.** Note which source classes were consulted and any engine/endpoint that blocked or failed (`web-research` §8).

## 7. Declare unresolved gaps

A clean "Open questions / Not verified" section is mandatory — omitting gaps hides risk.

List explicitly:

- **Unverified claims:** facts that could not be confirmed from a primary source, and *why* (paywall, JS-only private docs, missing benchmark, rate limit).
- **Version or scope limits:** e.g. "Findings verified against v2.4.1 on Linux; Windows behavior was not checked."
- **Next step to close each gap:** what concrete action (running an `experimentation` probe, asking a vendor, checking production telemetry) would settle it.

## 8. Common traps

- **Stopping at search snippets.** Titles and snippets omit caveats, version tags, and "deprecated" banners. Fetch and read the passage (`web-research` §5).
- **Confirmation bias.** Searching only `"why X is better than Y"` finds advocates. Always run an adversarial query per option (`"X limitations"`, `"X migration issues"`, `repo:owner/X is:issue label:bug`).
- **Source echo chamber.** Treating three rewrites of the same announcement as independent verification.
- **Unbounded rabbit holes.** Following tangential links instead of working the sub-question checklist. If a sub-question hits diminishing returns after two source-class pivots, mark it unresolved and move on.
- **Presenting synthesis as implementation approval.** Deep research delivers a grounded report; it does not authorize code changes unless the user asked to implement.
