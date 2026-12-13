---
name: web-research
description: Read this before any web search or external research. Covers multi-engine search (DuckDuckGo HTML, Brave, Marginalia, Bing), site-restricted search, site JSON APIs over scraping, search through the Computer tool, fetching a page, handling JavaScript-only pages, cross-verifying, and citing. A search is not finished until the result pages have actually been read.
---

# Web research

Search is a two-stage job: find candidate URLs, then READ them. A result list is a
lead, never a source. Do not report anything as found until you have fetched the
page and seen the sentence that supports it.

Never recall web content from memory. Everything below runs through Bash.

## 0. Decide the route first

| You need | Route |
|---|---|
| What a library/API/docs page says | Fetch the known URL directly — skip search (§4) |
| A specific package's released versions | Its registry JSON (§3.4) |
| One site's content (docs, a repo, a Q&A site) | `site:` search or that site's own API (§3) |
| An error message or exact phrase | Quoted-phrase search on 2+ engines (§2) |
| Non-English content, a niche blog, an old page | Marginalia plus one general engine |
| A page that only renders with JavaScript | Reader proxy, then Computer (§5) |

## 1. Encode the query

Never paste a raw query into a URL. Encode it first:

```bash
Q=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote_plus(sys.argv[1]))" 'asyncio task group')
```

`quote_plus` turns spaces into `+`. Keep quotes inside the query for exact phrases:

```bash
Q=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote_plus(sys.argv[1]))" '"TaskGroup" "ExceptionGroup"')
```

Set one user agent for every request — the default curl UA is challenged or
blocked by most engines:

```bash
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
```

Add `-H 'Accept-Language: en-US,en;q=0.9'` when the engine's UI locale must not
follow the host locale; results and titles are otherwise localised.

Always write to a file, then parse. Piping a 300 KB page into the tool output
gets truncated at 30 KB and you lose the results at the bottom.

```bash
curl -sL -o /tmp/search.html -w '%{http_code} %{size_download}\n' "URL" -A "$UA"
```

**Each Bash call is a fresh shell: `$Q` and `$UA` do not survive it.** Put the
encoding, the user agent and the request in ONE Bash call (the code blocks below
are written separately for readability — concatenate them), or the engine
receives an empty query and answers with its bare search form.

## 2. Search engines — in fallback order

An engine is **blocked** when the status is not 200, or when the page yields zero
results — `429` means the engine is rate-limiting this host, not that the query is
wrong. Blocked pages still return HTTP 200 with a captcha or interstitial, so
the zero-result count is the real test. Move to the next engine; do not retry the
same one with a different user agent more than once, and do not loop back to an
engine that returned 429 inside the same task.

### 2.1 DuckDuckGo HTML — first choice

No JavaScript, the most stable markup.

```bash
curl -sL -o /tmp/ddg.html -w '%{http_code} %{size_download}\n' \
  "https://html.duckduckgo.com/html/?q=$Q" -A "$UA"
```

```bash
python3 - <<'PY'
import html, re, urllib.parse
page = open('/tmp/ddg.html', encoding='utf-8', errors='replace').read()
pat = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
for href, title in pat.findall(page):
    url = html.unescape(href)
    m = re.search(r'uddg=([^&]+)', url)          # real target rides in uddg=
    if m:
        url = urllib.parse.unquote(m.group(1))
    print(re.sub(r'<[^>]+>', '', html.unescape(title)).strip(), '|', url)
PY
```

Snippets sit in `<a class="result__snippet">`. **Blocked shape**: HTTP 202, about
15 KB, `grep -c result__a` prints 0, and the page contains
`challenge-form` / `anomaly.js` / "bots use DuckDuckGo". This is a bot
challenge — go to the next engine.

### 2.2 Brave Search — second choice

Server-rendered, direct result URLs, useful for developer queries. Titles are in
a `title=` attribute; the real URL is in the `<cite>`.

