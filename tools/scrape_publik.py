"""Ambil halaman publik resmi Tel-U yang belum ada di korpus, simpan sebagai JSONL format korpus (CorpusRow).

Dijalankan di laptop (bukan di container), lalu dimuat dengan ETL yang sudah ada:

    pip install httpx trafilatura
    python tools/scrape_publik.py data/seed/corpus_web_publik.jsonl
    python tools/scrape_publik.py data/seed/tambahan.jsonl beasiswa sso   # hanya halaman yang URL-nya memuat kata itu
    docker compose run --rm etl python -m app.etl.load_corpus /data/seed/corpus_web_publik.jsonl
    (tunggu worker selesai meng-index, lalu) docker compose restart rag

Aturan pengambilan (16 Des 2026):
- Hanya halaman di bawah ini (dipilih manual: relevan untuk mahasiswa S1 SI Jakarta, isinya bukan sekadar menu).
- robots.txt dipatuhi, termasuk larangan untuk crawler AI (ClaudeBot, anthropic-ai, GPTBot). Karena itu situs
  BAA (melarang GPTBot/ChatGPT-User) dan Open Library (melarang ClaudeBot) TIDAK diambil.
- Jeda 1,5 detik antarpermintaan. HTML tidak disimpan; hanya teks utama hasil trafilatura.
- Nama orang di testimoni dan baris penulis/editor berita dibuang; menu, tombol, dan teks popup yang berulang dibuang.
- load_corpus menyaring duplikat berdasarkan isi (hash_konten). Halaman yang isinya berubah sejak pengambilan
  sebelumnya akan masuk sebagai dokumen BARU, jadi untuk menambah halaman pakai filter URL (contoh kedua di atas)
  dan muat hanya file tambahannya.

Sumber halaman, kategori, dan tier ditulis di PAGES supaya asal setiap dokumen bisa ditelusuri.
"""

import hashlib
import json
import re
import sys
import time
import urllib.robotparser
from datetime import date
from urllib.parse import urlparse

import httpx
import trafilatura

UA = "Mozilla/5.0 (compatible; kms-crawler/1.0; tugas akhir S1 SI Tel-U Jakarta)"
AGENTS = ("kms-crawler", "ClaudeBot", "anthropic-ai", "GPTBot")
DELAY = 1.5
DATASET = "web_publik_2026_12"

LAC = "https://lac.telkomuniversity.ac.id"
JKT = "https://jakarta.telkomuniversity.ac.id"
TELU = "https://telkomuniversity.ac.id"

