---
name: web-research
description: Read this when doing web search or any external research — before the first search query, when choosing a search engine, when a search returns a bot challenge or an empty page, when a result page needs JavaScript to render, and before citing any URL. Covers multi-engine search (DuckDuckGo, Bing, Brave, Startpage, Marginalia), site-restricted and API search, when to switch to the Computer tool, fetching pages with curl, dynamic-page fallbacks, cross-verification, and citation. A search is finished only when the results have been read.
---

# Web research

**A search is finished only when the results have been read.** A list of titles and URLs is not a finding; an unfetched page is not a source. The unit of work is: question → query → engine → result list → fetched pages → cross-check → cited statement. Stop anywhere earlier and you have nothing to report.

Never invent content from an unfetched page, and surface fetch failures verbatim. A skill covering web access takes precedence over raw `curl`. If a listed skill covers the source you need (a vendor's docs, a package's reference), read and follow it instead of searching.

All commands run through Bash. Set a User-Agent once per command — most engines return a challenge or a stripped page to the default `curl` agent:

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
```

## 1. Procedure

```
1. Design the query      → what fact, in what terms, with which constraints
2. Choose the route      → API / site search / general engine / Computer
3. Run the search        → one engine first; extract title + URL per result
4. Judge the response    → results, or challenge / empty / rate-limited?
5. Fetch                 → curl the pages that actually answer the question
6. Handle dynamic pages  → curl got a shell? → Computer, an alternate source, or a cache
7. Cross-verify          → a load-bearing fact needs two independent sources
8. Report                → cite URL + what it says; say what you could not verify
```

## 2. Design the query

1. **Name the fact.** Write down the one sentence you need to confirm: "Python 3.12 removed `distutils`", "flag X defaults to off".
2. **Pick 3–6 discriminating terms.** Error messages are the best queries: quote them verbatim. For an API question, the exact identifier (`asyncio.TaskGroup`) beats a paraphrase.
3. **Add constraints, not filler.**
   - Exact phrase: `"No module named 'distutils'"`.
   - Site: `site:docs.python.org`, `site:github.com/owner/repo`.
   - Version: `python 3.12`, `react 18`.
   - Exclude noise: `-w3schools -tutorial`.
   - File type for primary sources: `filetype:pdf`.
4. **URL-encode** before sending: spaces → `+`, quotes → `%22`, colons stay literal in a query string. In Python: `urllib.parse.urlencode({"q": q})`. By hand: `q=site%3Adocs.python.org+TaskGroup`.
5. **Prepare the fallbacks up front.** If the first query misses, the second uses a *different* vocabulary: a synonym, the error text, the project's own name for the thing. Do not re-send the same words to a second engine and call it a second attempt.

```bash
Q=$(python3 -c 'import urllib.parse,sys; print(urllib.parse.urlencode({"q": sys.argv[1]}))' 'site:docs.python.org TaskGroup')
curl -sL -A "$UA" "https://www.bing.com/search?$Q"
```

## 3. Choose the route

| You need | Route | Why |
|---|---|---|
| A repo, an issue, a code path on GitHub | GitHub API (§4.3) | Structured JSON, no HTML scraping, no challenge |
| A Stack Overflow answer with votes | Stack Exchange API (§4.3) | JSON, sorted by votes or relevance |
| An arXiv paper, a Wikipedia article | Their own APIs (§4.3) | Primary source, no engine in between |
| The content of one known site | Site search: `site:` operator, or the site's own search / `sitemap.xml` / `/search?q=` | Fewer irrelevant hits; skips the ranking layer |
| Anything broad, current, or unknown-origin | General engine (§4.1) | Coverage |
| The page needs JavaScript, a login, or a click to show the content | Computer tool (§6) | The only route that executes the page |

Prefer the most specific route. An API or a site search answers most library and tool questions without touching a general engine.

## 4. Search

### 4.1 General engines — HTML endpoints

Try engines in this order. Move to the next when one returns a challenge, nothing, or irrelevant hits.

**Pace your queries.** One request per engine per query, and no more than about one general-engine request every few seconds. Engines do not always announce a throttle: past a burst, Bing has been observed to answer `200 OK` with ten results that have nothing to do with the query, and DuckDuckGo answers `202` with a bot-challenge page. Both look like success to a script that only checks the status code — which is why §4.5 judges the *content*, never the status alone.

**DuckDuckGo HTML** — needs no JavaScript, the default first try:

```bash
curl -sL 'https://html.duckduckgo.com/html/?q=URL_ENCODED_QUERY' -A 'Mozilla/5.0'
```

The result link class is `result__a`; DDG wraps the destination in a redirect whose real URL is the `uddg` parameter, URL-decoded. **This endpoint serves a bot challenge (`202`, body containing `anomaly`) to many hosts and datacenter IPs** — when that happens, do not retry it with different headers; move to Bing.

**Bing** — two forms; the RSS one is the easiest to parse:

```bash
# RSS: <item><title>…</title><link>…</link><description>…</description></item>
curl -sL -A "$UA" 'https://www.bing.com/search?q=URL_ENCODED_QUERY&format=rss'
# HTML: one <li class="b_algo"> per result
curl -sL -A "$UA" 'https://www.bing.com/search?q=URL_ENCODED_QUERY'
```

Bing HTML wraps each destination in a tracking redirect `https://www.bing.com/ck/a?...&u=a1<base64url>&...`. Decode the original URL from the `u` parameter: strip the `a1` prefix, base64url-decode the rest (pad with `=` to a multiple of 4).

