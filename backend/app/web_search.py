"""Pencarian web sederhana (tanpa API key) sebagai cadangan saat jawaban belum ada di dokumen kampus.

Urutan:
1. DuckDuckGo HTML (https://html.duckduckgo.com/html/, wilayah Indonesia).
2. Wikipedia Indonesia API (cadangan bila DuckDuckGo kosong/gagal).
"""

from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote, urlparse

import httpx

log = logging.getLogger("web_search")

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
}
_TAG_RE = re.compile(r"<[^>]+>")
_DDG_RESULT_RE = re.compile(
    r'<a[^>]*class="result__a"[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>'
    r'(?:.*?<a[^>]*class="result__snippet"[^>]*>(?P<snippet>.*?)</a>)?',
    re.DOTALL | re.IGNORECASE,
)


@dataclass
class WebHit:
    title: str
    url: str
    snippet: str


def _clean_html(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub("", text or ""))).strip()


def _unwrap_ddg_url(href: str) -> str:
    raw = html.unescape(href)
    if raw.startswith("//"):
        raw = "https:" + raw
    parsed = urlparse(raw)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        uddg = parse_qs(parsed.query).get("uddg")
        if uddg:
            return unquote(uddg[0])
    return raw


def _search_duckduckgo(query: str, limit: int) -> list[WebHit]:
    r = httpx.post(
        "https://html.duckduckgo.com/html/",
        data={"q": query, "kl": "id-id"},
        headers=_HEADERS,
        timeout=8.0,
        follow_redirects=True,
    )
    r.raise_for_status()
    hits: list[WebHit] = []
    for m in _DDG_RESULT_RE.finditer(r.text):
        url = _unwrap_ddg_url(m.group("href"))
        title = _clean_html(m.group("title"))
        snippet = _clean_html(m.group("snippet") or "")
        if not url.startswith("http") or not title:
            continue
        hits.append(WebHit(title=title, url=url, snippet=snippet))
        if len(hits) >= limit:
            break
    return hits


def _search_wikipedia_id(query: str, limit: int) -> list[WebHit]:
    r = httpx.get(
        "https://id.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "srlimit": limit,
            "utf8": "1",
        },
        headers=_HEADERS,
        timeout=8.0,
        follow_redirects=True,
    )
    r.raise_for_status()
    data = r.json()
    hits: list[WebHit] = []
    for item in data.get("query", {}).get("search", [])[:limit]:
        title = str(item.get("title", "")).strip()
        if not title:
            continue
        url = f"https://id.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
        snippet = _clean_html(str(item.get("snippet", "")))
        hits.append(WebHit(title=title, url=url, snippet=snippet))
    return hits


def search(query: str, limit: int = 4) -> list[WebHit]:
    """Cari referensi web singkat. Tidak pernah melempar exception ke pemanggil."""
    q = query.strip()
    if not q:
        return []
    for name, fn in (("duckduckgo", _search_duckduckgo), ("wikipedia_id", _search_wikipedia_id)):
        try:
            hits = fn(q, limit)
            if hits:
                log.info("web_search (%s): %d hasil untuk %r", name, len(hits), q[:80])
                return hits
        except Exception as exc:  # noqa: BLE001
            log.warning("web_search (%s) gagal: %s", name, exc)
    return []
