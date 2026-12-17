# Status Pemenuhan Spesifikasi (draf untuk Bab IV)

Posisi per 16 Desember 2026, sebelum black-box oleh tim dan UAT. Bukti berupa uji otomatis (pytest, 429 uji
di `backend/tests`), evaluasi di `backend/eval/results`, dan pemeriksaan manual yang disebutkan. Kolom status:
**Terpenuhi**, **Sebagian/bersyarat**, atau **Belum diuji**.

## Spesifikasi fungsional

| Kode | Fitur | Status | Bukti utama | Catatan |
|---|---|---|---|---|
| F-01 | Autentikasi | Terpenuhi | test_auth (13), test_sso (45), test_users (ganti sandi) | SSO di URL UAT butuh *redirect URI* baru didaftarkan di aplikasi Azure |
| F-02 | Pengendalian akses | Terpenuhi | test_access (13), test_support (isolasi), test_chat_history, uji akses di test_users dan test_monitoring | Dua peran: mahasiswa dan admin/staf |
| F-03 | Manajemen pengguna | Terpenuhi | test_users (20) | Ditambah: membuat akun dan sandi baru oleh admin (kebutuhan akun uji UAT dan akun non-SSO) |
| F-04 | Basis pengetahuan | Terpenuhi | test_documents (24), test_kb_sources (28); uji ujung-ke-ujung 16 Des: unggah, terindeks 18 dtk, terpakai di jawaban | PDF/Markdown/teks dan URL domain kampus |
| F-05 | Pipeline dan pengindeksan | Terpenuhi | test_etl, test_chunking (19), test_indexer (13), test_hybrid (13) | Teks per halaman, potongan, embedding e5, ChromaDB, pencarian hybrid e5 + BM25 |
| F-06 | Chat dengan agen AI | Terpenuhi | test_chat, test_citations (13), test_contextualize (29), test_lists (15); eval 16 Des (sistem akhir, Gemini): 32/34 soal lolos (15 Des: 30/34) | Sitasi diperiksa per kalimat. Dua soal gagal: data akreditasi bertentangan (web-03) dan tanggal tanpa bulan (kal-05, potongan benar di peringkat 6) |
| F-07 | Klasifikasi niat dan routing | Terpenuhi | test_routing (33); eval routing 43/45 (95,6%) | Set soal routing buatan tim, angka cenderung optimistis |
| F-08 | Direktori tautan layanan | Terpenuhi | test_routing (CRUD tautan, pratinjau) | 5 tautan awal dari dokumen resmi |
| F-09 | Jawaban berkeyakinan rendah | Terpenuhi | eval 16 Des: 0 eskalasi terlewat, 0 eskalasi keliru (15 Des: 1 keliru) | Ambang skor + pencarian ulang sebelum eskalasi; bila dokumen hanya menjawab sebagian, bagian yang tidak tercantum disebutkan (BB-09-03) |
| F-10 | Eskalasi livechat | Terpenuhi | test_support (9) | Pembaruan dengan *polling* 1,5 dtk |
| F-11 | Riwayat percakapan | Terpenuhi | test_chat_history (5) | |
| F-12 | Umpan balik jawaban | Terpenuhi | test_answer_cache, test_monitoring | |
| F-13 | Pemantauan percakapan | Terpenuhi | test_monitoring (15) | Identitas disamarkan (kode HMAC), setiap akses dicatat di log audit |
| F-14 | Penyamaran data pribadi | Terpenuhi | test_pii (6) | Pertanyaan berdata pribadi dijawab model lokal |
| F-15 | Log audit | Terpenuhi | test_audit (5) dan pemeriksaan audit di uji fitur | |

## Spesifikasi non-fungsional

