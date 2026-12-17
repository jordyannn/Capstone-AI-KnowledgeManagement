import pytest

from app import suggest
from app.api import chat as chat_module
from app.ingest.chunking import heading_lines
from app.models import Chunk, Document
from app.models.document import STATUS_INDEXED
from tests.conftest import PASSWORD
from tests.test_chat import FakeStream, fake_post, hit, ollama_lines, parse_sse
from tests.test_contextualize import FakeBackend

QUESTIONS = [
    "Apa syarat sidang tugas akhir?",
    "Apa syarat sidang yudisium?",
    "Apa saja mata kuliah semester 1?",
    "Apa saja mata kuliah semester 2?",
    "Apa saja bidang yang dipelajari di Laboratorium SAGE?",
]
SAGE = "Laboratorium SAGE (Software and IT Governance Engineering) S1 Sistem Informasi"
PEDOMAN = "Pedoman Akademik Universitas Telkom 2026"
KPPM = "Buku Pedoman KPPM FRI 2025"
PEMINATAN = "Daftar mata kuliah pilihan prodi (peminatan) S1 Sistem Informasi"
ARTIKEL = "Prodi Sistem Informasi Kota Cerdas: Mata Kuliah & Kariernya"
KURIKULUM = "Buku Kurikulum 2024 S1 Sistem Informasi Kampus Jakarta"
PEMINATAN_S2 = "Memilih Peminatan S2 Sistem Informasi Telkom University"
JADWAL_KRS = "Jadwal registrasi, perwalian, dan KRS tahun akademik 2026/2027"
PANDUAN_TA = "Buku Panduan Tugas Akhir FRI 2024"
LOAD_QUESTIONS = suggest.load_questions  # sebelum diganti fixture di bawah


@pytest.fixture(autouse=True)
def fresh_index(monkeypatch):
    suggest.invalidate()
    monkeypatch.setattr(suggest, "load_questions", lambda path=None: list(QUESTIONS))
    yield
    suggest.invalidate()


def add_doc(db, title, category="akademik", roles=("publik",), chunks=(), source_type="seed"):
    doc = Document(title=title, source_type=source_type, category=category, content_hash=title,
                   allowed_roles=list(roles), status=STATUS_INDEXED)
    db.add(doc)
    db.flush()
    for i, (page, text) in enumerate(chunks):
        db.add(Chunk(document_id=doc.id, page_number=page, chunk_index=i, text=text, char_start=0, char_end=len(text),
                     token_estimate=10))
    db.commit()
    return doc


@pytest.fixture()
def corpus(db):
    add_doc(db, SAGE, category="profil_prodi", source_type="kurasi", chunks=[(1, "SAGE Laboratory adalah ...")])
    add_doc(db, PEDOMAN, chunks=[
        # Daftar isi: judulnya ada tetapi isinya di halaman lain, jadi tidak boleh jadi sumber topik.
        (8, "iii\nPasal 56 Cuti Akademik ........ 43\nPasal 57 Mahasiswa Nonaktif ........ 44\nPasal 58 Perwalian ...... 45"),
        # Judul Pasal di tengah potongan, sesudah sisa pasal sebelumnya.
        (51, "43\n(4) Perwalian kelompok tidak menghilangkan hak mahasiswa.\n\nPasal 56 Cuti Akademik\n(1) Cuti ..."),
        (52, "Pasal 57\n\nMahasiswa Nonaktif\n(1) Mahasiswa nonaktif adalah ..."),
        (60, "BAB XII\nPENUTUP\nPedoman ini berlaku sejak ditetapkan."),
    ])
    add_doc(db, KPPM, category="kp_magang", chunks=[
        (11, "1.2 Acuan\nPeraturan akademik ..."),
        (12, "2.1 Ketentuan Umum\nKPPM dilaksanakan ..."),
        (13, "BAB III TATA TERTIB PELAKSANAAN KPPM\nMahasiswa wajib ..."),
    ])
    add_doc(db, PEMINATAN, source_type="kurasi", chunks=[(1, "Mata kuliah pilihan ...")])
    add_doc(db, ARTIKEL, category="profil_prodi", chunks=[(1, "Prodi ini ...")])
    add_doc(db, KURIKULUM, chunks=[(62, "3.4 Tracer Study\nTracer study dilakukan ...")])
    add_doc(db, PEMINATAN_S2, category="profil_prodi", chunks=[(1, "Program magister ...")])
    add_doc(db, JADWAL_KRS, source_type="kurasi", chunks=[(1, "Registrasi dan KRS ...")])
    add_doc(db, PANDUAN_TA, category="tugas_akhir", chunks=[(30, "IV.2 Saran\nBagian saran berisi ...")])
    add_doc(db, "Lab SAGE juara lomba nasional", category="berita")
    add_doc(db, "Pedoman Penilaian Dosen", roles=("dosen",), chunks=[(3, "Pasal 3 Penilaian Kinerja Dosen\n(1) ...")])
    return db


