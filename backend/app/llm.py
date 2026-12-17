"""Lapisan model bahasa: lokal (Ollama) atau komersial (Groq, Gemini, Mistral, Cloudflare, OpenRouter, kustom).

Semua penyedia komersial dipanggil lewat endpoint bergaya OpenAI (`/chat/completions`), jadi cukup satu klien.
Ollama tetap memakai API-nya sendiri (`/api/chat`) karena butuh `keep_alive` dan `num_ctx`.

Aturan pemilihan (mengikuti proyek KP, "LLM Switching"):
1. Model lokal selalu tersedia. Model bawaan diatur LLM_DEFAULT (mis. gemini); bila model itu tidak
   tersedia, dipakai model lokal.
2. Model komersial hanya tersedia bila COMMERCIAL_LLM_ENABLED=true dan API key-nya terisi.
3. Pertanyaan yang memuat data pribadi (terdeteksi PII masking) atau kata sensitif (SENSITIVE_KEYWORDS)
   SELALU dijawab model lokal, apa pun pilihan pengguna. Lapisan ini hanya bisa memindahkan ke lokal,
   tidak pernah sebaliknya. Kata sensitif (kesehatan, kehamilan, kekerasan, ...) diperlakukan sebagai data
   pribadi karena termasuk data pribadi yang bersifat spesifik menurut UU PDP.
4. Bila model komersial gagal (kuota, timeout), dicoba model cadangan di LLM_FALLBACKS satu per satu, lalu
   model lokal (rantai cadangan, lihat chain()). Pertanyaan yang dipaksa ke lokal tidak pernah ikut rantai ini.

Rantai cadangan ditambahkan 16 Des 2026: kuota harian Gemini free tier (500 permintaan per model per hari) habis
pada 15 Des, sehingga semua jawaban jatuh ke model lokal (15-60 detik) padahal model Gemini lain (kuotanya
dihitung per model) dan Groq masih bisa dipakai. Penyedia yang gagal diistirahatkan sebentar (cooldown) supaya
pertanyaan berikutnya tidak menunggu kegagalan yang sama.
"""

import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterator
from typing import TypeVar
from dataclasses import dataclass

import httpx

from app.core.config import Settings, get_settings

log = logging.getLogger("llm")

LOCAL = "lokal"


@dataclass(frozen=True)
class Provider:
    code: str
    label: str
    model: str
    url: str = ""
    api_key: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.code, self.model)


class LLMError(Exception):
    """reason: ringkas untuk ditampilkan ke pengguna, mis. "batas kuota".
    cooldown: berapa detik penyedia ini sebaiknya tidak dicoba lagi."""

    def __init__(self, message: str, reason: str = "galat", cooldown: float = 30.0) -> None:
        super().__init__(message)
        self.reason = reason
        self.cooldown = cooldown


# Lama istirahat (detik) setelah gagal. Kuota harian Gemini baru pulih tengah malam waktu Pasifik (±15.00 WIB),
# tetapi dicoba lagi tiap 15 menit: satu kegagalan 429 hanya ±0,2 detik dan kuota bisa saja sudah dinaikkan.
_DAILY_QUOTA_SECONDS = 15 * 60
_COOLDOWN_BY_STATUS = {429: 60.0, 401: 3600.0, 403: 3600.0, 404: 3600.0, 500: 30.0, 502: 30.0, 503: 30.0, 504: 30.0}


def _retry_delay(response: httpx.Response, body: str) -> float | None:
    """Saran jeda dari penyedia: header Retry-After (Groq, OpenRouter) atau RetryInfo.retryDelay (Gemini)."""
    header = response.headers.get("retry-after", "")
    if re.fullmatch(r"\d+(?:\.\d+)?", header.strip()):
        return float(header)
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    return float(m.group(1)) if m else None


def _body(response: httpx.Response) -> str:
    try:
        return response.text[:4000]
    except httpx.ResponseNotRead:
        return ""


def _error(exc: Exception) -> LLMError:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        reason = "batas kuota" if code == 429 else "server penyedia sedang sibuk" if code == 503 else "kunci API ditolak" if code in (401, 403) else f"HTTP {code}"
        body = _body(exc.response)
        if code == 429 and re.search(r"PerDay|per day|requests per day|RPD", body, re.IGNORECASE):
            reason, cooldown = "batas kuota harian", float(_DAILY_QUOTA_SECONDS)
        else:
            delay = _retry_delay(exc.response, body)
            cooldown = min(max(delay, 5.0), 600.0) if delay is not None else _COOLDOWN_BY_STATUS.get(code, 30.0)
        return LLMError(f"HTTP {code}", reason, cooldown)
    if isinstance(exc, httpx.TimeoutException):
        return LLMError("timeout", "waktu habis", 60.0)
    return LLMError(type(exc).__name__, "galat", 30.0)