# (url, judul, kategori, tier)
PAGES = [
    (f"{LAC}/layanan/tes-bahasa/eprt/", "Tes EPrT (English Proficiency Test): syarat, pendaftaran, biaya, hasil - Pusat Bahasa (LaC) Tel-U", "layanan_kampus", "inti"),
    (f"{LAC}/eprt-mahasiswa-baru/tel-u-cabang-dan-pjj/", "EPrT Mahasiswa Baru (MABA) Tel-U Kampus Cabang (termasuk Jakarta) & PJJ S1 - LaC", "layanan_kampus", "inti"),
    (f"{LAC}/eprt-mahasiswa-baru/", "EPrT Mahasiswa Baru (MABA) Telkom University - LaC", "layanan_kampus", "pendukung"),
    (f"{LAC}/layanan/tes-bahasa/eprt-with-accommodation/", "EPrT with Accommodation (akomodasi khusus penyandang disabilitas) - LaC", "layanan_kampus", "pendukung"),
    (f"{LAC}/layanan/tes-bahasa/ecct/", "Tes ECCT (English Communicative Competence Test, tes speaking) - LaC Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/layanan/tes-bahasa/ecct-mkwu-bahasa-inggris/", "ECCT MKWU Bahasa Inggris (tes untuk mata kuliah wajib Bahasa Inggris) - LaC", "layanan_kampus", "inti"),
    (f"{LAC}/layanan/tes-bahasa/toefl-itp/", "Tes TOEFL ITP di Pusat Bahasa (LaC) Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/layanan/tes-bahasa/toefl-ibt/", "Tes TOEFL iBT di Pusat Bahasa (LaC) Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/layanan/tes-bahasa/ielts/", "Tes IELTS di Pusat Bahasa (LaC) Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/layanan/tes-bahasa/toeic/", "Tes TOEIC di Pusat Bahasa (LaC) Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/tes-bahasa-lac/", "Daftar tes bahasa dan biayanya di Pusat Bahasa (LaC) Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/informasi-keaslian-sertifikat-toefl-itp/", "Cek keaslian sertifikat TOEFL ITP - LaC Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/kursus-bahasa/eprt-preparation/", "Kursus EPrT Preparation (persiapan EPrT) - LaC Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/layanan/jasa-terjemahan-proofreading/", "Jasa terjemahan dan proofreading (mis. abstrak) - LaC Tel-U", "layanan_kampus", "pendukung"),
    (f"{LAC}/profil/", "Profil Pusat Bahasa / Language Center (LaC) Telkom University", "layanan_kampus", "pendukung"),
    (f"{JKT}/wisuda/", "Info pelaksanaan dan pendaftaran wisuda Telkom University Jakarta", "akademik", "inti"),
    (f"{JKT}/kebijakan-kewajiban-tata-krama-larangan/", "Kebijakan kewajiban, tata krama, dan larangan mahasiswa Telkom University (Jakarta)", "kemahasiswaan", "inti"),
    (f"{JKT}/alamat-dan-peta-kampus/", "Alamat dan peta kampus Telkom University Jakarta (Daan Mogot dan Halimun)", "layanan_kampus", "inti"),
    (f"{JKT}/kampus-halimun/", "Kampus Halimun Telkom University Jakarta: fasilitas, alamat, program studi", "layanan_kampus", "pendukung"),
    (f"{JKT}/kampus-daan-mogot/", "Kampus Daan Mogot (Gedung Stasiun Bumi) Telkom University Jakarta", "layanan_kampus", "pendukung"),
    (f"{JKT}/fasilitas/", "Fasilitas Telkom University Jakarta", "layanan_kampus", "pendukung"),
    (f"{JKT}/unit-kegiatan-mahasiswa/", "Unit Kegiatan Mahasiswa (UKM) Telkom University Jakarta", "kemahasiswaan", "pendukung"),
    (f"{JKT}/ukm-penalaran/", "UKM Penalaran Telkom University Jakarta", "kemahasiswaan", "pendukung"),
    (f"{JKT}/ukm-kerohanian/", "UKM Kerohanian Telkom University Jakarta", "kemahasiswaan", "pendukung"),
    (f"{JKT}/ukm-olahraga/", "UKM Olahraga Telkom University Jakarta", "kemahasiswaan", "pendukung"),
    (f"{JKT}/ukm-kesenian-dan-kebudayaan/", "UKM Kesenian dan Kebudayaan Telkom University Jakarta", "kemahasiswaan", "pendukung"),
    (f"{JKT}/ukm-pecinta-alam/", "UKM Pecinta Alam Telkom University Jakarta", "kemahasiswaan", "pendukung"),
    (f"{JKT}/aktivasi-sso-mahasiswa/", "Aktivasi akun SSO mahasiswa Tel-U Jakarta: iGracias, akun orang tua, kontak Service Desk (pengumuman Mei 2023)", "layanan_kampus", "pendukung"),
    (f"{JKT}/panduan-aktivasi-microsoft-office-365-untuk-mahasiswa-baru/", "Panduan aktivasi Microsoft Office 365 gratis untuk mahasiswa Tel-U (akun SSO)", "layanan_kampus", "pendukung"),
    # Berita resmi telkomuniversity.ac.id. Tahun ditulis di judul karena isinya terikat periode tertentu.
    (f"{TELU}/tes-eprt-gratis-untuk-mahasiswa-baru-telkom-university-dibuka-berlaku-untuk-kelulusan-hingga-beasiswa-lpdp/", "Tes EPrT gratis untuk mahasiswa baru Tel-U 2026 (9 Nov - 11 Des 2026) dan kegunaan sertifikat EPrT", "layanan_kampus", "inti"),
    (f"{TELU}/kesempatan-emas-beasiswa-endowment-fund-telkom-university-dibuka-untuk-semester-genap-2024-2025/", "Beasiswa Endowment Fund Tel-U untuk mahasiswa aktif yang kesulitan biaya: syarat dan dokumen (pembukaan Februari 2025)", "kemahasiswaan", "pendukung"),
    (f"{TELU}/cari-beasiswa-berikut-daftar-beasiswa-yang-bisa-telutizen-dapatkan-di-tel-u/", "Daftar beasiswa yang bisa diikuti mahasiswa aktif Tel-U (artikel Juni 2023)", "kemahasiswaan", "pendukung"),
]
# Sengaja TIDAK diambil:
# - {JKT}/accreditation/: masih mencantumkan S1 SI "Good" (SK LAM-INFOKOM 2023), padahal FAQ dan berita terbaru
#   menyebut "Baik Sekali". Info basi ini akan bertentangan dengan jawaban yang benar.
# - Halaman prodi (bis-jkt) tugas-akhir, daftarsidang, informasi, sejarah, unit-kegiatan-mahasiswa: sudah ada di
#   corpus_clean.jsonl. Halaman kalender-akademik, pedoman-akademik, struktur-organisasi, peo-plo, struktur-kurikulum
#   hanya berisi menu atau gambar.
# - {JKT}/predikat-kelulusan-lebih-dari-sekadar-ijazah/: rentang IPK umum ("tergantung kebijakan universitas") yang
#   bisa bertentangan dengan Pedoman Akademik 2026. {JKT}/pedoman-akademik-dan-kemahasiswaan/: merujuk pedoman 2022.
# - {TELU}/wisuda/: periode lama dan koperasi toga Jakarta berbeda dengan halaman wisuda Jakarta yang lebih baru.
# - {TELU}/transkrip-aktivitas-kemahasiswaan/ (2022): menambah sumber lama untuk aturan TAK yang sudah diperbarui
#   Nota Dinas 2026.
# - Berita beasiswa untuk calon mahasiswa (jalur masuk): itu ranah PMB, yang memang dikecualikan dari pencarian chat.

