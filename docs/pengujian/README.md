# Pengujian

Bahan verifikasi dan validasi sesuai Bab III, 3.5.3.

| Berkas | Isi | Dipakai oleh |
|---|---|---|
| [kasus-uji-black-box.md](kasus-uji-black-box.md) | Kasus uji F-01 sampai F-15 (*equivalence partitioning*, *state transition* untuk bantuan staf) | Tim, sebelum UAT |
| [skenario-uat.md](skenario-uat.md) | Persiapan, naskah fasilitator, tugas mahasiswa dan staf, lembar observasi | Fasilitator UAT |
| [kuesioner-sus.md](kuesioner-sus.md) | Kuesioner SUS, cara menghitung, interpretasi | Responden dan tim |
| [persetujuan-responden.md](persetujuan-responden.md) | Lembar persetujuan responden | Responden |
| [status-spesifikasi.md](status-spesifikasi.md) | Status pemenuhan F-01 sampai F-15 dan kebutuhan non-fungsional, beserta buktinya | Bab IV |

## Urutan

1. Uji otomatis: `pytest` di `backend` (lihat README utama).
2. Evaluasi retrieval dan jawaban: `backend/eval/run_eval.py` (top-k, MRR, kata kunci, sitasi) dan
   `tools/run_ragas.ps1` (RAGAS). Jangan dijalankan pada hari UAT, karena kuota model cloud dipakai bersama.
3. Black box oleh tim, sampai tidak ada temuan tingkat tinggi.
4. UAT dengan responden, lalu SUS (`python tools/hitung_sus.py jawaban.csv --group peran`).
5. Perbarui `status-spesifikasi.md` dengan hasil akhir.