def local() -> "Provider":
    return Provider(LOCAL, "Lokal", get_settings().ollama_model)


_GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


def _commercial(s: Settings) -> list[Provider]:
    """Satu penyedia per kode, dengan model bawaannya. Urutan = urutan di daftar pilihan model."""
    out = []
    if s.groq_api_key:
        out.append(Provider("groq", "Groq", s.groq_model, "https://api.groq.com/openai/v1/chat/completions", s.groq_api_key))
    if s.gemini_api_key:
        out.append(Provider("gemini", "Gemini", s.gemini_model, _GEMINI_URL, s.gemini_api_key))
    if s.mistral_api_key:
        out.append(Provider("mistral", "Mistral", s.mistral_model, "https://api.mistral.ai/v1/chat/completions", s.mistral_api_key))
    if s.cloudflare_api_token and s.cloudflare_account_id:
        out.append(Provider("cloudflare", "Cloudflare", s.cloudflare_model,
                            f"https://api.cloudflare.com/client/v4/accounts/{s.cloudflare_account_id}/ai/v1/chat/completions",
                            s.cloudflare_api_token))
    if s.openrouter_api_key and s.openrouter_model:
        out.append(Provider("openrouter", "OpenRouter", s.openrouter_model, "https://openrouter.ai/api/v1/chat/completions",
                            s.openrouter_api_key))
    if s.custom_llm_url and s.custom_llm_model:
        # Penyedia bergaya OpenAI lain tanpa mengubah kode (mis. GitHub Models, NVIDIA NIM, Cerebras).
        out.append(Provider("kustom", s.custom_llm_label or "Kustom", s.custom_llm_model, s.custom_llm_url, s.custom_llm_api_key))
    return out


def available() -> list[Provider]:
    s = get_settings()
    return [local()] + (_commercial(s) if s.commercial_llm_enabled else [])


def default() -> Provider:
    providers = {p.code: p for p in available()}
    return providers.get(get_settings().llm_default, providers[LOCAL])


def fallbacks() -> list[Provider]:
    """Model cadangan dari LLM_FALLBACKS ("gemini:gemini-3.1-flash-lite,groq"): kode penyedia, opsional dengan
    model lain dari penyedia yang sama. Penyedia yang tidak tersedia (belum diaktifkan, key kosong) dilewati."""
    providers = {p.code: p for p in available() if p.code != LOCAL}
    out: list[Provider] = []
    for entry in get_settings().llm_fallbacks.split(","):
        code, _, model = entry.strip().partition(":")
        base = providers.get(code.strip())
        if base is None:
            continue
        p = Provider(base.code, base.label, model.strip() or base.model, base.url, base.api_key)
        if p.key not in {q.key for q in out}:
            out.append(p)
    return out


def chain(primary: Provider) -> list[Provider]:
    """Urutan penyedia yang dicoba: pilihan utama, model cadangan, lalu lokal. Pertanyaan yang sudah diarahkan
    ke lokal (data pribadi/sensitif, atau pengguna memilih lokal) tetap hanya lokal."""
    if primary.code == LOCAL:
        return [primary]
    out = [primary]
    for p in fallbacks():
        if p.key not in {q.key for q in out}:
            out.append(p)
    return out + [local()]


# ---------- istirahat penyedia yang gagal ----------

_resting: dict[tuple[str, str], tuple[float, str]] = {}  # (kode, model) -> (waktu monotonic selesai, alasan)
_resting_lock = threading.Lock()


def rest(p: Provider, exc: LLMError) -> None:
    with _resting_lock:
        _resting[p.key] = (time.monotonic() + exc.cooldown, exc.reason)


def resting_reason(p: Provider) -> str | None:
    """Alasan penyedia sedang diistirahatkan, atau None bila boleh dicoba."""
    with _resting_lock:
        until, reason = _resting.get(p.key, (0.0, ""))
        if until <= time.monotonic():
            _resting.pop(p.key, None)
            return None
        return reason


