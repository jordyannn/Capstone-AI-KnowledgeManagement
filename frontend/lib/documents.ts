// Pengelolaan basis pengetahuan oleh admin/staf (F-04).

export type DocStatus = "pending" | "indexed" | "failed";

export type AdminDocument = {
  id: string;
  title: string;
  source_type: string;
  source_url: string | null;
  domain: string | null;
  category: string | null;
  tier: string | null;
  published_at: string | null;
  allowed_roles: string[];
  is_truncated: boolean;
  status: DocStatus;
  error_message: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
  indexed_at: string | null;
  page_count: number;
};

export type PagePreview = { page_number: number; chars: number; preview: string };
export type DocumentDetail = AdminDocument & { pages: PagePreview[] };

export type DocumentList = {
  items: AdminDocument[];
  total: number;
  status_counts: Record<DocStatus, number>;
  categories: string[];
  source_types: string[];
};

export type RefreshResult = { document: AdminDocument; changed: boolean };

/** Sama dengan KB_UPLOAD_MAX_MB di backend (bawaan 20). */
export const MAX_UPLOAD_MB = 20;
export const ACCEPT = ".pdf,.md,.markdown,.txt";

export const DOC_CATEGORIES: { code: string; label: string }[] = [
  { code: "akademik", label: "Akademik" },
  { code: "tugas_akhir", label: "Tugas akhir" },
  { code: "kp_magang", label: "KP / magang" },
  { code: "kemahasiswaan", label: "Kemahasiswaan" },
  { code: "keuangan", label: "Keuangan" },
  { code: "layanan_kampus", label: "Layanan kampus" },
  { code: "layanan_prodi", label: "Layanan prodi" },
  { code: "profil_prodi", label: "Profil prodi" },
  { code: "berita", label: "Berita" },
  { code: "berita_artikel_prodi", label: "Berita / artikel prodi" },
  // Lihat EXCLUDED_CATEGORIES di backend: info penerimaan mahasiswa baru di luar cakupan mahasiswa aktif.
  { code: "pmb", label: "PMB (tidak dipakai menjawab)" },
];

export const categoryName = (code: string | null) =>
  code ? (DOC_CATEGORIES.find((c) => c.code === code)?.label ?? code) : "-";

export const SOURCE_LABEL: Record<string, string> = {
  upload: "Unggahan",
  web: "Halaman web",
  seed: "Korpus awal",
  kurasi: "Kurasi tim",
};
export const sourceName = (code: string) => SOURCE_LABEL[code] ?? code;

export const STATUS_LABEL: Record<DocStatus, string> = {
  indexed: "Ter-index",
  pending: "Menunggu index",
  failed: "Gagal",
};

export const STATUS_STYLE: Record<DocStatus, string> = {
  indexed: "bg-green-100 text-green-800",
  pending: "bg-amber-100 text-amber-800",
  failed: "bg-red-100 text-red-800",
};

/** Judul awal dari nama file: "Kalender_Akademik-2027.pdf" -> "Kalender Akademik 2027". */
export const titleFromFile = (name: string) => name.replace(/\.[^.]+$/, "").replace(/[_\-\s]+/g, " ").trim();

export const formatDate = (iso: string) =>
  new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
