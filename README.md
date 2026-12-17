# AI Knowledge Management System

Asisten akademik berbasis AI untuk mahasiswa S1 Sistem Informasi Telkom University Jakarta.
Capstone Kelompok 31, Prodi S1 Sistem Informasi, Telkom University Jakarta.

Mahasiswa bertanya soal aturan akademik dan administrasi. Asisten menjawab dari dokumen resmi
(pedoman akademik, kalender, panduan TA/KPPM, kurikulum, halaman web kampus) lengkap dengan sumber
dan halamannya. Pertanyaan yang tidak terjawab diteruskan ke staf program studi.

## Fitur utama

**Untuk mahasiswa**
- **Chat asisten**: jawaban muncul bertahap, disertai sumber (dokumen + halaman), riwayat percakapan,
  dan pertanyaan lanjutan yang memahami konteks sebelumnya.
- **Bantuan menulis pertanyaan**: saran pertanyaan saat mengetik, koreksi salah ketik otomatis, dan
  "Mungkin maksud Anda" bila jawaban tidak ditemukan.
- **Bantuan staf**: bila dokumen tidak memuat jawaban, mahasiswa bisa lanjut ke livechat (saat staf
  online) atau tiket.
- **Privasi**: NIM, nomor telepon, dan surel disamarkan otomatis. Pertanyaan yang memuat data pribadi
  hanya dijawab model lokal.
- **Tautan layanan**: pertanyaan seperti "link sempro di mana?" langsung dijawab dengan tautan resmi
  (iGracias, pendaftaran seminar proposal, dan lainnya); permintaan bicara dengan staf langsung diarahkan.
- **Beranda**: topik yang sering ditanyakan, tanggal penting dari kalender akademik, dan aktivitas terakhir.
- Penilaian jawaban (membantu / tidak membantu) dan ganti sandi sendiri (akun bersandi lokal).

**Untuk staf dan admin**
- Antrean bantuan (livechat dan tiket).
- **Basis pengetahuan**: unggah PDF/Markdown atau impor halaman web kampus, isi metadata, pantau status
  pengindeksan, ubah atau hapus dokumen, tanpa mengubah kode.
- **Tautan layanan**: kelola daftar tautan resmi yang ditampilkan asisten, lengkap dengan uji pertanyaan.
- **Pengguna**: daftar akun, tambah akun (SSO atau sandi lokal), ubah peran, nonaktifkan, buat sandi baru.
- **Pemantauan percakapan**: baca percakapan mahasiswa dengan asisten untuk evaluasi; identitas
  disamarkan dan setiap akses tercatat.
- Dasbor pemakaian: jumlah pertanyaan, jalur jawaban, topik terpopuler, pertanyaan yang tidak terjawab,
  kualitas jawaban, dan status model AI.
- Log audit.

**Lainnya**
- Pencarian gabungan makna (embedding) dan kata kunci (BM25) atas dokumen PDF dan halaman web resmi.
- Model bahasa lokal (Ollama) atau model cloud (Gemini, Groq, OpenRouter, dan lainnya). Bila kuota
  model cloud habis, model cadangan dipakai otomatis.
- Login email + kata sandi, atau SSO Microsoft dengan akun Telkom University.
- Dua peran: Mahasiswa dan Admin/Staf.

## Kebutuhan

- **Git**
- **Docker Desktop** dalam keadaan berjalan (*Engine running*), dengan memori minimal **4 GB**
  (Settings → Resources). Dengan 2 GB, build gagal dan container bisa macet.