def texts(items):
    return [s.text for s in items]


def labels(items):
    return [s.label for s in items]


def test_daftar_pertanyaan_contoh_ada_dan_rapi():
    # File ini sempat tertutup aturan "data/" di .gitignore (15 Des); tanpa file, saran hanya berisi topik.
    questions = LOAD_QUESTIONS()
    assert len(questions) >= 30
    assert all(q.endswith("?") for q in questions)
    assert len({q.lower() for q in questions}) == len(questions)


def test_kata_kunci_dikenali():
    assert suggest.is_keyword_query("SAGE")
    assert suggest.is_keyword_query("mata kuliah s1")
    assert not suggest.is_keyword_query("Apa lab SAGE?")
    assert not suggest.is_keyword_query("bagaimana cara cuti")
    assert not suggest.is_keyword_query("syarat sidang tugas akhir mahasiswa reguler")


def test_placeholder_data_pribadi_bukan_kata():
    assert suggest.words("nomor saya [TELEPON] mau cuti") == ["nomor", "cuti"]
    assert not suggest.is_keyword_query("[SUREL]")


def test_judul_bagian_dibersihkan():
    assert suggest.clean_heading("III.1.2 Syarat Mengikuti Sidang Tugas Akhir") == "Syarat Mengikuti Sidang Tugas Akhir"
    assert suggest.clean_heading("Pasal 56 Cuti Akademik ") == "Cuti Akademik"
    assert suggest.clean_heading("BAB IV KERJA PRAKTEK DAN PENGABDIAN MASYARAKAT (KPPM)") == (
        "Kerja Praktek dan Pengabdian Masyarakat (KPPM)"
    )
    assert suggest.clean_heading("2.3 ") == ""
    assert suggest.clean_heading("BAB XII PENUTUP") == ""
    assert suggest.clean_heading("1.2 Acuan") == ""
    assert suggest.clean_heading("Pasal 56 Cuti Akademik ........ 43") == ""
    assert suggest.clean_heading("2.1 Mahasiswa wajib hadir minimal 75% dari seluruh pertemuan kuliah.") == ""


def test_judul_bagian_di_tengah_potongan_ikut_terbaca():
    text = "43\n(4) Perwalian kelompok.\n\nPasal 56 Cuti Akademik\n(1) Cuti ...\nPasal 57\n\nMahasiswa Nonaktif\n(1) ..."
    assert heading_lines(text) == ["Pasal 56 Cuti Akademik", "Pasal 57 Mahasiswa Nonaktif"]


def test_awalan_kata_yang_sedang_diketik(corpus):
    assert set(texts(suggest.autocomplete(corpus, "syarat sid", "mahasiswa"))[:2]) == {
        "Apa syarat sidang tugas akhir?", "Apa syarat sidang yudisium?",
    }


def test_salah_ketik_tetap_ketemu(corpus):
    assert "Apa syarat sidang yudisium?" in texts(suggest.autocomplete(corpus, "yudisum", "mahasiswa"))
    assert "Apa syarat sidang yudisium?" in texts(suggest.autocomplete(corpus, "sidnag yudisium", "mahasiswa"))


def test_singkatan_sehari_hari(corpus):
    assert texts(suggest.autocomplete(corpus, "syarat ta ", "mahasiswa"))[0] == "Apa syarat sidang tugas akhir?"
    assert SAGE in labels(suggest.autocomplete(corpus, "lab sage", "mahasiswa"))


def test_kata_tanya_saja_tidak_memberi_saran(corpus):
    assert suggest.autocomplete(corpus, "apa", "mahasiswa") == []
    assert suggest.autocomplete(corpus, "s", "mahasiswa") == []


def test_judul_bagian_jadi_topik_dengan_kalimat_utuh(corpus):
    [cuti] = [s for s in suggest.autocomplete(corpus, "cuti", "mahasiswa") if s.kind == suggest.KIND_TOPIC]
    assert cuti.label == "Cuti Akademik"
    assert cuti.text == f"Jelaskan tentang Cuti Akademik menurut {PEDOMAN}"
    assert cuti.source == f"{PEDOMAN}, hal. 51"  # halaman isinya, bukan halaman daftar isi
    assert "Mahasiswa Nonaktif" in labels(suggest.autocomplete(corpus, "nonaktif", "mahasiswa"))


