"""Pilihan model lokal/komersial (seperti proyek KP)."""

import json

from app import llm
from app.api import chat as chat_module
from app.core.config import get_settings
from tests.test_chat import FakeStream, hit, login, parse_sse


class FakeResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def enable_groq(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "commercial_llm_enabled", True)
    monkeypatch.setattr(s, "groq_api_key", "test-key")


def recording_post(calls, answer="Jawaban [1]."):
    def _post(url, json=None, timeout=None, headers=None):
        calls.append((url, json, headers))
        if url.endswith("/search"):
            return FakeResponse({"hits": [hit(1)]})
        if "groq.com" in url:
            return FakeResponse({"choices": [{"message": {"content": answer}}]})
        return FakeResponse({"message": {"content": answer}})

    return _post


def test_bawaan_hanya_model_lokal(client, make_user):
    login(client, make_user)
    models = client.get("/api/chat/models").json()
    assert [m["code"] for m in models] == ["lokal"]


def test_komersial_muncul_hanya_bila_diaktifkan_dan_ada_key(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(get_settings(), "groq_api_key", "test-key")
    assert [m["code"] for m in client.get("/api/chat/models").json()] == ["lokal"]  # belum diaktifkan
    monkeypatch.setattr(get_settings(), "commercial_llm_enabled", True)
    assert [m["code"] for m in client.get("/api/chat/models").json()] == ["lokal", "groq"]


def test_pertanyaan_biasa_ke_groq(client, make_user, monkeypatch):
    login(client, make_user)
    enable_groq(monkeypatch)
    calls = []
    monkeypatch.setattr(chat_module.httpx, "post", recording_post(calls))
    body = client.post("/api/chat", json={"question": "berapa poin TAK?", "model": "groq"}).json()
    assert body["llm_used"].startswith("Groq") and body["llm_note"] is None
    llm_call = [c for c in calls if "groq.com" in c[0]][0]
    assert llm_call[2]["Authorization"] == "Bearer test-key"
    detail = client.get(f"/api/chat/conversations/{body['conversation_id']}").json()
    assert detail["messages"][-1]["llm_used"].startswith("Groq")


def test_pertanyaan_berdata_pribadi_dipaksa_lokal(client, make_user, monkeypatch):
    login(client, make_user)
    enable_groq(monkeypatch)
    calls = []
    monkeypatch.setattr(chat_module.httpx, "post", recording_post(calls))
    body = client.post("/api/chat", json={"question": "NIM saya 1202220123, cara cuti?", "model": "groq"}).json()
    assert body["llm_used"].startswith("Lokal") and "sensitif" in body["llm_note"]
    assert not any("groq.com" in c[0] for c in calls)


def test_kata_sensitif_dipaksa_lokal(client, make_user, monkeypatch):
    login(client, make_user)
    enable_groq(monkeypatch)
    calls = []
    monkeypatch.setattr(chat_module.httpx, "post", recording_post(calls))
    body = client.post("/api/chat", json={"question": "saya sakit lama, bisa cuti?", "model": "groq"}).json()
    assert body["llm_used"].startswith("Lokal")
    assert not any("groq.com" in c[0] for c in calls)


def test_tanpa_pilihan_memakai_model_bawaan(client, make_user, monkeypatch):
    login(client, make_user)
    enable_groq(monkeypatch)
    monkeypatch.setattr(get_settings(), "llm_default", "groq")
    calls = []
    monkeypatch.setattr(chat_module.httpx, "post", recording_post(calls))
    assert [m["code"] for m in client.get("/api/chat/models").json() if m["default"]] == ["groq"]
    body = client.post("/api/chat", json={"question": "berapa poin TAK?"}).json()
    assert body["llm_used"].startswith("Groq")
    body = client.post("/api/chat", json={"question": "NIM saya 1202220123, cara cuti?"}).json()
    assert body["llm_used"].startswith("Lokal") and "sensitif" in body["llm_note"]


def test_model_bawaan_tidak_tersedia_pakai_lokal(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(get_settings(), "llm_default", "groq")  # komersial belum diaktifkan
    monkeypatch.setattr(chat_module.httpx, "post", recording_post([]))
    assert client.post("/api/chat", json={"question": "poin TAK?"}).json()["llm_used"].startswith("Lokal")


def test_model_tidak_tersedia_kembali_ke_lokal(client, make_user, monkeypatch):
    login(client, make_user)
    calls = []
    monkeypatch.setattr(chat_module.httpx, "post", recording_post(calls))
    body = client.post("/api/chat", json={"question": "poin TAK?", "model": "groq"}).json()
    assert body["llm_used"].startswith("Lokal") and body["llm_note"] == "model yang dipilih tidak tersedia"


def test_stream_groq_format_openai(client, make_user, monkeypatch):
    login(client, make_user)
    enable_groq(monkeypatch)
    monkeypatch.setattr(chat_module.httpx, "post", recording_post([]))
    lines = [
        "data: " + json.dumps({"choices": [{"delta": {"content": "Minimal 60 "}}]}),
        "",
        "data: " + json.dumps({"choices": [{"delta": {"content": "poin [1]."}}]}),
        "data: [DONE]",
    ]
    monkeypatch.setattr(chat_module.httpx, "stream", lambda *a, **k: FakeStream(lines))
    events = parse_sse(client.post("/api/chat/stream", json={"question": "poin TAK?", "model": "groq"}).text)
    done = events[-1][1]
    assert done["answer"] == "Minimal 60 poin [1]." and done["llm_used"].startswith("Groq")


def test_sitasi_gaya_gpt_oss_dinormalkan(client, make_user, monkeypatch):
    login(client, make_user)
    enable_groq(monkeypatch)
    monkeypatch.setattr(chat_module.httpx, "post", recording_post([], answer="Minimal **60 poin**【1†Nota】."))
    body = client.post("/api/chat", json={"question": "poin TAK?", "model": "groq"}).json()
    assert body["answer"] == "Minimal 60 poin [1]."
    assert [s["number"] for s in body["sources"]] == [1]


def test_kuota_cloud_habis_dialihkan_ke_lokal(client, make_user, monkeypatch):
    import httpx as real_httpx

    login(client, make_user)
    enable_groq(monkeypatch)
    calls = []

    def _post(url, json=None, timeout=None, headers=None):
        calls.append(url)
        if url.endswith("/search"):
            return FakeResponse({"hits": [hit(1)]})
        if "groq.com" in url:
            req = real_httpx.Request("POST", url)
            raise real_httpx.HTTPStatusError("429", request=req, response=real_httpx.Response(429, request=req))
        return FakeResponse({"message": {"content": "Jawaban lokal [1]."}})

    monkeypatch.setattr(chat_module.httpx, "post", _post)
    body = client.post("/api/chat", json={"question": "poin TAK?", "model": "groq"}).json()
    assert body["answer"] == "Jawaban lokal [1]."
    assert body["llm_used"].startswith("Lokal") and "batas kuota" in body["llm_note"]


def test_stream_kuota_cloud_habis_dialihkan_ke_lokal(client, make_user, monkeypatch):
    import httpx as real_httpx
    from tests.test_chat import ollama_lines

    login(client, make_user)
    enable_groq(monkeypatch)
    monkeypatch.setattr(chat_module.httpx, "post", recording_post([]))

    class Limited:
        def __enter__(self):
            req = real_httpx.Request("POST", "https://api.groq.com")
            raise real_httpx.HTTPStatusError("429", request=req, response=real_httpx.Response(429, request=req))

        def __exit__(self, *a):
            return False

    def _stream(method, url, json=None, timeout=None, headers=None):
        return Limited() if "groq.com" in url else FakeStream(ollama_lines("Jawaban lokal [1]."))

    monkeypatch.setattr(chat_module.httpx, "stream", _stream)
    events = parse_sse(client.post("/api/chat/stream", json={"question": "poin TAK?", "model": "groq"}).text)
    done = events[-1][1]
    assert done["answer"] == "Jawaban lokal [1]." and done["llm_used"].startswith("Lokal")
    assert "batas kuota" in done["llm_note"]


def test_choose_hanya_bisa_memindah_ke_lokal(monkeypatch):
    enable_groq(monkeypatch)
    p, note = llm.choose("groq", "jadwal wisuda?", [])
    assert p.code == "groq" and note is None
    p, note = llm.choose("lokal", "jadwal wisuda?", [])
    assert p.code == "lokal"


def test_simbol_latex_gemini_dinormalkan():
    assert chat_module._normalize(r"IPS $\le$ 3,50 dan $>$ 3,50 [1]") == "IPS ≤ 3,50 dan > 3,50 [1]"
    # Rumus berisi angka (ditemukan eval RAGAS 16 Des: mahasiswa melihat "$\le 3,00$" mentah).
    assert chat_module._normalize(r"IPS $\le 3,00$ maksimal 20 SKS [1]") == "IPS ≤ 3,00 maksimal 20 SKS [1]"
    assert chat_module._normalize(r"IPK $\geq 3,50$ dan nilai $\ge$ B, potongan $50\%$") == "IPK ≥ 3,50 dan nilai ≥ B, potongan 50%"
    # Bukan rumus: dibiarkan.
    assert chat_module._normalize("Biaya $5 dan $10 per halaman") == "Biaya $5 dan $10 per halaman"
    assert chat_module._normalize(r"$\frac{1}{2}$") == r"$\frac{1}{2}$"


def test_aturan_batas_akhir_hanya_untuk_model_cloud(monkeypatch):
    """Aturan 9 (tanggal awal bukan batas akhir) dikirim ke model cloud, tidak ke model lokal; bila rantai cadangan
    jatuh ke model lokal, prompt yang dikirim ikut berganti."""
    from app.api import chat

    cloud = llm.Provider(code="gemini", label="Gemini", model="m", url="http://x", api_key="k")
    local = next(p for p in llm.available() if p.code == llm.LOCAL)
    assert chat.DEADLINE_RULE in chat.system_prompt(cloud)
    assert chat.DEADLINE_RULE not in chat.system_prompt(local)

    sent: list[tuple[str, str]] = []

    def fake_generate(p, messages, read_timeout=None):
        sent.append((p.code, messages[0]["content"]))
        if p.code != llm.LOCAL:
            raise llm.LLMError("HTTP 503", "server penyedia sedang sibuk", 30.0)
        return "jawaban [1]"

    monkeypatch.setattr(llm, "generate", fake_generate)
    monkeypatch.setattr(llm, "chain", lambda primary: [cloud, local])
    monkeypatch.setattr(llm, "resting_reason", lambda p: None)
    monkeypatch.setattr(llm, "rest", lambda p, exc: None)
    text, used, _ = llm.generate_any(cloud, chat._messages("Kapan batas pembayaran?", []))
    assert (text, used.code) == ("jawaban [1]", llm.LOCAL)
    assert [(code, chat.DEADLINE_RULE in prompt) for code, prompt in sent] == [("gemini", True), (llm.LOCAL, False)]


def test_model_cloud_yang_diam_dialihkan_ke_cadangan(monkeypatch):
    """Model cloud yang tidak mengirim apa pun dalam llm_first_token_seconds dilewati (bukan ditunggu 60 detik),
    lalu diistirahatkan supaya permintaan berikutnya langsung ke model cadangan."""
    import httpx

    quiet = llm.Provider(code="gemini", label="Gemini", model="a", url="http://diam", api_key="k")
    backup = llm.Provider(code="groq", label="Groq", model="b", url="http://cadangan", api_key="k")
    timeouts = []

    def fake_stream(method, url, **kw):
        timeouts.append(kw["timeout"])
        if url == "http://diam":
            raise httpx.ReadTimeout("tidak ada data")
        return FakeStream(["data: " + json.dumps({"choices": [{"delta": {"content": "Halo [1]."}}]}), "data: [DONE]"])

    rested = {}
    monkeypatch.setattr(llm.httpx, "stream", fake_stream)
    monkeypatch.setattr(llm, "chain", lambda primary: [quiet, backup])
    monkeypatch.setattr(llm, "resting_reason", lambda p: None)
    monkeypatch.setattr(llm, "rest", lambda p, exc: rested.setdefault(p.code, exc))

    used, why, pieces = llm.open_stream(quiet, [{"role": "user", "content": "x"}])
    assert (used.code, why, "".join(pieces)) == ("groq", "waktu habis", "Halo [1].")
    assert rested["gemini"].cooldown == 60.0
    s = get_settings()
    assert [(t.read, t.connect) for t in timeouts] == [(s.llm_first_token_seconds, s.commercial_timeout_seconds)] * 2


def test_langkah_singkat_sebelum_menjawab_memakai_batas_kata_pertama(monkeypatch):
    """Kueri alternatif (dan pemahaman pertanyaan lanjutan) ditunggu pengguna, jadi tidak boleh menunggu 60 detik."""
    from app import contextualize

    seen = {}

    def fake_generate_any(primary, messages, read_timeout=None):
        seen["read_timeout"] = read_timeout
        return "syarat cuti akademik\nprosedur cuti", primary, None

    monkeypatch.setattr(llm, "generate_any", fake_generate_any)
    p = llm.Provider(code="gemini", label="Gemini", model="a", url="http://x", api_key="k")
    assert contextualize.alternative_queries("cara cuti?", p)
    assert seen["read_timeout"] == get_settings().llm_first_token_seconds


def test_batas_kata_pertama_berlaku_total_bukan_per_operasi(monkeypatch):
    """Model yang menggantung tanpa memicu timeout httpx (mis. header datang, lalu diam) tetap dilewati tepat
    setelah llm_first_token_seconds."""
    import threading
    import time

    release = threading.Event()

    class HangingStream(FakeStream):
        def iter_lines(self):
            release.wait(10)  # model yang menggantung; dilepas di akhir uji
            yield from ()

    hanging = llm.Provider(code="gemini", label="Gemini", model="a", url="http://gantung", api_key="k")
    backup = llm.Provider(code="groq", label="Groq", model="b", url="http://cadangan", api_key="k")

    def fake_stream(method, url, **kw):
        if url == "http://gantung":
            return HangingStream([])
        return FakeStream(["data: " + json.dumps({"choices": [{"delta": {"content": "Halo [1]."}}]}), "data: [DONE]"])

    monkeypatch.setattr(get_settings(), "llm_first_token_seconds", 0.3)
    monkeypatch.setattr(llm.httpx, "stream", fake_stream)
    monkeypatch.setattr(llm, "chain", lambda primary: [hanging, backup])
    monkeypatch.setattr(llm, "resting_reason", lambda p: None)
    monkeypatch.setattr(llm, "rest", lambda p, exc: None)
    try:
        start = time.perf_counter()
        used, why, pieces = llm.open_stream(hanging, [{"role": "user", "content": "x"}])
        assert (used.code, why, "".join(pieces)) == ("groq", "waktu habis", "Halo [1].")
        assert time.perf_counter() - start < 2
    finally:
        release.set()


def test_batas_tunggu_singkat_tidak_berlaku_untuk_model_lokal(monkeypatch):
    """Model lokal ujung rantai (tidak ada cadangan lagi), jadi langkah singkat tetap menunggunya."""
    import time

    local = next(p for p in llm.available() if p.code == llm.LOCAL)

    def slow_local(p, messages, read_timeout=None):
        time.sleep(0.5)
        return "Kapan batas pembayaran BPP?"

    monkeypatch.setattr(llm, "generate", slow_local)
    monkeypatch.setattr(llm, "chain", lambda primary: [local])
    text, used, _ = llm.generate_any(local, [{"role": "user", "content": "x"}], read_timeout=0.1)
    assert (text, used.code) == ("Kapan batas pembayaran BPP?", llm.LOCAL)
