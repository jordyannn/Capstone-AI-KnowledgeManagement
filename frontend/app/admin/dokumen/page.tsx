"use client";

import { useRouter } from "next/navigation";
import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import AppShell, { isStaff } from "@/components/AppShell";
import { IconExternal, IconPlus, IconSearch } from "@/components/Icons";
import { fetchMe, User } from "@/lib/auth";
import {
  ACCEPT,
  AdminDocument,
  categoryName,
  DOC_CATEGORIES,
  DocStatus,
  DocumentDetail,
  DocumentList,
  formatDate,
  MAX_UPLOAD_MB,
  RefreshResult,
  sourceName,
  STATUS_LABEL,
  STATUS_STYLE,
  titleFromFile,
} from "@/lib/documents";
import { api, ApiError, formatTime } from "@/lib/support";

const PAGE_SIZE = 50;
const POLL_PENDING_MS = 3000;
const STATUSES: DocStatus[] = ["indexed", "pending", "failed"];
const DOT: Record<DocStatus, string> = { indexed: "bg-green-500", pending: "bg-amber-500", failed: "bg-red-500" };

const field = "mt-1 w-full rounded border border-gray-300 bg-white px-2 py-1.5 text-sm font-normal";
const primary = "rounded bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700 disabled:opacity-50";
const secondary = "rounded border border-gray-300 bg-white px-3 py-1.5 text-xs hover:bg-gray-100 disabled:opacity-50";

type Fail = (e: unknown) => string | null;
type Meta = { title: string; category: string; tier: string; published_at: string; source_url: string };
const NEW_META: Meta = { title: "", category: "akademik", tier: "inti", published_at: "", source_url: "" };

const toMeta = (d: AdminDocument): Meta => ({
  title: d.title,
  category: d.category ?? "",
  tier: d.tier ?? "",
  published_at: d.published_at ?? "",
  source_url: d.source_url ?? "",
});

const tooBig = (f: File) => f.size > MAX_UPLOAD_MB * 1024 * 1024;

function StatusBadge({ doc }: { doc: Pick<AdminDocument, "status" | "chunk_count" | "error_message"> }) {
  return (
    <span
      title={doc.status === "failed" ? (doc.error_message ?? undefined) : undefined}
      className={`whitespace-nowrap rounded px-1.5 py-0.5 text-xs ${STATUS_STYLE[doc.status]}`}
    >
      {STATUS_LABEL[doc.status]}
      {doc.status === "indexed" && <span className="hidden sm:inline"> · {doc.chunk_count} potongan</span>}
    </span>
  );
}

/** Isian metadata untuk unggah, impor URL, dan ubah dokumen. */
function MetaFields({ meta, onChange, titleHint, sourceUrl = true }: {
  meta: Meta;
  onChange: (m: Meta) => void;
  titleHint?: string;
  sourceUrl?: boolean;
}) {
  const set = (key: keyof Meta) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement>) => onChange({ ...meta, [key]: e.target.value });
  const knownCategory = DOC_CATEGORIES.some((c) => c.code === meta.category);
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <label className="block text-xs font-medium text-gray-700 sm:col-span-2">
        Judul
        <input value={meta.title} onChange={set("title")} maxLength={500} placeholder={titleHint} className={field} />
      </label>
      <label className="block text-xs font-medium text-gray-700">
        Kategori
        <select value={meta.category} onChange={set("category")} className={field}>
          {meta.category === "" && <option value="">-</option>}
          {DOC_CATEGORIES.map((c) => <option key={c.code} value={c.code}>{c.label}</option>)}
          {meta.category !== "" && !knownCategory && <option value={meta.category}>{meta.category}</option>}
        </select>
      </label>
      <label className="block text-xs font-medium text-gray-700">
        Tingkat
        <select value={meta.tier} onChange={set("tier")} className={field}>
          {meta.tier === "" && <option value="">-</option>}
          <option value="inti">Inti (aturan, panduan resmi)</option>
          <option value="pendukung">Pendukung (berita, info tambahan)</option>
        </select>
      </label>
      <label className="block text-xs font-medium text-gray-700">
        Tanggal terbit <span className="font-normal text-gray-400">(opsional)</span>
        <input type="date" value={meta.published_at} onChange={set("published_at")} className={field} />
      </label>
      {sourceUrl && (
        <label className="block text-xs font-medium text-gray-700">
          URL sumber <span className="font-normal text-gray-400">(opsional)</span>
          <input type="url" value={meta.source_url} onChange={set("source_url")} placeholder="https://..." maxLength={2048} className={field} />
        </label>
      )}
    </div>
  );
}

