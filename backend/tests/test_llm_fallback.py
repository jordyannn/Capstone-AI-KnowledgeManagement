"""Rantai cadangan model (16 Des 2026): kuota Gemini habis -> model Gemini lain -> Groq -> lokal."""

import json

import httpx as real_httpx

from app import llm
from app.api import chat as chat_module
from app.core.config import get_settings
from tests.test_chat import FakeStream, hit, login, ollama_lines, parse_sse
from tests.test_llm_switch import FakeResponse

SSE_LINE = "data: " + json.dumps({"choices": [{"delta": {"content": "Minimal 60 poin [1]."}}]})
DAILY = json.dumps({"error": {"code": 429, "details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}})


def enable(monkeypatch, fallbacks="gemini:gemini-cadangan,groq"):
    s = get_settings()
    monkeypatch.setattr(s, "commercial_llm_enabled", True)
    monkeypatch.setattr(s, "groq_api_key", "groq-key")
    monkeypatch.setattr(s, "gemini_api_key", "gemini-key")
    monkeypatch.setattr(s, "gemini_model", "gemini-utama")
    monkeypatch.setattr(s, "llm_default", "gemini")
    monkeypatch.setattr(s, "llm_fallbacks", fallbacks)


def http_error(url, code, body="", headers=None):
    req = real_httpx.Request("POST", url)
    resp = real_httpx.Response(code, request=req, text=body, headers=headers or {})
    return real_httpx.HTTPStatusError(str(code), request=req, response=resp)


class Backend:
    """rag + penyedia LLM palsu. failing: model -> (kode HTTP, isi galat)."""

    def __init__(self, failing=None, answer="Jawaban [1]."):
        self.failing, self.answer, self.models = failing or {}, answer, []

    def post(self, url, json=None, timeout=None, headers=None):
        if url.endswith("/search"):
            return FakeResponse({"hits": [hit(1)]})
        model = json.get("model") if "/api/chat" not in url else "lokal"
        self.models.append(model)
        if model in self.failing:
            code, body = self.failing[model]
            raise http_error(url, code, body)
        if "/api/chat" in url:
            return FakeResponse({"message": {"content": self.answer}})
        return FakeResponse({"choices": [{"message": {"content": self.answer}}]})


def test_urutan_rantai(monkeypatch):
    enable(monkeypatch)
    primary = llm.default()
    assert [p.key for p in llm.chain(primary)] == [
        ("gemini", "gemini-utama"), ("gemini", "gemini-cadangan"), ("groq", "openai/gpt-oss-120b"), ("lokal", get_settings().ollama_model)]


def test_cadangan_melewati_penyedia_tanpa_key_dan_duplikat(monkeypatch):
    enable(monkeypatch, fallbacks="mistral, gemini, gemini:gemini-cadangan, gemini:gemini-cadangan, ,groq")
    assert [p.key for p in llm.fallbacks()] == [("gemini", "gemini-utama"), ("gemini", "gemini-cadangan"), ("groq", "openai/gpt-oss-120b")]
    assert [p.key for p in llm.chain(llm.default())][:3] == [("gemini", "gemini-utama"), ("gemini", "gemini-cadangan"), ("groq", "openai/gpt-oss-120b")]


def test_lokal_tidak_punya_cadangan_cloud(monkeypatch):
    enable(monkeypatch)
    assert [p.code for p in llm.chain(llm.local())] == ["lokal"]


def test_kuota_harian_habis_dijawab_model_cadangan_lalu_diistirahatkan(client, make_user, monkeypatch):
    login(client, make_user)
    enable(monkeypatch)
    backend = Backend(failing={"gemini-utama": (429, DAILY)})
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    body = client.post("/api/chat", json={"question": "berapa poin TAK?"}).json()
    assert body["llm_used"] == "Gemini (gemini-cadangan)"
    assert "batas kuota harian" in body["llm_note"] and "Dijawab model cadangan Gemini (gemini-cadangan)" in body["llm_note"]
    assert backend.models == ["gemini-utama", "gemini-cadangan"]
    # Pertanyaan berikutnya tidak menunggu kegagalan yang sama: model utama sedang diistirahatkan.
    body = client.post("/api/chat", json={"question": "kapan wisuda?"}).json()
    assert backend.models[2:] == ["gemini-cadangan"] and "batas kuota harian" in body["llm_note"]
    assert [r["model"] for r in llm.resting_status()] == ["gemini-utama"]
    assert llm.resting_status()[0]["seconds_left"] > 600


def test_semua_cloud_gagal_dijawab_lokal(client, make_user, monkeypatch):
    login(client, make_user)
    enable(monkeypatch)
    backend = Backend(failing={"gemini-utama": (429, DAILY), "gemini-cadangan": (503, ""), "openai/gpt-oss-120b": (429, "")})
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    body = client.post("/api/chat", json={"question": "berapa poin TAK?"}).json()
    assert body["llm_used"].startswith("Lokal") and body["llm_note"].startswith("Dijawab model lokal")
    assert backend.models == ["gemini-utama", "gemini-cadangan", "openai/gpt-oss-120b", "lokal"]


def test_pertanyaan_sensitif_tidak_pernah_ke_cadangan_cloud(client, make_user, monkeypatch):
    login(client, make_user)
    enable(monkeypatch)
    backend = Backend()
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    body = client.post("/api/chat", json={"question": "NIM saya 1202220123, cara cuti?"}).json()
    assert body["llm_used"].startswith("Lokal") and backend.models == ["lokal"]


def test_stream_pindah_ke_cadangan_sebelum_teks_tampil(client, make_user, monkeypatch):
    login(client, make_user)
    enable(monkeypatch)
    monkeypatch.setattr(chat_module.httpx, "post", Backend().post)
    opened = []

    class Failing:
        def __init__(self, url):
            self.url = url

        def __enter__(self):
            raise http_error(self.url, 429, DAILY)

        def __exit__(self, *a):
            return False

    def _stream(method, url, json=None, timeout=None, headers=None):
        opened.append(json["model"])
        if json["model"] == "gemini-utama":
            return Failing(url)
        return FakeStream([SSE_LINE, "data: [DONE]"])

    monkeypatch.setattr(chat_module.httpx, "stream", _stream)
    events = parse_sse(client.post("/api/chat/stream", json={"question": "poin TAK?"}).text)
    done = events[-1][1]
    assert done["answer"] == "Minimal 60 poin [1]." and done["llm_used"] == "Gemini (gemini-cadangan)"
    assert opened == ["gemini-utama", "gemini-cadangan"]


def test_stream_semua_cloud_istirahat_langsung_lokal(client, make_user, monkeypatch):
    login(client, make_user)
    enable(monkeypatch, fallbacks="")
    monkeypatch.setattr(chat_module.httpx, "post", Backend().post)
    llm.rest(llm.default(), llm.LLMError("HTTP 429", "batas kuota harian", 900))
    monkeypatch.setattr(chat_module.httpx, "stream", lambda *a, **k: FakeStream(ollama_lines("Jawaban lokal [1].")))
    done = parse_sse(client.post("/api/chat/stream", json={"question": "poin TAK?"}).text)[-1][1]
    assert done["llm_used"].startswith("Lokal") and "batas kuota harian" in done["llm_note"]


def test_lama_istirahat_dari_jenis_galat():
    url = "https://contoh"
    assert llm._error(http_error(url, 429, DAILY)).cooldown == 15 * 60
    assert llm._error(http_error(url, 429, DAILY)).reason == "batas kuota harian"
    gemini_minute = json.dumps({"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"}]}})
    assert llm._error(http_error(url, 429, gemini_minute)).cooldown == 17
    assert llm._error(http_error(url, 429, "", {"retry-after": "2"})).cooldown == 5  # batas bawah
    assert llm._error(http_error(url, 429, "")).cooldown == 60
    assert llm._error(http_error(url, 401, "")).reason == "kunci API ditolak"
    assert llm._error(real_httpx.ReadTimeout("t")).cooldown == 60


