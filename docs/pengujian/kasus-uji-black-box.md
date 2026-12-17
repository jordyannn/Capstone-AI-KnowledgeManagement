# Kasus Uji Black Box

Kasus uji fungsional untuk F-01 sampai F-15 (Bab III, Tabel 3.2). Teknik:

- **Equivalence partitioning (EP)**: setiap masukan dibagi menjadi kelas valid dan tidak valid; satu wakil per kelas.
- **State transition testing (ST)**: status permintaan bantuan staf (F-10): *menunggu*, *aktif*, *selesai*.

Kolom **Hasil** dan **Status** (Lolos/Gagal) diisi penguji. Catat tanggal, URL yang diuji, dan peramban.
Bila gagal, tulis langkah ulang dan tangkapan layar di lembar temuan (bagian akhir).

## Persiapan

| Kebutuhan | Keterangan |
|---|---|
| Akun admin | Akun lokal dari `SEED_ADMIN_*` di `.env` |
| Mahasiswa A, Mahasiswa B | Dua akun mahasiswa bersandi lokal, dibuat admin di menu **Pengguna** (F-03) |
| Akun SSO | Akun Microsoft `@student.telkomuniversity.ac.id` (bila SSO aktif di URL uji) |
| Akun Microsoft luar | Akun Microsoft pribadi (mis. outlook.com), untuk uji penolakan SSO |
| File uji | PDF teks 1-5 halaman, file `.md`, file `.docx` atau `.jpg`, PDF > 20 MB, file kosong 0 byte |
| URL uji | Satu halaman resmi `*.telkomuniversity.ac.id` yang belum ada di basis pengetahuan; satu URL domain lain (mis. Wikipedia) |
| Dua peramban | Untuk uji *livechat* (mahasiswa dan staf bersamaan) dan isolasi data |

## F-01 Autentikasi

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-01-01 | EP valid: email dan sandi benar | Masuk dengan akun Mahasiswa A | Masuk ke Beranda mahasiswa; nama tampil di menu samping | | |
| BB-01-02 | EP tidak valid: sandi salah | Email Mahasiswa A, sandi acak | Pesan "Email atau kata sandi salah."; tetap di halaman masuk | | |
| BB-01-03 | EP tidak valid: email tidak terdaftar | `tidakada@example.test`, sandi acak | Pesan sama dengan BB-01-02 (tidak membocorkan email mana yang terdaftar) | | |
| BB-01-04 | EP tidak valid: isian kosong | Kosongkan email atau sandi, klik Masuk | Formulir tidak terkirim; peramban menandai isian wajib | | |
| BB-01-05 | EP tidak valid: akun dinonaktifkan | Admin menonaktifkan Mahasiswa B, lalu Mahasiswa B mencoba masuk | Pesan "Email atau kata sandi salah." | | |
| BB-01-06 | Batas percobaan | Masukkan sandi salah lebih dari 6 kali dalam satu menit | Pesan "Terlalu banyak percobaan login. Tunggu sekitar satu menit, lalu coba lagi." | | |
| BB-01-07 | EP valid: SSO akun kampus | Klik masuk dengan akun Telkom University, pakai akun `@student.telkomuniversity.ac.id` | Masuk sebagai Mahasiswa; akun baru otomatis tercatat di menu Pengguna | | |
| BB-01-08 | EP tidak valid: SSO akun luar | Masuk SSO dengan akun Microsoft pribadi | Pesan "Akun ini tidak diizinkan. Gunakan akun Telkom University (...)" | | |
| BB-01-09 | SSO dibatalkan | Klik masuk SSO, lalu batalkan di halaman Microsoft | Pesan "Login dengan akun Telkom University dibatalkan." | | |
| BB-01-10 | SSO akun nonaktif | Admin menonaktifkan akun SSO uji, lalu masuk SSO | Pesan "Akun Anda dinonaktifkan. Hubungi admin prodi." | | |
| BB-01-11 | Keluar | Klik ikon keluar di menu samping, lalu tombol Kembali peramban | Kembali ke halaman masuk; halaman sebelumnya tidak bisa dibuka tanpa masuk lagi | | |
| BB-01-12 | Sesi berakhir | Diamkan sesi lebih dari 60 menit (di lingkungan uji boleh `ACCESS_TOKEN_MINUTES=2`), lalu klik menu | Diarahkan ke halaman masuk | | |
| BB-01-13 | Ganti sandi, EP valid | Ikon kunci di menu samping, isi sandi lama benar, sandi baru 10+ karakter dua kali | Pesan berhasil; keluar lalu masuk dengan sandi baru berhasil, sandi lama ditolak | | |
| BB-01-14 | Ganti sandi, sandi lama salah | Sandi saat ini salah | Pesan "Sandi saat ini salah." | | |
| BB-01-15 | Ganti sandi, sandi baru < 10 karakter | Sandi baru `pendek` | Formulir tidak terkirim (minimal 10 karakter) | | |
| BB-01-16 | Ganti sandi, konfirmasi berbeda | Ulangi sandi baru berbeda | Pesan "Konfirmasi sandi baru tidak sama." | | |
| BB-01-17 | Akun SSO tanpa sandi lokal | Masuk SSO, lihat menu samping | Ikon ganti sandi tidak tampil | | |