**Brave Search** — independent index, good for technical content:

```bash
curl -sL -A "$UA" 'https://search.brave.com/search?q=URL_ENCODED_QUERY&source=web'
```

Save the page to a file and confirm the result markup before writing an extractor: a result block is a `div` whose class starts with `snippet`, and the destination is its `<cite>` element. Brave rate-limits scripted queries hard (HTTP `429` with a captcha page, often on the very first request from a server IP) — treat it as a bonus engine, never as the plan.

**Startpage** — Google results through a privacy proxy:

```bash
curl -sL -A "$UA" 'https://www.startpage.com/do/search?q=URL_ENCODED_QUERY'
```

**Marginalia** — a small non-commercial index, strong for personal sites, blogs, and older technical writing that mainstream engines bury:

```bash
curl -sL -A "$UA" 'https://search.marginalia.nu/search?query=URL_ENCODED_QUERY'
```

Send queries one at a time, with a pause between engines. Bursts are what trigger challenges.

### 4.2 Extract results

Count and list before fetching. A reusable extractor for the Bing HTML route:

```bash
curl -sL -A "$UA" "https://www.bing.com/search?$Q" | python3 -c '
import re, sys, html, base64
h = sys.stdin.read()
def unwrap(u):
    u = html.unescape(u)
    m = re.search(r"[?&]u=a1([A-Za-z0-9_-]+)", u)
    if not m:
        return u
    s = m.group(1); s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s).decode("utf-8", "replace")
rows = re.findall(r"<li class=\"b_algo\".*?<h2[^>]*><a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", h, re.S)
print(f"{len(rows)} results")
for href, title in rows:
    print("-", re.sub(r"<[^>]+>", "", html.unescape(title)).strip(), "|", unwrap(href))
'
```

