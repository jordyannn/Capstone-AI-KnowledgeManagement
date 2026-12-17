"""Memori percakapan, pencarian ulang, dan kategori topik (rapat 27 Nov 2026)."""

import pytest

from app import llm
from app.api import chat as chat_module
from app.contextualize import Turn, alternative_queries, needs_context, standalone
from app.core.config import get_settings
from app.topics import classify, classify_thread
from tests.test_chat import FakeResponse, FakeStream, hit, login, ollama_lines, parse_sse


class FakeBackend:
    """Meniru layanan rag + Ollama. Peran panggilan model dibedakan dari prompt sistemnya."""

    def __init__(self, answers, rewrite="", queries="", hits=None):
        self.answers, self.rewrite, self.queries = list(answers), rewrite, queries
        self.hits = hits or (lambda q: [hit(1)])
        self.searched, self.answer_prompts, self.urls, self.rewrites = [], [], [], 0

    def post(self, url, json=None, timeout=None, headers=None):
        self.urls.append(url)
        if url.endswith("/search"):
            self.searched.append(json["query"])
            return FakeResponse({"hits": self.hits(json["query"])})
        system = json["messages"][0]["content"]
        if "menulis ulang" in system:
            self.rewrites += 1
            text = self.rewrite
        elif "kueri pencarian lain" in system:
            text = self.queries
        else:
            self.answer_prompts.append(json["messages"][1]["content"])
            text = self.answers.pop(0)
        if "groq.com" in url:
            return FakeResponse({"choices": [{"message": {"content": text}}]})
        return FakeResponse({"message": {"content": text}})


def ask(client, question, conversation_id=None, **extra):
    r = client.post("/api/chat", json={"question": question, "conversation_id": conversation_id, **extra})
    assert r.status_code == 200
    return r.json()


@pytest.mark.parametrize("q", ["kalau D3?", "syaratnya apa saja?", "berapa lama durasi maksimal untuk yang tadi?"])
def test_pertanyaan_lanjutan_dikenali(q):
    assert needs_context(q)


def test_pertanyaan_lengkap_tidak_ditulis_ulang():
    assert not needs_context("Berapa poin TAK minimal untuk lulus program sarjana reguler?")


def test_lanjutan_dicari_dan_dijawab_dengan_pertanyaan_lengkap(client, make_user, monkeypatch):
    login(client, make_user)
    full = "Berapa poin TAK minimal untuk program D3?"
    fake = FakeBackend(["Minimal 60 poin [1].", "Minimal 45 poin [1]."], rewrite=full)
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    first = ask(client, "Berapa poin TAK minimal untuk lulus sarjana?")
    assert first["interpreted_as"] is None and fake.rewrites == 0
    second = ask(client, "kalau D3?", first["conversation_id"])
    assert second["interpreted_as"] == full
    assert fake.searched[-1] == full and fake.answer_prompts[-1].endswith(full)
    # Yang tersimpan di riwayat tetap kata-kata mahasiswa sendiri.
    detail = client.get(f"/api/chat/conversations/{first['conversation_id']}").json()
    assert [m["content"] for m in detail["messages"] if m["sender"] == "mahasiswa"][-1] == "kalau D3?"


def test_percakapan_baru_tidak_membawa_memori(client, make_user, monkeypatch):
    login(client, make_user)
    fake = FakeBackend(["A [1].", "B [1]."], rewrite="tidak dipakai")
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    ask(client, "Berapa poin TAK minimal untuk lulus sarjana?")
    assert ask(client, "kalau D3?")["interpreted_as"] is None and fake.rewrites == 0


