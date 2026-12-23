import type { MascotPose } from "./SiaiMascot";

export type TourStep = {
  id: string;
  /** Route Next.js. Kosong = tetap di halaman saat ini. */
  route?: string;
  /** Selector CSS elemen target, mis. '[data-tour="quick-ask"]'. Kosong = tampil di tengah layar. */
  target?: string;
  title: string;
  body: string;
  pose: MascotPose;
};

export const STUDENT_STEPS: TourStep[] = [
  {
    id: "welcome",
    route: "/",
    title: "Halo, aku SIAI",
    body: "Aku bantu cari jawaban akademik dari dokumen resmi kampus. Yuk aku tunjukkan cara pakainya sebentar.",
    pose: "wave",
  },
  {
    id: "carousel",
    route: "/",
    target: '[data-tour="carousel"]',
    title: "Info singkat SIAI",
    body: "Geser slide ini untuk melihat ringkasan kemampuan dan sumber jawaban SIAI.",
    pose: "point-left",
  },
  {
    id: "quick-ask",
    route: "/",
    target: '[data-tour="quick-ask"]',
    title: "Tanya cepat",
    body: "Tulis pertanyaan akademik di sini, nanti langsung terbuka dan dijawab di halaman Chat.",
    pose: "nod",
  },
  {
    id: "shortcuts",
    route: "/",
    target: '[data-tour="shortcuts"]',
    title: "Pintasan menu",
    body: "Akses cepat ke Chat, riwayat percakapan, Bantuan Staf, dan panduan cara bertanya.",
    pose: "point-left",
  },
  {
    id: "chat-input",
    route: "/chat",
    target: '[data-tour="chat-input"]',
    title: "Kotak chat",
    body: "Tulis pertanyaanmu di sini kapan saja untuk mulai atau melanjutkan obrolan.",
    pose: "point-right",
  },
  {
    id: "chat-history",
    route: "/chat",
    target: '[data-tour="chat-history"]',
    title: "Riwayat percakapan",
    body: "Semua obrolan sebelumnya tersimpan di sini supaya mudah dibuka lagi.",
    pose: "point-left",
  },
  {
    id: "sources",
    route: "/chat",
    title: "Cek sumber jawaban",
    body: "Setiap jawaban menyertakan nomor sumber. Klik untuk melihat dokumen resmi dan halamannya.",
    pose: "nod",
  },
  {
    id: "escalate",
    route: "/chat",
    target: '[data-tour="nav-bantuan"]',
    title: "Hubungi staf prodi",
    body: 'Kalau jawabanku belum lengkap, kamu bisa cari bantuan lewat tombol "Bantuan Staf" di sini atau tekan "Hubungi Admin" di bawah jawaban.',
    pose: "point-left",
  },
  {
    id: "support-list",
    route: "/bantuan",
    target: '[data-tour="support-list"]',
    title: "Daftar Bantuan Staf",
    body: "Semua balasan livechat dan tiketmu dari staf muncul di sini.",
    pose: "point-left",
  },
  {
    id: "done",
    title: "Siap dipakai",
    body: "Aku akan menunggu di pojok layar. Klik aku kapan saja kalau ingin mengulang panduan atau menyembunyikan bot.",
    pose: "happy",
  },
];

export const STAFF_STEPS: TourStep[] = [
  {
    id: "staff-welcome",
    route: "/",
    title: "Halo, aku SIAI",
    body: "Ini tur singkat untuk staf dan admin. Aku tunjukkan menu utama yang biasa dipakai.",
    pose: "wave",
  },
  {
    id: "staff-quick-ask",
    route: "/",
    target: '[data-tour="quick-ask"]',
    title: "Uji tanya cepat",
    body: "Coba ketik pertanyaan mahasiswa untuk memeriksa jawaban asisten secara langsung.",
    pose: "nod",
  },
  {
    id: "nav-admin",
    route: "/",
    target: '[data-tour="nav-admin"]',
    title: "Antrean Bantuan",
    body: "Layani livechat dan tiket eskalasi dari mahasiswa di halaman ini.",
    pose: "point-left",
  },
  {
    id: "nav-pemantauan",
    route: "/",
    target: '[data-tour="nav-pemantauan"]',
    title: "Pemantauan Percakapan",
    body: "Pantau percakapan dan kualitas jawaban asisten yang perlu ditinjau.",
    pose: "point-left",
  },
  {
    id: "nav-dokumen",
    route: "/",
    target: '[data-tour="nav-dokumen"]',
    title: "Basis Pengetahuan",
    body: "Kelola dokumen resmi kampus yang dipakai SIAI sebagai sumber jawaban.",
    pose: "point-left",
  },
  {
    id: "nav-tautan",
    route: "/",
    target: '[data-tour="nav-tautan"]',
    title: "Tautan Layanan",
    body: "Atur direktori tautan layanan kampus untuk mengarahkan pertanyaan mahasiswa.",
    pose: "point-left",
  },
  {
    id: "nav-pengguna",
    route: "/",
    target: '[data-tour="nav-pengguna"]',
    title: "Pengguna",
    body: "Kelola akun mahasiswa, staf, dan admin serta status aksesnya.",
    pose: "point-left",
  },
  {
    id: "nav-audit",
    route: "/",
    target: '[data-tour="nav-audit"]',
    title: "Log Audit",
    body: "Tinjau riwayat aktivitas penting untuk keperluan keamanan dan pelacakan.",
    pose: "point-left",
  },
  {
    id: "staff-done",
    title: "Tur selesai",
    body: "Aku menunggu di pojok layar kalau kamu ingin mengulang panduan kapan saja.",
    pose: "happy",
  },
];