def test_bab_penanda_struktur_tidak_disarankan(corpus):
    assert not {"Penutup", "Acuan"} & set(labels(suggest.autocomplete(corpus, "pe", "mahasiswa", limit=10)))
    assert "Saran" not in labels(suggest.autocomplete(corpus, "saran", "mahasiswa", limit=10))


def test_jenjang_lain_diturunkan_kecuali_disebut(corpus):
    found = labels(suggest.autocomplete(corpus, "peminatan", "mahasiswa"))
    assert found.index(PEMINATAN) < found.index(PEMINATAN_S2)
    assert labels(suggest.autocomplete(corpus, "peminatan s2", "mahasiswa"))[0] == PEMINATAN_S2


def test_istilah_sehari_hari_mahasiswa(corpus):
    assert JADWAL_KRS in labels(suggest.autocomplete(corpus, "her regis", "mahasiswa"))
    assert JADWAL_KRS in labels(suggest.autocomplete(corpus, "krs", "mahasiswa"))


def test_judul_bagian_harus_cocok_dengan_labelnya_sendiri(corpus):
    # "Ketentuan Umum" hanya cocok lewat judul bukunya (KPPM): tidak disarankan untuk "kppm" saja ...
    assert "Ketentuan Umum" not in labels(suggest.autocomplete(corpus, "kppm", "mahasiswa", limit=10))
    # ... tetapi disarankan bila kata di labelnya ikut diketik.
    assert "Ketentuan Umum" in labels(suggest.autocomplete(corpus, "ketentuan kppm", "mahasiswa"))
    assert "Tata Tertib Pelaksanaan KPPM" in labels(suggest.autocomplete(corpus, "kppm", "mahasiswa", limit=10))


def test_kata_umum_saja_tidak_memunculkan_saran(corpus):
    assert suggest.did_you_mean(corpus, "cuaca jakarta", "mahasiswa", set()) == []
    assert suggest.did_you_mean(corpus, "Siapa presiden Indonesia?", "mahasiswa", set()) == []
    # Kata umum boleh tidak cocok: "s1" tidak menghalangi pertanyaan mata kuliah.
    assert "Apa saja mata kuliah semester 1?" in texts(suggest.autocomplete(corpus, "mata kuliah s1", "mahasiswa"))


def test_dokumen_kurasi_didahulukan(corpus):
    found = labels(suggest.autocomplete(corpus, "mata kuliah", "mahasiswa", limit=10))
    assert found.index(PEMINATAN) < found.index(ARTIKEL)


def test_berita_dan_dokumen_peran_lain_tidak_disarankan(corpus):
    assert "Lab SAGE juara lomba nasional" not in labels(suggest.autocomplete(corpus, "sage", "mahasiswa"))
    assert suggest.autocomplete(corpus, "penilaian kinerja", "mahasiswa") == []
    assert suggest.autocomplete(corpus, "penilaian kinerja", "dosen")


def test_saran_campuran_pertanyaan_dan_topik(corpus):
    found = suggest.autocomplete(corpus, "mata kuliah", "mahasiswa", limit=3)
    assert [s.kind for s in found] == [suggest.KIND_QUESTION, suggest.KIND_QUESTION, suggest.KIND_TOPIC]


def test_mungkin_maksud_anda(corpus):
    found = labels(suggest.did_you_mean(corpus, "peminatan SAGE", "mahasiswa", set()))
    assert "Apa saja bidang yang dipelajari di Laboratorium SAGE?" in found
    assert PEMINATAN in found
    assert suggest.did_you_mean(corpus, "Bagaimana resep rendang padang?", "mahasiswa", set()) == []


def test_tafsiran_lanjutan_tidak_menenggelamkan_kata_mahasiswa(corpus):
    # Uji 15 Des: "peminatan SAGE" sesudah bertanya soal yudisium ditafsirkan keliru jadi soal yudisium.
    found = texts(suggest.did_you_mean(corpus, "peminatan SAGE", "mahasiswa", set(),
                                       interpreted="Apa syarat sidang yudisium untuk peminatan SAGE?"))
    assert "SAGE" in found[0] or "peminatan" in found[0].lower()
    # Kata-kata yang tidak menyebut topik apa pun: saran dari tafsirannya.
    found = texts(suggest.did_you_mean(corpus, "kalau D3?", "mahasiswa", set(),
                                       interpreted="Apa syarat sidang yudisium untuk program D3?"))
    assert found[0] == "Apa syarat sidang yudisium?"


def test_pertanyaan_terkait_tanpa_dokumen_yang_sudah_menjawab(corpus):
    found = labels(suggest.related(corpus, "SAGE", "mahasiswa", {SAGE}))
    assert SAGE not in found and "Apa saja bidang yang dipelajari di Laboratorium SAGE?" in found