def test_memori_bisa_dimatikan(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(get_settings(), "chat_memory_turns", 0)
    fake = FakeBackend(["A [1].", "B [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    cid = ask(client, "Berapa poin TAK minimal untuk lulus sarjana?")["conversation_id"]
    assert ask(client, "kalau D3?", cid)["interpreted_as"] is None and fake.rewrites == 0


@pytest.mark.parametrize("bad", ["", "Minimal 45 poin untuk D3", "x" * 400])
def test_tulis_ulang_yang_mencurigakan_ditolak(monkeypatch, bad):
    monkeypatch.setattr(llm, "generate", lambda p, m, read_timeout=None: bad)
    turns = [Turn("Berapa poin TAK minimal?", "Minimal 60 poin [1].")]
    assert standalone("kalau D3?", turns, llm.local()) == "Berapa poin TAK minimal? kalau D3?"


@pytest.mark.parametrize("first", ["NIM saya 1202220123, bagaimana cara cuti akademik?", "saya sakit lama, bagaimana cara cuti akademik?"])
def test_riwayat_sensitif_tidak_dikirim_ke_cloud(client, make_user, monkeypatch, first):
    login(client, make_user)
    monkeypatch.setattr(get_settings(), "commercial_llm_enabled", True)
    monkeypatch.setattr(get_settings(), "groq_api_key", "test-key")
    fake = FakeBackend(["A [1].", "B [1]."], rewrite="Apa syarat cuti akademik?")
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    cid = ask(client, first, model="groq")["conversation_id"]
    body = ask(client, "syaratnya apa?", cid, model="groq")
    assert body["llm_used"].startswith("Lokal")
    assert not any("groq.com" in u for u in fake.urls)


def test_pencarian_ulang_menemukan_jawaban(client, make_user, monkeypatch):
    login(client, make_user)
    fake = FakeBackend(
        ["TIDAK_DITEMUKAN", "Batasnya 5 September [1]."],
        queries="1. perwalian dan registrasi semester\n- jadwal registrasi",
        hits=lambda q: [hit(2)] if "registrasi" in q else [hit(1)],
    )
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    body = ask(client, "Kapan batas ambil mata kuliah semester ini?")
    assert body["escalate"] is False and body["sources"][0]["page"] == 2
    assert fake.searched[1:] == ["perwalian dan registrasi semester", "jadwal registrasi"]


def test_pencarian_ulang_tanpa_potongan_baru_langsung_eskalasi(client, make_user, monkeypatch):
    login(client, make_user)
    fake = FakeBackend(["TIDAK_DITEMUKAN"], queries="istilah lain")
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    assert ask(client, "Kapan batas ambil mata kuliah semester ini?")["escalate"] is True
    assert len(fake.answer_prompts) == 1


def test_di_luar_topik_tidak_dicari_ulang(monkeypatch):
    monkeypatch.setattr(llm, "generate", lambda p, m, read_timeout=None: "DI_LUAR_TOPIK")
    assert alternative_queries("Bagaimana resep rendang?", llm.local()) == []


def test_stream_pencarian_ulang(client, make_user, monkeypatch):
    login(client, make_user)
    fake = FakeBackend([], queries="jadwal registrasi", hits=lambda q: [hit(2)] if "registrasi" in q else [hit(1)])
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    streams = [ollama_lines("TIDAK_", "DITEMUKAN"), ollama_lines("Batasnya tanggal 5 ", "September [1].")]
    monkeypatch.setattr(chat_module.httpx, "stream", lambda *a, **k: FakeStream(streams.pop(0)))
    events = parse_sse(client.post("/api/chat/stream", json={"question": "Kapan batas ambil mata kuliah semester ini?"}).text)
    assert [e[0] for e in events][0] == "status" and events[-1][1]["escalate"] is False
    assert "TIDAK" not in "".join(e[1]["text"] for e in events if e[0] == "token")


@pytest.mark.parametrize(
    "question, topic",
    [
        ("Apa syarat sidang TA?", "tugas_akhir"),
        ("berapa poin tak minimal", "tak"),
        ("bisa tidak bayar dicicil?", "keuangan"),  # "tidak" bukan TAK
        ("Kapan batas KRS?", "registrasi"),
        ("minimal skor EPrT berapa", "bahasa"),
        ("flexible week kapan", "jadwal"),
        ("syarat ambil KP", "kppm_magang"),
        ("resep rendang", "lainnya"),
    ],
)
def test_kategori_topik(question, topic):
    assert classify(question) == topic


def test_lanjutan_mengikuti_topik_sebelumnya():
    assert classify_thread(["berapa poin TAK?", "kalau D3?", "resep rendang padang yang paling enak"]) == ["tak", "tak", "lainnya"]


def test_statistik_per_topik(client, make_user, monkeypatch):
    from tests.test_support import login as login_as

    make_user(email="a@example.test", role="mahasiswa")
    make_user(email="admin@example.test", role="admin")
    login_as(client, "a@example.test")
    fake = FakeBackend(["60 [1].", "TIDAK_DITEMUKAN"], rewrite="poin TAK D3?")
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    cid = ask(client, "Berapa poin TAK minimal untuk lulus sarjana?")["conversation_id"]
    ask(client, "kalau D3?", cid)
    login_as(client, "admin@example.test")
    assert client.get("/api/admin/stats").json()["by_topic"] == [
        {"code": "tak", "label": "TAK & kemahasiswaan", "questions": 2, "escalated": 1}
    ]


@pytest.mark.parametrize(
    "question, rewrite",
    [
        # Uji 16 Des 2026 (model lokal): disalin apa adanya padahal topiknya hanya rujukan "-nya".
        ("pendaftarannya kapan?", "pendaftarannya kapan?"),
        # ... atau malah dijawab, bukan ditulis ulang menjadi pertanyaan.
        ("bikinnya di mana?", "Surat Keputusan Tugas Akhir dibuat di kantor Dekan Fakultas."),
    ],
)
def test_tulis_ulang_yang_gagal_diganti_pertanyaan_sebelumnya(monkeypatch, question, rewrite):
    monkeypatch.setattr(llm, "generate", lambda p, m, read_timeout=None: rewrite)
    turns = [Turn("Apa syarat wisuda?", "Syaratnya lulus yudisium [1].")]
    assert standalone(question, turns, llm.local()) == f"Apa syarat wisuda? {question}"


def test_tulis_ulang_yang_baik_tetap_dipakai(monkeypatch):
    monkeypatch.setattr(llm, "generate", lambda p, m, read_timeout=None: "Kapan pendaftaran wisuda?")
    turns = [Turn("Apa syarat wisuda?", "Syaratnya lulus yudisium [1].")]
    assert standalone("pendaftarannya kapan?", turns, llm.local()) == "Kapan pendaftaran wisuda?"
    # Pertanyaan yang menyebut topik sendiri boleh disalin apa adanya (ganti topik).
    monkeypatch.setattr(llm, "generate", lambda p, m, read_timeout=None: "Kapan batas pembayaran BPP?")
    assert standalone("Kapan batas pembayaran BPP?", turns, llm.local()) == "Kapan batas pembayaran BPP?"
