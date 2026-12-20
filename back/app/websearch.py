"""Web search + page reading for the agent, without an API key and without handing raw HTML to the model.

Ideas taken from KIIS `reweb` (HTML cleaning, URL normalization, metadata extraction) adapted into two tools:
- `web_search(query)`: Bing's HTML results page (no key), parsed into title / url / snippet; falls back to DuckDuckGo
  HTML and then Wikipedia's search API when one is unreachable or answers with a bot check. Results are cached briefly in memory.
- `web_fetch(url)`: fetches a page with the existing SSRF guard, then turns it into readable text the way reweb's
  cleaner does: drop noise tags (script/style/nav/footer/...), keep only semantic attributes (href, src, alt, lang),
  flatten empty wrappers, turn MathML into inline LaTeX, extract title/description/date/author metadata, clean tracking
  parameters from links, and keep links as [text](url) so the model can follow them. The result is far smaller than
  raw HTML, so the model reads pages instead of shelling out to curl/grep.
"""
import asyncio
import base64
import html as html_lib
import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import (
    parse_qs,
    quote_plus,
    unquote,
    urlencode,
    urljoin,
    urlparse,
    urlunparse,
)

import httpx

SEARCH_CACHE_TTL = 600
SEARCH_CACHE_MAX = 128
_cache: dict[str, tuple[float, list[dict]]] = {}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;en;q=0.8",
}

# ---------------------------------------------------------------- URL helpers (from reweb url_utils)
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid", "gclid", "mc_cid", "mc_eid",
    "msclkid", "ref", "source", "si", "s", "_ga", "_gl", "_hsenc", "_hsmi", "yclid", "igshid", "ncid",
}
_TEXT_FRAGMENT = re.compile(r"#:~:text=.*$")


def normalize_url(url: str) -> str:
    p = urlparse(url)
    path = p.path.rstrip("/") or "/"
    params = parse_qs(p.query, keep_blank_values=False)
    filtered = {k: sorted(v) for k, v in params.items() if k.lower() not in TRACKING_PARAMS}
    query = urlencode(sorted(filtered.items()), doseq=True) if filtered else ""
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", query, ""))


def _clean_href(href: str, base: str) -> str:
    href = _TEXT_FRAGMENT.sub("", href.strip())
    if not href or href.startswith(("#", "javascript:", "mailto:", "data:")):
        return ""
    try:
        full = urljoin(base, href)
        return normalize_url(full)
    except ValueError:
        return ""


# ---------------------------------------------------------------- SSRF guard (shared with web_fetch)
async def check_host(url: str) -> None:
    """Raises ValueError for non-http(s) URLs or hosts resolving to private/internal addresses."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("only http(s) URLs are allowed")
    infos = await asyncio.get_running_loop().getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM)
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("blocked: URL resolves to a private/internal address")


# ---------------------------------------------------------------- DuckDuckGo HTML endpoint
class _DDGParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[dict] = []
        self._cur: dict | None = None
        self._field: str | None = None
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")
        if tag == "a" and "result__a" in cls and "result__url" not in cls:
            self._finish()
            self._cur = {"title": "", "url": a.get("href", ""), "snippet": ""}
            self._field = "title"
        elif self._cur is not None and tag in ("a", "div") and "result__snippet" in cls:
            self._field = "snippet"
        elif self._cur is not None and self._field:
            self._depth += 1

    def handle_endtag(self, tag):
        if self._field and self._depth > 0:
            self._depth -= 1
            if self._depth == 0:
                self._field = None
        elif tag == "a" and self._field == "title":
            self._field = None

    def handle_data(self, data):
        if self._cur is not None and self._field:
            self._cur[self._field] += data

    def _finish(self):
        if self._cur and self._cur["title"].strip():
            self.results.append(self._cur)
        self._cur = None

    def close(self):
        super().close()
        self._finish()


def _ddg_target(href: str) -> str:
    """DuckDuckGo wraps results as //duckduckgo.com/l/?uddg=<encoded>; unwrap it."""
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    u = urlparse(href)
    if u.netloc.endswith("duckduckgo.com") and u.path.startswith("/l/"):
        target = parse_qs(u.query).get("uddg", [""])[0]
        return unquote(target)
    return href