SITEMAPS = [f"{LAC}/page-sitemap.xml", f"{LAC}/layanan-sitemap.xml", f"{JKT}/page-sitemap.xml"]

# Teks popup LaC yang ikut terambil di setiap halaman. Hanya yang relevan dengan halamannya yang dipertahankan.
POPUPS = {
    "Pelaksanaan tes EPrT": ("eprt",),
    "Pelaksanaan tes ECCT": ("ecct",),
    "Bagi Civitas Tel-U, silakan gunakan akun SSO": ("eprt", "ecct", "toefl", "toeic", "ielts"),
    "Saat ini, penyelenggaraan TelUVEE": (),
    "Pastikan Anda sudah membaca panduan tes TOEFL ITP": (),
}
DROP_LINES = {
    "Kategori", "Bahasa Inggris", "Rating", "5.0", "Peserta Tes", "Terpopuler", "Akomodasi Khusus", "Tes Bahasa Lainnya",
    "Lainnya", "Show more +Show less –", "Text", "Tersedia untuk", "Direkomendasikan", "Paling Diminati", "Baca",
    "NIM:", "Nama Lengkap:", "Fakultas:", "Program Studi:", "Kelas:", "Detail Jadwal", "Pelaksanaan:", "Hari, Tanggal Tes:",
    "Waktu Tes:", "Ruang / Link Zoom:", "Grup:", "Jenis Perangkat:", "Data dengan NIM tersebut tidak ditemukan.",
    "Cek Jadwal EPrT Mahasiswa Baru", "Masukkan NIM Anda untuk melihat detail jadwal tes EPrT.", "Jadwal EPrT Mahasiswa Baru",
}
CUT_AT = ("Apa Kata Mereka", "Jangan Lewatkan Informasi Terbaru!", "Masih Punya Pertanyaan", "Butuh Bantuan Lebih Lanjut?")
SHORTCODE = re.compile(r"\[/?[a-z_]+[^\]]*\]")
COUNT_LINE = re.compile(r"^[\d.]+$")  # jumlah peserta tes di bawah "Peserta Tes"
DROP_PATTERN = re.compile(r"^(\(\d+\) Comments?|Penulis\s*:.*)$")  # jumlah komentar; nama penulis/editor berita