def test_indeks_lama_dipakai_selama_dibangun_ulang(corpus, monkeypatch):
    first = suggest.get_index(corpus)
    monkeypatch.setattr(suggest, "CACHE_SECONDS", 0)
    with suggest._lock:  # seolah permintaan lain sedang membangun ulang
        assert suggest.get_index(corpus) is first
    assert suggest.get_index(corpus) is not first


def login(client, make_user):
    make_user(role="mahasiswa")
    client.post("/api/auth/login", json={"email": "dosen@example.test", "password": PASSWORD})


def test_endpoint_saran(client, make_user, corpus):
    assert client.post("/api/chat/suggest", json={"q": "cuti"}).status_code == 401
    login(client, make_user)
    body = client.post("/api/chat/suggest", json={"q": "cuti aka"}).json()
    assert body[0] == {"text": f"Jelaskan tentang Cuti Akademik menurut {PEDOMAN}", "label": "Cuti Akademik",
                       "kind": "topik", "source": f"{PEDOMAN}, hal. 51"}


def test_eskalasi_membawa_mungkin_maksud_anda(client, make_user, corpus, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1)], "TIDAK_DITEMUKAN"))
    body = client.post("/api/chat", json={"question": "peminatan SAGE"}).json()
    assert body["escalate"] is True
    assert "Apa saja bidang yang dipelajari di Laboratorium SAGE?" in [s["text"] for s in body["suggestions"]]


def test_kata_kunci_terjawab_diberi_pertanyaan_terkait(client, make_user, corpus, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1)], "Struktur mata kuliah ... [1]."))
    body = client.post("/api/chat", json={"question": "mata kuliah"}).json()
    assert body["escalate"] is False
    assert "Apa saja mata kuliah semester 1?" in [s["text"] for s in body["suggestions"]]
    # Pertanyaan lengkap yang terjawab tidak diberi saran tambahan.
    body = client.post("/api/chat", json={"question": "Apa saja mata kuliah semester 1?"}).json()
    assert body["suggestions"] == []


def test_saran_lanjutan_dari_kata_mahasiswa_sendiri(client, make_user, corpus, monkeypatch):
    login(client, make_user)
    wrong = "Apa syarat sidang yudisium untuk peminatan SAGE?"
    fake = FakeBackend(["Syaratnya ... [1].", "TIDAK_DITEMUKAN"], rewrite=wrong)
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    cid = client.post("/api/chat", json={"question": "Apa syarat sidang yudisium?"}).json()["conversation_id"]
    body = client.post("/api/chat", json={"question": "peminatan SAGE", "conversation_id": cid}).json()
    assert body["escalate"] is True and body["interpreted_as"] == wrong
    first = body["suggestions"][0]["text"]
    assert "SAGE" in first or "peminatan" in first.lower()


def test_kata_kunci_yang_ditafsirkan_tetap_diberi_pertanyaan_terkait(client, make_user, corpus, monkeypatch):
    login(client, make_user)
    fake = FakeBackend(["Syaratnya ... [1].", "Mata kuliah semester 1 ... [1]."],
                       rewrite="Apa saja mata kuliah sistem informasi untuk program S1?")
    monkeypatch.setattr(chat_module.httpx, "post", fake.post)
    cid = client.post("/api/chat", json={"question": "Apa syarat sidang yudisium?"}).json()["conversation_id"]
    body = client.post("/api/chat", json={"question": "mata kuliah s1", "conversation_id": cid}).json()
    assert body["escalate"] is False and body["interpreted_as"]
    assert "Apa saja mata kuliah semester 2?" in [s["text"] for s in body["suggestions"]]


def test_stream_membawa_saran(client, make_user, corpus, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1)], "TIDAK_DITEMUKAN"))
    monkeypatch.setattr(chat_module.httpx, "stream", lambda *a, **k: FakeStream(ollama_lines("TIDAK_", "DITEMUKAN")))
    events = parse_sse(client.post("/api/chat/stream", json={"question": "peminatan SAGE"}).text)
    done = events[-1][1]
    assert events[-1][0] == "done" and done["escalate"] is True
    assert "Apa saja bidang yang dipelajari di Laboratorium SAGE?" in [s["text"] for s in done["suggestions"]]


def test_saran_gagal_tidak_menggagalkan_jawaban(client, make_user, monkeypatch):
    login(client, make_user)
    monkeypatch.setattr(chat_module.httpx, "post", fake_post([hit(1)], "TIDAK_DITEMUKAN"))

    def broken(*args, **kwargs):
        raise RuntimeError("basis data sibuk")

    monkeypatch.setattr(suggest, "build_index", broken)
    body = client.post("/api/chat", json={"question": "peminatan SAGE"}).json()
    assert body["escalate"] is True and body["suggestions"] == []
