"""Daftar bernomor yang dikutip model hanya sebagian dilengkapi dari teks dokumen."""

from app.api.lists import complete_lists, source_lists

KPPM = """18
BAB III. Ketentuan dan Mekanisme Kerja Praktek dan
Pengabdian Masyarakat

III.1. Ketentuan Kerja Praktek dan Pengabdian Masyarakat
Pada bagian ini akan dijelaskan mengenai persyaratan mahasiswa untuk mengambil Mata
Kuliah Kerja Praktek dan Pengabdian Masyarakat, di antaranya sebagai berikut:
1. Peserta KPPM adalah mahasiswa aktif Program S1 yang sudah lulus mata kuliah
minimal 90 SKS dengan IPK ≥ 2,00, dan sudah dinyatakan lulus Tingkat I/ Tahap
Pertama Bersama (TPB)
2. Durasi pelaksanaan KPPM adalah selama 8 (delapan) minggu di luar jadwal
perkuliahan, pada jam kerja penuh (8 jam per hari) dalam hari kerja penuh (5 hari per
minggu)
3. KPPM dapat dilaksanakan dalam masa libur pergantian tahun akademik dengan
jangka waktu sesuai pada poin 2 tanpa mengganggu jalannya perkuliahan.
4. Mahasiswa peserta KPPM diwajibkan mengambil SKS mata kuliah Kerja Praktek dan
Pengabdian Masyarakat pada registrasi semester sesuai dengan kebijakan Program
Studi.
III.2. Mekanisme Kerja Praktek dan Pengabdian Masyarakat
"""
SEMESTER = """Mata kuliah semester 3 S1 Sistem Informasi, total 20 SKS:
1. Analisis dan Perancangan Sistem Informasi (3 SKS)
2. Etika Profesi (2 SKS)
3. Sistem Operasi (3 SKS)
Sumber: Buku Kurikulum 2024 hal. 172-173."""

HITS = [{"text": "Pendahuluan KPPM tanpa daftar."}, {"text": KPPM}]
ONE = ("1. Peserta KPPM adalah mahasiswa aktif Program S1 yang sudah lulus mata kuliah minimal 90 SKS "
       "dengan IPK ≥ 2,00, dan sudah dinyatakan lulus Tingkat I/ Tahap Pertama Bersama (TPB) [2].")


def test_daftar_dibaca_dari_teks_pdf_yang_terbungkus():
    [(intro, items, complete)] = source_lists(KPPM)
    assert "persyaratan" in intro and len(items) == 4 and complete
    assert items[1][1].startswith("Durasi pelaksanaan KPPM") and items[1][1].endswith("(5 hari per minggu)")


def test_butir_terakhir_yang_terpotong_dibuang():
    [(_, items, complete)] = source_lists(KPPM.split("Pengabdian Masyarakat pada registrasi")[0])
    assert len(items) == 3 and not complete


def test_daftar_di_ujung_potongan_tetap_utuh_bila_diakhiri_titik():
    [(_, items, complete)] = source_lists(KPPM.split("III.2.")[0].rstrip())
    assert len(items) == 4 and complete


def test_daftar_yang_mungkin_terpotong_tidak_dipakai_melengkapi():
    hits = [{"text": KPPM.split("Pengabdian Masyarakat pada registrasi")[0]}]
    assert complete_lists("Apa syarat KPPM?", ONE, hits) == ONE


def test_syarat_kppm_dilengkapi_dari_dokumen():
    out = complete_lists("Apa syarat mengambil KPPM?", ONE, HITS)
    lines = out.splitlines()
    assert len(lines) == 4 and lines[3].startswith("4. Mahasiswa peserta KPPM") and lines[3].endswith("Program Studi [2].")


def test_kalimat_pengantar_dan_penutup_dipertahankan():
    out = complete_lists("syarat KP apa aja?", f"Syaratnya:\n{ONE}\nHubungi prodi bila ragu.", HITS)
    assert out.startswith("Syaratnya:\n1. ") and out.endswith("\nHubungi prodi bila ragu.") and "\n4. " in out


def test_butir_yang_dipecah_model_juga_dilengkapi():
    split = "1. Mahasiswa aktif Program S1 [2].\n2. Sudah lulus minimal 90 SKS [2].\n3. IPK minimal 2,00 [2]."
    assert "Durasi pelaksanaan" in complete_lists("Apa syarat KPPM?", split, HITS)