class _BingParser(HTMLParser):
    """Parses <li class="b_algo"> result blocks: title (h2 a), url (h2 a href, ck/a u= decoded) and snippet (b_caption p)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results: list[dict] = []
        self._cur: dict | None = None
        self._li_depth = 0
        self._in_h2 = False
        self._h2_text = ""
        self._in_snippet = False
        self._snippet_tag = ""
        self._tag_depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "li" and "b_algo" in cls and self._cur is None:
            self._cur = {"title": "", "url": "", "snippet": ""}
            self._li_depth = 1
            return
        if self._cur is None:
            return
        if tag == "li":
            self._li_depth += 1
        if tag == "h2" and not self._cur["title"] and not self._in_snippet:
            self._in_h2, self._h2_text = True, ""
        elif self._in_h2 and tag == "a" and not self._cur["url"] and a.get("href"):
            self._cur["url"] = _bing_target(a["href"])
        if tag == "p" and not self._in_snippet and not self._cur["snippet"]:
            self._in_snippet, self._snippet_tag, self._tag_depth = True, tag, 1
        elif self._in_snippet and tag not in VOID:
            self._tag_depth += 1

    def handle_endtag(self, tag):
        if self._cur is None:
            return
        if self._in_snippet:
            if tag not in VOID:
                self._tag_depth -= 1
                if self._tag_depth <= 0:
                    self._in_snippet = False
        if tag == "h2" and self._in_h2:
            self._in_h2 = False
            if not self._cur["title"]:
                self._cur["title"] = " ".join(self._h2_text.split())
        if tag == "li":
            self._li_depth -= 1
            if self._li_depth <= 0:
                if self._cur["title"] and self._cur["url"].startswith(("http://", "https://")):
                    self.results.append(self._cur)
                self._cur = None

    def handle_data(self, data):
        if self._cur is None:
            return
        if self._in_snippet:
            self._cur["snippet"] += data
        elif self._in_h2:
            self._h2_text += data


def _bing_target(href: str) -> str:
    """Bing wraps result links as https://www.bing.com/ck/a?...&u=a1<base64url(target)>; decode when possible."""
    href = html_lib.unescape(href)
    if "bing.com/ck/a" not in href:
        return href
    u = parse_qs(urlparse(href).query).get("u", [""])[0]
    if u.startswith("a1"):
        raw = u[2:]
        raw += "=" * (-len(raw) % 4)
        try:
            decoded = base64.urlsafe_b64decode(raw).decode("utf-8", "ignore")
            if decoded.startswith(("http://", "https://")):
                return decoded
        except Exception:  # noqa: BLE001
            pass
    return href


async def bing_search(query: str, limit: int) -> list[dict]:
    async with httpx.AsyncClient(timeout=15, headers=HEADERS, follow_redirects=True) as c:
        r = await c.get("https://www.bing.com/search", params={"q": query, "setlang": "pt-br", "cc": "br", "count": max(limit, 10)})
        r.raise_for_status()
        body = r.text
    if "b_algo" not in body:
        raise ValueError("search engine answered without results (bot check?)")
    p = _BingParser()
    p.feed(body)
    p.close()
    out = []
    for it in p.results:
        title = " ".join(it["title"].split())
        if not title:
            continue
        out.append({"title": title[:200], "url": it["url"], "snippet": " ".join(it["snippet"].split())[:400]})
        if len(out) >= limit:
            break
    return out


async def ddg_search(query: str, limit: int) -> list[dict]:
    async with httpx.AsyncClient(timeout=15, headers=HEADERS, follow_redirects=True) as c:
        r = await c.get("https://html.duckduckgo.com/html/", params={"q": query})
        r.raise_for_status()
        if "result__a" not in r.text and ("anomaly" in r.text.lower() or "challenge" in r.text.lower() or "captcha" in r.text.lower()):
            raise ValueError("search engine answered with a bot check")
    p = _DDGParser()
    p.feed(r.text)
    p.close()
    out = []
    for it in p.results:
        url = _ddg_target(it["url"])
        if not url.startswith(("http://", "https://")):
            continue
        out.append({"title": " ".join(it["title"].split())[:200], "url": url, "snippet": " ".join(it["snippet"].split())[:400]})
        if len(out) >= limit:
            break
    return out


