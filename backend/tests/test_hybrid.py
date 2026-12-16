from app.retrieval.hybrid import BM25Index, attach_neighbours, fuse, is_toc, stem, tokenize
from app.retrieval.search import Hit


def hit(doc, page=1, chunk=0, score=0.9, text="", title="Dok"):
    return Hit(score=score, title=title, source_url="", page_number=page, chunk_index=chunk,
               document_id=doc, allowed_roles="publik", text=text)


class FakeCollection:
    def __init__(self, rows):
        self.rows = rows  # (text, meta)

    def get(self, include):
        return {"documents": [r[0] for r in self.rows], "metadatas": [r[1] for r in self.rows]}


def meta(doc, title="Dok", category=None, page=1, chunk=0):
    return {"document_id": doc, "title": title, "category": category, "page_number": page, "chunk_index": chunk}


def test_stem_menyamakan_imbuhan():
    assert stem("mendaftar") == stem("pendaftaran") == "daftar"
    assert stem("prasyarat") == stem("persyaratan") == "syarat"
    assert stem("pembayaran") == stem("membayar") == "bayar"
    assert stem("praktek") == "praktek"  # "pra" hanya dibuang bila sisanya panjang
    assert stem("2026") == "2026"


def test_tokenize_buang_kata_fungsi():
    assert tokenize("Apa syarat untuk mendaftar sidang?") == ["syarat", "daftar", "sidang"]


def test_is_toc():
    assert is_toc("Pasal 12 Beban ....... 11 Pasal 13 ....... 12 Pasal 14 ........ 13")
    assert not is_toc("Mahasiswa wajib lulus 144 SKS. Lihat juga pasal 12.")


def test_bm25_mencocokkan_prasyarat_dengan_syarat_dan_lewati_daftar_isi_serta_pmb():
    col = FakeCollection([
        ("prasyarat sidang Tugas Akhir: lulus minimal 144 SKS", meta("ta", "Panduan TA", page=16)),
        ("Sidang ....... 3 Syarat ....... 4 Daftar ....... 5", meta("ta", "Panduan TA", page=2)),
        ("syarat pendaftaran mahasiswa baru jalur rapor", meta("pmb1", "PMB", category="pmb")),
        ("jadwal wisuda periode I", meta("kal", "Kalender")),
    ])
    index = BM25Index.from_collection(col)
    assert "pmb1" in index.excluded_documents
    hits = index.search("Apa syarat mendaftar sidang tugas akhir?", k=5)
    assert [(h.document_id, h.page_number) for h in hits] == [("ta", 16)]


def test_fuse_berselang_seling_tanpa_duplikat():
    v = [hit("a"), hit("b"), hit("c")]
    b = [hit("b", score=0.0), hit("d", score=0.0)]
    out = fuse(v, b, k=4)
    assert [h.document_id for h in out] == ["a", "b", "d", "c"]


def test_judul_bagian_di_awal_potongan_dikenali():
    from app.retrieval.hybrid import leading_heading

    assert leading_heading("16 \nIII.1.2 Syarat Mengikuti Sidang Tugas Akhir \nMerujuk pada ...").startswith("III.1.2 Syarat Mengikuti")
    assert leading_heading("Pasal 56 Cuti Akademik\n(1) ...") == "Pasal 56 Cuti Akademik"
    assert leading_heading("Mahasiswa wajib ... III.1.2 Syarat") == ""


def test_salah_ketik_satu_huruf_dikoreksi_ke_kata_korpus():
    from collections import Counter

    from app.retrieval.hybrid import Speller, within_one_edit

    assert within_one_edit("yudisum", "yudisium") and within_one_edit("persyratan", "persyaratan")
    assert within_one_edit("sidnag", "sidang") and within_one_edit("akademk", "akademik")
    assert not within_one_edit("yudisum", "yudisiumnya") and not within_one_edit("cuti", "batu")
    speller = Speller(Counter({"yudisium": 12, "persyaratan": 30, "sidang": 40, "sidan": 2, "akademik": 50, "gadis": 1}))
    query, fixes = speller.fix("syarat Yudisum dan persyratan sidnag?")
    assert fixes == {"yudisum": "yudisium", "persyratan": "persyaratan", "sidnag": "sidang"}
    assert query == "syarat Yudisum dan persyratan sidnag? (yudisium persyaratan sidang)"
    # Kata yang ada di korpus, kata pendek, angka, dan kata yang terlalu jauh tidak diubah.
    assert speller.fix("sidang cuti 2026 xyzabc") == ("sidang cuti 2026 xyzabc", {})
    # Kandidat yang muncul sekali di korpus diabaikan (bisa jadi salah ketik di dokumen).
    assert speller.correct("gadisx") is None


