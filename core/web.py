"""Интернет для ассистента: настоящий поиск (с запасными движками) и чтение страниц.
Порядок движков при search_backend=auto: SearXNG (если указан адрес) → Brave API (если есть ключ) →
DuckDuckGo → DuckDuckGo Lite → Bing → Википедия. Разметка поисковиков меняется, поэтому цепочка запасных обязательна."""
import base64
import html as htmllib
import re
import urllib.parse

import requests

from .log import log

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
MAX_PAGE_BYTES = 1_500_000


def _txt(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", htmllib.unescape(s)).strip()


def _unwrap(url):
    """Ссылки-редиректы поисковиков -> настоящий адрес."""
    url = htmllib.unescape(url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    if "uddg" in q:
        return urllib.parse.unquote(q["uddg"][0])
    if "bing.com/ck/a" in url and "u" in q:
        u = q["u"][0]
        if u.startswith("a1"):
            try:
                b = u[2:] + "=" * (-len(u[2:]) % 4)
                return base64.urlsafe_b64decode(b).decode("utf-8", "replace")
            except Exception:
                pass
    return url


def _anchors(page, cls):
    for m in re.finditer(r"<a\s+([^>]*)>(.*?)</a>", page, re.S):
        attrs = m.group(1)
        if cls in attrs:
            h = re.search(r"href=[\"']([^\"']+)[\"']", attrs)
            if h:
                yield m.start(), m.end(), h.group(1), _txt(m.group(2))


def parse_ddg_html(page):
    res = []
    items = list(_anchors(page, "result__a"))
    for i, (s, e, href, title) in enumerate(items):
        nxt = items[i + 1][0] if i + 1 < len(items) else len(page)
        seg = page[e:nxt]
        sn = re.search(r"class=[\"'][^\"']*result__snippet[^\"']*[\"'][^>]*>(.*?)</(?:a|div|td)>", seg, re.S)
        url = _unwrap(href)
        if "duckduckgo.com/y.js" in href or not url.startswith("http"):
            continue
        res.append({"title": title, "url": url, "snippet": _txt(sn.group(1)) if sn else ""})
    return res


def parse_ddg_lite(page):
    res = []
    items = list(_anchors(page, "result-link"))
    for i, (s, e, href, title) in enumerate(items):
        nxt = items[i + 1][0] if i + 1 < len(items) else len(page)
        sn = re.search(r"class=[\"']result-snippet[\"'][^>]*>(.*?)</td>", page[e:nxt], re.S)
        url = _unwrap(href)
        if url.startswith("http"):
            res.append({"title": title, "url": url, "snippet": _txt(sn.group(1)) if sn else ""})
    return res


def parse_bing(page):
    res = []
    for blk in re.findall(r"<li[^>]*class=\"[^\"]*b_algo[^\"]*\"[^>]*>(.*?)</li>", page, re.S):
        a = re.search(r"<h2[^>]*>\s*<a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", blk, re.S)
        if not a:
            continue
        p = re.search(r"<p[^>]*>(.*?)</p>", blk, re.S)
        url = _unwrap(a.group(1))
        if url.startswith("http"):
            res.append({"title": _txt(a.group(2)), "url": url, "snippet": _txt(p.group(1)) if p else ""})
    return res


def _get(url, **kw):
    kw.setdefault("timeout", 12)
    h = kw.pop("headers", {})
    h.setdefault("User-Agent", UA)
    h.setdefault("Accept-Language", "ru,en;q=0.8")
    return requests.get(url, headers=h, **kw)


class Search:
    def __init__(self, cfg, secrets):
        self.cfg, self.secrets = cfg, secrets

    def _lang(self):
        return "ru" if self.cfg.get("language", "ru") == "ru" else "en"

    def searxng(self, q, n):
        base = (self.cfg.get("searxng_url") or "").rstrip("/")
        r = _get(base + "/search", params={"q": q, "format": "json", "language": self._lang()})
        r.raise_for_status()
        return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("content", "")} for x in r.json().get("results", [])[:n]]

    def brave(self, q, n):
        r = _get("https://api.search.brave.com/res/v1/web/search", params={"q": q, "count": n},
                 headers={"X-Subscription-Token": self.secrets.get("brave"), "Accept": "application/json"})
        r.raise_for_status()
        return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": _txt(x.get("description", ""))}
                for x in r.json().get("web", {}).get("results", [])[:n]]

    def ddg(self, q, n):
        kl = "ru-ru" if self._lang() == "ru" else "us-en"
        r = _get("https://html.duckduckgo.com/html/", params={"q": q, "kl": kl})
        return parse_ddg_html(r.text)[:n] if r.status_code == 200 else []

    def ddg_lite(self, q, n):
        r = _get("https://lite.duckduckgo.com/lite/", params={"q": q})
        return parse_ddg_lite(r.text)[:n] if r.status_code == 200 else []

    def bing(self, q, n):
        r = _get("https://www.bing.com/search", params={"q": q, "setlang": self._lang()})
        return parse_bing(r.text)[:n] if r.status_code == 200 else []

    def wikipedia(self, q, n):
        lang = self._lang()
        r = _get(f"https://{lang}.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": q,
                                                                    "format": "json", "srlimit": n})
        r.raise_for_status()
        return [{"title": x["title"], "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(x["title"].replace(" ", "_")),
                 "snippet": _txt(x.get("snippet", ""))} for x in r.json().get("query", {}).get("search", [])]

    def run(self, q, n=6):
        """-> (результаты, имя движка). Первый движок, который вернул хоть что-то."""
        mode = self.cfg.get("search_backend", "auto")
        chain = []
        if mode in ("auto", "searxng") and self.cfg.get("searxng_url"):
            chain.append(("SearXNG", self.searxng))
        if mode in ("auto", "brave") and self.secrets.get("brave"):
            chain.append(("Brave", self.brave))
        if mode in ("auto", "duckduckgo"):
            chain += [("DuckDuckGo", self.ddg), ("DuckDuckGo Lite", self.ddg_lite)]
        if mode in ("auto", "bing"):
            chain.append(("Bing", self.bing))
        if mode == "auto":
            chain.append(("Wikipedia", self.wikipedia))
        errs = []
        for name, fn in chain or [("DuckDuckGo", self.ddg)]:
            try:
                res = [r for r in fn(q, n) if r.get("url")]
                if res:
                    return res, name
                errs.append(f"{name}: пусто")
            except Exception as e:
                errs.append(f"{name}: {type(e).__name__}")
        log.warning("поиск «%s» не дал результатов: %s", q, "; ".join(errs))
        return [], ""


