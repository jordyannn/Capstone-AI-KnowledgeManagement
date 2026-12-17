"""Ambil satu halaman web resmi untuk basis pengetahuan (F-04, impor URL oleh admin).

Aturannya sama dengan tools/scrape_publik.py:
- robots.txt dipatuhi, termasuk larangan untuk crawler AI;
- yang disimpan hanya teks utama hasil trafilatura, HTML-nya tidak.

Hanya domain di KB_URL_ALLOWED_DOMAINS (dan subdomainnya) yang boleh diambil. Setiap pengalihan (redirect)
diperiksa ulang, sehingga server tidak bisa diarahkan ke alamat internal (SSRF).
"""

import re
import urllib.robotparser
from dataclasses import dataclass
from datetime import date
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

UA = "Mozilla/5.0 (compatible; kms-crawler/1.0; tugas akhir S1 SI Tel-U Jakarta)"
AGENTS = ("kms-crawler", "ClaudeBot", "anthropic-ai", "GPTBot")
MAX_BYTES = 5 * 1024 * 1024
MIN_CHARS = 200
MAX_REDIRECTS = 5
TIMEOUT_SECONDS = 20.0
HTML_TYPES = ("text/html", "application/xhtml+xml")

_SHORTCODE = re.compile(r"\[/?[a-z_]+[^\]]*\]")


class FetchError(ValueError):
    """Halaman tidak bisa diimpor. Pesannya ditampilkan ke admin."""


@dataclass
class WebPage:
    url: str
    title: str | None
    text: str
    published_at: date | None


def normalize_url(url: str) -> str:
    """Bentuk baku untuk MEMBANDINGKAN alamat (bukan untuk diambil): http dan https dianggap sama, tanpa
    fragmen (#...), dan tanpa garis miring di akhir path."""
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", parts.netloc.lower(), path, parts.query, ""))


def check_url(url: str, allowed_domains: list[str]) -> str:
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise FetchError("Alamat harus diawali http:// atau https://.")
    try:
        port = parts.port
    except ValueError as exc:
        raise FetchError("Alamat tidak valid.") from exc
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise FetchError("Alamat tidak valid.")
    if parts.username or parts.password:
        raise FetchError("Alamat tidak boleh memuat nama pengguna atau kata sandi.")
    if port not in (None, 80, 443):
        raise FetchError("Port pada alamat tidak diizinkan.")
    if not any(host == d or host.endswith("." + d) for d in allowed_domains):
        raise FetchError(f"Hanya halaman dari domain resmi ({', '.join(allowed_domains)}) yang bisa diimpor.")
    return url


def _download(client: httpx.Client, url: str, allowed_domains: list[str]) -> tuple[str, httpx.Response, bytes]:
    """(alamat akhir, respons, isi). Pengalihan diikuti manual supaya tiap alamat lolos check_url."""
    for _ in range(MAX_REDIRECTS + 1):
        check_url(url, allowed_domains)
        with client.stream("GET", url) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get("location", ""))
                continue
            body = bytearray()
            for piece in response.iter_bytes():
                body.extend(piece)
                if len(body) > MAX_BYTES:
                    raise FetchError("Halaman terlalu besar untuk diimpor.")
            return url, response, bytes(body)
    raise FetchError("Terlalu banyak pengalihan (redirect).")


def _robots_allow(client: httpx.Client, url: str, allowed_domains: list[str]) -> bool:
    parts = urlsplit(url)
    robots_url = urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))
    _, response, body = _download(client, robots_url, allowed_domains)
    if response.status_code >= 500:
        # RFC 9309: robots.txt yang tidak terbaca karena galat server berarti semua dilarang.
        raise FetchError("robots.txt situs tidak dapat dibaca. Coba lagi nanti.")
    parser = urllib.robotparser.RobotFileParser()
    # 4xx (mis. tidak ada robots.txt) berarti tidak ada larangan.
    parser.parse(body.decode("utf-8", errors="replace").splitlines() if response.status_code == 200 else [])
    return all(parser.can_fetch(agent, url) for agent in AGENTS)


def clean_page_text(text: str) -> str:
    """Pembersihan umum: shortcode WordPress, baris kosong, dan baris kembar berurutan. Aturan khusus situs
    (pop-up, jumlah komentar, dll.) hanya ada di tools/scrape_publik.py."""
    out: list[str] = []
    for raw in text.splitlines():
        line = _SHORTCODE.sub("", raw).strip()
        if line and (not out or out[-1] != line):
            out.append(line)
    return "\n".join(out)


def _published(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if value else None
    except ValueError:
        return None


def fetch_page(url: str, allowed_domains: list[str], transport: httpx.BaseTransport | None = None) -> WebPage:
    """Ambil dan ekstrak satu halaman. FetchError untuk semua kegagalan yang perlu diketahui admin."""
    import trafilatura

    check_url(url, allowed_domains)
    client = httpx.Client(headers={"User-Agent": UA}, timeout=TIMEOUT_SECONDS, follow_redirects=False, transport=transport)
    try:
        with client:
            if not _robots_allow(client, url, allowed_domains):
                raise FetchError("Situs ini melarang pengambilan otomatis untuk halaman tersebut (robots.txt).")
            final_url, response, body = _download(client, url, allowed_domains)
    except httpx.HTTPError as exc:
        raise FetchError("Situs tidak dapat dihubungi. Periksa alamatnya atau coba lagi nanti.") from exc
    if response.status_code != 200:
        raise FetchError(f"Halaman tidak bisa diambil (HTTP {response.status_code}).")
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in HTML_TYPES:
        raise FetchError("Alamat ini bukan halaman web (HTML). Untuk PDF, unduh lalu unggah filenya.")
    html = body.decode(response.encoding or "utf-8", errors="replace")
    text = clean_page_text(trafilatura.extract(html, include_tables=True, favor_recall=True, deduplicate=True) or "")
    if len(text) < MIN_CHARS:
        raise FetchError(
            "Teks utama halaman terlalu pendek. Mungkin halaman hanya berisi menu atau isinya dimuat dengan JavaScript."
        )
    meta = trafilatura.extract_metadata(html)
    return WebPage(
        url=final_url,
        title=(meta.title or "").strip() or None if meta else None,
        text=text,
        published_at=_published(meta.date) if meta else None,
    )
