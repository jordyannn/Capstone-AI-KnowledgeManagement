# Kuesioner System Usability Scale (SUS)

Instrumen validasi (Bab III, 3.5.3). Diisi responden **setelah** menyelesaikan skenario UAT, sebelum
diskusi atau wawancara, supaya jawaban tidak terpengaruh penjelasan tim.

> Terjemahan kerja dari sepuluh butir SUS (Brooke, 1996). Ada adaptasi bahasa Indonesia yang sudah diuji
> (Sharfina & Santoso, 2016); bandingkan rumusannya dan pakai versi itu bila dosen pembimbing meminta
> instrumen tervalidasi. Urutan dan arah butir (ganjil positif, genap negatif) jangan diubah.

## Petunjuk untuk responden

Berikan tanda pada satu angka untuk setiap pernyataan, sesuai pengalaman Anda memakai Asisten Akademik tadi.
Jawab cepat, jangan terlalu lama berpikir. Bila ragu, pilih 3.

1 = Sangat tidak setuju, 2 = Tidak setuju, 3 = Netral, 4 = Setuju, 5 = Sangat setuju

| No | Pernyataan | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| 1 | Saya rasa saya akan sering menggunakan sistem ini. | | | | | |
| 2 | Saya merasa sistem ini terlalu rumit. | | | | | |
| 3 | Saya merasa sistem ini mudah digunakan. | | | | | |
| 4 | Saya merasa butuh bantuan orang yang paham teknis untuk bisa menggunakan sistem ini. | | | | | |
| 5 | Saya merasa fitur-fitur dalam sistem ini terpadu dengan baik. | | | | | |
| 6 | Saya merasa ada terlalu banyak hal yang tidak konsisten dalam sistem ini. | | | | | |
| 7 | Saya membayangkan kebanyakan orang akan cepat belajar menggunakan sistem ini. | | | | | |
| 8 | Saya merasa sistem ini merepotkan untuk digunakan. | | | | | |
| 9 | Saya merasa yakin saat menggunakan sistem ini. | | | | | |
| 10 | Saya perlu mempelajari banyak hal sebelum bisa menggunakan sistem ini. | | | | | |

**Butir tambahan (opsional, skala kata sifat Bangor dkk., 2009).** Secara keseluruhan, kemudahan penggunaan
sistem ini menurut saya: Terburuk yang bisa dibayangkan / Sangat buruk / Buruk / Cukup / Baik / Sangat baik /
Terbaik yang bisa dibayangkan.

**Pertanyaan terbuka.** (1) Apa yang paling membantu? (2) Apa yang paling menyulitkan atau membingungkan?
(3) Apakah ada jawaban asisten yang menurut Anda salah? Bila ada, pertanyaan apa?

## Cara menghitung

Untuk setiap responden:

1. Butir ganjil (1, 3, 5, 7, 9): skor = jawaban - 1.
2. Butir genap (2, 4, 6, 8, 10): skor = 5 - jawaban.
3. Jumlahkan kesepuluh skor (0-40), lalu kalikan 2,5. Hasilnya skor SUS 0-100.

Rumus spreadsheet bila jawaban butir 1-10 ada di kolom B-K:
`=((B2-1)+(5-C2)+(D2-1)+(5-E2)+(F2-1)+(5-G2)+(H2-1)+(5-I2)+(J2-1)+(5-K2))*2.5`

Atau jalankan `python tools/hitung_sus.py jawaban.csv` (kolom `q1` sampai `q10`, satu baris per responden).

Skor SUS **bukan persentase**. Laporkan: jumlah responden (n), rata-rata, simpangan baku, interval kepercayaan
95%, serta skor terendah dan tertinggi. Target Bab III: rata-rata **minimal 68** (kira-kira rata-rata
skor SUS berbagai produk).

## Interpretasi (Bangor dkk., 2009)

Cocokkan batas berikut dengan gambar dan tabel di artikel aslinya sebelum dikutip di laporan.

| Skor SUS | *Acceptability* | *Grade* | Kata sifat terdekat (rata-rata skor) |
|---|---|---|---|
| >= 90 | Acceptable | A | Best imaginable (+-90,9) |
| 80-89 | Acceptable | B | Excellent (+-85,5) |
| 70-79 | Acceptable | C | Good (+-71,4) |
| 60-69 | Marginal | D | OK (+-50,9) sampai Good |
| 50-59 | Marginal (rendah) | F | OK (+-50,9) |
| < 50 | Not acceptable | F | Poor (+-35,7) dan lebih buruk |

## Jumlah responden

SUS memberi hasil yang cukup stabil mulai sekitar 12-14 responden (Tullis & Stetson, 2004). Usahakan minimal
15 mahasiswa, ditambah 2-3 staf untuk fitur admin (skor staf dilaporkan terpisah).

## Rujukan

- Bangor, A., Kortum, P., & Miller, J. (2009). Determining what individual SUS scores mean: Adding an adjective
  rating scale. *Journal of Usability Studies, 4*(3), 114-123.
- Brooke, J. (1996). SUS: A "quick and dirty" usability scale. Dalam *Usability Evaluation in Industry*
  (hlm. 189-194). Taylor & Francis.
- Sharfina, Z., & Santoso, H. B. (2016). An Indonesian adaptation of the System Usability Scale (SUS).
  *2016 International Conference on Advanced Computer Science and Information Systems (ICACSIS)*.
- Tullis, T. S., & Stetson, J. N. (2004). A comparison of questionnaires for assessing website usability.
  *Usability Professionals Association Conference*.

Detail rujukan ditulis dari ingatan; periksa halaman, penerbit, dan DOI sebelum masuk daftar pustaka.
