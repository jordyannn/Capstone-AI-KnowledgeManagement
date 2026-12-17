"""Kategori topik pertanyaan mahasiswa untuk analitik admin (hasil rapat 27 Nov 2026, butir 1).

Sengaja memakai aturan kata kunci, bukan LLM: hasilnya bisa dijelaskan dan diuji, tidak menambah waktu
respons, dan riwayat lama ikut terhitung tanpa migrasi karena kategori dihitung saat statistik dibaca.
Urutan daftar = prioritas: topik yang lebih khusus diperiksa lebih dulu.
"""

import re

OTHER = "lainnya"

# (kode, label, pola). Pola dicocokkan pada huruf kecil, di awal kata.
_RULES: list[tuple[str, str, str]] = [
    ("tugas_akhir", "Tugas Akhir & sidang", r"tugas akhir|ta\b|skripsi|sidang|sempro|seminar proposal|proposal|yudisium|pembimbing"),
    ("kppm_magang", "KPPM, KP & magang", r"kppm|kp\b|kerja prakt|magang|mbkm|pengabdian masyarakat|internship"),
    ("tak", "TAK & kemahasiswaan", r"tak\b|transkrip aktivitas|kemahasiswaan|organisasi|ormawa|lomba|ukm\b"),
    ("keuangan", "Biaya & beasiswa", r"bpp\b|ukt\b|biaya|bayar|pembayaran|membayar|beasiswa|cicil|tagihan|keuangan|denda"),
    ("bahasa", "EPrT & bahasa", r"eprt|toefl|ielts|bahasa inggris|ecct|tes bahasa"),
    ("cuti_status", "Cuti & status studi", r"cuti|undur diri|mengundurkan|masa studi|drop ?out|do\b|surat peringatan|pindah|aktif kuliah"),
    ("wisuda", "Wisuda & kelulusan", r"wisuda|kelulusan|lulus|ijazah|predikat|cum ?laude|toga"),
    ("registrasi", "Registrasi & KRS", r"krs\b|prs\b|registrasi|rencana studi|perwalian|dosen wali|kelas tawar"),
    ("jadwal", "Kalender & jadwal", r"kalender|jadwal|libur|uts\b|uas\b|flexible|fleksibel|minggu ke|awal semester|akhir semester"),
    ("kurikulum", "Mata kuliah & nilai", r"mata ?kuliah|matkul|mk\b|kurikulum|sks\b|nilai|ipk?\b|ips\b|khs\b|prasyarat|mengulang|semester"),
    ("layanan", "Layanan & kontak prodi", r"kontak|nomor|whatsapp|wa\b|surat|legalisir|komplain|akreditasi|kaprodi|layanan|igracias"),
]

LABELS = {code: label for code, label, _ in _RULES} | {OTHER: "Lainnya"}
_COMPILED = [(code, re.compile(rf"\b(?:{pattern})")) for code, _, pattern in _RULES]


def classify(question: str) -> str:
    low = question.lower()
    return next((code for code, rx in _COMPILED if rx.search(low)), OTHER)


def classify_thread(questions: list[str]) -> list[str]:
    """Kategori per pertanyaan dalam satu percakapan. Pertanyaan lanjutan tanpa kata kunci ("kalau D3?")
    mengikuti topik sebelumnya, hanya bila memang tampak sebagai lanjutan."""
    from app.contextualize import needs_context

    out: list[str] = []
    for q in questions:
        topic = classify(q)
        if topic == OTHER and out and needs_context(q):
            topic = out[-1]
        out.append(topic)
    return out