```bash
curl -sL -o /tmp/brave.html -w '%{http_code} %{size_download}\n' \
  "https://search.brave.com/search?q=$Q&source=web" -A "$UA" -H 'Accept-Language: en-US,en;q=0.9'
```

```bash
python3 - <<'PY'
import html, re
page = open('/tmp/brave.html', encoding='utf-8', errors='replace').read()
blocks = re.split(r'<div class="snippet svelte[^"]*" data-pos="\d+" data-type="web"', page)[1:]
clean = lambda x: re.sub(r'\s+', ' ', re.sub(r'<[^>]+>|<!--.*?-->', '', html.unescape(x))).strip()
for blk in blocks:
    t = re.search(r'<div class="title search-snippet-title[^"]*"[^>]*title="([^"]*)"', blk)
    c = re.search(r'<cite class="snippet-url[^"]*">(.*?)</cite>', blk, re.S)
    s = re.search(r'<div class="content desktop-default-regular[^"]*"[^>]*>(.*?)</div>', blk, re.S)
    print(html.unescape(t.group(1)) if t else '?', '|', clean(c.group(1)).replace(' › ', '/') if c else '?')
    if s:
        print('   ', clean(s.group(1))[:160])
PY
```

Take the URL from the `<cite>`, NOT from the anchor's `href`: result anchors point at
`/go/v1/<token>` redirect links that need JavaScript to resolve. The cite is
`host › path › segments`; join with `/`. A cite that ends without a path is a
host root — confirm it before citing.

### 2.3 Marginalia — niche, non-commercial, and text-only pages

Its index favours independent blogs and documentation. Use the OLD interface:
it is plain HTML, the new one needs JavaScript and shows a bot wall. It
rate-limits by query rate: a **"Wait For A Moment"** page (`<title>Error</title>`,
about 1 KB, zero `card search-result` sections) means you queried too fast —
wait a few seconds and retry ONCE, then move on. Do not follow the countdown
link on that page: it returns the same interstitial.

```bash
curl -sL -o /tmp/marg.html -w '%{http_code} %{size_download}\n' \
  "https://old-search.marginalia.nu/search?query=$Q" -A "$UA"
```

```bash
python3 - <<'PY'
import html, re
page = open('/tmp/marg.html', encoding='utf-8', errors='replace').read()
clean = lambda x: re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', html.unescape(x))).strip()
for sec in re.findall(r'<section[^>]*class="card search-result"[^>]*>(.*?)</section>', page, re.S):
    h = re.search(r'<h2>\s*<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', sec, re.S)
    d = re.search(r'<p class="description">(.*?)</p>', sec, re.S)
    if h:
        print(clean(h.group(2))[:90], '|', html.unescape(h.group(1)))
        if d:
            print('   ', clean(d.group(1))[:160])
PY
```

Its syntax is keyword-based: terms are matched in proximity, `-term` excludes,
`"term"` forces the exact word. It is weak on brand names and very recent pages.

### 2.4 Bing — last resort, and verify it answered YOUR query

```bash
curl -sL -o /tmp/bing.html -w '%{http_code} %{size_download}\n' \
  "https://www.bing.com/search?q=$Q" -A "$UA" -H 'Accept-Language: en-US,en;q=0.9'
```

```bash
python3 - <<'PY'
import base64, html, re
page = open('/tmp/bing.html', encoding='utf-8', errors='replace').read()
seen = set()
for m in re.finditer(r'<h2><a [^>]*href="([^"]+)"[^>]*>(.*?)</a></h2>', page):
    href = html.unescape(m.group(1))
    u = re.search(r'[?&]u=a1([^&]+)', href)       # target is base64 in u=a1...
    if not u:
        continue
    s = u.group(1)
    url = base64.urlsafe_b64decode(s + '=' * (-len(s) % 4)).decode('utf-8', 'replace')
    if url not in seen:
        seen.add(url)
        print(url, '|', html.unescape(re.sub(r'<[^>]+>', '', m.group(2)))[:80])
PY
```

