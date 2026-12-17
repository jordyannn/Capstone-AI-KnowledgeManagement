"""Klasifikasi niat dan routing (F-07) serta direktori tautan layanan (F-08)."""

from types import SimpleNamespace

import pytest

from app import routing
from app.api import chat as chat_module
from app.models import AuditLog, ServiceLink
from tests.conftest import PASSWORD
from tests.test_chat import FakeStream, fake_post, hit, ollama_lines, parse_sse

LINKS = [
    SimpleNamespace(title="iGracias", keywords="igracias, portal akademik, krs, registrasi mata kuliah, cek nilai, lihat nilai, khs"),
    SimpleNamespace(title="TA 1 Virtual FRI", keywords="sempro, seminar proposal, ta 1, tugas akhir 1"),
    SimpleNamespace(title="Form komplain prodi", keywords="komplain, keluhan, pengaduan"),
    SimpleNamespace(title="Informasi pembayaran BPP", keywords="bpp, pembayaran bpp, virtual account"),
]


def titles(decision) -> list[str]:
    return [link.title for link in decision.links]


# --- klasifikasi ---


@pytest.mark.parametrize(
    "question",
    ["saya mau bicara dengan staf", "Bisa chat sama admin?", "hubungkan saya ke petugas", "admin", "CS",
     "minta bantuan staf dong", "mau ke admin aja", "ada livechat?"],
)
def test_permintaan_staf_diarahkan_ke_eskalasi(question):
    assert routing.classify(question, question, LINKS).route == routing.ROUTE_ESCALATE


@pytest.mark.parametrize(
    "question",
    ["Bagaimana cara menghubungi staf prodi?", "Kapan jam layanan admin prodi?", "Saya ingin berbicara dengan dosen wali",
     "Dosen pembimbing saya sulit dihubungi, harus bagaimana?"],
)
def test_pertanyaan_tentang_staf_tetap_dijawab_dari_dokumen(question):
    assert routing.classify(question, question, LINKS).route == routing.ROUTE_KNOWLEDGE


@pytest.mark.parametrize(
    "question,expected",
    [
        ("link igracias", ["iGracias"]),
        ("Di mana daftar sempro?", ["TA 1 Virtual FRI"]),
        ("form komplain", ["Form komplain prodi"]),
        ("Bagaimana cara akses KRS?", ["iGracias"]),
        ("Ke mana saya harus bayar BPP?", ["Informasi pembayaran BPP"]),
    ],
)
def test_pertanyaan_tautan_dijawab_dengan_tautan(question, expected):
    decision = routing.classify(question, question, LINKS)
    assert decision.route == routing.ROUTE_SERVICE and titles(decision) == expected


def test_tautan_terkait_ikut_jawaban_pengetahuan():
    decision = routing.classify("Kapan batas pembayaran BPP?", "Kapan batas pembayaran BPP?", LINKS)
    assert decision.route == routing.ROUTE_KNOWLEDGE and titles(decision) == ["Informasi pembayaran BPP"]


def test_tanda_layanan_tanpa_tautan_cocok_tetap_ke_dokumen():
    decision = routing.classify("Apa itu pemrograman web?", "Apa itu pemrograman web?", LINKS)
    assert decision.route == routing.ROUTE_KNOWLEDGE and decision.links == []


def test_kata_kunci_berangka_harus_lengkap():
    # "ta 1" tidak boleh cocok hanya karena pertanyaan menyebut "TA".
    assert routing.match_links("Apa syarat sidang TA?", LINKS) == []
    assert titles(routing.classify("link TA 1", "link TA 1", LINKS)) == ["TA 1 Virtual FRI"]


def test_pertanyaan_lanjutan_memakai_pertanyaan_lengkap():
    # Mahasiswa hanya menulis "linknya?"; pertanyaan lengkapnya hasil penulisan ulang dari percakapan.
    decision = routing.classify("linknya?", "Apa link pendaftaran sempro?", LINKS)
    assert decision.route == routing.ROUTE_SERVICE and titles(decision) == ["TA 1 Virtual FRI"]


