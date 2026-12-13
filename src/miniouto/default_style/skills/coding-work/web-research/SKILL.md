---
name: web-research
description: Read when you need to search the web or investigate external documentation: query design, choosing a reliable route (APIs, source, issue trackers, search engines), detecting blocked or fake result pages, reading pages, handling JavaScript-rendered sites, cross-verifying and citing. A search is finished only when the results have been read.
---

# Web research — from question to verified, cited answer

Read this when a task needs information from outside the repository: an API's current behavior, a library version's breaking change, an error message nobody in the codebase can explain. **Never invent or recall web content.** If a fetch fails, report the failure verbatim; a clearly labeled "not found" is a valid result, a plausible-sounding guess is not.

A search is **complete only when you have read the results**: returned links are not an answer, and content from an unfetched page is never cited.

## The procedure

```
1. Design the question    → what would count as an answer; which artifact finds it
2. Choose the route       → executed code > package API > source file > issue tracker > search engine
3. Run it                 → and CHECK the response is real, not a block or a substitute page
4. Read the results       → rank, spot-check relevance, fetch the primary source
5. Handle dynamic pages   → when curl returns a shell, switch route
6. Cross-verify           → every load-bearing claim, two independent sources
7. Report                 → answer + sources + what stayed unverified
```

## 1. Design the question

Before the first request, write down what would count as an answer. The more precisely you can name the artifact, the less you depend on a search engine.

- **An API's signature or default** → the installed package or the source file. No search needed.
- **A package's current version / metadata** → the registry JSON. No search needed.
- **An error message** → search it verbatim, in quotes: `"TypeError: cannot pickle '_thread.RLock' object"`.
- **A known bug or regression** → the project's issue tracker.
- **A concept, a comparison, "how do people do X"** → a search engine, then the primary docs.

Build the query from the artifact's own vocabulary — the exact symbol (`httpx.Client verify`), the version (`pydantic v2 model_validator`), the exception name — with 3–6 distinctive tokens. Plan two or three variants up front: the symbol, the error text, the concept.

Encode the query before it goes into a URL. Spaces become `+` or `%20`; quotes, colons and parentheses must be percent-encoded. Let a tool do it:

```bash
Q=$(python3 -c 'import urllib.parse,sys; print(urllib.parse.quote_plus(sys.argv[1]))' 'httpx "verify" parameter')
```

## 2. Choose the route — the reliable order

**Search engines are the least reliable route, so they come last.** From an automated client, HTML search endpoints frequently answer with a captcha, a rate limit, or a page of unrelated "results" instead of an error. Everything higher in this list returns either real data or an honest failure.

### Route 1 — run it (strongest evidence that exists)

If the question is about a library that is installed, ask the library directly:

```bash
python3 -c 'import inspect, httpx; print(httpx.__version__); print(inspect.signature(httpx.Client.__init__).parameters["verify"])'
```

This is not a web source at all, and it beats every web page: it is the behavior of the exact version the project uses. Use it first; use the web to confirm it matches the docs.

### Route 2 — package registries (structured JSON, no auth)

| Registry | Endpoint | Gives you |
|---|---|---|
| PyPI | `https://pypi.org/pypi/<pkg>/json` | latest version, `requires_python`, dependencies, project / docs URLs, release history |
| npm | `https://registry.npmjs.org/<pkg>` | versions, `dist-tags`, repository, engines |
| crates.io | `https://crates.io/api/v1/crates/<crate>` (send a `User-Agent`) | versions, features |
| Go | `https://proxy.golang.org/<module>/@v/list` | versions |

```bash
curl -sL --max-time 20 https://pypi.org/pypi/httpx/json \
| python3 -c 'import sys,json; d=json.load(sys.stdin)["info"]; print(d["version"], d["requires_python"], (d.get("project_urls") or {}).get("Documentation"))'
```

Compare the registry's latest version with what the project's lock file pins. **They often differ** — quote behavior for the pinned one, and say which you read.

### Route 3 — the source file at a tag

When the docs are unclear, the source is the truth. Fetch the raw file at the project's version and read the definition:

```bash
curl -sL --max-time 20 https://raw.githubusercontent.com/encode/httpx/master/httpx/_client.py -o /tmp/_client.py
grep -n 'verify' /tmp/_client.py | head
```

Rules for this route:

- **Grep for a broad token first**, then narrow. Guessing the full signature and grepping for it returns nothing even when the code is there — a miss means "your pattern was wrong", not "it does not exist".
- Pin the tag or commit instead of `master`/`main` when the behavior is version-specific.
- Other hosts follow the same pattern: GitLab `https://gitlab.com/<owner>/<repo>/-/raw/<ref>/<path>`, Codeberg and sourcehut offer `/raw/`.

