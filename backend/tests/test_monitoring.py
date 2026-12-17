"""Pemantauan percakapan (F-13): admin melihat percakapan mahasiswa dengan nama samaran, tercatat di log audit."""

from datetime import datetime, timedelta, timezone

import pytest

from app.api.monitoring import pseudonym, student_key
from app.models import AuditLog, Conversation, Message
from tests.conftest import PASSWORD


def login(client, email):
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def conversation(db, user, turns, *, title=None, age_days=0):
    """turns: [(pertanyaan, {atribut pesan asisten})]."""
    when = datetime.now(timezone.utc) - timedelta(days=age_days)
    conv = Conversation(user_id=user.id, title=title or turns[0][0], created_at=when, updated_at=when)
    db.add(conv)
    db.flush()
    for i, (question, answer) in enumerate(turns):
        at = when + timedelta(seconds=2 * i)
        db.add(Message(conversation_id=conv.id, sender="mahasiswa", content=question, sources=[], created_at=at))
        db.add(Message(
            conversation_id=conv.id,
            sender="asisten",
            content=answer.get("content", "Jawaban."),
            sources=answer.get("sources", []),
            escalated=answer.get("escalated", False),
            reason=answer.get("reason"),
            feedback=answer.get("feedback"),
            llm_used=answer.get("llm_used"),
            route=answer.get("route"),
            links=answer.get("links", []),
            created_at=at + timedelta(seconds=1),
        ))
    db.commit()
    return conv


@pytest.fixture
def data(db, make_user):
    budi = make_user(email="budi@student.example.test", role="mahasiswa")
    siti = make_user(email="siti@student.example.test", role="mahasiswa")
    staf = make_user(email="staf@example.test", role="staf")
    make_user(email="admin@example.test", role="admin")
    source = {"number": 1, "title": "Pedoman Akademik", "page": 12, "url": "", "score": 0.9, "snippet": "..."}
    return {
        "budi": budi,
        "a": conversation(db, budi, [
            ("Apa syarat sidang TA?", {"content": "Syaratnya ... [1]", "sources": [source], "route": "pengetahuan",
                                       "feedback": "membantu", "llm_used": "Gemini"}),
            ("link sempro di mana?", {"route": "layanan", "links": [{"title": "Sempro", "url": "https://x.test", "description": ""}]}),
        ]),
        "b": conversation(db, budi, [
            ("Kapan yudisium?", {"escalated": True, "reason": "tidak ditemukan", "route": "eskalasi", "feedback": "tidak"}),
        ], age_days=10),
        "c": conversation(db, siti, [("Berapa biaya BPP? NIM [NOMOR_IDENTITAS]", {"route": "pengetahuan"})], age_days=40),
        "staf": conversation(db, staf, [("uji coba staf", {"route": "pengetahuan"})]),
    }


def test_hanya_staf(client, make_user, data):
    assert client.get("/api/admin/conversations").status_code == 401
    login(client, "budi@student.example.test")
    assert client.get("/api/admin/conversations").status_code == 403
    assert client.get(f"/api/admin/conversations/{data['a'].id}").status_code == 403


def test_daftar_dengan_nama_samaran_tanpa_percakapan_staf(client, data):
    login(client, "admin@example.test")
    r = client.get("/api/admin/conversations").json()
    assert r["total"] == 3  # percakapan staf tidak ikut
    assert [i["id"] for i in r["items"]] == [str(data["a"].id), str(data["b"].id), str(data["c"].id)]
    first = r["items"][0]
    assert first["student"] == pseudonym(data["budi"].id) == f"Mahasiswa #{student_key(data['budi'].id)}"
    assert "budi" not in str(r).lower() and "siti" not in str(r).lower()  # tidak ada email/nama
    assert (first["questions"], first["escalated"], first["helpful"], first["unhelpful"]) == (2, 0, 1, 0)
    assert first["routes"] == {"pengetahuan": 1, "layanan": 1}
    assert r["items"][1]["student_key"] == first["student_key"]  # samaran stabil per mahasiswa


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"escalated": "true"}, ["b"]),
        ({"escalated": "false"}, ["a", "c"]),
        ({"feedback": "tidak"}, ["b"]),
        ({"feedback": "membantu"}, ["a"]),
        ({"route": "layanan"}, ["a"]),
        ({"days": 30}, ["a", "b"]),
        ({"q": "SEMPRO"}, ["a"]),  # cocok di pesan kedua, bukan judul
        ({"q": "biaya"}, ["c"]),
        ({"q": "%"}, []),
    ],
)
def test_saring(client, data, params, expected):
    login(client, "admin@example.test")
    ids = [i["id"] for i in client.get("/api/admin/conversations", params=params).json()["items"]]
    assert ids == [str(data[k].id) for k in expected]


def test_saring_per_mahasiswa(client, data):
    login(client, "admin@example.test")
    key = student_key(data["budi"].id)
    r = client.get("/api/admin/conversations", params={"student": key.lower()}).json()
    assert r["total"] == 2
    assert client.get("/api/admin/conversations", params={"student": "zzzzzz"}).status_code == 422
    assert client.get("/api/admin/conversations", params={"student": "000000" if key != "000000" else "111111"}).json()["total"] == 0


def test_halaman(client, data):
    login(client, "admin@example.test")
    r = client.get("/api/admin/conversations", params={"limit": 2, "offset": 2}).json()
    assert (r["total"], [i["id"] for i in r["items"]]) == (3, [str(data["c"].id)])


def test_buka_percakapan_tercatat_di_audit(client, db, data):
    login(client, "admin@example.test")
    r = client.get(f"/api/admin/conversations/{data['a'].id}")
    assert r.status_code == 200
    body = r.json()
    assert body["student"] == pseudonym(data["budi"].id)
    assert [m["sender"] for m in body["messages"]] == ["mahasiswa", "asisten", "mahasiswa", "asisten"]
    answer = body["messages"][1]
    assert (answer["route"], answer["feedback"], answer["llm_used"]) == ("pengetahuan", "membantu", "Gemini")
    assert answer["sources"][0]["title"] == "Pedoman Akademik"
    assert body["messages"][3]["links"][0]["title"] == "Sempro"

    (entry,) = db.query(AuditLog).filter_by(action="percakapan_lihat").all()
    assert (entry.target_id, entry.detail) == (str(data["a"].id), {"mahasiswa": pseudonym(data["budi"].id)})


def test_percakapan_staf_dan_yang_tidak_ada_404(client, data):
    login(client, "admin@example.test")
    assert client.get(f"/api/admin/conversations/{data['staf'].id}").status_code == 404
    assert client.get("/api/admin/conversations/00000000-0000-0000-0000-000000000000").status_code == 404