/** Tambah dokumen: unggah file (PDF/Markdown/teks) atau impor satu halaman web resmi. */
function AddPanel({ fail, onAdded, onClose }: { fail: Fail; onAdded: (doc: AdminDocument) => void; onClose: () => void }) {
  const [mode, setMode] = useState<"file" | "url">("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [meta, setMeta] = useState<Meta>(NEW_META);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const autoTitle = useRef("");

  const pick = (f: File | null) => {
    setFile(f);
    setError(f && tooBig(f) ? `Ukuran file melebihi batas ${MAX_UPLOAD_MB} MB.` : null);
    // Judul diisi dari nama file, kecuali admin sudah mengetik judul sendiri.
    if (f && (meta.title === "" || meta.title === autoTitle.current)) {
      autoTitle.current = titleFromFile(f.name);
      setMeta({ ...meta, title: autoTitle.current });
    }
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (mode === "file" && !file) return setError("Pilih file terlebih dahulu.");
    if (mode === "file" && file && tooBig(file)) return setError(`Ukuran file melebihi batas ${MAX_UPLOAD_MB} MB.`);
    setBusy(true);
    try {
      let doc: AdminDocument;
      if (mode === "file") {
        const form = new FormData();
        form.append("file", file as File);
        (Object.keys(meta) as (keyof Meta)[]).forEach((k) => form.append(k, meta[k].trim()));
        doc = await api<AdminDocument>("/api/admin/documents/upload", { method: "POST", body: form });
      } else {
        doc = await api<AdminDocument>("/api/admin/documents/url", {
          method: "POST",
          body: JSON.stringify({
            url: url.trim(),
            title: meta.title.trim() || null,
            category: meta.category,
            tier: meta.tier,
            published_at: meta.published_at || null,
          }),
        });
      }
      onAdded(doc);
    } catch (err) {
      setError(fail(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4 rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-lg border border-gray-200 p-0.5 text-xs" role="tablist" aria-label="Cara menambah dokumen">
          {(["file", "url"] as const).map((m) => (
            <button
              key={m}
              type="button"
              role="tab"
              aria-selected={mode === m}
              onClick={() => { setMode(m); setError(null); }}
              className={`rounded-md px-3 py-1 ${mode === m ? "bg-gray-900 text-white" : "text-gray-600 hover:bg-gray-100"}`}
            >
              {m === "file" ? "Unggah file" : "Dari URL"}
            </button>
          ))}
        </div>
        <button type="button" onClick={onClose} className="text-xs text-gray-500 underline">Batal</button>
      </div>

      {mode === "file" ? (
        <div className="text-xs font-medium text-gray-700">
          File <span className="font-normal text-gray-400">(PDF, Markdown .md, atau teks .txt; maks. {MAX_UPLOAD_MB} MB)</span>
          <div className="mt-1 flex min-w-0 items-center gap-3">
            <label className="shrink-0 cursor-pointer rounded border border-gray-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-gray-100 focus-within:ring-2 focus-within:ring-red-200">
              Pilih file
              <input type="file" accept={ACCEPT} onChange={(e) => pick(e.target.files?.[0] ?? null)} className="sr-only" />
            </label>
            <span className={`min-w-0 truncate text-sm font-normal ${file ? "text-gray-800" : "text-gray-400"}`}>
              {file ? file.name : "Belum ada file dipilih"}
            </span>
          </div>
          <span className="mt-1 block font-normal text-gray-500">
            PDF hasil pindaian (gambar) tidak bisa dibaca; gunakan PDF yang teksnya bisa disalin.
          </span>
        </div>
      ) : (
        <label className="block text-xs font-medium text-gray-700">
          URL halaman
          <input
            type="url"
            required
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://jakarta.telkomuniversity.ac.id/..."
            maxLength={2048}
            className={field}
          />
          <span className="mt-1 block font-normal text-gray-500">
            Hanya halaman resmi Telkom University. Teks utama halaman diambil sekali (robots.txt situs dipatuhi); bila
            halamannya berubah, gunakan &quot;Ambil ulang&quot; di detail dokumen.
          </span>
        </label>
      )}

      <MetaFields
        meta={meta}
        onChange={setMeta}
        sourceUrl={mode === "file"}
        titleHint={mode === "url" ? "Kosongkan untuk memakai judul halaman" : "Judul dokumen"}
      />

      {error && <p className="rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}
      <div className="flex items-center gap-3">
        <button disabled={busy} className={primary}>
          {busy ? (mode === "file" ? "Mengunggah..." : "Mengambil halaman...") : mode === "file" ? "Unggah" : "Ambil & tambahkan"}
        </button>
        <span className="text-xs text-gray-500">Dokumen di-index otomatis dalam beberapa detik setelah ditambahkan.</span>
      </div>
    </form>
  );
}

/** Detail satu dokumen: metadata, isi per halaman, dan aksi (ganti isi, ambil ulang, index ulang, hapus). */
function DocDrawer({ id, fail, onClose, onChanged, onDeleted }: {
  id: string;
  fail: Fail;
  onClose: () => void;
  onChanged: () => void;
  onDeleted: (title: string) => void;
}) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [meta, setMeta] = useState<Meta>(NEW_META);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [allPages, setAllPages] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async (resetForm: boolean) => {
    try {
      const d = await api<DocumentDetail>(`/api/admin/documents/${id}`);
      setDoc(d);
      if (resetForm) setMeta(toMeta(d));
    } catch (e) {
      setError(fail(e));
    }
  }, [id, fail]);

  useEffect(() => {
    setDoc(null);
    setError(null);
    setNotice(null);
    setAllPages(false);
    load(true);
  }, [load]);

  // Selama menunggu index, status diperbarui berkala tanpa menimpa isian yang sedang diubah.
  useEffect(() => {
    if (doc?.status !== "pending") return;
    const t = setTimeout(() => load(false), POLL_PENDING_MS);
    return () => clearTimeout(t);
  }, [doc, load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const run = async (name: string, action: () => Promise<string | null>) => {
    setBusy(name);
    setError(null);
    setNotice(null);
    try {
      const message = await action();
      if (message) setNotice(message);
      onChanged();
    } catch (e) {
      setError(fail(e));
    } finally {
      setBusy(null);
    }
  };

  const save = (e: FormEvent) => {
    e.preventDefault();
    if (!doc) return;
    if (!meta.title.trim()) return setError("Judul tidak boleh kosong.");
    const body: Record<string, string | null> = {};
    if (meta.title.trim() !== doc.title) body.title = meta.title.trim();
    if (meta.category !== (doc.category ?? "")) body.category = meta.category;
    if (meta.tier !== (doc.tier ?? "")) body.tier = meta.tier;
    if (meta.published_at !== (doc.published_at ?? "")) body.published_at = meta.published_at || null;
    if (meta.source_url.trim() !== (doc.source_url ?? "")) body.source_url = meta.source_url.trim() || null;
    if (Object.keys(body).length === 0) return setNotice("Tidak ada perubahan.");
    run("save", async () => {
      await api<AdminDocument>(`/api/admin/documents/${id}`, { method: "PATCH", body: JSON.stringify(body) });
      await load(true);
      return "Perubahan disimpan. Dokumen di-index ulang dengan metadata baru.";
    });
  };

  const replace = (f: File | null) => {
    if (fileInput.current) fileInput.current.value = "";
    if (!f) return;
    if (tooBig(f)) return setError(`Ukuran file melebihi batas ${MAX_UPLOAD_MB} MB.`);
    run("file", async () => {
      const form = new FormData();
      form.append("file", f);
      await api<AdminDocument>(`/api/admin/documents/${id}/file`, { method: "PUT", body: form });
      await load(false);
      return `Isi diganti dengan "${f.name}". Sedang di-index ulang.`;
    });
  };

  const refresh = () =>
    run("refresh", async () => {
      const r = await api<RefreshResult>(`/api/admin/documents/${id}/refresh`, { method: "POST" });
      await load(false);
      return r.changed ? "Isi halaman diperbarui dari URL. Sedang di-index ulang." : "Isi halaman tidak berubah sejak terakhir diambil.";
    });

  const reindex = () =>
    run("reindex", async () => {
      await api<AdminDocument>(`/api/admin/documents/${id}/reindex`, { method: "POST" });
      await load(false);
      return "Dokumen masuk antrean index ulang.";
    });

  const remove = () => {
    if (!doc) return;
    const ok = window.confirm(
      `Hapus "${doc.title}"?\n\nDokumen beserta potongan dan vektornya dihapus permanen dan tidak dipakai lagi untuk menjawab.`,
    );
    if (!ok) return;
    run("delete", async () => {
      await api<void>(`/api/admin/documents/${id}`, { method: "DELETE" });
      onDeleted(doc.title);
      return null;
    });
  };

  const web = doc && (doc.source_type === "web" || doc.source_type === "seed") && doc.source_url;
  const pages = doc ? (allPages ? doc.pages : doc.pages.slice(0, 5)) : [];

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button aria-label="Tutup detail dokumen" className="absolute inset-0 bg-black/30" onClick={onClose} />
      <aside role="dialog" aria-modal="true" aria-labelledby="doc-title" className="relative flex h-full w-full max-w-xl flex-col bg-white shadow-xl">
        <header className="flex items-start justify-between gap-3 border-b border-gray-200 px-4 py-3">
          <div className="min-w-0">
            <h2 id="doc-title" className="text-base font-semibold leading-snug">{doc?.title ?? "Memuat..."}</h2>
            {doc && (
              <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-500">
                <StatusBadge doc={doc} />
                <span>{sourceName(doc.source_type)}</span>
                <span>· {doc.page_count} halaman</span>
              </div>
            )}
          </div>
          <button onClick={onClose} className={secondary}>Tutup</button>
        </header>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4">
          {error && <p className="rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}
          {notice && <p className="rounded bg-green-50 px-3 py-2 text-xs text-green-800">{notice}</p>}
          {doc?.status === "failed" && (
            <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
              Index gagal: {doc.error_message ?? "tanpa keterangan"}. Perbaiki isinya bila perlu, lalu tekan &quot;Index ulang&quot;.
            </p>
          )}

          {doc && (
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs">
              <dt className="text-gray-500">Kategori</dt><dd>{categoryName(doc.category)}</dd>
              <dt className="text-gray-500">Ditambahkan</dt><dd>{formatTime(doc.created_at)}</dd>
              <dt className="text-gray-500">Terakhir di-index</dt><dd>{doc.indexed_at ? formatTime(doc.indexed_at) : "-"}</dd>
              {doc.published_at && (<><dt className="text-gray-500">Terbit</dt><dd>{formatDate(doc.published_at)}</dd></>)}
              {doc.source_url && (
                <>
                  <dt className="text-gray-500">Sumber</dt>
                  <dd className="min-w-0">
                    <a href={doc.source_url} target="_blank" rel="noreferrer" className="inline-flex max-w-full items-center gap-1 text-red-700 underline">
                      <span className="min-w-0 truncate">{doc.source_url}</span> <IconExternal size={12} className="shrink-0" />
                    </a>
                  </dd>
                </>
              )}
            </dl>
          )}

          {doc && (
            <form onSubmit={save} className="space-y-3">
              <h3 className="text-sm font-medium">Metadata</h3>
              <MetaFields meta={meta} onChange={setMeta} />
              <button disabled={busy !== null} className={primary}>{busy === "save" ? "Menyimpan..." : "Simpan perubahan"}</button>
            </form>
          )}

          {doc && (
            <section className="space-y-3">
              <h3 className="text-sm font-medium">Isi dokumen</h3>
              <div className="flex flex-wrap items-center gap-2">
                {doc.source_type === "upload" && (
                  <>
                    <input ref={fileInput} type="file" accept={ACCEPT} className="hidden" onChange={(e) => replace(e.target.files?.[0] ?? null)} />
                    <button type="button" disabled={busy !== null} onClick={() => fileInput.current?.click()} className={secondary}>
                      {busy === "file" ? "Mengunggah..." : "Ganti file"}
                    </button>
                  </>
                )}
                {web && (
                  <button type="button" disabled={busy !== null} onClick={refresh} className={secondary}>
                    {busy === "refresh" ? "Mengambil halaman..." : "Ambil ulang dari URL"}
                  </button>
                )}
                {doc.source_type === "kurasi" && (
                  <p className="text-xs text-gray-500">Isi dokumen kurasi diperbarui lewat file kurasi tim.</p>
                )}
              </div>
              <ol className="space-y-2">
                {pages.map((p) => (
                  <li key={p.page_number} className="rounded border border-gray-100 bg-gray-50 px-3 py-2 text-xs">
                    <div className="mb-1 text-gray-500">Halaman {p.page_number} · {p.chars.toLocaleString("id-ID")} karakter</div>
                    <p className="line-clamp-4 whitespace-pre-line text-gray-700">{p.preview}</p>
                  </li>
                ))}
              </ol>
              {doc.pages.length > 5 && (
                <button type="button" onClick={() => setAllPages((v) => !v)} className="text-xs text-gray-600 underline">
                  {allPages ? "Tampilkan lebih sedikit" : `Tampilkan semua ${doc.pages.length} halaman`}
                </button>
              )}
            </section>
          )}

          {doc && (
            <section className="flex flex-wrap gap-2 border-t border-gray-100 pt-4">
              <button type="button" disabled={busy !== null || doc.status === "pending"} onClick={reindex} className={secondary}>
                {busy === "reindex" ? "Memproses..." : "Index ulang"}
              </button>
              <button
                type="button"
                disabled={busy !== null}
                onClick={remove}
                className="rounded border border-red-300 bg-white px-3 py-1.5 text-xs text-red-700 hover:bg-red-50 disabled:opacity-50"
              >
                {busy === "delete" ? "Menghapus..." : "Hapus dokumen"}
              </button>
            </section>
          )}
        </div>
      </aside>
    </div>
  );
}

/** Basis pengetahuan (F-04): daftar dokumen dan status index, tambah, ubah, dan hapus. Hanya admin/staf. */
export default function DocumentsPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<"" | DocStatus>("");
  const [category, setCategory] = useState("");
  const [source, setSource] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<DocumentList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    fetchMe().then((me) => {
      if (!me) return router.replace("/login");
      if (!isStaff(me)) return router.replace("/");
      setUser(me);
    });
  }, [router]);

  const fail = useCallback<Fail>((e) => {
    if (e instanceof ApiError && e.status === 401) {
      router.replace("/login");
      return null;
    }
    return (e as Error).message;
  }, [router]);

  useEffect(() => {
    const t = setTimeout(() => {
      setQ(qInput.trim());
      setOffset(0);
    }, 300);
    return () => clearTimeout(t);
  }, [qInput]);

  const load = useCallback(async () => {
    const qs = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    if (q) qs.set("q", q);
    if (status) qs.set("status", status);
    if (category) qs.set("category", category);
    if (source) qs.set("source_type", source);
    try {
      setData(await api<DocumentList>(`/api/admin/documents?${qs}`));
      setError(null);
    } catch (e) {
      setError(fail(e));
    }
  }, [q, status, category, source, offset, fail]);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  // Selama ada dokumen yang menunggu index, daftar diperbarui berkala supaya perubahan statusnya terlihat.
  useEffect(() => {
    if (!data?.status_counts.pending) return;
    const t = setTimeout(load, POLL_PENDING_MS);
    return () => clearTimeout(t);
  }, [data, load]);

  const closeDrawer = useCallback(() => setSelected(null), []);

  if (!user) return <p className="p-8 text-sm text-gray-500">Memuat...</p>;

  const filterSelect = "rounded border border-gray-300 bg-white px-2 py-1.5 text-sm";

  return (
    <AppShell user={user} active="dokumen">
      <main className="flex min-h-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-200 bg-white px-4 py-3 md:px-6">
          <div>
            <h1 className="text-lg font-semibold">Basis Pengetahuan</h1>
            <p className="text-xs text-gray-500">Dokumen yang dipakai asisten untuk menjawab. Perubahan di-index otomatis dalam beberapa detik.</p>
          </div>
          {!adding && (
            <button onClick={() => { setAdding(true); setNotice(null); }} className={`inline-flex items-center gap-1.5 ${primary}`}>
              <IconPlus size={14} /> Tambah dokumen
            </button>
          )}
        </header>

        <div className="min-h-0 flex-1 space-y-4 overflow-auto px-4 py-4 md:px-6">
          {adding && (
            <AddPanel
              fail={fail}
              onClose={() => setAdding(false)}
              onAdded={(doc) => {
                setAdding(false);
                setNotice(`"${doc.title}" ditambahkan dan sedang di-index.`);
                setOffset(0);
                load();
              }}
            />
          )}
          {notice && <p className="rounded bg-green-50 px-3 py-2 text-xs text-green-800">{notice}</p>}
          {error && <p className="rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}

          {data && (
            <div className="flex flex-wrap gap-2 text-xs" aria-label="Ringkasan status index">
              {STATUSES.map((s) => (
                <button
                  key={s}
                  aria-pressed={status === s}
                  onClick={() => { setStatus(status === s ? "" : s); setOffset(0); }}
                  className={`inline-flex items-center gap-1.5 rounded-full border bg-white px-2.5 py-1 ${status === s ? "border-gray-800" : "border-gray-200 hover:border-gray-400"}`}
                >
                  <span aria-hidden className={`h-2 w-2 rounded-full ${DOT[s]}`} />
                  {STATUS_LABEL[s]}: <span className="font-semibold tabular-nums">{data.status_counts[s] ?? 0}</span>
                </button>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <label className="relative min-w-[12rem] flex-1">
              <span className="sr-only">Cari judul atau URL</span>
              <IconSearch size={16} className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-gray-400" />
              <input
                value={qInput}
                onChange={(e) => setQInput(e.target.value)}
                placeholder="Cari judul atau URL"
                className="w-full rounded border border-gray-300 bg-white py-1.5 pl-8 pr-2 text-sm"
              />
            </label>
            <select aria-label="Saring status" value={status} onChange={(e) => { setStatus(e.target.value as "" | DocStatus); setOffset(0); }} className={filterSelect}>
              <option value="">Semua status</option>
              {STATUSES.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
            </select>
            <select aria-label="Saring kategori" value={category} onChange={(e) => { setCategory(e.target.value); setOffset(0); }} className={filterSelect}>
              <option value="">Semua kategori</option>
              {data?.categories.map((c) => <option key={c} value={c}>{categoryName(c)}</option>)}
            </select>
            <select aria-label="Saring sumber" value={source} onChange={(e) => { setSource(e.target.value); setOffset(0); }} className={filterSelect}>
              <option value="">Semua sumber</option>
              {data?.source_types.map((s) => <option key={s} value={s}>{sourceName(s)}</option>)}
            </select>
          </div>

          <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white">
            <table className="w-full text-left text-sm md:min-w-[720px]">
              <thead className="border-b border-gray-100 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-3 py-2">Judul</th>
                  <th className="hidden px-3 md:table-cell">Kategori</th>
                  <th className="hidden px-3 md:table-cell">Sumber</th>
                  <th className="px-3">Status</th>
                  <th className="hidden px-3 md:table-cell">Diperbarui</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {!data && <tr><td colSpan={5} className="px-3 py-6 text-gray-500">Memuat dokumen...</td></tr>}
                {data?.items.length === 0 && <tr><td colSpan={5} className="px-3 py-6 text-gray-500">Tidak ada dokumen yang cocok.</td></tr>}
                {data?.items.map((d) => (
                  <tr key={d.id} className="align-top hover:bg-gray-50">
                    <td className="max-w-[22rem] px-3 py-2">
                      <button onClick={() => setSelected(d.id)} className="text-left font-medium text-gray-900 hover:text-red-700 hover:underline">
                        {d.title}
                      </button>
                      <div className="truncate text-xs text-gray-500">
                        {d.domain ?? (d.source_type === "upload" ? `${d.page_count} halaman` : "")}
                      </div>
                      <div className="mt-0.5 text-xs text-gray-500 md:hidden">
                        {categoryName(d.category)} · {sourceName(d.source_type)} · {formatTime(d.updated_at)}
                      </div>
                    </td>
                    <td className="hidden px-3 py-2 text-xs text-gray-700 md:table-cell">{categoryName(d.category)}</td>
                    <td className="hidden px-3 py-2 text-xs text-gray-700 md:table-cell">{sourceName(d.source_type)}</td>
                    <td className="px-3 py-2"><StatusBadge doc={d} /></td>
                    <td className="hidden whitespace-nowrap px-3 py-2 text-xs text-gray-600 md:table-cell">{formatTime(d.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data && data.total > PAGE_SIZE && (
            <div className="flex items-center gap-2 text-xs text-gray-600">
              <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} className={secondary}>Sebelumnya</button>
              <span className="tabular-nums">{offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} dari {data.total}</span>
              <button disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)} className={secondary}>Berikutnya</button>
            </div>
          )}
        </div>
      </main>

      {selected && (
        <DocDrawer
          id={selected}
          fail={fail}
          onClose={closeDrawer}
          onChanged={load}
          onDeleted={(title) => {
            setSelected(null);
            setNotice(`"${title}" dihapus.`);
          }}
        />
      )}
    </AppShell>
  );
}