def test_indeks_bm25_membangun_kamus_ejaan():
    col = FakeCollection([
        ("Syarat yudisium: lulus semua mata kuliah. Yudisium dilaksanakan tiap periode.", meta("akd", "Pedoman")),
    ])
    index = BM25Index.from_collection(col)
    query, fixes = index.speller.fix("kapan yudisum?")
    assert fixes == {"yudisum": "yudisium"}
    assert [h.document_id for h in index.search(query, k=3)] == ["akd"]


def test_kata_tidak_baku_tidak_dikoreksi():
    from collections import Counter

    from app.retrieval.hybrid import Speller

    speller = Speller(Counter({"dimana": 9, "begitu": 5, "yudisium": 4}))
    assert speller.fix("gimana cara daftar yudisum, nggak ngerti") == (
        "gimana cara daftar yudisum, nggak ngerti (yudisium)", {"yudisum": "yudisium"},
    )


def test_koreksi_hanya_untuk_salah_ketik_yang_masuk_akal():
    from collections import Counter

    from app.retrieval.hybrid import Speller, plausible_typo

    # Uji korpus nyata 16 Des: "resep" -> "reset", "rendang" -> "rentang", "bayar" -> "badar" keliru dikoreksi.
    assert plausible_typo("sudang", "sidang") and plausible_typo("ijasah", "ijazah")
    assert plausible_typo("yudisum", "yudisium") and plausible_typo("wisdua", "wisuda")
    assert not plausible_typo("resep", "reset") and not plausible_typo("rendang", "rentang")
    speller = Speller(Counter({"badar": 5, "reset": 7, "sidang": 40}), known_stems={"bayar"})
    assert speller.correct("bayar") is None  # bentuk dasar dari "pembayaran" ada di korpus
    assert speller.correct("resep") is None
    assert speller.correct("sudang") == "sidang"


def test_potongan_tetangga_yang_nyaris_lolos_disambung_tanpa_mengulang_overlap():
    awal = "Apa itu SSO? Akun tunggal untuk semua layanan kampus. Berikut informasi untuk aktivasi:"
    lanjutan = "Berikut informasi untuk aktivasi: panduan di servicedesk.telkomuniversity.ac.id"
    top = [hit("sso", chunk=0, text=awal), hit("lain", text="dokumen lain")]
    rest = [hit("x", text="tidak terkait"), hit("sso", chunk=1, score=0.0, text=lanjutan)]
    out = attach_neighbours(top, rest)
    assert len(out) == 2 and out[1] == top[1]
    assert out[0].text == awal + " panduan di servicedesk.telkomuniversity.ac.id"
    assert (out[0].document_id, out[0].chunk_index) == ("sso", 0)  # sitasi tetap menunjuk hit aslinya


def test_potongan_sebelumnya_ditaruh_di_depan_dan_tiap_tetangga_dipakai_sekali():
    top = [hit("d", chunk=5, text="bagian kedua"), hit("d", chunk=7, text="bagian keempat")]
    rest = [hit("d", chunk=4, text="bagian pertama"), hit("d", chunk=6, text="bagian ketiga")]
    out = attach_neighbours(top, rest)
    assert out[0].text == "bagian pertama\nbagian kedua\nbagian ketiga"
    assert out[1].text == "bagian keempat"  # potongan 6 sudah dipakai hit pertama


def test_tetangga_beda_halaman_atau_bukan_bersebelahan_tidak_disambung():
    top = [hit("d", page=3, chunk=2, text="isi halaman 3")]
    rest = [hit("d", page=4, chunk=3, text="halaman 4"), hit("d", page=3, chunk=4, text="tidak bersebelahan")]
    assert attach_neighbours(top, rest) == top