### Route 4 — issue trackers and Q&A APIs

| Source | Endpoint | Notes |
|---|---|---|
| GitHub issues / PRs | `https://api.github.com/search/issues?q=repo:<owner>/<repo>+<terms>` | Works **without auth**. Code search (`/search/code`) returns **HTTP 401** unauthenticated — do not use it. |
| GitHub one issue | `https://api.github.com/repos/<owner>/<repo>/issues/<n>` | body, comments link, state, labels |
| Stack Overflow / Stack Exchange | `https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=votes&q=<terms>&site=stackoverflow` | Send `--compressed`; the response is gzipped. |
| Wikipedia | `https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=<terms>&format=json` | |

GitHub's unauthenticated limit is small — **60 requests/hour for the core API, 10/minute for search** (`https://api.github.com/rate_limit`). Batch what you need; a `403` with a rate-limit message is not a missing issue.

### Route 5 — search engines (HTML; expect blocks)

There are many engines. Treat every one as **unverified until you have checked the response** (step 3). All of the following were observed from a single automated client in one session, on the same query: DuckDuckGo HTML and DDG-lite → an HTTP 202 "anomaly" challenge page with no results; Brave → HTTP 429; Mojeek → a "Captcha" page; Yandex → a "Verification" page; Startpage → an empty page; Bing → HTTP 200 with ten results that had **nothing to do with the query**, and a different unrelated set on each call. Which engine behaves how depends on the egress IP's region and reputation, so **probe rather than assume**, and do not conclude "no results exist" from a blocked engine.

| Engine | Endpoint | Extraction hook |
|---|---|---|
| DuckDuckGo HTML | `https://html.duckduckgo.com/html/?q=…` | `<a class="result__a" href="…">`; links are wrapped as `//duckduckgo.com/l/?uddg=<encoded>` |
| Bing | `https://www.bing.com/search?q=…` | `<li class="b_algo">` → `<a class="tilk" href="https://www.bing.com/ck/a?…&u=a1<base64>">`; the real URL is the base64 in `u=a1…` |
| Brave | `https://search.brave.com/search?q=…` | HTML results; rate-limits quickly |
| Startpage | `https://www.startpage.com/sp/search?query=…` | proxy for Google-style results; may return a non-result page |
| Mojeek | `https://www.mojeek.com/search?q=…` | independent index; may present a captcha |
| Marginalia | `https://search.marginalia.com/search?query=…` | non-commercial / niche technical pages; may be unreachable |
| Site search | `<engine>?q=site:docs.python.org …` | `site:` works on DuckDuckGo, Bing, Brave |

Always send a browser-like User-Agent and a timeout:

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
curl -sSL -A "$UA" --max-time 25 'https://html.duckduckgo.com/html/?q=URL_ENCODED_QUERY' -o /tmp/search.html -w 'http=%{http_code} bytes=%{size_download}\n'
```

`-s` silent, `-S` keep real errors, `-L` follow redirects, `--max-time` so a hung connection cannot eat the turn, `-o` so the body lands in a file you can inspect, `-w` so the status and size are printed.

## 3. Check that the response is real — before extracting anything

**This step is what separates research from hallucination.** A block page parses; a substitute-results page parses; both yield "results". Run these four checks on every search response:

```bash
printf 'http=%s bytes=%s\n' "$HTTP" "$(wc -c < /tmp/search.html)"
grep -o -i '<title>[^<]*' /tmp/search.html | head -1                 # "Captcha", "Verification", "Anomaly" → blocked
grep -c -i 'anomaly\|captcha\|challenge\|unusual traffic\|verification' /tmp/search.html
grep -c "<KEY_TERM_FROM_YOUR_QUERY>" /tmp/search.html                # the query's own term should appear in real results
```

1. **Status.** `200` is necessary, not sufficient. `202`, `429`, `403` are blocks.
2. **Title / markers.** A captcha, verification, anomaly, or consent page is a block → switch engine or route.
3. **Size.** A few hundred bytes, or a body that is mostly `<script src=…>`, is not a result page.
4. **Relevance — the check that catches the dangerous case.** Count how many of the top results contain a distinctive term from your query. **If the results are about something else, the engine served you a substitute page.** Bing did exactly this: ten well-formed results, none about the query. A well-formed but irrelevant page is a block, not a result.

A blocked engine is not evidence of absence. Record it as a fetch failure and move up the route list (an API, the source, the tracker) or to another engine.

## 4. Extract and read the results

A result page is HTML; pull titles and URLs out of it rather than reading the raw markup.

**DuckDuckGo HTML:**

```bash
python3 - <<'PY'
import re, html
from urllib.parse import urlparse, parse_qs, unquote
page = open('/tmp/search.html', encoding='utf-8', errors='replace').read()
seen, out = set(), []
for url, title in re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
    title = html.unescape(re.sub(r'<[^>]+>', '', title)).strip()
    if url.startswith('//duckduckgo.com/l/?uddg='):                 # unwrap the redirect
        url = unquote(parse_qs(urlparse('https:' + url).query).get('uddg', [url])[0])
    if url not in seen:
        seen.add(url); out.append((title, url))
