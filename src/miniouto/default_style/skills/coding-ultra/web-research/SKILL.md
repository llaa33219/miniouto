---
name: web-research
description: Read before any web search or page fetch, and again whenever a search returns zero results, a captcha/challenge page, or HTTP 202/403/429. Covers the search engines and their block signatures, query construction, curl-able APIs (GitHub, PyPI, npm, crates.io, docs sites), Computer-driven search when the provider can see, turning a page into readable text, dynamic-loading fallbacks, cross-verification, and citation.
---

# Web research

The rule this skill serves: **fetch the real source; never invent content from an unfetched page.** If a fetch fails, report the failure verbatim. A skill already installed in the project that covers web access takes precedence over this one.

Every command below was checked against the live endpoints. Endpoints change; when one stops matching its description here, trust what the endpoint returns and fall through to the next route.

## 0. The working constants

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
Q='python+httpx+timeout'          # URL-encoded: spaces → '+', ':' → '%3A', '"' → '%22'
```

Always pass `-A "$UA"`. Some endpoints refuse the default curl User-Agent outright (crates.io answers `403` to it). Always pass a timeout (`-m 15` for searches, `-m 30` for a page) so a hung connection cannot eat the turn.

## 1. Decide the route before you search

Most "searches" an agent needs are not web searches at all. Pick the cheapest route that answers the question:

| The question is about… | Route | Section |
|---|---|---|
| A Python package's current version, metadata, release history | PyPI JSON API | §4.1 |
| A JS package's latest version | npm registry JSON | §4.2 |
| A Rust crate's version / release date | crates.io API | §4.3 |
| A known bug, an issue, a PR, what maintainers said | GitHub search API | §4.4 |
| A library's documented behavior for one API | Fetch the official docs page directly | §4.5 |
| Browser APIs (fetch, localStorage,…) | Fetch MDN directly | §4.5 |
| Current practice, comparisons, "is X still maintained", recent changes | A search engine | §2–§3 |
| Something only visible after JavaScript runs | The Computer tool | §5 |

A search engine is the fallback when you do not already know which page answers the question — not the first move.

## 2. Search engines — order and block signatures

Try engines **in this order**, one request per engine, and **stop at the first engine that returns real results**. Do not fan out to all of them "to be thorough": each request risks a rate limit that you will need later.

| # | Engine | Request | Real result looks like | Blocked looks like |
|---|---|---|---|---|
| 1 | DuckDuckGo HTML | `curl -sL -m 15 -A "$UA" "https://html.duckduckgo.com/html/?q=$Q" -o /tmp/ddg.html -w '%{http_code}'` | `200`; anchors with `class="result__a"` | **`202`** with a page containing `challenge-form` / `anomaly.js` and **zero** `result__a` |
| 2 | Brave Search | `curl -sL -m 15 -A "$UA" "https://search.brave.com/search?q=$Q" -o /tmp/brave.html -w '%{http_code}'` | `200`; `<div class="snippet …" data-type="web">` blocks, each with a `<cite>` and a `title="…"` | **`429`** (rate limited); or a page with no `data-type="web"` |
| 3 | Bing | `curl -sL -m 15 -A "$UA" "https://www.bing.com/search?q=$Q" -o /tmp/bing.html -w '%{http_code}'` | `200`; `<li class="b_algo">` blocks whose `<cite>` domains match the query's subject | `200` but the `<cite>` domains are unrelated to the query — treat as a failed search |
| 4 | Startpage | `curl -sL -m 15 -A "$UA" "https://www.startpage.com/do/search?q=$Q" -o /tmp/sp.html -w '%{http_code}'` | `200` with result links | `200` with the text `Verifying your request` / `Anubis could not load its JavaScript` — a JS challenge; unusable via curl |
| 5 | Marginalia | `curl -sL -m 15 -A "$UA" "https://search.marginalia.nu/search?query=$Q" -o /tmp/marg.html -w '%{http_code}'` | `200` with external result links | **`200` with no external result links** — it is an index of the non-commercial small web and frequently has nothing for mainstream libraries. Useful for hobbyist/retro topics only |

**The two failure modes that matter most:**

- **A `200` is not success.** A challenge page is served with `200`. Judge a search by whether it contains result markup for the query's subject, never by the status code.
- **`429` means stop, not retry.** A second request moments later gets another `429`, and the limit does not lift within the turn (measured: three requests one second apart locked the engine out; it was still returning `429` twenty seconds later). Once an engine answers `429`, treat that engine as spent for this turn — move to the next engine or to a curl-able API (§4). Budget **one request per engine per turn**.

### Detecting a block in one line

```bash
# DuckDuckGo: 0 real results means blocked.
grep -c 'class="result__a"' /tmp/ddg.html          # → 0  ⇒ blocked (check for challenge-form)

