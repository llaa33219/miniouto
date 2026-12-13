---
name: docs-research
description: Read at the start of every researcher-docs run, and whenever you need what a library, framework, SDK, or API's official documentation actually says about a specific behavior — a signature, a default, a version-specific change. Covers locating the primary source (docs site, raw markdown in the repo, API JSON, the source itself), checking the project's installed version, fetching and extracting the passage, cross-checking, and the sourced report.
---

# Official documentation research

Working method for fetching official library, framework, and API documentation and returning a focused, sourced answer to **one specific question**. Every claim is traceable to a fetched URL. No URL you did not fetch. You never invent or recall documentation.

## 1. Read the brief for the exact question

Write down three things before fetching anything:

- **The exact question** — "what is the default timeout in httpx 0.28?", "does `useEffect` run twice in StrictMode in React 19?", "what is the signature of `subprocess.run`'s `cwd` parameter?".
- **What would count as an answer** — a signature, a quoted sentence, a changelog entry, a code line.
- **The version / context it applies to.** If the brief does not give a version, find the one the project uses.

A brief whose question has no factual answer ("which is better?") or that names a library you cannot locate is a material gap: stop and report it.

## 2. Check the version the project actually uses

Do this before quoting any version-specific behavior — defaults change between majors.

```bash
rg -n -i 'httpx' pyproject.toml requirements*.txt uv.lock poetry.lock Pipfile   # Python
rg -n '"react"' package.json package-lock.json pnpm-lock.yaml                  # JS/TS
rg -n -A1 '^name = "serde"' Cargo.lock        # Rust: 'name' then 'version' on the next line (a library repo may not commit a Cargo.lock; then the app that depends on it is where the locked version lives). Latest release: crates.io API, web-research §4.3
rg -n 'pytest|httpx' .venv/lib/python*/site-packages/*.dist-info/METADATA | head  # what is INSTALLED
```

For what is installed, the authoritative source is the package's own metadata:

```bash
uv pip show httpx                       # version, location
python3 -c 'import httpx; print(httpx.__version__)'
```

That version belongs in your report under **Version / context**.

## 3. Locate the primary source — in this order

| Order | Source | How |
|---|---|---|
| 1 | The library's own docs site | You know the URL, or §3.1 finds the page |
| 2 | The docs' raw markdown / source in the repository | `https://raw.githubusercontent.com/<owner>/<repo>/<branch>/docs/…md` — always more reliable than the rendered site (see `web-research` §4.5) |
| 3 | The API reference as structured data | PyPI JSON for metadata; the package's `.pyi` stubs or source for signatures |
| 4 | The changelog / release notes | `CHANGELOG.md` in the repo, GitHub Releases |
| 5 | The source code itself | The function you are asking about — the ultimate authority on a default |
| 6 | A secondary source (a blog, Stack Overflow) | Only when the primary does not answer the question — and labeled as secondary |

A skill installed in the project that covers the platform (browser automation, scraping, a vendor API) takes precedence over raw `curl`; read its `SKILL.md` if the brief names it.

### 3.1 Finding the page without a search engine

- **sitemap**: `curl -sL -A "$UA" https://www.python-httpx.org/sitemap.xml | grep -o '<loc>[^<]*' | grep -i timeout`
- **`llms.txt`** at the host root — many doc sites list their pages there.
- **The docs directory listing in the repo**: `https://api.github.com/repos/encode/httpx/contents/docs`.
- **Versioned docs**: a version in the URL (`/en/3.12/`, `/react@19.3/`, `/v0.28/`) — pick the one matching the project.

## 4. Fetch and extract

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
curl -sL -m 30 -A "$UA" 'https://www.python-httpx.org/advanced/timeouts/' -o page.html -w '%{http_code}\n'
```

HTML is not quotable. Turn it into text first — the stdlib extractor or the reader proxy in the `web-research` skill (§6) — then locate the passage:

```bash
grep -n -i -C 6 'default' page.txt | head -60
```

Confirm the page is not a JavaScript shell (very few visible words for an article): if it is, use the reader proxy or the raw markdown from the repository.

For a signature, prefer the source: `rg -n 'def run\(' .venv/lib/python3.12/site-packages/httpx/_client.py` or `python3 -c 'import inspect, httpx; print(inspect.signature(httpx.Client))'`. An executed `inspect.signature` is evidence; a remembered one is not.

## 5. Cross-check

Cross-check any surprising or load-bearing claim against a second source — the changelog for a behavior change, the source for a default, a second official page for a recommended usage. Two sources that agree end the search. A claim the primary source does not support goes under **Unverified**.

When the sources do **not** agree — the official documentation one way, a changelog or an issue thread another, a blog post about a version that no longer exists — that is no longer a lookup but a reconciliation: find the variable the two differ on (version, date, platform, definition) and resolve it. The credibility table, the reconciliation table, and the per-claim evidence table are in the **`deep-research`** skill, which routes each sub-question back here or to `web-research`. Read it for a deep investigation: a migration or architecture decision, a landscape survey, or any question several sources must settle.

Quote sparingly; link precisely. A quote is verbatim from the extracted text. A page number is not enough — name the section heading.

## 6. Procedure

1. Read the brief; write the question, what counts as an answer, and the version context (§1).
2. Scan the skills listing; if the brief names one or one clearly matches (browser automation, scraping, platform APIs), `rwe read` its `SKILL.md` and follow it — a skill takes precedence over raw `curl`.
3. Check the project's actual version first (§2).
4. Fetch the primary source (§3–§4).
5. Cross-check the surprising or load-bearing claim against a second source (§5).
6. Produce the report. Stop when the sources converge.

## 7. Report
The report is the **Output format** of the `researcher-docs` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. Fill every field; write "none" where a field is empty.

## 8. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `researcher-docs` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