def test_istirahat_berakhir(monkeypatch):
    enable(monkeypatch)
    p = llm.default()
    llm.rest(p, llm.LLMError("x", "batas kuota", 60))
    assert llm.resting_reason(p) == "batas kuota"
    now = llm.time.monotonic()
    monkeypatch.setattr(llm.time, "monotonic", lambda: now + 61)
    assert llm.resting_reason(p) is None and llm.resting_status() == []


def test_status_model_untuk_admin(client, make_user, monkeypatch):
    from tests.conftest import PASSWORD

    enable(monkeypatch)
    make_user(email="admin@example.test", role="admin")
    client.post("/api/auth/login", json={"email": "admin@example.test", "password": PASSWORD})
    llm.rest(llm.default(), llm.LLMError("HTTP 429", "batas kuota harian", 900))
    body = client.get("/api/admin/stats/llm").json()
    assert [(p["role"], p["model"]) for p in body["chain"]] == [
        ("utama", "gemini-utama"), ("cadangan", "gemini-cadangan"), ("cadangan", "openai/gpt-oss-120b"), ("lokal", get_settings().ollama_model)]
    assert body["chain"][0]["resting_reason"] == "batas kuota harian" and body["chain"][1]["resting_reason"] is None
    assert body["cache_entries"] == 0


def test_status_model_tertutup_bagi_mahasiswa(client, make_user):
    login(client, make_user)
    assert client.get("/api/admin/stats/llm").status_code == 403