Bing is known to return results for a DIFFERENT query than the one sent — read
the first three titles and check they match the subject. If they do not, treat
the engine as failed and say so; do not cite its results.

### 2.5 Engines that do not work from curl

Do not spend turns on these. Startpage returns an empty shell that needs
JavaScript; Mojeek answers with a captcha page; Google is not scripted here.
When every curl-able engine is blocked, go to §2.6.

### 2.6 Search with the Computer tool

Use it when the engines above are all blocked, or when a login or a human-only
check is required. It needs a vision-capable provider — without image results
you cannot drive a browser. Launch the browser against a throwaway profile
directory that you CREATE FIRST, never the user's own:

```bash
mkdir -p /tmp/<task>-profile
```

Then open a search URL in the virtual display, and read the results from the
screenshots. Record each result's URL and title as text before you leave the
page. Close translation banners and privacy notices — they cover the first
results. This style ships no `computer-gui` skill, so the screen loop is just
these steps: one action, then a `screenshot` to confirm it landed; take the click
coordinate from the latest screenshot only; and when done, `kill` the screen you
spawned and remove the profile by its one explicit path.

## 3. Site-restricted and structured search

### 3.1 `site:` on a general engine

```bash
Q=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote_plus(sys.argv[1]))" 'site:docs.astral.sh uv lock --upgrade-package')
```

Use it for one domain's docs. Results from outside the domain mean the operator
was ignored — fall back to the site's own search.

### 3.2 A site's own search page

Most documentation sites and wikis have a plain search URL, e.g.
`https://docs.python.org/3/search.html?q=<terms>`, `https://github.com/<owner>/<repo>/issues?q=<terms>`.
Fetch it with §4 and read the result links.

### 3.3 Prefer a JSON API over scraping

When the site has an API, the API is the source: it is stable, paginated, and
complete, while the HTML changes without notice. Send a descriptive User-Agent.

```bash
# Wikipedia search
curl -s 'https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=asyncio&format=json&srlimit=5' -A 'miniouto-research/0'
# Stack Overflow / Stack Exchange: search, then answers by id
curl -s --compressed 'https://api.stackexchange.com/2.3/search/advanced?order=desc&sort=relevance&q=asyncio&site=stackoverflow&pagesize=5' -A 'miniouto-research/0'
curl -s --compressed 'https://api.stackexchange.com/2.3/questions/34499400/answers?site=stackoverflow&filter=withbody' -A 'miniouto-research/0'
# Hacker News (titles, urls, comment threads)
curl -s 'https://hn.algolia.com/api/v1/search?query=asyncio&hitsPerPage=5'
# GitHub issues and repositories (unauthenticated: 10 searches/minute)
curl -s 'https://api.github.com/search/issues?q=repo:astral-sh/uv+lock+upgrade+in:title&per_page=5' -A 'miniouto-research'
# arXiv papers
curl -sL 'https://export.arxiv.org/api/query?search_query=all:asyncio&max_results=5'
# MDN docs as raw markdown, without the page chrome
curl -sL 'https://raw.githubusercontent.com/mdn/content/main/files/en-us/web/javascript/reference/global_objects/promise/index.md'
```

Parse with `python3 -c "import json,sys; ..."` — never eyeball raw JSON. For
Atom/XML (arXiv) strip tags with a regex over `<entry>` blocks.

### 3.4 Package registries

For versions, release dates and deprecation — do not search, read the registry:

```bash
curl -s https://pypi.org/pypi/httpx/json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['info']['version'])"
curl -s 'https://registry.npmjs.org/-/v1/search?text=<name>&size=5'
```

## 4. Fetch and read a page

```bash
curl -sL -o /tmp/page.html -w '%{http_code} %{size_download}\n' 'https://docs.python.org/3/library/asyncio-task.html' -A "$UA"
```

Read the status before the body:

