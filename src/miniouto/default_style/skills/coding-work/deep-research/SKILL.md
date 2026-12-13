---
name: deep-research
description: Read when a question needs deep, multi-source research that decomposes sub-questions, evaluates source credibility, reconciles conflicting claims, and synthesizes a cited report.
---

# Deep research — multi-source investigation and synthesis

Working method for investigations that one lookup cannot settle: decompose the question, pull evidence from diverse primary and secondary sources, score each source's authority, resolve contradictions explicitly, and synthesize a structured, citation-backed conclusion with open gaps named.

For the mechanics of running individual queries, fetching pages, checking for blocked/substitute search results, and handling JavaScript-rendered pages, follow the `web-research` skill (`~/.miniouto/skills/coding-work-skills/skills/web-research/SKILL.md`). Never invent or recall web content; every cited URL must be fetched and read.

## 1. Decide: single lookup vs. deep research

Do not run a multi-source investigation when one authoritative artifact settles the question.

| Signal | Use `web-research` only | Use `deep-research` |
|---|---|---|
| Single concrete fact (signature, default, one error message, latest version) | Yes — run it or fetch the primary doc/source and stop | No |
| Architectural comparison, migration risk, or tradeoff across tools/libraries | No | Yes |
| Conflicting documentation, undocumented edge behavior, or version-dependent quirks | No | Yes |
| High-stakes decision where a wrong assumption causes rework, data loss, or security risk | No | Yes |
| Open-ended landscape survey ("how do X, Y, Z handle …", "what are known failure modes of …") | No | Yes |

If a `web-research` lookup turns up contradictory sources, missing edge cases, or version drift, escalate to this procedure.

## 2. Decompose the research question

A broad question produces shallow summaries. Split the main question into **3–6 concrete, answerable sub-questions** before fetching anything.

```
Main question: "Should we move HTTP retries from custom logic to library X?"
Sub-questions:
  Q1. Exact retry semantics of X at our target version (backoff, jitter, status codes, idempotency)?
  Q2. Known bugs, edge cases, or breaking changes in recent releases?
  Q3. Interaction with our runtime constraints (async loop, streaming bodies, timeouts)?
  Q4. Maintenance health and compatibility with our pinned Python/dependency versions?
  Q5. Concrete failure modes reported in production use?
```

For each sub-question, write down **what evidence would settle it** (source code, benchmark, issue thread, RFC/spec, release notes) and **what scope is out of bounds** (version ceiling, OS/runtime constraints, non-goals) so the investigation stops when the decision is settled instead of wandering.

Keep a lightweight scratch log under `/tmp/research-<topic>/notes.md` (never inside the project tree) recording each sub-question, URL fetched, key quote/finding, date/version, and fetch failures.

## 3. Diversify sources

Relying on one source class produces systematic blind spots: official docs omit bugs, blog posts lag versions, issue trackers over-represent edge failures. Pull from **at least two distinct source classes** for every load-bearing sub-question.

| Source class | What it reveals | Typical acquisition |
|---|---|---|
| **Executed behavior / installed code** | Ground truth for the exact version in the environment | `python3 -c 'import inspect, pkg; ...'` or minimal `/tmp` probe |
| **Source code & tests at a pinned tag** | Actual implementation, undocumented defaults, edge guards | `curl -sL 'https://raw.githubusercontent.com/<org>/<repo>/<tag>/<path>'` |
| **Official docs, RFCs, specs, changelogs** | Intended contract, stability guarantees, deprecation timelines | Official docs site, `CHANGELOG.md`, GitHub Releases API (`https://api.github.com/repos/<org>/<repo>/releases?per_page=10`) |
| **Issue trackers & PR discussions** | Real-world bugs, design rationale, rejected alternatives, workarounds | `https://api.github.com/search/issues?q=repo:<org>/<repo>+<terms>`, PR review comments |
| **Papers, benchmarks, standards** | Formal guarantees, complexity bounds, measured tradeoffs | arXiv (`https://arxiv.org/abs/<id>`), W3C/IETF RFC (`https://www.rfc-editor.org/rfc/rfc<n>.txt`) |
| **Community / field reports** | Operational pain points, migration pitfalls, ecosystem adoption | StackExchange API, mailing lists, postmortems, engineering blogs |

Use `web-research` routes (executed code → registry JSON → raw source → tracker APIs → HTML search engines) for each fetch, and run its step-3 validity checks so blocked or substitute search pages never enter the evidence set.

## 4. Evaluate source credibility and freshness

