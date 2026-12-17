# Skenario Uji Penerimaan Pengguna (UAT)

Validasi bahwa sistem menjawab kebutuhan pengguna sebenarnya (Bab III, 3.5.3). Responden utama mahasiswa
S1 Sistem Informasi; staf/admin prodi menguji fitur admin. Setiap sesi: persetujuan, tugas, SUS, pertanyaan
terbuka. Lama sesi +-25 menit per mahasiswa, +-30 menit per staf.

## Sebelum hari UAT

- [ ] Semua kasus uji black-box (kasus-uji-black-box.md) berstatus Lolos, atau temuan tingginya sudah diperbaiki.
- [ ] Akun responden siap: SSO kampus aktif di URL uji, **atau** admin membuat akun sandi lokal per responden
      lewat menu Pengguna (sandi awal dibagikan langsung, bukan di grup).
      Bila memakai sandi lokal dalam satu sesi kelas: login dengan sandi dibatasi 10 per menit untuk semua
      pengguna bersama (di belakang Docker/terowongan semua pengguna terlihat dari satu alamat IP). Minta
      responden login bergiliran (mis. per 5 orang), atau naikkan sementara `rate`/`burst` di
      `nginx/nginx.conf` lalu `docker compose up -d --build nginx`. Login SSO tidak terkena batas ini.
- [ ] Ada staf yang menyalakan status online selama sesi (untuk tugas livechat).
- [ ] Kuota model: jangan menjalankan evaluasi (eval_set, RAGAS) di hari UAT. Kuota harian Gemini dipakai
      bersama; bila habis, jawaban beralih ke model lokal yang jauh lebih lambat (15-46 detik pada eval 15 Des).
- [ ] Cadangan basis data dibuat sebelum dan sesudah UAT (`tools/backup_db.ps1`).
- [ ] Formulir: persetujuan, lembar observasi, kuesioner SUS (bisa Google Form).
- [ ] Uji coba satu sesi lengkap dengan anggota tim sebelum responden pertama.

## Naskah fasilitator (ringkas)

1. Jelaskan tujuan: yang diuji sistemnya, bukan kemampuan responden. Tidak ada jawaban salah.
2. Minta persetujuan (persetujuan-responden.md). Tanpa persetujuan, sesi tidak dilanjutkan.
3. Berikan kartu tugas satu per satu. Minta responden berpikir keras bila nyaman (*think aloud*).
4. Jangan membantu kecuali responden macet lebih dari 2 menit; bila membantu, catat "dengan bantuan".
5. Catat waktu per tugas, kesalahan, dan komentar spontan di lembar observasi.
6. Setelah tugas selesai: kuesioner SUS, lalu pertanyaan terbuka. Ucapkan terima kasih.

## Tugas mahasiswa

| No | Tugas (dibacakan/diberikan ke responden) | Berhasil bila | Fitur |
|---|---|---|---|
| M1 | Masuk ke Asisten Akademik dengan akun yang diberikan. | Sampai di Beranda | F-01 |
| M2 | Cari tahu apa saja syarat mendaftar sidang tugas akhir. Sebutkan dari dokumen apa dan halaman berapa jawabannya. | Menyebut syarat dan dokumen sumber beserta halamannya | F-06 |
| M3 | Masih di percakapan yang sama, tanyakan hal lanjutan dari jawaban tadi (bebas, mis. tentang biayanya atau jadwalnya). | Asisten memahami pertanyaan lanjutan | F-06 |
| M4 | Anda ingin mendaftar seminar proposal tugas akhir. Temukan tautan pendaftarannya lewat asisten. | Membuka tautan TA 1 Virtual FRI | F-07, F-08 |
| M5 | Nilai salah satu mata kuliah Anda belum keluar dan Anda ingin bertanya ke staf prodi. Sampaikan lewat sistem. | Permintaan bantuan terkirim; status terlihat di Bantuan Staf | F-09, F-10 |
| M6 | Balas pesan dari staf yang masuk, lalu periksa statusnya. | Pesan terkirim; status berubah sesuai balasan/penutupan staf | F-10, F-11 |
| M7 | Beri penilaian pada salah satu jawaban asisten. | Penilaian tersimpan | F-12 |
| M8 | Mulai percakapan baru, lalu buka kembali percakapan tentang sidang tadi. | Percakapan lama terbuka | F-11 |
| M9 | Ulangi tugas M2 di ponsel Anda (bila responden bersedia). | Bisa dibaca dan dipakai tanpa menggeser ke samping | NFR seluler |
| M10 | Selama 5 menit, tanyakan hal akademik yang benar-benar ingin Anda ketahui. Untuk tiap jawaban, nilai: benar, salah, atau tidak tahu. | (dicatat, bukan lulus/gagal) | Validasi isi |

## Tugas staf/admin

| No | Tugas | Berhasil bila | Fitur |
|---|---|---|---|
| S1 | Nyalakan status online, lalu balas permintaan bantuan yang masuk dan tutup setelah selesai. | Mahasiswa menerima balasan; status selesai | F-10 |
| S2 | Unggah dokumen PDF baru (disediakan), tunggu sampai terindeks, lalu tanyakan isinya di Chat Asisten. | Jawaban mengutip dokumen baru | F-04, F-05 |
| S3 | Tambahkan tautan layanan baru, lalu periksa dengan "Coba pertanyaan". | Tautan muncul pada pertanyaan uji | F-08 |
| S4 | Daftarkan akun mahasiswa baru dengan sandi lokal, lalu nonaktifkan akun itu. | Akun dibuat lalu berstatus nonaktif | F-03 |
| S5 | Temukan percakapan mahasiswa yang dinilai tidak membantu minggu ini dan baca isinya. | Percakapan terbuka | F-13 |
| S6 | Temukan di log audit kapan dokumen pada S2 diunggah dan oleh siapa. | Entri ditemukan | F-15 |

## Lembar observasi (satu per responden)

Kode responden: ______ Peran: mahasiswa / staf Perangkat: laptop / ponsel Tanggal: ______

| Tugas | Berhasil / Dengan bantuan / Gagal | Waktu (menit) | Kesalahan dan komentar |
|---|---|---|---|
| M1 / S1 | | | |
| M2 / S2 | | | |
| M3 / S3 | | | |
| M4 / S4 | | | |
| M5 / S5 | | | |
| M6 / S6 | | | |
| M7 | | | |
| M8 | | | |
| M9 | | | |

Pertanyaan bebas (M10):

| Pertanyaan | Benar / Salah / Tidak tahu | Catatan |
|---|---|---|
| | | |

## Yang dilaporkan

- Tingkat keberhasilan per tugas (berhasil tanpa bantuan / total responden) dan waktu median per tugas.
- Skor SUS (kuesioner-sus.md): n, rata-rata, SD, IK 95%, grade, *acceptability*, kata sifat; mahasiswa dan
  staf terpisah.
- Temuan kegunaan dikelompokkan, beserta tindak lanjutnya.
- Dari M10: proporsi jawaban yang dinilai benar oleh mahasiswa, dan contoh pertanyaan yang gagal (bahan
  perbaikan basis pengetahuan).
- Pemantauan selama UAT: waktu respons (median, p90) dan jumlah jawaban yang dialihkan ke model lokal,
  dari halaman Beranda staf.