# ---------- чтение страниц ----------
def extract_main(page, max_chars=6000):
    title = _txt((re.search(r"<title[^>]*>(.*?)</title>", page, re.S) or [None, ""])[1])
    page = re.sub(r"<!--.*?-->", " ", page, flags=re.S)
    page = re.sub(r"<(script|style|noscript|svg|form|iframe|nav|footer|header|aside|button|select)\b.*?</\1>", " ", page, flags=re.S | re.I)
    m = re.search(r"<article\b.*?</article>", page, re.S | re.I) or re.search(r"<main\b.*?</main>", page, re.S | re.I)
    body = m.group(0) if m and len(_txt(m.group(0))) > 400 else page
    body = re.sub(r"</(p|div|h[1-6]|li|tr|section|blockquote)>|<br\s*/?>", "\n", body, flags=re.I)
    lines = [_txt(x) for x in body.split("\n")]
    keep, seen = [], set()
    for l in lines:
        if len(l) < 25 or l in seen:
            continue
        seen.add(l)
        keep.append(l)
    text = "\n".join(keep)
    return title, (text[:max_chars] + ("…" if len(text) > max_chars else ""))


def fetch_page(url, max_chars=6000):
    if not re.match(r"^https?://", url or ""):
        url = "https://" + (url or "")
    r = _get(url, stream=True, timeout=15)
    ctype = r.headers.get("content-type", "")
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    raw = b""
    for chunk in r.iter_content(65536):
        raw += chunk
        if len(raw) > MAX_PAGE_BYTES:
            break
    r.close()
    if "html" not in ctype and "text" not in ctype and "xml" not in ctype:
        raise RuntimeError(f"это не страница ({ctype or 'неизвестный тип'})")
    enc = r.encoding or "utf-8"
    m = re.search(rb"charset=[\"']?([\w-]+)", raw[:3000])
    if m:
        enc = m.group(1).decode()
    try:
        page = raw.decode(enc, "replace")
    except LookupError:
        page = raw.decode("utf-8", "replace")
    title, text = extract_main(page, max_chars)
    return title, text


class WebOps:
    def __init__(self, cfg, secrets, ui=None):
        self.cfg, self.search = cfg, Search(cfg, secrets)
        self.ui = ui or (lambda *a: None)

    def t(self, ru, en):
        return ru if self.cfg.get("language", "ru") == "ru" else en

    def tool_search_internet(self, query, n=5):
        q = (query or "").strip()
        if not q:
            return self.t("Пустой запрос.", "Empty query.")
        n = max(1, min(8, int(n or 5)))
        res, engine = self.search.run(q, n)
        if not res:
            return self.t("Поиск в интернете не дал результатов (нет сети или поисковик недоступен).", "No search results (offline or blocked).")
        self.ui("sources", [{"title": r["title"], "url": r["url"]} for r in res[:n]])
        lines = [f"{i}. {r['title']} — {r['url']}\n   {r['snippet'][:300]}" for i, r in enumerate(res[:n], 1)]
        return (self.t(f"Результаты ({engine}):\n", f"Results ({engine}):\n") + "\n".join(lines) +
                self.t("\nЕсли сниппетов мало, прочитайте лучшую страницу через read_webpage.", "\nIf snippets are not enough call read_webpage."))

    def tool_read_webpage(self, url, max_chars=6000):
        try:
            title, text = fetch_page(url, max(1000, min(12000, int(max_chars or 6000))))
        except Exception as e:
            return self.t(f"Не удалось открыть страницу: {e}", f"Could not open the page: {e}")
        if not text:
            return self.t("На странице нет читаемого текста (возможно, она строится скриптами).", "No readable text on the page.")
        return f"{title}\n{url}\n\n{text}"


def _fn(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": req}}}


WEB_SCHEMAS = [
    _fn("search_internet", "Search the internet and get titles, links and snippets. Use for facts you are unsure about, news, prices, "
        "anything recent. Then answer from the results (mention the source site briefly).",
        {"query": {"type": "string"}, "n": {"type": "integer", "description": "number of results, default 5"}}, ["query"]),
    _fn("read_webpage", "Download a web page and return its main text. Use after search_internet when snippets are not enough.",
        {"url": {"type": "string"}, "max_chars": {"type": "integer"}}, ["url"]),
]
WEB_TOOL_NAMES = {s["function"]["name"] for s in WEB_SCHEMAS}