def clean(url: str, text: str) -> str:
    slug = url.lower()
    out: list[str] = []
    for raw in text.replace("®", "").replace("™", "").replace("️", "").splitlines():
        line = SHORTCODE.sub("", raw).strip()
        if any(line.startswith(c) for c in CUT_AT):
            break
        popup = next((p for p in POPUPS if line.startswith(p)), None)
        if popup is not None:
            if any(k in slug for k in POPUPS[popup]) and line not in out:
                out.append(line)
            continue
        if not line or line in DROP_LINES or DROP_PATTERN.match(line) or (COUNT_LINE.match(line) and out and out[-1] == "Peserta Tes"):
            continue
        if out and out[-1] == line:
            continue
        out.append(line)
    return "\n".join(_prices(out)).strip()


def _prices(lines: list[str]) -> list[str]:
    """Daftar harga LaC: "EPrT / 53.448 (jumlah peserta) / Rp150.000" -> "Biaya tes EPrT: Rp150.000"."""
    out, i = [], 0
    while i < len(lines):
        if i + 2 < len(lines) and COUNT_LINE.match(lines[i + 1]) and lines[i + 2].startswith("Rp"):
            out.append(f"Biaya tes {lines[i]}: {lines[i + 2]}")
            i += 3
            continue
        out.append(lines[i])
        i += 1
    return out


def lastmods(client: httpx.Client) -> dict[str, str]:
    found: dict[str, str] = {}
    for sm in SITEMAPS:
        time.sleep(DELAY)
        body = client.get(sm).text
        for entry in re.findall(r"<url>(.*?)</url>", body, re.S):
            loc = re.search(r"<loc>\s*([^<\s]+)", entry)
            mod = re.search(r"<lastmod>\s*([^<\s]+)", entry)
            if loc and mod:
                found[loc.group(1)] = max(found.get(loc.group(1), ""), mod.group(1)[:10])
    return found


def main(dst: str, only: list[str]) -> int:
    client = httpx.Client(headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
    robots: dict[str, urllib.robotparser.RobotFileParser] = {}
    modified = lastmods(client)
    rows = 0
    with open(dst, "w", encoding="utf-8") as out:
        for url, judul, kategori, tier in PAGES:
            if only and not any(o in url for o in only):
                continue
            host = urlparse(url).netloc
            if host not in robots:
                rp = urllib.robotparser.RobotFileParser()
                r = client.get(f"https://{host}/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
                robots[host] = rp
            if not all(robots[host].can_fetch(a, url) for a in AGENTS):
                print("dilarang robots.txt, dilewati:", url)
                continue
            time.sleep(DELAY)
            r = client.get(url)
            if r.status_code != 200:
                print("gagal", r.status_code, url)
                continue
            text = clean(url, trafilatura.extract(r.text, include_tables=True, favor_recall=True, deduplicate=True) or "")
            meta = trafilatura.extract_metadata(r.text)
            if len(text) < 200:
                print("terlalu pendek, dilewati:", url)
                continue
            digest = hashlib.sha1(text.encode()).hexdigest()
            row = {
                "id": digest[:12], "judul": judul, "url_sumber": url, "domain": host, "sumber_dataset": DATASET,
                "kategori": kategori, "tier": tier, "konten": text, "tanggal_publikasi": modified.get(url) or (meta.date if meta else None),
                "tanggal_diambil": date.today().isoformat(), "bahasa": "id", "jumlah_karakter": len(text),
                "terpotong_saat_scrape": False, "peran_akses_usulan": "publik", "hash_konten": digest,
            }
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            rows += 1
            print(f"{len(text):6d}  {judul}")
    print(f"{rows} halaman disimpan ke {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "data/seed/corpus_web_publik.jsonl", sys.argv[2:]))