for t, u in out[:10]:
    print(f"{t}\n    {u}")
TERM = "httpx"  # a distinctive token from YOUR query
n = sum(TERM.lower() in (t + " " + u).lower() for t, u in out)
print(f"hits: {len(out)}  containing {TERM!r}: {n}")
print("SUBSTITUTE PAGE — results are not about the query; treat as blocked (step 3)" if out and n == 0 else "")
PY
```

**Bing** — the real URL is base64-encoded inside the redirect wrapper:

```bash
python3 - <<'PY'
import re, html, base64
page = open('/tmp/search.html', encoding='utf-8', errors='replace').read()
rows = []
for blk in re.split(r'<li class="b_algo"', page)[1:]:
    m = re.search(r'<a class="tilk"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
    if not m:
        continue
    href = html.unescape(m.group(1))
    title = html.unescape(re.sub(r'<[^>]+>', '', m.group(2))).strip()
    real, u = href, re.search(r'[?&]u=a1([A-Za-z0-9_\-]+)', href)
    if u:
        s = u.group(1); s += '=' * (-len(s) % 4)
        real = base64.urlsafe_b64decode(s).decode('utf-8', 'replace')
    rows.append((title, real))
for t, u in rows[:10]:
    print(f"{t}\n    {u}")
TERM = "httpx"  # a distinctive token from YOUR query
n = sum(TERM.lower() in (t + " " + u).lower() for t, u in rows)
print(f"hits: {len(rows)}  containing {TERM!r}: {n}  unresolved:", sum('bing.com/ck/a' in u for _, u in rows))
print("SUBSTITUTE PAGE — results are not about the query; treat as blocked (step 3)" if rows and n == 0 else "")
PY
```

`hits: 0` with a `200`/`202` status is **not** "nothing found" — go back to step 3. For another engine, look at the first ~40 lines of the page (`| head -40`) and adapt the selectors to what is actually there; never assume a selector.

**Reading the results is part of the search.** Go down the list and decide:

- Which hits are **primary** — the official docs, the spec, the source repository, the changelog?
- Which are **secondary** — blog posts, Stack Overflow, forums? Use them only when the primary source does not answer, or to learn the vocabulary.
- Does the list reveal that the query missed the mark? If every hit is about something else, **redo step 1** rather than fetching ten wrong pages.

Rank: primary about the exact version → primary, general → secondary, recent → secondary, old.

## 5. Fetch and read the pages

Fetch the top two or three, not all ten.

```bash
curl -sSL -A "$UA" --max-time 25 'URL' -o /tmp/page.html -w 'http=%{http_code} bytes=%{size_download}\n'
```

- **Check the status and the size before reading.** `http=200` with a few hundred bytes is a block page, not the article.
- **Convert HTML to text before reading.** Use a reader tool if one is installed (`pandoc -f html -t plain /tmp/page.html`, `trafilatura`, `readability`); they often are not, so the standard library does it with no dependency:

```bash
python3 - <<'PY' > /tmp/page.txt
import re
from html.parser import HTMLParser
class T(HTMLParser):
    def __init__(self):
        super().__init__(); self.out = []; self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"): self.skip += 1
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "pre", "tr"): self.out.append("\n")
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self.skip: self.skip -= 1
    def handle_data(self, data):
        if not self.skip: self.out.append(data)