Not every fetched page carries equal weight. Tag each source with **authority**, **version/date**, and **independence** before citing it.

| Dimension | Strong | Weak — verify before relying |
|---|---|---|
| **Authority** | Primary spec, source code at exact tag, maintainer statement, reproducible measurement | Reposted summary, AI-generated aggregator, unverified forum comment |
| **Version / freshness** | Matches the project's exact or target version; dated clearly | Undated blog post, written for a prior major version, pre-deprecation API |
| **Evidence basis** | Shows code, reproducer, benchmark methodology, or spec section | Bare assertion ("X is faster", "Y is deprecated") without proof |
| **Independence** | Distinct author/repo/methodology corroborating the same claim | Two tutorials copying the same docs paragraph; mirrors of the same page |

Check the project's actual pinned versions (`pyproject.toml`, `uv.lock`, `package-lock.json`, `Cargo.lock`) early so you do not mix guidance from an incompatible release.

## 5. Cross-verify and reconcile conflicts

Every load-bearing conclusion requires **at least two independent sources**. When sources disagree, **never silently pick one and never average them into vague prose**. Walk the conflict-resolution hierarchy:

```
1. Executed behavior in the target version / environment
2. Source code & unit tests at the exact tag
3. Official specification / RFC / API docs for that version
4. Release notes / changelog / maintainer comment on an issue or PR
5. Independent reproducible third-party evidence (benchmark, postmortem)
6. Unverified community claims (lowest — flag, never rely on alone)
```

For each contradiction you encounter, check why the sources differ:

- **Version drift** — Source A describes v1, Source B describes v2. Pin both to their versions; the one matching the project's version governs.
- **Configuration or environment difference** — true under default flags, false with strict mode / specific OS / specific runtime. State the condition explicitly.
- **Docs behind implementation** — code does X while docs claim Y. Verify against tests or issue tracker, cite both `source:line` and doc URL, and flag the discrepancy.
- **Unresolved genuine disagreement** — e.g., competing benchmarks with incompatible workloads. Record both positions, why they differ, and what local measurement would settle it.

## 6. Synthesize into an evidence-cited report

Organize the deliverable around **conclusions and decisions**, not the chronological order in which you searched.

Structure for a deep-research deliverable (when running as the `researcher` role, map this into the role's output contract — put the synthesized conclusion under **Answer**, list every fetched source under **Sources**, capture pinned versions under **Version / context**, list unresolved items under **Unverified**, and verbatim errors under **Fetch failures**):

1. **Executive conclusion** — direct answer to the main question in 2–4 sentences, stating scope and target version(s).
2. **Findings by sub-question** — one tight section per sub-question:
   - Claim backed by inline source citation (`[title](URL)` or `repo@tag:path:line`).
   - Source class and version/date where it affects validity.
3. **Conflicts & resolutions** — table or bullets naming each disagreement found, the competing sources, and why one took precedence (or why it remains open).
4. **Source inventory** — every URL actually fetched and read, with what it confirmed and its credibility tier (primary / secondary / empirical). No unfetched links.
5. **Open questions & unverified gaps** — what could not be confirmed (paywalled, JS-blocked, contradictory without local test, version-specific behavior needing an experiment). If settling a gap requires testing code or configurations before adopting them, hand off to the `experimentation` skill.

## 7. Pitfalls

- **Stopping at the first plausible hit.** One blog post or outdated docs page is an unverified hypothesis, not research.
- **Echo-chamber corroboration.** Three blog posts paraphrasing the same README are one source, not three.
- **Version blindness.** Mixing v1 answers into a v2 question without checking tags or release dates produces subtly wrong code.
- **Silent conflict smoothing.** Writing "generally works" when an issue tracker documents a concrete failure mode hides the exact risk the caller asked to uncover.
- **Unfetched citations.** Listing a URL seen in search snippets without fetching and reading it violates evidence rules.
- **Infinite rabbit-holing.** Chasing tangential sub-questions past the decision criteria wastes budget; stop once every sub-question is either settled with two independent sources or explicitly logged as an open gap.

## Quick reference

| Step | Concrete output |
|---|---|
| Decide scope | Confirm single lookup (`web-research`) is insufficient |
| Decompose | 3–6 sub-questions + stopping criteria + `/tmp` scratch log |
| Diversify | ≥2 source classes per load-bearing sub-question |
| Score | Authority + version/date + independence checked against project lockfile |
| Reconcile | Apply evidence hierarchy; document every conflict and its cause |
| Synthesize | Conclusions by sub-question + citations + conflicts + explicit open gaps |
