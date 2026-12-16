"""Cache jawaban dan umpan balik jawaban (16 Des 2026)."""

from app import answer_cache
from app.api import chat as chat_module
from app.core.config import get_settings
from tests.conftest import PASSWORD
from tests.test_chat import FakeResponse, FakeStream, hit, login, ollama_lines, parse_sse


class Backend:
    def __init__(self, answers, hits=None):
        self.answers = list(answers)
        self.hits = hits or [hit(1)]
        self.llm_calls = 0

    def post(self, url, json=None, timeout=None, headers=None):
        if url.endswith("/search"):
            return FakeResponse({"hits": self.hits})
        self.llm_calls += 1
        return FakeResponse({"message": {"content": self.answers.pop(0)}})


def ask(client, question, **extra):
    r = client.post("/api/chat", json={"question": question, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_pertanyaan_sama_dijawab_dari_cache(client, make_user, monkeypatch):
    login(client, make_user)
    backend = Backend(["Minimal 60 poin [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    first = ask(client, "Berapa poin TAK minimal?")
    # Huruf besar/kecil dan tanda baca tidak membedakan pertanyaan.
    second = ask(client, "berapa  poin TAK minimal")
    assert backend.llm_calls == 1
    assert first["cached"] is False and second["cached"] is True
    assert second["answer"] == first["answer"] and second["sources"] == first["sources"]
    assert second["llm_used"] == first["llm_used"] and second["message_id"] != first["message_id"]
    assert answer_cache.stats()["hits"] == 1


def test_isi_dokumen_berubah_tidak_memakai_cache(client, make_user, monkeypatch):
    login(client, make_user)
    backend = Backend(["Jawaban lama [1].", "Jawaban baru [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    ask(client, "Berapa poin TAK minimal?")
    backend.hits = [dict(hit(1), text="isi yang sudah diperbarui")]
    assert ask(client, "Berapa poin TAK minimal?")["answer"] == "Jawaban baru [1]."
    assert backend.llm_calls == 2


def test_eskalasi_tidak_di_cache(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(get_settings(), "chat_retry_search", False)
    backend = Backend(["TIDAK_DITEMUKAN", "Ternyata ada [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    assert ask(client, "Apa itu SKPI?")["escalate"] is True
    second = ask(client, "Apa itu SKPI?")
    assert second["escalate"] is False and second["cached"] is False and backend.llm_calls == 2


def test_pertanyaan_berdata_pribadi_tidak_di_cache(client, make_user, monkeypatch):
    login(client, make_user)
    backend = Backend(["A [1].", "B [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    ask(client, "NIM saya 1202220123, cara cuti?")
    assert ask(client, "NIM saya 1202220123, cara cuti?")["cached"] is False
    assert backend.llm_calls == 2


def test_cache_bisa_dimatikan(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(get_settings(), "chat_cache_enabled", False)
    backend = Backend(["A [1].", "B [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    ask(client, "Berapa poin TAK minimal?")
    assert ask(client, "Berapa poin TAK minimal?")["answer"] == "B [1]."


def test_stream_dari_cache(client, make_user, monkeypatch):
    login(client, make_user)
    backend = Backend(["Minimal 60 poin [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    ask(client, "Berapa poin TAK minimal?")
    monkeypatch.setattr(chat_module.httpx, "stream", lambda *a, **k: FakeStream(ollama_lines("tidak dipakai")))
    events = parse_sse(client.post("/api/chat/stream", json={"question": "Berapa poin TAK minimal?"}).text)
    assert [e[0] for e in events] == ["token", "done"]
    assert events[0][1]["text"] == "Minimal 60 poin [1]."
    assert events[1][1]["cached"] is True and events[1][1]["message_id"]


def test_stream_menyimpan_ke_cache(client, make_user, monkeypatch):
    login(client, make_user)
    backend = Backend([])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    monkeypatch.setattr(chat_module.httpx, "stream", lambda *a, **k: FakeStream(ollama_lines("Minimal ", "60 poin [1].")))
    client.post("/api/chat/stream", json={"question": "Berapa poin TAK minimal?"})
    assert ask(client, "Berapa poin TAK minimal?")["cached"] is True and backend.llm_calls == 0


def test_umpan_balik_disimpan_dan_dihitung(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", Backend(["A [1]."]).post)
    body = ask(client, "Berapa poin TAK minimal?")
    r = client.post(f"/api/chat/messages/{body['message_id']}/feedback", json={"value": "membantu"})
    assert r.status_code == 204
    detail = client.get(f"/api/chat/conversations/{body['conversation_id']}").json()
    assert detail["messages"][-1]["feedback"] == "membantu"
    assert client.post(f"/api/chat/messages/{body['message_id']}/feedback", json={"value": None}).status_code == 204
    detail = client.get(f"/api/chat/conversations/{body['conversation_id']}").json()
    assert detail["messages"][-1]["feedback"] is None
    assert client.post(f"/api/chat/messages/{body['message_id']}/feedback", json={"value": "bagus"}).status_code == 422


def test_umpan_balik_tidak_membantu_membuang_cache(client, make_user, monkeypatch):
    login(client, make_user)
    backend = Backend(["Jawaban keliru [1].", "Jawaban baru [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    first = ask(client, "Berapa poin TAK minimal?")
    client.post(f"/api/chat/messages/{first['message_id']}/feedback", json={"value": "tidak"})
    second = ask(client, "Berapa poin TAK minimal?")
    assert second["cached"] is False and second["answer"] == "Jawaban baru [1]."


def test_umpan_balik_hanya_untuk_jawaban_milik_sendiri(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", Backend(["A [1]."]).post)
    body = ask(client, "Berapa poin TAK minimal?")
    detail = client.get(f"/api/chat/conversations/{body['conversation_id']}").json()
    own_question = detail["messages"][0]["id"]
    assert client.post(f"/api/chat/messages/{own_question}/feedback", json={"value": "tidak"}).status_code == 404
    make_user(email="lain@example.test", role="mahasiswa")
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "lain@example.test", "password": PASSWORD})
    assert client.post(f"/api/chat/messages/{body['message_id']}/feedback", json={"value": "tidak"}).status_code == 404


def test_koreksi_ejaan_dari_pencarian_ditampilkan(client, make_user, monkeypatch):
    login(client, make_user)

    def _post(url, json=None, timeout=None, headers=None):
        if url.endswith("/search"):
            return FakeResponse({"hits": [hit(1)], "corrections": {"yudisum": "yudisium"}})
        return FakeResponse({"message": {"content": "Syarat yudisium ... [1]."}})

    monkeypatch.setattr(chat_module.httpx, "post", _post)
    assert ask(client, "syarat yudisum?")["spelling"] == {"yudisum": "yudisium"}


def test_fresh_melewati_cache_tetapi_tetap_menyimpan(client, make_user, monkeypatch):
    login(client, make_user)
    backend = Backend(["A [1].", "B [1]."])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    ask(client, "Berapa poin TAK minimal?")
    # Skrip evaluasi meminta jawaban baru supaya yang diukur adalah model, bukan cache.
    fresh = ask(client, "Berapa poin TAK minimal?", fresh=True)
    assert fresh["cached"] is False and fresh["answer"] == "B [1]." and backend.llm_calls == 2
    third = ask(client, "Berapa poin TAK minimal?")
    assert third["cached"] is True and third["answer"] == "B [1]."


def test_jawaban_rusak_tanpa_kata_tidak_ditampilkan(client, make_user, monkeypatch):
    from app.api.chat import _unreadable

    assert _unreadable("7 - 7 III 5 - [1]") and _unreadable("[1][2]")
    assert not _unreadable("60 poin [1].") and not _unreadable("Ya [1].") and not _unreadable("60 [1].")
    # Eval lokal 16 Des: jawaban singkat yang benar ini sempat dianggap rusak lalu dieskalasi.
    for ok in ("4 SKS [1]", "145 SKS [2]", "2 SKS [2].", "+62 822-5856-9083 [2]", "(021) 2900 1234 [1].", "B [1].", "D III [1]"):
        assert not _unreadable(ok), ok
    assert _unreadable("III IV [1]") and _unreadable("- - [1]") and _unreadable("5 7 [1]")
    login(client, make_user)
    monkeypatch.setattr(get_settings(), "chat_retry_search", False)
    backend = Backend(["7 - 7 III 5 - [1]"])
    monkeypatch.setattr(chat_module.httpx, "post", backend.post)
    body = ask(client, "Berapa poin TAK minimal?")
    assert body["escalate"] is True and "7 - 7" not in body["answer"]
    # Jawaban rusak juga tidak disimpan di cache.
    backend.answers = ["Minimal 60 poin [1]."]
    assert ask(client, "Berapa poin TAK minimal?")["answer"] == "Minimal 60 poin [1]."