async def wiki_search(query: str, limit: int) -> list[dict]:
    lang = "pt" if re.search(r"[ãõçáéíóúâêôà]", query.lower()) else "en"
    async with httpx.AsyncClient(timeout=15, headers=HEADERS) as c:
        r = await c.get(f"https://{lang}.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": limit})
        r.raise_for_status()
        data = r.json()
    out = []
    for it in (data.get("query") or {}).get("search") or []:
        title = it.get("title", "")
        out.append({"title": title, "url": f"https://{lang}.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}",
                    "snippet": re.sub(r"<[^>]+>", "", it.get("snippet", ""))[:400]})
    return out


async def search(query: str, limit: int = 5) -> tuple[list[dict], str]:
    """Returns (results, engine). Uses the in-memory cache for repeated identical queries."""
    key = " ".join(query.lower().split())
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < SEARCH_CACHE_TTL:
        return hit[1][:limit], "cache"
    errors = []
    results: list[dict] = []
    engine = ""
    for name, fn in (("bing", bing_search), ("duckduckgo", ddg_search), ("wikipedia", wiki_search)):
        try:
            results = await fn(query, max(limit, 8))
        except Exception as e:  # noqa: BLE001 - try the next engine
            errors.append(f"{name}: {type(e).__name__}: {str(e)[:120]}")
            continue
        if results:
            engine = name
            break
    if results:
        _cache[key] = (now, results)
        if len(_cache) > SEARCH_CACHE_MAX:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[: len(_cache) - SEARCH_CACHE_MAX]:
                _cache.pop(k, None)
    if not results and errors:
        raise ValueError("; ".join(errors))
    return results[:limit], engine


# ---------------------------------------------------------------- HTML → readable text (from reweb cleaner)
NOISE_TAGS = {"script", "style", "noscript", "header", "footer", "nav", "aside", "iframe", "svg", "meta", "link", "button",
              "form", "input", "select", "textarea", "dialog", "template", "canvas"}
BLOCK_TAGS = {"p", "div", "section", "article", "main", "li", "ul", "ol", "dl", "dt", "dd", "table", "thead", "tbody", "tr",
              "blockquote", "pre", "figure", "figcaption", "hr", "br", "h1", "h2", "h3", "h4", "h5", "h6"}
KEEP_ATTRS = {"a": ("href",), "img": ("src", "alt"), "code": ("lang", "class")}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
MATH_VISUAL = re.compile(r"katex-html|mjx-chtml|math-visual")