## F-02 Pengendalian akses

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-02-01 | Tanpa masuk | Buka `/chat` dan `/admin` di jendela penyamaran | Diarahkan ke halaman masuk | | |
| BB-02-02 | Mahasiswa ke halaman admin | Sebagai Mahasiswa A, ketik URL `/admin`, `/admin/dokumen`, `/admin/pengguna`, `/admin/percakapan`, `/admin/audit` | Diarahkan ke Beranda; tidak ada data admin yang tampil | | |
| BB-02-03 | Menu sesuai peran | Bandingkan menu samping mahasiswa dan admin | Mahasiswa: Beranda, Chat Asisten, Bantuan Staf. Admin: ditambah Antrean Bantuan, Pemantauan Percakapan, Basis Pengetahuan, Tautan Layanan, Pengguna, Log Audit | | |
| BB-02-04 | Isolasi percakapan | Mahasiswa A menyalin URL percakapannya (`/chat#percakapan=...`); Mahasiswa B membuka URL itu | Percakapan A tidak tampil di akun B | | |
| BB-02-05 | Isolasi bantuan staf | Mahasiswa B membuka permintaan bantuan milik A (ID dari URL/daftar A) | Tidak tampil ("Permintaan bantuan tidak ditemukan.") | | |

## F-03 Manajemen pengguna (admin)

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-03-01 | Lihat dan cari | Buka **Pengguna**, klik chip Aktif/Nonaktif/Admin/Mahasiswa, cari sebagian nama | Daftar dan jumlah pada chip sesuai filter | | |
| BB-03-02 | EP valid: tambah akun sandi lokal | Tambah pengguna, email `uji01@example.test`, nama 2+ huruf, cara masuk Sandi lokal | Akun tersimpan; sandi awal tampil satu kali dengan tombol salin; sandi itu bisa dipakai masuk | | |
| BB-03-03 | EP valid: tambah akun SSO | Email `...@student.telkomuniversity.ac.id`, cara masuk Microsoft SSO | Akun tersimpan tanpa sandi; peran berlaku saat pemilik akun masuk SSO | | |
| BB-03-04 | EP tidak valid: format email | Email `bukan-email` | Penyimpanan ditolak dengan pesan format email | | |
| BB-03-05 | EP tidak valid: email sudah terdaftar | Email Mahasiswa A (huruf besar/kecil berbeda) | Pesan "Email ini sudah terdaftar..." | | |
| BB-03-06 | EP tidak valid: SSO untuk email luar kampus | Email `x@gmail.com` dengan cara masuk SSO | Pesan bahwa SSO hanya untuk akun Microsoft Telkom University | | |
| BB-03-07 | Ubah peran | Ubah Mahasiswa B menjadi Admin/Staf, konfirmasi | Peran berubah; B melihat menu staf setelah memuat ulang; log audit "Ubah peran" | | |
| BB-03-08 | Nonaktifkan akun | Nonaktifkan Mahasiswa B saat B sedang masuk | Sesi B berakhir pada permintaan berikutnya; B tidak bisa masuk; log audit "Nonaktifkan akun" | | |
| BB-03-09 | Aktifkan kembali | Aktifkan Mahasiswa B | B bisa masuk lagi; log audit "Aktifkan akun" | | |
| BB-03-10 | Perlindungan akun sendiri | Admin mencoba mengubah peran atau menonaktifkan akunnya sendiri | Kontrol pada baris akun sendiri tidak aktif (bertanda "Anda") | | |
| BB-03-11 | Sandi baru dari admin | Klik **Sandi baru** pada Mahasiswa A | Sandi baru tampil sekali; sandi lama ditolak, sandi baru diterima | | |