| Kebutuhan | Target | Hasil | Status |
|---|---|---|---|
| Waktu respons agen AI | <= 5 dtk | Waktu sampai jawaban selesai, eval 15 Des (34 soal, Gemini normal): median 1,35 dtk, p90 3,1 dtk, 33/34 <= 5 dtk; satu soal 46,1 dtk karena dialihkan ke model lokal (median model lokal 15,5 dtk). Waktu sampai kata pertama tampil (`stream_latency.py`), 16 Des malam saat Gemini sering "server sibuk" dan kena batas kuota: median 1,5 dtk, 21/27 <= 5 dtk, maks 29 dtk (semua model cloud gagal, dijawab model lokal). Sebelum perbaikan batas tunggu malam itu, kasus terburuk 121 dtk | Bersyarat: terpenuhi saat model cloud normal |
| Waktu muat halaman | < 3 dtk | 16 Des, lokal (Edge headless): isi halaman tampil <= 0,21 dtk di semua halaman | Terpenuhi lokal; ukur ulang di URL UAT |
| Pesan livechat | < 2 dtk | 16 Des, lokal, dua peramban terpisah (mahasiswa dan staf), 10 pesan per arah, waktu dari kirim sampai teks tampil di layar penerima: staf -> mahasiswa median 0,81 dtk (maks 1,42); mahasiswa -> staf median 0,58 dtk (maks 1,28); 20/20 < 2 dtk. Permintaan baru muncul di antrean staf setelah 4,7 dtk (antrean diperbarui tiap 5 dtk) | Terpenuhi lokal; ulangi di URL UAT (ST-10-03/04) |
| Ketepatan retrieval | top-3 >= 80% | 29/30 = 96,7%; top-1 60%; MRR 0,772 (eval 16 Des, sistem akhir). 15 Des: 27/30 = 90%, MRR 0,728 | Terpenuhi |
| Kualitas jawaban (RAGAS) | masing-masing >= 0,80 | Uji coba 16 Des (3 soal, penilai Groq): faithfulness 0,83, answer relevancy 0,93 (pembanding 0,84), context precision 0,83. Setelah perbaikan prompt pemecah pernyataan, 2 soal yang diulang: faithfulness 1,0 | Belum diuji penuh |
| Proteksi sandi | bcrypt | Semua sandi lokal di basis data berawalan `$2b$` (diperiksa 16 Des) | Terpenuhi |
| Durasi sesi | 60 menit tanpa aktivitas | Sesi bergulir; test_auth: token diam 59 menit diterima, 61 menit ditolak | Terpenuhi |
| Pembatasan SSO | tenant Telkom University | test_sso (tenant dan domain email) | Terpenuhi |
| Isolasi data | hanya data sendiri | test_support, test_chat_history, test_answer_cache | Terpenuhi (otomatis); diulang di black-box BB-02-04/05 |
| Ramah ponsel | 360 px tanpa gulir horizontal | 16 Des: 8/8 tampilan mahasiswa lolos pada 360 x 780 (masuk, beranda, chat kosong dan berisi jawaban, menu, bantuan staf, isi permintaan, dialog ganti sandi) | Terpenuhi |
| Kegunaan | SUS >= 68 | | Belum diuji (UAT) |
| Ketersediaan | selama pengujian dan UAT | Semua layanan `restart: unless-stopped` dengan *healthcheck* | Belum diuji (periode UAT) |
| Cadangan data | otomatis harian | `tools/backup_db.ps1` (rotasi 14 cadangan) dan `tools/restore_db.ps1`; pemulihan diuji 16 Des ke database terpisah, jumlah baris sama persis | Sebagian: penjadwalan harian belum dipasang |
| Pembaruan basis pengetahuan | tanpa ubah kode | F-04: unggah lewat halaman admin, siap ditelusuri +-18 dtk | Terpenuhi |

## Catatan untuk pembahasan

- **Answer relevancy perlu dibaca bersama pembandingnya.** Embedding e5 memberi kemiripan tinggi bahkan untuk
  pertanyaan yang tidak berhubungan: pada uji coba, pertanyaan dari topik lain tetap bernilai 0,84, sedangkan
  answer relevancy 0,93. Ambang 0,80 hampir pasti terlampaui, jadi laporkan juga selisihnya terhadap pembanding
  ini (`answer_relevancy_random_baseline` di hasil `run_ragas.py`), bukan hanya angka mentahnya.
- **Penilai RAGAS berbeda keluarga dari model penjawab** (penjawab Gemini, penilai Groq gpt-oss-120b) untuk
  menghindari bias menilai jawaban sendiri.
- **Waktu respons bergantung pada kuota model cloud.** Bila kuota harian habis, jawaban beralih ke model lokal
  yang tidak memenuhi 5 detik. Hindari menjalankan evaluasi pada hari UAT.
- **Beban serentak.** Uji beban pencarian 16 Des (tanpa model bahasa, pertanyaan berbeda dikirim bersamaan):
  1 permintaan 0,10 dtk; 10 serentak 0,69 dtk; 30 serentak 1,82 dtk (semua nilai maksimum). Pencarian bukan
  hambatan untuk satu kelas UAT. Batas yang lebih mungkin tercapai adalah batas permintaan per menit model cloud
  gratis; sistem lalu beralih ke model berikutnya di daftar cadangan (Gemini lain, Groq, lalu model lokal).
- **Angka routing (95,6%)** berasal dari soal buatan tim; validasi yang lebih kuat adalah pertanyaan asli
  mahasiswa saat UAT (tugas M10 di skenario UAT).
