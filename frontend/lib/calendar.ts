// Tanggal penting mahasiswa, disalin manual dari Kalender Pendidikan 2026 (Lampiran I dan II).
// `page` = halaman sumber di PDF, supaya bisa diperiksa ulang. Perbarui saat kalender baru terbit:
// tanggal yang sudah lewat otomatis tidak tampil, jadi daftar yang kedaluwarsa menjadi kosong, bukan salah.

export const CALENDAR_SOURCE = "Kalender Pendidikan Universitas Telkom 2026";

export type AcademicDate = { title: string; start: string; end: string; page: number; note?: string };

export const ACADEMIC_DATES: AcademicDate[] = [
  // Kalender hanya menandai "FS" di baris nomor minggu (12, 13, 14, FS, 15); tanggalnya diturunkan dari
  // kolom minggu itu (Senin 21 Desember), bukan dari agenda tertulis.
  { title: "Flexible Study (FS) Week", start: "2026-12-21", end: "2026-12-26", page: 3, note: "dibaca dari kolom minggu kalender" },
  { title: "Cuti bersama dan libur Natal", start: "2026-12-24", end: "2026-12-25", page: 3 },
  { title: "Awal pembayaran registrasi semester 2026-2", start: "2027-01-04", end: "2027-01-04", page: 3 },
  { title: "Minggu terakhir perkuliahan/asesmen 2026-1", start: "2027-01-04", end: "2027-01-09", page: 3 },
  { title: "Akhir semester ganjil 2026/2027", start: "2027-01-23", end: "2027-01-23", page: 3 },
  { title: "Batas sidang yudisium semester 2026-1", start: "2027-01-29", end: "2027-01-29", page: 6 },
  { title: "Perwalian dan registrasi semester 2026-2", start: "2027-02-01", end: "2027-02-12", page: 3 },
  { title: "Perkuliahan semester 2026-2 dimulai", start: "2027-02-22", end: "2027-02-22", page: 3 },
];

const day = (iso: string) => new Date(`${iso}T00:00:00`);

export function upcoming(today: Date, count: number): (AcademicDate & { daysLeft: number })[] {
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  return ACADEMIC_DATES.filter((d) => day(d.end) >= t)
    .sort((a, b) => a.start.localeCompare(b.start))
    .slice(0, count)
    .map((d) => ({ ...d, daysLeft: Math.round((day(d.start).getTime() - t.getTime()) / 86_400_000) }));
}

export function formatRange(d: AcademicDate): string {
  const f = (iso: string, o: Intl.DateTimeFormatOptions) => day(iso).toLocaleDateString("id-ID", o);
  const full: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" };
  if (d.start === d.end) return f(d.start, full);
  const sameMonth = d.start.slice(0, 7) === d.end.slice(0, 7);
  return `${f(d.start, sameMonth ? { day: "numeric" } : { day: "numeric", month: "short" })}–${f(d.end, full)}`;
}

export const countdown = (daysLeft: number) =>
  daysLeft < 0 ? "Sedang berlangsung" : daysLeft === 0 ? "Hari ini" : daysLeft === 1 ? "Besok" : `${daysLeft} hari lagi`;