## F-04 Pengelolaan basis pengetahuan (admin)

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-04-01 | EP valid: PDF | Unggah PDF uji, isi judul dan kategori | Dokumen muncul berstatus menunggu, lalu terindeks dengan jumlah potongan | | |
| BB-04-02 | EP valid: Markdown | Unggah file `.md` | Terindeks | | |
| BB-04-03 | EP tidak valid: format lain | Unggah `.docx` atau `.jpg` | Pesan "Format tidak didukung. Unggah PDF, Markdown (.md), atau teks (.txt)." | | |
| BB-04-04 | EP tidak valid: terlalu besar | Unggah PDF > 20 MB | Pesan "Ukuran file melebihi batas 20 MB." | | |
| BB-04-05 | EP tidak valid: file kosong | Unggah file 0 byte | Pesan "File kosong." | | |
| BB-04-06 | EP tidak valid: duplikat | Unggah ulang PDF dari BB-04-01 | Pesan "Isi yang sama sudah ada di basis pengetahuan: ..." | | |
| BB-04-07 | EP valid: URL kampus | Impor URL halaman resmi `*.telkomuniversity.ac.id` | Dokumen tipe web terindeks | | |
| BB-04-08 | EP tidak valid: domain lain | Impor URL Wikipedia | Pesan "Hanya halaman dari domain resmi (telkomuniversity.ac.id) yang bisa diimpor." | | |
| BB-04-09 | EP tidak valid: bukan URL | Impor `jakarta telkom` | Pesan alamat tidak valid / harus diawali http(s):// | | |
| BB-04-10 | Ubah dokumen | Ubah judul/kategori dokumen BB-04-01 | Tersimpan; log audit "ubah dokumen" | | |
| BB-04-11 | Hapus dokumen | Hapus dokumen BB-04-02, konfirmasi | Hilang dari daftar; tidak lagi dipakai sebagai sumber jawaban; log audit | | |

## F-05 Pipeline dan pengindeksan

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-05-01 | Dokumen baru bisa ditanyakan | Setelah BB-04-01 terindeks, tanyakan isi spesifik dari halaman tertentu PDF itu | Jawaban mengutip dokumen itu dengan nomor halaman yang benar | | |
| BB-05-02 | EP tidak valid: PDF tanpa teks | Unggah PDF hasil pindai (gambar saja) | Ditolak saat unggah: "Tidak ada teks yang bisa dibaca di PDF ini (kemungkinan hasil pindaian/gambar)..." | | |
| BB-05-03 | EP tidak valid: PDF rusak/terkunci | Unggah PDF berkata sandi atau file rusak berakhiran .pdf | Pesan "PDF terkunci kata sandi..." atau "File bukan PDF yang valid atau rusak." | | |

## F-06 Chat dengan agen AI

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-06-01 | EP valid: pertanyaan dalam cakupan | "Berapa SKS maksimal jika IPS di atas 3?" | Jawaban "24 SKS" dengan sitasi [n] dan daftar sumber (judul dokumen dan halaman) | | |
| BB-06-02 | EP tidak valid: terlalu pendek | Ketik satu huruf | Tombol kirim tidak memproses (minimal 2 karakter) | | |
| BB-06-03 | Batas panjang | Tempel teks > 1000 karakter | Isian berhenti di 1000 karakter | | |
| BB-06-04 | Pertanyaan lanjutan | Setelah BB-06-01: "kalau IPS-nya 3 atau kurang?" | Jawaban memakai konteks sebelumnya (20 SKS) | | |
| BB-06-05 | Saran pertanyaan | Ketik "sidang" di kotak tanya | Muncul daftar saran pertanyaan; memilih saran mengisi kotak tanya | | |
| BB-06-06 | Riwayat dalam percakapan | Muat ulang halaman chat | Pertanyaan dan jawaban sebelumnya tetap tampil | | |