def test_jawaban_lengkap_tidak_diubah():
    [(_, items, _)] = source_lists(KPPM)
    full = "\n".join(f"{label}. {t} [2]" for label, t in items)
    assert complete_lists("Apa syarat KPPM?", full, HITS) == full


def test_pertanyaan_yang_tidak_meminta_daftar_tidak_diubah():
    assert complete_lists("Berapa minimal SKS untuk KPPM?", ONE, HITS) == ONE


def test_pilihan_sebagian_mata_kuliah_tidak_diubah():
    answer = "1. Etika Profesi (2 SKS) [1]"
    assert complete_lists("mata kuliah 2 SKS di semester 3 apa saja?", answer, [{"text": SEMESTER}]) == answer


def test_butir_dari_sumber_lain_tidak_dilengkapi():
    answer = "1. Surat pengantar TOSS [1]\n2. Laporan akhir [1]"
    assert complete_lists("dokumen syarat KPPM apa saja?", answer, HITS) == answer


SIDANG = """(2) Mahasiswa yang akan sidang wajib memenuhi prasyarat sidang tugas akhir sebagai berikut:
a) Lulus seluruh mata kuliah minimal 140 SKS
dengan IPK minimal 2,00;
b) Memiliki skor EPrT minimal 450;
c) Memenuhi poin TAK sesuai ketentuan:
1) poin TAK minimal 60;
2) sudah divalidasi kemahasiswaan;
d) Tidak memiliki tunggakan BPP.
(3) Jadwal sidang ditetapkan program studi.
"""


def test_daftar_berhuruf_dengan_sub_butir_dan_ayat_berikutnya():
    [(intro, items, _)] = source_lists(SIDANG)
    assert "prasyarat" in intro and [label for label, _ in items] == ["a", "b", "c", "d"]
    assert items[0][1] == "Lulus seluruh mata kuliah minimal 140 SKS dengan IPK minimal 2,00;"
    assert "1) poin TAK minimal 60" in items[2][1] and "2) sudah divalidasi" in items[2][1]
    assert items[3][1] == "Tidak memiliki tunggakan BPP."


def test_syarat_sidang_berhuruf_dilengkapi():
    answer = "Syarat sidang TA:\n1. Lulus minimal 140 SKS dengan IPK minimal 2,00 [1].\n2. Skor EPrT minimal 450 [1]."
    out = complete_lists("syarat sidang TA apa aja?", answer, [{"text": SIDANG}])
    assert out.splitlines()[1:] == [
        "a. Lulus seluruh mata kuliah minimal 140 SKS dengan IPK minimal 2,00 [1].",
        "b. Memiliki skor EPrT minimal 450 [1].",
        "c. Memenuhi poin TAK sesuai ketentuan: 1) poin TAK minimal 60; 2) sudah divalidasi kemahasiswaan [1].",
        "d. Tidak memiliki tunggakan BPP [1].",
    ]


def test_paragraf_sesudah_daftar_tidak_masuk_butir_terakhir():
    text = (
        "terbagi menjadi 4 jenis pembelajaran, yaitu:\n"
        "a. Dalam program studi yang berbeda di dalam Universitas Telkom;\n"
        "b. Pada unit-unit internal di lingkungan\n"
        "Universitas Telkom;\n"
        "c. Pada institusi/lembaga di luar Universitas.\n"
        "Dari 4 (empat) jenis pembelajaran di luar program studi ini dibagi\n"
        "menjadi dua tipe"
    )
    [(_, items, complete)] = source_lists(text)
    assert [t for _, t in items][-1] == "Pada institusi/lembaga di luar Universitas."
    assert "Universitas Telkom;" in items[1][1] and complete


def test_ayat_boleh_berisi_beberapa_kalimat():
    text = (
        "Pasal 10 Kewajiban Lulus Ujian\n"
        "(1) Mahasiswa wajib memiliki EPrT dengan skor minimal.\n"
        "Pengecualian hanya diberikan apabila selang waktu antartes 30 hari.\n"
        "(2) Persyaratan EPrT dapat digantikan dengan tes lain yang setara.\n"
    )
    [(_, items, _)] = source_lists(text)
    assert len(items) == 2 and "Pengecualian" in items[0][1]