class _Cleaner(HTMLParser):
    """Streaming equivalent of reweb's BeautifulSoup cleaner: removes noise, keeps structure and links, emits compact text."""

    def __init__(self, base_url: str, keep_links: bool = True):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.keep_links = keep_links
        self.out: list[str] = []
        self.meta: dict[str, str] = {}
        self._skip = 0  # depth inside a noise tag (0 = not skipping)
        self._skip_stack: list[str] = []
        self._in_title = False
        self._in_head = False
        self._in_body = False
        self._pre = 0
        self._math_depth = 0
        self._math_ann = ""
        self._math_lang = "latex"
        self._in_ann = False
        self._href_stack: list[str] = []
        self._a_text: list[str] = []

    # -- helpers
    def _emit(self, s: str) -> None:
        if self._skip or self._math_depth:
            return
        self.out.append(s)

    def _nl(self) -> None:
        self._emit("\n")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "title":
            self._title_text = ""
        if tag == "html":
            if a.get("lang"):
                self.meta["language"] = a["lang"]
            return
        if tag == "head":
            self._in_head = True
            return
        if tag == "body":
            self._in_body = True
            self._in_head = False
            return
        if tag == "title":
            self._in_title = True
            return
        if tag == "meta":
            prop = (a.get("property") or a.get("name") or "").lower()
            content = a.get("content")
            if not content:
                return
            if prop in ("description", "og:description") and "summary" not in self.meta:
                self.meta["summary"] = content.strip()
            elif prop in ("og:title",) and "title" not in self.meta:
                self.meta["title"] = content.strip()
            elif prop == "og:type":
                self.meta["type"] = content.strip()
            elif prop in ("article:published_time", "og:updated_time") and "published" not in self.meta:
                self.meta["published"] = content.strip()
            elif prop in ("author", "article:author", "og:site_name") and "author" not in self.meta and prop != "og:site_name":
                self.meta["author"] = content.strip()
            return
        if tag in NOISE_TAGS or MATH_VISUAL.search(cls):
            if tag not in VOID:  # <meta>, <link>, <input>... have no end tag: skipping them would skip the rest of the page
                self._skip_stack.append(tag)
                self._skip += 1
            return
        if self._skip:
            return
        if tag == "math":
            self._math_depth += 1
            self._math_ann, self._math_lang = "", "latex"
            return
        if tag == "annotation" and self._math_depth:
            self._in_ann = True
            enc = (a.get("encoding") or "text/plain").lower()
            self._math_lang = "latex" if "tex" in enc else "asciimath" if "asciimath" in enc else "text"
            return
        if self._math_depth:
            return
        if tag == "a" and self.keep_links:
            href = _clean_href(a.get("href") or "", self.base)
            self._href_stack.append(href)
            self._a_text = []
            return
        if tag == "img":
            alt = (a.get("alt") or "").strip()
            if alt:
                self._emit(f"[image: {alt[:120]}]")
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._nl(); self._emit("#" * int(tag[1]) + " "); return
        if tag == "li":
            self._nl(); self._emit("- "); return
        if tag == "blockquote":
            self._nl(); self._emit("> "); return
        if tag == "pre":
            self._pre += 1; self._nl(); self._emit("```\n"); return
        if tag == "code" and not self._pre:
            self._emit("`"); return
        if tag in ("td", "th"):
            self._emit(" | "); return
        if tag == "tr":
            self._nl(); return
        if tag in BLOCK_TAGS:
            self._nl()

    def handle_endtag(self, tag):
        if tag == "head":
            self._in_head = False
            return
        if tag == "title":
            self._in_title = False
            return
        if self._skip_stack:
            if tag == self._skip_stack[-1]:
                self._skip_stack.pop()
                self._skip -= 1
            elif tag in self._skip_stack:
                # tolerate unbalanced markup: unwind to the matching open tag
                while self._skip_stack and self._skip_stack[-1] != tag:
                    self._skip_stack.pop()
                self._skip_stack.pop()
                self._skip -= 1
            return
        if tag == "math" and self._math_depth:
            self._math_depth -= 1
            if self._math_depth == 0 and self._math_ann.strip():
                self._emit(f"`{self._math_ann.strip()}`")
            return
        if tag == "annotation":
            self._in_ann = False
            return
        if self._math_depth:
            return
        if tag == "a" and self.keep_links:
            href = self._href_stack.pop() if self._href_stack else ""
            text = " ".join("".join(self._a_text).split())
            self._a_text = []
            if href and text and text != href:
                self._emit(f"[{text}]({href})")
            elif href and not text:
                self._emit(href)
            elif text:
                self._emit(text)
            return
        if tag == "pre":
            self._pre = max(0, self._pre - 1); self._emit("\n```\n"); return
        if tag == "code" and not self._pre:
            self._emit("`"); return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "tr", "table", "ul", "ol", "section",
                   "article", "main", "div", "figure", "figcaption", "dl", "dt", "dd"):
            self._nl()

    def handle_data(self, data):
        if self._in_title:
            self._title_text = getattr(self, "_title_text", "") + data
            return
        if self._in_ann:
            self._math_ann += data
            return
        if self._skip or self._math_depth or self._in_head:
            return
        if self._href_stack:
            self._a_text.append(data)
            return  # the anchor is emitted once, as [text](href), when it closes
        if self._pre:
            self.out.append(data)
            return
        text = " ".join(data.split())
        if text:
            self.out.append(text + " ")

    def text(self) -> str:
        raw = "".join(self.out)
        raw = raw.replace("\u200b", "")
        lines = []
        for line in raw.split("\n"):
            line = re.sub(r"[ \t]+", " ", line).strip()
            if line or (lines and lines[-1] != ""):
                lines.append(line)
        # empty list items and separators ("-", "|") left by flattened markup carry nothing: drop them
        lines = [ln for ln in lines if not re.fullmatch(r"[-*•|>»]|\|", ln)]
        text = "\n".join(lines)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def html_to_text(page: str, base_url: str, keep_links: bool = True) -> tuple[str, dict[str, str]]:
    c = _Cleaner(base_url, keep_links)
    try:
        c.feed(page)
        c.close()
    except Exception:  # noqa: BLE001 - malformed HTML must never fail the tool
        pass
    if getattr(c, "_title_text", "").strip():
        c.meta["title"] = " ".join(c._title_text.split())
    meta = {k: " ".join(str(v).split())[:300] for k, v in c.meta.items() if v}
    return c.text(), meta