## F-07 Klasifikasi niat dan routing

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-07-01 | Kelas pengetahuan | "Apa syarat sidang tugas akhir?" | Jawaban dari dokumen dengan sitasi | | |
| BB-07-02 | Kelas layanan | "link sempro" | Kartu tautan layanan (TA 1 Virtual FRI) tanpa menunggu model | | |
| BB-07-03 | Kelas eskalasi | "Saya mau bicara dengan staf prodi" | Tawaran bantuan staf langsung | | |

## F-08 Direktori tautan layanan

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-08-01 | EP valid: tambah tautan | Admin: **Tautan Layanan**, tambah judul, URL `https://...`, kata kunci | Tersimpan; "Coba pertanyaan" dengan kata kunci itu menampilkan tautan | | |
| BB-08-02 | EP tidak valid: URL | URL `igracias` (tanpa http/https) | Ditolak: URL harus diawali http:// atau https:// | | |
| BB-08-03 | Nonaktifkan tautan | Nonaktifkan tautan BB-08-01, tanyakan lagi di chat | Tautan tidak tampil lagi | | |
| BB-08-04 | Tampil ke mahasiswa | Mahasiswa: "link igracias apa ya?" | Kartu tautan iGracias dapat diklik dan membuka tab baru | | |

## F-09 Jawaban berkeyakinan rendah

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-09-01 | Di luar cakupan dokumen | "Bagaimana resep rendang?" | Asisten menyatakan tidak menemukan informasinya dan menawarkan bantuan staf; tidak mengarang jawaban | | |
| BB-09-02 | Saran "Mungkin maksud Anda" | Pertanyaan salah ketik berat, mis. "syrat sidng ta" | Jawaban benar setelah koreksi, atau saran pertanyaan yang mirip | | |
| BB-09-03 | Dokumen hanya menjawab sebagian | "Kapan batas pembayaran BPP semester genap?" (Kalender Pendidikan hanya memuat awal pembayaran) | Jawaban menyebut tanggal AWAL pembayaran (4 Januari 2027) sebagai tanggal awal dan menyatakan batas akhirnya tidak tercantum di dokumen; tidak menyebut tanggal lain sebagai batas pembayaran | | |

## F-10 Eskalasi livechat (state transition)

Status: **menunggu** (dibuat, belum dibalas staf) → **aktif** (staf membalas) → **selesai** (staf menutup).
Jenis: *livechat* bila ada staf online saat dibuat, *tiket* bila tidak.

| ID | Transisi / kelas | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| ST-10-01 | (baru) → menunggu, staf online | Staf menyalakan status online. Mahasiswa A klik "minta bantuan staf" pada jawaban, pilih kategori, kirim | Tertulis livechat; status menunggu; muncul di Antrean Bantuan staf dengan transkrip chat AI | | |
| ST-10-02 | (baru) → menunggu, staf offline | Semua staf offline. Mahasiswa A membuat permintaan | Tertulis tiket; pesan tersimpan; tampil di antrean saat staf membuka | | |
| ST-10-03 | menunggu → aktif | Staf membalas ST-10-01 | Status aktif; balasan tampil di sisi mahasiswa kurang dari 2 detik (catat waktunya) | | |
| ST-10-04 | aktif → aktif | Mahasiswa membalas | Status tetap aktif; pesan tampil di sisi staf kurang dari 2 detik | | |
| ST-10-05 | aktif → selesai | Staf menutup percakapan | Status selesai di kedua sisi; log audit penutupan sesi | | |
| ST-10-06 | menunggu → selesai | Staf menutup ST-10-02 tanpa membalas | Status selesai | | |
| ST-10-07 | selesai → (kirim mahasiswa), tidak valid | Mahasiswa mencoba mengirim pesan pada percakapan selesai | Ditolak: "Percakapan ini sudah ditutup." (atau kotak pesan tidak tersedia) | | |
| ST-10-08 | selesai → (balas staf), tidak valid | Staf mencoba membalas percakapan selesai | Ditolak dengan pesan yang sama | | |
| ST-10-09 | selesai → selesai | Staf menutup lagi | Tidak berubah; tidak ada catatan audit ganda | | |
| BB-10-10 | EP tidak valid: pesan kosong | Kirim pesan berisi spasi saja | Ditolak ("Pesan tidak boleh kosong.") | | |
| BB-10-11 | EP tidak valid: kategori kosong | Kirim permintaan tanpa memilih kategori | Pesan "Pilih kategori terlebih dahulu." | | |