def resting_status() -> list[dict]:
    """Untuk dasbor admin: penyedia yang sedang diistirahatkan dan sisa waktunya."""
    now = time.monotonic()
    with _resting_lock:
        return [{"code": code, "model": model, "reason": reason, "seconds_left": round(until - now)}
                for (code, model), (until, reason) in _resting.items() if until > now]


def reset_resting() -> None:
    with _resting_lock:
        _resting.clear()


def is_sensitive(question: str, masked: list[str]) -> bool:
    low = question.lower()
    return bool(masked) or any(k in low for k in get_settings().sensitive_keyword_list)


def choose(requested: str | None, question: str, masked: list[str]) -> tuple[Provider, str | None]:
    """Kembalikan (penyedia yang dipakai, alasan bila berbeda dari yang diminta)."""
    providers = {p.code: p for p in available()}
    local = providers[LOCAL]
    requested = requested or default().code
    if requested == LOCAL:
        return local, None
    if requested not in providers:
        return local, "model yang dipilih tidak tersedia"
    if is_sensitive(question, masked):
        return local, "pertanyaan memuat data pribadi/sensitif, dijawab model lokal"
    return providers[requested], None


def label(p: Provider) -> str:
    return f"{p.label} ({p.model})"


def fallback_note(primary: Provider, used: Provider, reason: str | None) -> str:
    """Mis. "Dijawab model cadangan Gemini (gemini-3.1-flash-lite): model utama Gemini (gemini-flash-lite-latest)
    sedang tidak tersedia (batas kuota harian)." Nama model ikut ditulis karena cadangan bisa dari penyedia yang sama."""
    who = "model lokal" if used.code == LOCAL else f"model cadangan {label(used)}"
    return f"Dijawab {who}: model utama {label(primary)} sedang tidak tersedia ({reason or 'galat'})."


# ---------- pemanggilan ----------


def _ollama_payload(messages: list[dict], stream: bool) -> dict:
    s = get_settings()
    return {
        "model": s.ollama_model,
        "messages": messages,
        "stream": stream,
        "keep_alive": s.ollama_keep_alive,
        "options": {"num_ctx": s.ollama_num_ctx, "temperature": 0.2},
    }


def _openai_payload(p: Provider, messages: list[dict], stream: bool) -> dict:
    body = {"model": p.model, "messages": messages, "stream": stream, "temperature": 0.2,
            "max_tokens": get_settings().commercial_max_tokens}
    if "gpt-oss" in p.model:
        # Model "reasoning": penalaran dipendekkan supaya token tidak habis sebelum jawaban ditulis
        # (diuji 26 Nov di Groq: 141 → 72 token, isi jawaban sama).
        body["reasoning_effort"] = "low"
    return body


def _cloud_timeout(read: float | None = None) -> httpx.Timeout:
    """Batas waktu panggilan model cloud. `read` = lama menunggu data berikutnya; pada stream itu juga batas
    menunggu kata pertama (lihat Settings.llm_first_token_seconds)."""
    s = get_settings()
    return httpx.Timeout(s.commercial_timeout_seconds, read=read or s.commercial_timeout_seconds)


def generate(p: Provider, messages: list[dict], read_timeout: float | None = None) -> str:
    """read_timeout: batas menunggu jawaban model cloud (tanpa stream, jawaban datang sekaligus), bawaan
    commercial_timeout_seconds. Diperpendek untuk langkah singkat yang ditunggu pengguna."""
    s = get_settings()
    try:
        if p.code == LOCAL:
            r = httpx.post(f"{s.ollama_url}/api/chat", json=_ollama_payload(messages, False), timeout=s.ollama_timeout_seconds)
            r.raise_for_status()
            return r.json()["message"]["content"]
        r = httpx.post(p.url, json=_openai_payload(p, messages, False), timeout=_cloud_timeout(read_timeout),
                       headers={"Authorization": f"Bearer {p.api_key}"})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise _error(exc) from exc


# Pesan untuk model: daftar tetap, atau fungsi penyedia -> daftar bila isinya bergantung pada penyedia yang
# akhirnya dicoba di rantai cadangan (mis. prompt sistem chat; lihat app/api/chat.py system_prompt()).
Messages = list[dict] | Callable[[Provider], list[dict]]


def _for(p: Provider, messages: Messages) -> list[dict]:
    return messages(p) if callable(messages) else messages


T = TypeVar("T")