For DDG: `grep -o 'class="result__a"[^>]*>[^<]*'` for titles and `grep -o 'uddg=[^&"]*'` for targets. For an engine you have not parsed before, save the page to a file first and inspect it (`grep -c 'http' page.html`, then look at one result's markup) before writing the pattern. **After extracting, read the first result's title: if it is not about the query, the page is a throttle or challenge response dressed as a success status — discard it (§4.5).**

### 4.3 curl-able APIs and site search

```bash
# GitHub: repositories, issues, releases. Unauthenticated limits: 60 requests/hour for
# the core API, 10 per minute for `search`. Check what is left before a burst:
#   curl -sL https://api.github.com/rate_limit
curl -sL -A "$UA" 'https://api.github.com/search/repositories?q=asyncio+language:python&per_page=5'
curl -sL -A "$UA" 'https://api.github.com/repos/owner/repo/issues/123'

# Stack Exchange: answers sorted by votes or relevance
curl -sL --compressed 'https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=votes&q=asyncio&site=stackoverflow'   # gzip; the response also reports the daily quota (`quota_max`)

# Wikipedia and arXiv: primary sources
curl -sL 'https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=asyncio&format=json'
curl -sL 'https://arxiv.org/abs/1706.03762'

# One site, through an engine
curl -sL 'https://html.duckduckgo.com/html/?q=site%3Adocs.python.org+TaskGroup' -A 'Mozilla/5.0'

# A site's own index
curl -sL -A "$UA" 'https://docs.python.org/sitemap.xml'   # docs.python.org; a wrong path returns 404
```

Gzip-compressed responses (Stack Exchange always, others by negotiation) read as garbage without `--compressed`. Add it whenever the body is not readable text.

### 4.4 Search with the Computer tool

The Computer tool is required when any of these hold — plain `curl` cannot do the job:

- The result page is rendered by JavaScript: `curl` returns a shell with no result markup and the page's `<script>` tags carry the data.
- The site demands a login, a cookie banner, or a click before showing content.
- The content is behind an interactive widget (a filter, a tab, an expandable section).
- You need to see the page — a screenshot of a chart, a UI state, an error dialog.

Read the `computer-gui` skill before the first Computer action. The loop is `spawn` → `launch "<browser> <url>"` → `screenshot` → act → `screenshot`. Use the browser's address bar or the site's own search box for the query; read results from the screenshot; then fetch each chosen page again with `curl` when it is static, to get clean text for quoting.

### 4.5 Judge the response — before extracting

Check the status, the body, and **the first result's title**. The status code alone proves nothing: this host's measurements returned a DDG bot challenge as `202`, a Startpage block page as `200` (~20 KB, zero result links), and — after too many rapid calls — Bing pages as `200` with either zero results or ten results unrelated to the query.

| Signal | Meaning | Action |
|---|---|---|
| `202` / `403` / `429`, or a body containing `anomaly`, `challenge`, `captcha`, `Too many requests` | Bot challenge or rate limit (a challenge can arrive as `202`) | Do not retry the same engine now, and not with other headers. Go to the next engine, or the API route. |
| `200` but zero external result links — even with a normal-size body (a block page served with a success status can be ~20 KB) | Interstitial or block page | Treat as blocked. Next engine. |
| `200`, full page, but `0 results` after extraction, right after other queries to the same engine | **Likely a soft throttle**, not an empty index | Stop using that engine for this task. Change engine or route; redesign the query only if a fresh engine also returns nothing. |
| `200`, full page, but `0 results` on the first query to that engine | Query too narrow, or the engine has nothing | Re-design the query (§2, step 5). If the second phrasing also yields nothing, switch route. |
| `200` with results that are **unrelated** to the query — a different language or topic entirely | A throttle response dressed as success; the query was ignored | Discard the page. Do not re-send the same words: change engine or route. |
| `200` with results that are on the same subject but miss the point | Wrong vocabulary | Add the exact identifier or the error text; add `site:`. |
| `200` with results on topic | Success | Extract and rank (§4.6). |

A challenge on one engine says nothing about the others — their indexes and defenses are independent.

### 4.6 Rank before fetching

You will not read twenty pages. Rank by, in order:

1. **Primary source** — official docs, the repository, the specification, the vendor's changelog, the paper. Beats any tutorial.
2. **Recency** — for anything version-sensitive (an API, a price, a release), the date must cover the version in question. A 2019 answer about a 2024 API is a trap.
3. **Specificity** — the title or snippet contains your exact identifier or error text.
4. **Independence** — two pages that matter are better than two copies of one page. Syndicated copies of the same article count once.

Fetch the top 2–4. Fetch a second source for every load-bearing claim (§7).

## 5. Fetch

```bash
curl -sL 'URL' -A "$UA" -o /tmp/page.html -w '%{http_code} %{size_download} %{content_type}\n'
```

- `-L` follows redirects; `-w` prints the facts you need for §4.5 before you read a byte of the body.
- Save to a file, then read with `rwe read` / `grep`. Fetching into the terminal floods the context with markup.
- For an HTML page, strip to text before reading it:

```bash
python3 - <<'PY'
import re, html
raw = open("/tmp/page.html", encoding="utf-8", errors="replace").read()
raw = re.sub(r"(?is)<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", raw)
text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw))
print(re.sub(r"[ \t]{2,}|\n\s*\n+", "\n", text).strip()[:6000])
PY
```

- Search inside the page for the fact rather than reading it whole: `grep -n -i -C2 'TaskGroup' /tmp/page.html`.
- **Read the passage that answers the question, in the fetched text.** Then quote it. A page you saved but did not read is an unfetched page.
- PDF: `pdftotext file.pdf - | grep -n -C2 'term'` (if `pdftotext` is installed); otherwise note that the PDF could not be read.
- If the fetch fails (non-2xx after redirects, empty body, timeout), say so verbatim and move to the next ranked result.

## 6. Dynamic pages — when curl is not enough

Signs: the body is a few KB of `<div id="root"></div>` plus `<script src="…">`; your extractor finds zero results where the browser shows ten; the text you need is absent from a page whose title is right.

Work down this ladder:

1. **Find the data endpoint.** Open the page's script tags or network paths; many SPAs load JSON from an endpoint such as `/api/v1/search?q=…` that `curl` can call directly. Check the page source for `fetch(` or `/api/`.
2. **Use an alternate static source.** The project's README on GitHub (`https://raw.githubusercontent.com/owner/repo/main/README.md`), the docs mirror, the package index, the paper's abstract page, the Wikipedia API. Most facts on a JS-heavy site exist in a static form elsewhere.
3. **Use a cache or reader.** `https://r.jina.ai/URL` returns a page as text; archive caches (`https://web.archive.org/web/2/URL`) hold the rendered HTML of past captures. A cache is a copy — cite the original URL and state the cache was used.
4. **Switch to the Computer tool.** Launch the browser, open the URL, `screenshot`, scroll to the content, read it from the screen. Read the `computer-gui` skill first.
5. **Report the gap.** If none of the above reaches the content, the fact is **not verified** — say exactly what blocked you. Do not fill it from memory.

## 7. Cross-verify

- **What must be cross-checked:** anything the work depends on — an API signature, a default value, a version boundary, a price, a date, a security claim.
- **What need not be:** background and definitions from one authoritative primary source (official docs for the library's own API).
- **Two independent sources** means two origins: the official docs plus the repository, or the changelog plus the issue thread. The same article on two aggregators is one source.
- **When sources disagree:** prefer the primary over the secondary, the newer over the older *for the version in question*, and the one that quotes the source artifact (the commit, the spec line). State the disagreement in the report with both citations.
- **Stop when the sources agree.** Another pass adds latency, not knowledge.

This skill answers one question with fetched pages. When the question outgrows that — comparing tools or architectures, a multi-version migration, sources that stay in conflict after this ladder, a high-blast-radius decision — the triage, decomposition, source-tier scoring, and evidence-cited synthesis are in the `deep-research` skill; read it there rather than stretching a single lookup. Deep research uses this skill for every search and fetch.

## 8. Cite and report

Every external claim in the report carries its source:

```
- asyncio.TaskGroup was added in Python 3.11 — https://docs.python.org/3/library/asyncio-task.html ("Added in version 3.11")
- DDG HTML returned HTTP 202 with a bot-challenge page from this host; results came from Bing instead.
- Not verified: the Brave Search index was unreachable (HTTP 429); no second source was read for the pricing claim.
```

- Cite the URL you actually fetched, plus the phrase or line that supports the claim.
- Say which engine or route produced the results, and name any engine that blocked you.
- List what you could not verify under "Not verified", with the reason.
- Never present a page title or a search snippet as if you had read the page. A snippet is a lead; the fetched passage is the evidence.