| Result | Meaning | Next step |
|---|---|---|
| 200, size matches the real page | Fetched | Extract (below) |
| 200, very small (a few KB) | Interstitial or app shell | §5 |
| 403 / 429 | Bot block or rate limit | Reader proxy (§4.1), then Computer (§2.6) |
| 404 | Wrong URL | Search again; never guess the content |
| 301/302 chain | Moved | `-L` already followed it — check the final URL is the one you meant |

Strip to text and look for the passage you need — do not dump the whole page
into the context:

```bash
python3 - <<'PY'
import html, re
page = open('/tmp/page.html', encoding='utf-8', errors='replace').read()
body = re.search(r'<main[^>]*>(.*?)</main>', page, re.S)
body = body.group(1) if body else page
body = re.sub(r'<(script|style|nav|footer|header)\b.*?</\1>', '', body, flags=re.S | re.I)
text = re.sub(r'[ \t]+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', body)))
text = re.sub(r'\n\s*\n+', '\n', text)
i = text.find('Task groups combine')       # the phrase you are looking for
print(len(text), 'chars'); print(text[max(0, i - 300):i + 500] if i >= 0 else 'PHRASE NOT ON PAGE')
PY
```

`PHRASE NOT ON PAGE` is a real answer: the page does not support the claim.
Do not paraphrase around it — find another source or report it as unverified.

### 4.1 A reader proxy for text

`https://r.jina.ai/<url>` returns any public page as markdown, with the chrome
removed. It also renders JavaScript and passes most bot blocks. It is a third
party: do not send it URLs that carry tokens, session ids or private data.

```bash
curl -sL -o /tmp/page.md -w '%{http_code} %{size_download}\n' "https://r.jina.ai/https://docs.python.org/3/library/asyncio.html" -A "$UA"
```

Add `-H 'Accept: application/json'` to also get the title, description and final
URL as JSON — use it to confirm a redirect landed where you expected.

## 5. JavaScript-only and dynamic pages

Detect it: `curl` returns 200 with a few KB of text, the body holds an app root
(`id="app"`, `id="root"`, `__sveltekit`, `window.__DATA__`), and the content you
expect is absent. Do NOT conclude the page is empty.

In order:

1. Look for a JSON endpoint the page itself calls (docs sites often have a
   `/search.json`, an `llms.txt`, or a `/api/` route) — fetch that.
2. Try `https://r.jina.ai/<url>` (§4.1) — it executes JavaScript.
3. Use the Computer tool (§2.6): open the page in the virtual browser, wait
   1–2 s, screenshot, scroll (the pointer must be over the page body — over a
   nested panel the wheel is swallowed), screenshot again, and read the text
   from the screenshots.

Record only what you can see in a screenshot. Never fill the rest in from
memory.

## 6. Cross-verify

A claim from one page is a claim. Before it goes in the answer:

1. **Two independent sources** for anything consequential (a version number, a
   breaking change, a security issue, a price). "Independent" means not two
   pages copying each other — prefer the primary source plus one other.
2. **Primary beats secondary**: official docs, the repository, the changelog,
   the package registry, the standard, over a blog or a tutorial.
3. **Check the date.** A page can describe an old version. Compare its date
   with the current release (§3.4). A tutorial from before the API changed is
   not wrong — it is about a different version.
4. **Conflicting sources**: state both, name which is more recent or more
   primary, and say that the conflict exists. Do not silently pick one.

## 7. Cite

Every external fact gets its URL, and only URLs you actually fetched:

```
`uv lock --upgrade-package <package>` upgrades one package while keeping the
others locked (https://docs.astral.sh/uv/concepts/projects/sync/, "Locking and syncing").
```

Quote the short passage that supports the claim when the wording matters.
Mark anything you could not fetch as **not verified**, with what blocked it
(403, captcha, JavaScript only). Never present a search-result snippet as if
the page had been read: the snippet is what the engine chose to show, and it
may be stale or truncated.