t = T(); t.feed(open("/tmp/page.html", encoding="utf-8", errors="replace").read())
text = "".join(t.out)
print("\n".join(l for l in (re.sub(r"[ \t]+", " ", x).strip() for x in text.splitlines()) if l))
PY
wc -l /tmp/page.txt
```

Then `rwe read /tmp/page.txt`, and jump to what matters with `grep -n -i "$TERM" /tmp/page.txt` (`TERM` = a distinctive word from your query). Read the result, do not just count it: **text extracted but your term absent** means this is the wrong page or the wrong section — fetch the next result, or a more specific page, rather than concluding the fact is absent. The text/HTML ratio is a hint only (a 250 KB page yielding 8 KB of text can be a server-rendered docs site, not a shell); the reliable signal of a dynamic shell is that the text you expected from the search snippet is missing — then go to step 6.
- **Prefer the machine-readable form of the same page.** Many docs sites offer it: `README.md` on GitHub, `/llms.txt`, a `.md` version of the page, the `docs/` source in the repository. Smaller and cleaner than rendered HTML.
- **Quote sparingly; link precisely** — the anchor or section, not just the domain.

## 6. When the page is dynamic (JavaScript-rendered)

Symptom: `curl` returns a short page whose body is mostly `<script src=…>` and an empty `<div id="root">`, or a "Loading…" placeholder, while the snippet showed real content. The content is built in the browser, so a plain fetch never sees it. Escalate in this order:

1. **Find a non-dynamic source for the same content** — usually the fastest answer: the docs' markdown source in the repository (`raw.githubusercontent.com`); the site's `sitemap.xml`, `llms.txt`, or `.md` variant; an API the page itself calls (look at the fetch URLs inside its scripts); the registry entry or README.
2. **A reader / rendering proxy** that renders the page for you, or the engine's cached copy. Treat the result as possibly stale and say so.
3. **Drive a real browser with the Computer tool.** This needs a **vision-capable provider** — `screenshot` must return pixels; without them the tool is unusable and you must not pretend. Read the `computer-gui` skill first and follow it strictly: its own screen, a **throwaway profile directory you create for the task**, never the user's real profile; screenshot before every click; kill the screen when done. This is also the route that may get past a search engine's challenge, because a real browser executes it — verify the page you land on is real results (step 3) before trusting it.
4. **Say so.** "The page at URL is JavaScript-rendered and could not be read by curl; not verified." That is a correct result. Never fill the gap from memory.

Also treat as dynamic: infinite-scroll listings (use the site's API or `?page=`), content behind a consent wall (try the markdown source), and PDFs (`curl -o /tmp/page.pdf` then `pdftotext /tmp/page.pdf -` if available — write only to /tmp, never the project tree).

## 7. Cross-verify

**Every load-bearing claim gets two independent sources.** A claim is load-bearing when code you are about to write depends on it — a signature, a default value, a version's breaking change, a limit or timeout.

- Two pages on the **same site** are one source, not two.
- The strongest pair is **executed behavior plus the primary doc**: run `inspect.signature` on the installed version, then confirm the docs say the same for the version the project pins.
- When sources **disagree**, prefer: executed behavior → the source at the project's version → official docs → changelog → secondary. Report the disagreement; do not silently pick one.
- A surprising claim is load-bearing by default — verify it before repeating it.

## 8. Report

The report is the **Output format** of the `researcher` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. Lead with the answer, then the sources, then what you could not confirm.

Citation rules:

- **No URL you did not fetch.** A link you only saw in a results list is not a source.
- Cite what a source **confirmed**, not what it was about.
- Mark anything from memory, from a cache, from a single source, or from a page you could not read as **unverified**.
- List blocked engines under **Fetch failures**, with the status or page title you saw — so the next reader does not repeat the attempt.
- Quote errors verbatim; do not paraphrase them.
- Answer the question that was asked. Do not write a tutorial.

## Quick reference

| Situation | Route |
|---|---|
| "What is the signature / default of X?" | Run `inspect.signature` on the installed package → confirm in docs. |
| "What is the latest version of X?" | Registry JSON → compare with the lock file. |
| "What does version X actually do?" | Raw source file at the tag; grep a broad token first. |
| "Is this a known bug?" | `/search/issues` on the project's repo (no auth) → StackExchange API. |
| An error message | Verbatim quoted search; check the page is real (step 3); primary hit first. |
| A concept / comparison | Search engine → primary docs → cross-verify. |
| Engine returned 202/429/403, a captcha, or irrelevant results | Blocked or substituted. Record it; move up the route list or to another engine. Never "no results found". |
| JS-only page | Markdown source → API → proxy/cache → Computer with a throwaway profile → report unverified. |
| Will code depend on this claim? | Cross-verify: executed behavior + a second independent source. |
| The question needs many sources reconciled into one conclusion, not one lookup | Read the `deep-research` skill: sub-question decomposition, source diversification and credibility scoring, conflict resolution, and a cited synthesis report. |