- **Ollama** di komputer host dengan model `qwen2.5:7b` (±4,7 GB).
  - GPU NVIDIA ≥ 6 GB disarankan. Tanpa GPU, jawaban model lokal bisa lebih dari 1 menit.
  - Alternatifnya, pakai model cloud (lihat [Model cloud](#model-cloud-opsional)).
- **Folder `data/`** berisi korpus dan PDF dokumen. Folder ini tidak di-commit, jadi minta ke pemegang repo.
- Ruang disk beberapa GB untuk image Docker (PyTorch) dan model.

Python dan Node.js tidak perlu dipasang di komputer.

## Instalasi

**1. Siapkan Ollama** (sekali per komputer):

```powershell
ollama pull qwen2.5:7b
setx OLLAMA_FLASH_ATTENTION 1
setx OLLAMA_KV_CACHE_TYPE q8_0
```

Lalu tutup Ollama lewat ikon tray → **Quit**, dan buka lagi.

**2. Clone repo dan buat `.env`:**

```powershell
git clone https://github.com/jordyannn/Capstone-AI-KnowledgeManagement.git
cd Capstone-AI-KnowledgeManagement
copy .env.example .env
```

Buka `.env` dan ganti semua nilai `ganti-dengan-...`:

| Variabel | Isi |
|---|---|
| `POSTGRES_PASSWORD` | Sandi database, bebas |
| `SECRET_KEY` | String acak minimal 32 karakter |
| `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` | Akun admin untuk login pertama |

**3. Salin folder `data/`** ke root repo, sehingga ada `data/seed/` dan `data/dokumen/`.

**4. Jalankan:**

```powershell
docker compose up -d --build
```

**5. Isi basis pengetahuan** (sekali, aman diulang karena dokumen yang sama dilewati):

```powershell
docker compose run --rm etl python -m app.etl.load_corpus /data/seed/corpus_clean.jsonl
docker compose run --rm etl python -m app.etl.load_corpus /data/seed/corpus_web_publik.jsonl
docker compose run --rm etl python -m app.etl.load_pdfs /data/dokumen
docker compose exec backend python -m app.etl.load_links
```

Perintah terakhir mengisi lima tautan layanan awal (`backend/app/etl/tautan_layanan.json`); tautan yang sudah ada dilewati.

Perintah ini memakai service `etl`, satu-satunya yang membaca folder `data/`. Pertama kali dijalankan, image-nya dibangun dulu.

- **Tunggu pengindeksan.** Kali pertama, model embedding ikut diunduh, jadi butuh beberapa menit. Cek dengan perintah di bawah; selesai bila semua dokumen berstatus `indexed`.

```powershell
docker compose exec postgres psql -U kms -d kms -c "select status, count(*) from documents group by status;"
```

- **Muat ulang index kata kunci** setelah semua dokumen ter-index:

```powershell
docker compose restart rag
```

- **Bila `corpus_web_publik.jsonl` belum ada**, buat ulang dengan `python tools/scrape_publik.py data/seed/corpus_web_publik.jsonl`. Perintah ini perlu `pip install httpx trafilatura`.

**6. Buka http://localhost:8080** (pakai `localhost`, bukan `127.0.0.1`) dan masuk dengan akun admin dari `.env`.

## Konfigurasi opsional

### Model cloud (opsional)

Tanpa pengaturan ini, semua jawaban memakai model lokal. Untuk memakai model cloud sebagai model utama, isi `.env` lalu jalankan `docker compose up -d`:

```env
COMMERCIAL_LLM_ENABLED=true
LLM_DEFAULT=gemini
GEMINI_API_KEY=<key dari Google AI Studio>
# Cadangan bila model utama gagal/kuota habis, dicoba berurutan sebelum model lokal:
LLM_FALLBACKS=gemini:gemini-3.1-flash-lite,gemini:gemini-flash-latest,groq
```

| Penyedia | Variabel |
|---|---|
| Google Gemini | `GEMINI_API_KEY`, `GEMINI_MODEL` |
| Groq | `GROQ_API_KEY`, `GROQ_MODEL` |
| OpenRouter | `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` |
| Cloudflare Workers AI | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_MODEL` |
| API lain bergaya OpenAI (GitHub Models, NVIDIA NIM, dll.) | `CUSTOM_LLM_URL`, `CUSTOM_LLM_API_KEY`, `CUSTOM_LLM_MODEL`, `CUSTOM_LLM_LABEL` |

Catatan:
- Pada tier gratis, isi percakapan bisa dipakai penyedia untuk perbaikan produk.
- Jangan membuat banyak akun untuk melipatgandakan kuota gratis, karena umumnya melanggar ketentuan penyedia.
- API key hanya ditaruh di `.env`, jangan di-commit.

### Login SSO Microsoft (opsional)

1. Minta `SSO_CLIENT_ID` dan `SSO_CLIENT_SECRET` ke pemegang repo lewat chat pribadi.
2. Isi `.env` dengan nilai berikut, lalu jalankan `docker compose up -d`:

```env
SSO_ENABLED=true
SSO_CLIENT_ID=<dari pemegang repo>
SSO_CLIENT_SECRET=<dari pemegang repo>
```

- **Port dan alamat:** biarkan `HTTP_PORT=8080`, dan buka aplikasi lewat `http://localhost:8080`. Redirect URI yang terdaftar di Azure adalah `http://localhost:8080/api/auth/sso/callback`.
- **Akun mahasiswa:** akun `@student.telkomuniversity.ac.id` otomatis dibuat sebagai Mahasiswa.
- **Akun lain:** email lain (dosen, staf) tidak dibuat otomatis. Admin menyiapkannya di menu **Pengguna** dengan cara masuk Microsoft SSO, lengkap dengan perannya.

## Perintah sehari-hari

| Keperluan | Perintah |
|---|---|
| Menjalankan | `docker compose up -d` |
| Setelah `git pull` atau mengubah kode | `docker compose up -d --build` |
| Melihat status | `docker compose ps` |
| Melihat log | `docker compose logs -f backend` |
| Berhenti (data tetap) | `docker compose down` |
| Berhenti dan **hapus database** | `docker compose down -v` |
| Menjalankan test | `docker compose exec backend pytest -q -p no:cacheprovider` |
| Cadangan database | `powershell -File tools\backup_db.ps1` (lihat bagian Cadangan data) |

## Masalah umum

| Gejala | Penyebab / solusi |
|---|---|
| `failed to connect to the docker API` | Docker Desktop belum berjalan. |
| Postgres langsung berhenti, `POSTGRES_USER variable is not set` | File `.env` belum dibuat. |
| Login gagal setelah mengubah sandi di `.env` | Sandi database dan akun admin hanya dibaca saat pertama kali. Reset dengan `docker compose down -v`, lalu `docker compose up -d`. Perintah ini **menghapus seluruh data**. |
| Chat selalu menjawab "belum ditemukan" | Langkah 5 instalasi belum selesai, atau Ollama belum berjalan. |
| Build gagal `error reading from server: EOF`, atau container `Restarting (137)` | Memori Docker kurang. Naikkan ke minimal 4 GB, lalu restart Docker Desktop. |
| `docker compose up -d` berhenti di status `Created` | Jalankan `docker start <nama-container>`. Bila tidak kunjung selesai, ulangi; percobaan kedua biasanya berhasil. |
| Tombol SSO tidak muncul | `SSO_ENABLED` belum `true`, atau backend belum dibuat ulang (`docker compose up -d`). |
| Port 8080 sudah dipakai | Ubah `HTTP_PORT` di `.env`. SSO hanya jalan di port 8080. |

## Cadangan data

`tools/backup_db.ps1` membuat cadangan basis data (pengguna, dokumen, percakapan, bantuan, log audit) di
folder `backups/` dan menyimpan 14 cadangan terbaru. File cadangan memuat data pribadi: folder ini tidak
di-commit, jangan dibagikan. Vektor ChromaDB tidak ikut dicadangkan karena bisa dibangun ulang dari teks dokumen.

Jadwal harian lewat Task Scheduler (jalankan skrip sekali secara manual dulu supaya folder `backups/` ada).
Docker Desktop harus berjalan pada jam itu; bila komputer mati, tugas dijalankan saat menyala kembali.

```powershell
$act = New-ScheduledTaskAction -Execute "powershell.exe" -Argument '-NoProfile -ExecutionPolicy Bypass -Command "& C:\Capstone-AI-KnowledgeManagement\tools\backup_db.ps1 *>> C:\Capstone-AI-KnowledgeManagement\backups\backup.log"'
Register-ScheduledTask -TaskName "KMS cadangan harian" -Action $act -Trigger (New-ScheduledTaskTrigger -Daily -At 02:00) -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable)
```

Memulihkan (menimpa seluruh data, diminta konfirmasi; `-Reindex` bila dokumen berubah sejak cadangan dibuat):

```powershell
powershell -File tools\restore_db.ps1 -File backups\kms-20261217-020000.dump
```

Untuk memeriksa isi cadangan lama tanpa menyentuh data aktif, tambahkan `-Database kms_arsip`.

## Evaluasi

Set uji berisi 34 pertanyaan dengan kunci jawaban di `backend/eval/eval_set.jsonl`. Hasilnya disimpan di `backend/eval/results/`.

```powershell
docker compose cp backend/eval/. backend:/tmp/eval/
docker compose exec -e EVAL_EMAIL=<email akun uji> -e EVAL_PASSWORD=<sandi> backend python /tmp/eval/run_eval.py --label nama-run
docker compose cp backend:/tmp/eval-results/. backend/eval/results/
```

Opsi skrip:
- `--model gemini` menguji model cloud (bawaan: model lokal).
- `--no-chat` hanya mengukur pencarian dokumen.
- Percakapan yang dibuat evaluasi dihapus lagi setelah selesai supaya tidak ikut statistik dasbor; `--keep` untuk menyimpannya.

Waktu sampai kata pertama tampil (yang dirasakan pengguna) dan waktu selesai, dengan model bawaan:

```powershell
docker compose exec -e EVAL_EMAIL=<email akun uji> -e EVAL_PASSWORD=<sandi> backend python /tmp/eval/stream_latency.py --label nama-run
```

**RAGAS** (*faithfulness*, *answer relevancy*, *context precision*; target Bab III masing-masing >= 0,80).
Jawaban dibuat dengan alur chat yang sama, lalu dinilai model dari keluarga lain (bawaan: Groq). Coba dulu
dengan beberapa soal; set lengkap memakai kuota model cloud yang juga dipakai pengguna.

```powershell
powershell -File tools\run_ragas.ps1 --limit 3 --label coba
powershell -File tools\run_ragas.ps1 --label lengkap
```

Bila kuota harian penilai habis, skrip berhenti rapi; lanjutkan esok hari dengan `--resume /tmp/eval/results/<berkas>.jsonl`.

**Routing** (pengetahuan / layanan / eskalasi, 45 soal; tanpa model bahasa, jadi tidak memakai kuota). Setelah
`docker compose cp backend/eval/. backend:/tmp/eval/` seperti di atas:

```powershell
docker compose exec -e EVAL_OUT=/tmp/eval-results backend python /tmp/eval/run_routing.py --save
```

Bahan uji black box, UAT, dan kuesioner SUS ada di [`docs/pengujian`](docs/pengujian/README.md).

## Struktur folder

```
backend/    API (FastAPI), pencarian dokumen, pipeline data, test, set evaluasi
worker/     Dockerfile pengindeks dokumen (kodenya di backend/app/ingest)
frontend/   Antarmuka web (Next.js)
nginx/      Konfigurasi reverse proxy
tools/      Cadangan/pemulihan database, evaluasi RAGAS, hitung SUS, pengumpul halaman web publik
docs/       Bahan pengujian (black box, UAT, SUS)
data/       Korpus dan PDF dokumen (tidak di-commit)
```