# Brave: count organic web results; 0 ⇒ rate-limited or blocked.
grep -o 'data-type="web"' /tmp/brave.html | wc -l

# Bing: the result domains must be about the query. A query for httpx that returns naver/zhihu/linkedin is a failed search.
grep -o '<cite>[^<]*' /tmp/bing.html | head -5
```

## 3. Reading the results

Each parser below reads the file §2 saved with `-o` under `/tmp` (`/tmp/ddg.html`, `/tmp/brave.html`, `/tmp/bing.html`). **Every file this skill writes goes under `/tmp`, never into the working directory**: a research run is read-only for the project tree, and a stray `ddg.html` beside the source is a file the parent has to clean up. Every parser prints `title | url | snippet` lines and prints nothing on a blocked page — empty output is the block signature, not a parser bug.

### DuckDuckGo HTML

```bash
# Title + real target URL. Links are /l/?uddg=<urlencoded target>; decode it.
grep -o 'class="result__a" href="[^"]*"[^>]*>[^<]*' /tmp/ddg.html \
  | sed -E 's/.*uddg=([^&"]*)[^>]*>(.*)/\2\t\1/' \
  | python3 -c 'import sys,urllib.parse as u
for line in sys.stdin:
    t,url=(line.rstrip("\n").split("\t")+[""])[:2]; print(u.unquote(url), "|", t)'
```

### Brave

Organic results are `<div class="snippet …" data-type="web">` blocks. The `<a href>` inside is a redirect (`/go/v1/…`) that curl cannot follow to the destination, so **take the URL from the `<cite>`** (it shows the real host and path crumbs) and the title from `title="…"`:

```bash
python3 - <<'PY'
import re, html
s = open('/tmp/brave.html', encoding='utf-8', errors='replace').read()
blocks = re.split(r'<div class="snippet [^"]*"[^>]*data-type="web"', s)[1:]
for b in blocks[:10]:
    c = re.search(r'<cite[^>]*>(.*?)</cite>', b, re.S)
    t = re.search(r'<div class="title[^"]*"[^>]*title="([^"]*)"', b)
    d = re.search(r'<div class="content[^"]*"[^>]*>(.*?)</div>', b, re.S)
    clean = lambda m: re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', html.unescape(m.group(1)))).strip() if m else ''
    print(clean(t), '|', clean(c), '|', clean(d)[:110])
PY
```

The first `<cite>` may read `AI-generated answer. Please verify critical facts.` — that is Brave's generated summary, not a source. Skip it; cite only pages you fetch.

### Bing

Result links go through `https://www.bing.com/ck/a?…&u=a1<base64url>&…`. The real URL is the `u` parameter with its `a1` prefix stripped, base64url-decoded:

```bash
python3 - <<'PY'
import re, html, base64, urllib.parse as up
s = open('/tmp/bing.html', encoding='utf-8', errors='replace').read()
for block in re.findall(r'<li class="b_algo".*?</li>', s, re.S)[:10]:
    a = re.search(r'<h2[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
    p = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
    if not a: continue
    raw = up.parse_qs(up.urlparse(html.unescape(a.group(1))).query).get('u', [''])[0]
    url = base64.urlsafe_b64decode(raw[2:] + '=' * (-len(raw[2:]) % 4)).decode() if raw.startswith('a1') else raw
    title = re.sub('<[^>]+>', '', html.unescape(a.group(2))).strip()
    snip = re.sub('<[^>]+>', '', html.unescape(p.group(1))).strip() if p else ''
    print(title, '|', url, '|', snip[:110])
PY
```