def test_urutan_tautan_paling_spesifik_dulu_dan_dibatasi():
    links = [SimpleNamespace(title=f"T{i}", keywords="nilai") for i in range(5)]
    links.append(SimpleNamespace(title="Khusus", keywords="cek nilai akhir"))
    found = routing.match_links("cara cek nilai akhir", links)
    assert len(found) == routing.MAX_LINKS and found[0].title == "Khusus"


def test_service_answer():
    assert routing.service_answer(LINKS[:1]) == "Silakan gunakan tautan resmi berikut: iGracias."
    assert routing.service_answer(LINKS[:3]).endswith("iGracias, TA 1 Virtual FRI atau Form komplain prodi.")


# --- chat ---


def login(client, make_user, email="mhs@example.test", role="mahasiswa"):
    make_user(email=email, role=role)
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


@pytest.fixture
def links(db):
    rows = [
        ServiceLink(title="iGracias", url="https://igracias.telkomuniversity.ac.id/", description="Portal akademik",
                    keywords="igracias, krs, cek nilai"),
        ServiceLink(title="Informasi pembayaran BPP", url="https://finance.telkomuniversity.ac.id/", keywords="bpp"),
        ServiceLink(title="Nonaktif", url="https://contoh.telkomuniversity.ac.id/", keywords="krs", active=False),
    ]
    db.add_all(rows)
    db.commit()
    return rows


def no_search(*args, **kwargs):
    raise AssertionError("jalur ini tidak boleh mencari dokumen atau memanggil model")


def test_chat_jalur_layanan_tanpa_rag(client, make_user, links, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", no_search)
    body = client.post("/api/chat", json={"question": "link KRS di mana?"}).json()
    assert body["route"] == "layanan" and body["escalate"] is False
    assert [link["title"] for link in body["links"]] == ["iGracias"]  # yang nonaktif tidak ikut
    assert body["links"][0]["url"] == "https://igracias.telkomuniversity.ac.id/"
    assert body["answer"] == "Silakan gunakan tautan resmi berikut: iGracias."

    detail = client.get(f"/api/chat/conversations/{body['conversation_id']}").json()
    saved = detail["messages"][-1]
    assert saved["route"] == "layanan" and saved["links"][0]["title"] == "iGracias"


def test_chat_jalur_eskalasi_tanpa_rag(client, make_user, links, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", no_search)
    body = client.post("/api/chat", json={"question": "saya mau bicara dengan admin"}).json()
    assert body["route"] == "eskalasi" and body["escalate"] is True and "Hubungi Admin" in body["answer"]


def test_chat_pengetahuan_dengan_tautan_terkait(client, make_user, links, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1), hit(2)], "BPP dibayar sebelum registrasi [1]."))
    body = client.post("/api/chat", json={"question": "Kapan batas pembayaran BPP?"}).json()
    assert body["route"] == "pengetahuan" and body["escalate"] is False
    assert [link["title"] for link in body["links"]] == ["Informasi pembayaran BPP"]


def test_stream_jalur_layanan_dan_pengetahuan(client, make_user, links, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", no_search)
    events = parse_sse(client.post("/api/chat/stream", json={"question": "link igracias"}).text)
    assert [e[0] for e in events] == ["token", "done"]
    assert events[-1][1]["route"] == "layanan" and events[-1][1]["links"][0]["title"] == "iGracias"

    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1)], ""))
    monkeypatch.setattr(chat_module.httpx, "stream", lambda *a, **k: FakeStream(ollama_lines("Cek nilai lewat portal [1].")))
    done = parse_sse(client.post("/api/chat/stream", json={"question": "Bagaimana cara cek nilai?"}).text)[-1][1]
    assert done["route"] == "pengetahuan" and [link["title"] for link in done["links"]] == ["iGracias"]


def test_riwayat_lama_tanpa_kolom_tautan(client, make_user, db, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1)], "Jawaban [1]."))
    cid = client.post("/api/chat", json={"question": "syarat sempro?"}).json()["conversation_id"]
    from app.models import Message

    for m in db.query(Message).all():  # seperti pesan sebelum migrasi 0008
        m.links, m.route = None, None
    db.commit()
    detail = client.get(f"/api/chat/conversations/{cid}").json()
    assert detail["messages"][-1]["links"] == [] and detail["messages"][-1]["route"] is None