def _within(seconds: float, fn: Callable[[], T]) -> T:
    """Jalankan fn dengan batas waktu TOTAL. Timeout httpx berlaku per operasi (sambung, header, tiap potongan),
    jadi model yang lambat di tiap tahap bisa menahan jauh lebih lama dari batasnya (uji 16 Des: 22 detik untuk
    batas 12). Lewat batas: LLMError "waktu habis"; panggilan yang tertinggal dibiarkan selesai sendiri di
    latar (dibatasi timeout httpx-nya) dan hasilnya dibuang."""
    box: dict = {}
    done = threading.Event()

    def run() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - diteruskan ke pemanggil apa adanya
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=run, daemon=True, name="llm-batas-waktu").start()
    if not done.wait(seconds):
        raise LLMError("timeout", "waktu habis", 60.0)
    if "error" in box:
        raise box["error"]
    return box["value"]


def generate_any(primary: Provider, messages: Messages, read_timeout: float | None = None) -> tuple[str, Provider, str | None]:
    """generate() dengan rantai cadangan. Kembalikan (teks, penyedia yang menjawab, alasan pilihan utama
    dilewati atau None). Melempar LLMError hanya bila model lokal pun gagal."""
    reason: str | None = None
    for p in chain(primary):
        if p.code != LOCAL and (why := resting_reason(p)):
            reason = reason or why
            continue
        try:
            msgs = _for(p, messages)
            if read_timeout is None or p.code == LOCAL:  # batas ini hanya untuk model cloud (ada cadangannya)
                return generate(p, msgs), p, reason
            return _within(read_timeout, lambda p=p, msgs=msgs: generate(p, msgs, read_timeout)), p, reason
        except LLMError as exc:
            if p.code == LOCAL:
                raise
            log.warning("model %s gagal (%s), mencoba model berikutnya", label(p), exc.reason)
            rest(p, exc)
            reason = reason or exc.reason
    raise LLMError("tidak ada penyedia", "galat")  # tidak tercapai: lokal selalu ada di ujung rantai


def stream(p: Provider, messages: list[dict]) -> Iterator[str]:
    """Menghasilkan potongan teks jawaban. Melempar LLMError bila penyedia gagal."""
    s = get_settings()
    try:
        if p.code == LOCAL:
            with httpx.stream("POST", f"{s.ollama_url}/api/chat", json=_ollama_payload(messages, True),
                              timeout=s.ollama_timeout_seconds) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line:
                        continue
                    part = json.loads(line)
                    piece = part.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if part.get("done"):
                        break
            return
        with httpx.stream("POST", p.url, json=_openai_payload(p, messages, True), timeout=_cloud_timeout(s.llm_first_token_seconds),
                          headers={"Authorization": f"Bearer {p.api_key}"}) as r:
            if getattr(r, "status_code", 200) >= 400:
                r.read()  # isi galat (mis. jenis kuota) dibutuhkan untuk menentukan lama istirahat
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                choices = json.loads(data).get("choices") or [{}]
                piece = (choices[0].get("delta") or {}).get("content") or ""
                if piece:
                    yield piece
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise _error(exc) from exc


def _prepend(first: str, rest_: Iterator[str]) -> Iterator[str]:
    if first:
        yield first
    yield from rest_


def open_stream(primary: Provider, messages: Messages) -> tuple[Provider, str | None, Iterator[str]]:
    """stream() dengan rantai cadangan: penyedia dianggap berhasil bila potongan pertamanya datang. Setelah teks
    mulai tampil, kegagalan tidak bisa dialihkan lagi (ditangani pemanggil). Galat model lokal juga diteruskan
    ke pemanggil lewat iterator."""
    reason: str | None = None
    for p in chain(primary):
        if p.code == LOCAL:
            return p, reason, stream(p, _for(p, messages))
        if why := resting_reason(p):
            reason = reason or why
            continue
        pieces = stream(p, _for(p, messages))
        try:
            first = _within(get_settings().llm_first_token_seconds, lambda it=pieces: next(it, ""))
        except LLMError as exc:
            log.warning("model %s gagal (%s), mencoba model berikutnya", label(p), exc.reason)
            rest(p, exc)
            reason = reason or exc.reason
            continue
        return p, reason, _prepend(first, pieces)
    raise LLMError("tidak ada penyedia", "galat")  # tidak tercapai: lokal selalu ada di ujung rantai