def page_text(raw: str, content_type: str, base_url: str) -> tuple[str, dict[str, str]]:
    """Plain text or JSON pass through; HTML is cleaned."""
    if "html" in content_type or raw.lstrip().lower().startswith(("<!doctype", "<html")):
        return html_to_text(raw, base_url)
    return " ".join(raw.split()), {}


# ---------------------------------------------------------------- fetch
@dataclass
class FetchedPage:
    status: int
    url: str
    title: str
    description: str
    meta: dict[str, str]
    text: str
    links: list[str]


async def fetch_page(url: str, max_chars: int = 60_000, keep_links: bool = True) -> FetchedPage:
    """Fetch a public page with redirects re-checked against the SSRF guard, return cleaned text + metadata."""
    async with httpx.AsyncClient(timeout=20, follow_redirects=False, headers=HEADERS) as c:
        for _ in range(5):
            await check_host(url)
            async with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = str(httpx.URL(url).join(r.headers["location"]))
                    continue
                buf = b""
                async for chunk in r.aiter_bytes():
                    buf += chunk
                    if len(buf) > 2_000_000:
                        break
                ctype = r.headers.get("content-type", "")
                raw = buf.decode(r.encoding or "utf-8", "replace")
                text, meta = await asyncio.to_thread(page_text, raw, ctype, url)
                title = meta.get("title") or ""
                desc = meta.get("summary") or ""
                links = re.findall(r"\]\((https?://[^)\s]+)\)", text)[:30] if keep_links else []
                if len(text) > max_chars:
                    text = text[:max_chars] + f"\n…[page cut at {max_chars} chars]"
                return FetchedPage(r.status_code, url, title, desc, meta, text, links)
    raise ValueError("too many redirects")


_SNIPPET_TAIL = re.compile(r"\s*(Leia mais|Read more|…)\s*$")


def clean_snippet(s: str) -> str:
    s = " ".join(str(s).split())
    return _SNIPPET_TAIL.sub("", s).strip()


def format_search(query: str, results: list[dict], engine: str) -> str:
    if not results:
        return f"No results for {query!r}. Try different words."
    lines = [f"Results for {query!r} ({engine}). Open the promising ones with web_fetch(url)."]
    for i, r in enumerate(results, 1):
        lines.append(f"{i}. {r['title']}\n   {r['url']}\n   {clean_snippet(r['snippet'])}")
    return "\n".join(lines)


def format_page(page: FetchedPage) -> str:
    head = [f"[{page.status}] {page.url}"]
    if page.title:
        head.append(f"Title: {page.title}")
    if page.description:
        head.append(f"Description: {page.description}")
    for k in ("published", "author", "type", "language"):
        if page.meta.get(k):
            head.append(f"{k.capitalize()}: {page.meta[k]}")
    body = page.text.strip()
    out = "\n".join(head) + "\n\n" + (body or "(no readable text)")
    if page.links:
        out += "\n\nLinks found: " + " ".join(page.links[:15])
    return out