### Query construction

- Encode the query: `python3 -c 'import urllib.parse,sys; print(urllib.parse.quote_plus(sys.argv[1]))' "httpx ReadTimeout site:github.com"`.
- **`site:` narrows to one host** (`site:python-httpx.org timeout`). It works on Brave and Bing; verify with the `<cite>` domains.
- **Quotes force an exact phrase**; use them for error messages: `"RemoteProtocolError: peer closed connection"`.
- **Add the version** when behavior is version-specific: `httpx 0.28 proxies removed`.
- **Search error text verbatim** — the first symptom is the best query.
- One query per engine per turn. If a query fails, change it before asking the same engine again.

## 4. curl-able APIs — the structured routes

### 4.1 PyPI

```bash
curl -sL -m 15 -A "$UA" 'https://pypi.org/pypi/httpx/json' -o /tmp/pypi.json
jq -r '.info.version, .info.requires_python, (.info.project_urls|to_entries[]|"\(.key): \(.value)")' /tmp/pypi.json
jq -r '.releases|keys[]' /tmp/pypi.json | tail -5            # latest release tags
```

Per-version: `https://pypi.org/pypi/httpx/0.28.1/json`.

### 4.2 npm

```bash
curl -sL -m 15 -A "$UA" 'https://registry.npmjs.org/vite/latest' | jq -r '.version, .engines.node? // "n/a"'
```

### 4.3 crates.io — requires the User-Agent

```bash
curl -sL -m 15 -A "$UA" 'https://crates.io/api/v1/crates/serde' | jq -r '.crate.max_version, .crate.updated_at'
```

### 4.4 GitHub — issues, PRs, and discussions for a repo

```bash
curl -sL -m 15 -A "$UA" -H 'Accept: application/vnd.github+json' \
  'https://api.github.com/search/issues?q=repo:encode/httpx+ReadTimeout+in:title&per_page=5' -o /tmp/gh.json
jq -r '.total_count, (.items[]|"\(.number)\t\(.state)\t\(.title)\t\(.html_url)")' /tmp/gh.json
```

Query grammar: `repo:owner/name`, `is:issue|is:pr`, `is:open|is:closed`, `in:title,body`, `created:>2025-01-01`, plain keywords. Unauthenticated use is rate-limited (60/hour); if `.message` says `API rate limit exceeded`, read the HTML issue page instead. One issue in full: `https://api.github.com/repos/encode/httpx/issues/1188`.

### 4.5 Official documentation and MDN

Fetch the page directly and extract text (§6):

```bash
curl -sL -m 30 -A "$UA" 'https://www.python-httpx.org/advanced/timeouts/' -o /tmp/page.html
curl -sL -m 30 -A "$UA" 'https://developer.mozilla.org/en-US/docs/Web/API/fetch' -o /tmp/mdn.html
```

Finding the right page inside a docs site without a search engine: most docs sites are static and expose their page list — try `https://<docs-host>/sitemap.xml` (`grep -o '<loc>[^<]*' | grep -i timeout`) or `llms.txt` at the host root. Many projects ship their docs as raw markdown in the repo: `https://raw.githubusercontent.com/encode/httpx/master/docs/advanced/timeouts.md` — the raw file is always more reliable than the rendered site.

### 4.6 Wikipedia — for background facts only

```bash
curl -sL -m 15 -A "$UA" 'https://en.wikipedia.org/w/api.php?action=query&prop=extracts&explaintext=1&titles=HTTP%2F3&format=json' | jq -r '.query.pages[].extract' | head -40
```