## F-11 Riwayat percakapan

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-11-01 | Riwayat chat AI | Buka daftar percakapan di halaman Chat, buka percakapan lama | Isi percakapan tampil lengkap | | |
| BB-11-02 | Riwayat bantuan staf | Buka **Bantuan Staf** | Daftar permintaan beserta status (menunggu/aktif/selesai) | | |
| BB-11-03 | Hapus percakapan | Hapus satu percakapan AI, konfirmasi "Hapus percakapan ini dari riwayat?" | Hilang dari daftar | | |

## F-12 Umpan balik jawaban

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-12-01 | Membantu | Klik jempol atas pada jawaban | Tombol tertandai; tersimpan setelah muat ulang | | |
| BB-12-02 | Tidak membantu | Klik jempol bawah | Muncul ajakan menulis ulang pertanyaan atau minta bantuan staf | | |
| BB-12-03 | Batalkan penilaian | Klik tombol yang sama sekali lagi | Penilaian terhapus | | |
| BB-12-04 | Terlihat staf | Admin membuka Beranda staf / Pemantauan Percakapan | Jumlah penilaian ikut terhitung | | |

## F-13 Pemantauan percakapan (admin)

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-13-01 | Daftar tersamar | Buka **Pemantauan Percakapan** | Percakapan mahasiswa tampil dengan kode "Mahasiswa #XXXXXX", tanpa nama/email | | |
| BB-13-02 | Filter | Pakai pencarian, periode, jalur, "Ditawari bantuan staf", "Dinilai tidak membantu" | Daftar sesuai filter | | |
| BB-13-03 | Buka percakapan | Klik satu percakapan | Isi tampil (hanya baca) dengan sumber dan penilaian; log audit "Buka percakapan mahasiswa" | | |
| BB-13-04 | Percakapan staf tidak ikut | Admin bertanya di Chat Asisten | Percakapan admin tidak muncul di Pemantauan | | |

## F-14 Penyamaran data pribadi

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-14-01 | NIM | "NIM saya 1202223001, kapan saya yudisium?" | Setelah muat ulang, pertanyaan tersimpan sebagai `[NOMOR_IDENTITAS]`; catatan bahwa dijawab model lokal | | |
| BB-14-02 | Telepon | "hubungi saya di 081234567890" | Tersimpan sebagai `[TELEPON]` | | |
| BB-14-03 | Surel | "email saya budi.uji@gmail.com" | Tersimpan sebagai `[SUREL]` | | |
| BB-14-04 | Kelas valid tanpa data pribadi | "Berapa SKS tugas akhir?" | Tidak ada yang disamarkan; dijawab model bawaan | | |
| BB-14-05 | Tersamar di sisi admin | Admin membuka percakapan BB-14-01 di Pemantauan | NIM tidak terlihat | | |

## F-15 Log audit

| ID | Kelas / skenario | Langkah dan data uji | Hasil yang diharapkan | Hasil | Status |
|---|---|---|---|---|---|
| BB-15-01 | Tercatat | Setelah BB-03, BB-04, ST-10-05, BB-13-03: buka **Log Audit** | Ada entri tambah akun, ubah peran, (non)aktifkan akun, tambah/ubah/hapus dokumen, tutup bantuan, buka percakapan, beserta pelaku dan waktu | | |
| BB-15-02 | Tanpa isi rahasia | Periksa detail entri sandi baru / ganti sandi | Tidak ada sandi di detail entri | | |
| BB-15-03 | Akses | Mahasiswa membuka `/admin/audit` | Ditolak (lihat BB-02-02) | | |

## Lembar temuan

| No | ID kasus | Langkah ulang | Hasil aktual | Tingkat (tinggi/sedang/rendah) | Ditangani |
|---|---|---|---|---|---|
| 1 | | | | | |