def test_statistik_jalur_jawaban(client, make_user, links, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", no_search)
    client.post("/api/chat", json={"question": "link igracias"})
    client.post("/api/chat", json={"question": "mau bicara dengan staf"})
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1, score=0.5)], ""))
    client.post("/api/chat", json={"question": "resep rendang?"})  # dokumen tidak relevan -> eskalasi
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1)], "Jawaban [1]."))
    client.post("/api/chat", json={"question": "syarat sempro?"})

    login(client, make_user, "staf@example.test", "staf")
    stats = client.get("/api/admin/stats").json()
    assert stats["by_route"] == {"pengetahuan": 1, "layanan": 1, "eskalasi": 2}


# --- API direktori tautan ---


def test_tautan_admin_crud_dan_audit(client, make_user, db):
    login(client, make_user, "admin@example.test", "admin")
    r = client.post("/api/admin/links", json={"title": "iGracias", "url": "https://igracias.telkomuniversity.ac.id/",
                                              "description": "Portal akademik", "keywords": "krs,  cek nilai,,khs"})
    assert r.status_code == 201
    link = r.json()
    assert link["keywords"] == "krs, cek nilai, khs" and link["active"] is True

    r = client.patch(f"/api/admin/links/{link['id']}", json={"active": False, "title": "iGracias"})
    assert r.status_code == 200 and r.json()["active"] is False
    assert client.patch(f"/api/admin/links/{link['id']}", json={"title": None}).status_code == 422
    assert client.post("/api/admin/links", json={"title": "Jahat", "url": "javascript:alert(document.cookie)"}).status_code == 422

    assert len(client.get("/api/admin/links").json()) == 1
    assert client.get("/api/links").json() == []  # nonaktif tidak tampil untuk pengguna

    assert client.delete(f"/api/admin/links/{link['id']}").status_code == 204
    assert client.delete(f"/api/admin/links/{link['id']}").status_code == 404
    db.expire_all()
    acts = [a.action for a in db.query(AuditLog).order_by(AuditLog.id) if a.action.startswith("tautan")]
    assert acts == ["tautan_tambah", "tautan_ubah", "tautan_hapus"]
    assert db.query(AuditLog).filter_by(action="tautan_ubah").one().detail["diubah"] == "status aktif"


def test_tautan_hak_akses(client, make_user, links):
    assert client.get("/api/links").status_code == 401
    login(client, make_user)
    assert [link["title"] for link in client.get("/api/links").json()] == ["iGracias", "Informasi pembayaran BPP"]
    assert client.get("/api/admin/links").status_code == 403
    assert client.post("/api/admin/links", json={"title": "x y", "url": "https://a.b/cdefgh"}).status_code == 403


def test_muat_tautan_awal_idempoten(db):
    from app.etl.load_links import DEFAULT_PATH, Entry, load_links

    entries = [Entry.model_validate(row) for row in __import__("json").loads(DEFAULT_PATH.read_text(encoding="utf-8"))]
    assert load_links(db, entries) == (len(entries), 0)
    first = db.query(ServiceLink).first()
    first.active = False  # diubah admin: tidak boleh ditimpa
    db.commit()
    assert load_links(db, entries) == (0, len(entries))
    assert db.get(ServiceLink, first.id).active is False


def test_coba_pertanyaan_untuk_admin(client, make_user, links):
    login(client, make_user, "admin@example.test", "admin")
    r = client.post("/api/admin/links/preview", json={"question": "link krs"}).json()
    assert r == {"route": "layanan", "links": [{"title": "iGracias", "url": "https://igracias.telkomuniversity.ac.id/",
                                                "description": "Portal akademik"}]}
    assert client.post("/api/admin/links/preview", json={"question": "mau bicara dengan staf"}).json()["route"] == "eskalasi"
    login(client, make_user)
    assert client.post("/api/admin/links/preview", json={"question": "link krs"}).status_code == 403