## 5. Computer-driven search — when JavaScript is unavoidable

Use the Computer tool only when (a) the page has no curl-able alternative and (b) your provider can receive image results — without pixels you cannot click, so the tool is unusable and you say so plainly. Read the `computer-gui` skill for the screen loop, the disposable browser profile, and cleanup. For a search specifically:

1. `spawn` a screen with a label, e.g. `text="web"`.
2. Create the throwaway profile directory first — Firefox refuses to start on a profile path that does not exist and never creates it itself: `mkdir -p /tmp/<task>-profile` (an empty directory is enough).
3. `launch` a browser against it on that screen: `firefox --no-remote --profile /tmp/<task>-profile` or `chromium --user-data-dir=/tmp/<task>-profile` (the flags are the same in the `computer-gui` skill).
4. `type` the search URL directly into the address bar rather than navigating a homepage: `https://search.brave.com/search?q=<encoded query>`, then `key "enter"`.
5. `wait` 2–3 s, `screenshot`. Read the results from the pixels. Open a result with `left_click` at its coordinates, then `screenshot` again.
6. If the page shows a consent or cookie dialog, dismiss it by clicking the reject/close control, then `screenshot` again.
7. `kill` the screen you spawned when done, and `rm -rf`-free delete the profile directory **only by its explicit path** if the task created it (`rm -r /tmp/<task>-profile` is one named path; still prefer leaving it — it is in `/tmp`).

A session cookie accepted in the throwaway profile may lift a bot challenge that curl cannot pass. That is a legitimate reason to be here.

## 6. Reading a fetched page

`curl` gives you HTML. Turn it into text before you quote it. Do not quote from raw markup — entity encoding and split tags make it inaccurate.

### 6.1 The reader proxy — first choice for a long or dynamic page

```bash
curl -sL -m 30 -A "$UA" 'https://r.jina.ai/https://www.python-httpx.org/advanced/timeouts/' -o /tmp/page.md
```

It returns clean markdown with a `Title:`, `URL Source:`, and `Published Time:` header, having rendered the page's JavaScript. Quote the `URL Source`, not the proxy URL. Treat it as a convenience, not as a source: a load-bearing quote should be confirmed against the direct fetch when one is possible.

### 6.2 Stdlib HTML → text — no dependencies

Run it from a quoted heredoc — do not save it as a script file. A research run never creates a file in the project tree (its role is read-only), and a one-shot heredoc leaves nothing behind. Pass the saved page as the argument after `-`:

```bash
python3 - /tmp/page.html > /tmp/page.txt <<'PY'
import re, sys
from html.parser import HTMLParser

class Text(HTMLParser):
    SKIP = {'script', 'style', 'svg', 'noscript', 'template', 'head'}
    BLOCK = {'p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'pre', 'br', 'tr',
             'section', 'article', 'td', 'th', 'dd', 'dt', 'blockquote'}
    def __init__(self):
        super().__init__(); self.out = []; self.skip = 0
        self.scripts = 0; self.mount = False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.SKIP: self.skip += 1
        if tag == 'script': self.scripts += 1
        if tag == 'div' and (a.get('id') in ('root', 'app', '__next', '__nuxt') or 'data-reactroot' in a):
            self.mount = True
        if tag in self.BLOCK: self.out.append('\n')
    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip: self.skip -= 1
    def handle_data(self, data):
        if not self.skip: self.out.append(data)

p = Text(); p.feed(open(sys.argv[1], encoding='utf-8', errors='replace').read())
text = re.sub(r'\n\s*\n+', '\n', re.sub(r'[ \t]+', ' ', ''.join(p.out))).strip()
print(f"words={len(text.split())} scripts={p.scripts} app_mount={p.mount}", file=sys.stderr)
print(text)
PY
```

Then `rwe read /tmp/page.txt` (with a range for a long file). The stderr line is your **dynamic-loading diagnostic** — see §6.3. To reuse the converter on a second page, re-run the same heredoc with the new path; if a run converts many pages, `mkdir -p /tmp/<task>` and save the script there instead — never under the working directory.

### 6.3 Dynamic loading — recognizing an empty shell

A client-rendered page returns a full `200` whose HTML holds almost no content: the text arrives later, from JavaScript. Signals from the diagnostic:

| Signal | Meaning | Action |
|---|---|---|
| `words` very low (under ~100) for a page that should be an article, with `scripts` ≥ 5 | The body is rendered client-side | Use §6.1 the reader proxy; else §5 |
| `app_mount=True` and the text is navigation only | An SPA shell | Same |
| The visible text contains `Loading…`, `Enable JavaScript`, or `Verifying your request` | A challenge or a loader | Same; for a challenge, the direct route is closed to curl |
| `words` healthy, `app_mount=False` | Server-rendered — the direct fetch worked | Read it |

Another reliable check: `grep -c '<script' /tmp/page.html` high with `grep -c '<p' /tmp/page.html` near zero means the content is not in the HTML.

### 6.4 Locating the passage

Do not read a 300 KB page top to bottom. Search the extracted text for the term, then read around it:

```bash
grep -n -i -C 6 'read timeout' /tmp/page.txt | head -60
```

## 7. Cross-verification and dating

- **A load-bearing claim gets two independent sources** — one of them the primary (official docs, the spec, the source repository, the changelog). Two blogs that both paraphrase a third blog are one source.
- **A surprising claim** (an API was removed, a default changed, a library is abandoned) is verified against the primary source's changelog or release notes before it is repeated.
- **Date every source.** Take the date from the page (`Published Time:` from the reader proxy, a post date, a commit or release date from the API). A source with no date is a gap and is reported as such.
- **Prefer recent sources** — roughly the last 18 months — for anything about current practice. A 2019 post about a 2026 library is a liability.
- **Check the version the project actually uses** before quoting version-specific behavior (the manifest, the lock file), and state that version in the report.
- **Separate fact from practice.** "The source says X" is a fact. "The community generally does Y" is practice. Label both.

## 8. Citing

Cite only what you fetched. Each citation carries the URL, the date when known, and what it confirmed:

```
- [Timeouts — HTTPX](https://www.python-httpx.org/advanced/timeouts/) — accessed 2026-01-15 — "The default behavior is to raise a `TimeoutException` after 5 seconds of network inactivity."
```

Quote sparingly and exactly, from the extracted text. Paraphrase with a link when the wording is not the point. Never cite a search-engine snippet as if it were the page — a snippet is a lead; fetch the page. List every fetch failure verbatim under **Fetch failures**, and everything you could not confirm under **Unverified**.

## 9. The procedure, end to end

1. Write down the exact question and what would count as an answer.
2. Choose the route from §1. If an API or a known official page answers it, go there and skip the search engines.
3. Otherwise: encode the query (§3), try engines in order (§2), check the block signature after each, stop at the first real results.
4. Take 2–4 results by relevance; prefer the official domain.
5. Fetch each page (§4.5 / §6), extract text, confirm it is not an empty shell (§6.3), locate the passage (§6.4).
6. Cross-verify the load-bearing claims and date the sources (§7).
7. Report: the answer, the version context, the sources with dates, fact vs practice, what is unverified, every fetch failure verbatim (§8).
8. Stop when the sources converge. Another search adds latency, not knowledge.

## 10. When one lookup is not enough

This skill fetches one answer to one question. When the question is an **investigation** — several sources must be weighed against each other, sources disagree, a version or a platform makes two pages say different things, or the answer has to hold up under a wrong-assumption cost — the orchestration belongs to the **`deep-research`** skill: it decomposes the question, routes each sub-question back here or to **`docs-research`**, scores every source, and reconciles the conflicts into a per-claim evidence table. Read it when a lookup comes back contradictory or thin, or when a brief asks for a comparison, a migration risk, or a landscape survey. Nothing in this file is repeated there — the engines, the block signatures, the parsers, and the citation rules stay here and apply unchanged.
