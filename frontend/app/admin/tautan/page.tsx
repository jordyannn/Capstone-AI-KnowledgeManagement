"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell, { isStaff } from "@/components/AppShell";
import { IconExternal, IconPlus } from "@/components/Icons";
import { fetchMe, User } from "@/lib/auth";
import { LinkCard, Route } from "@/lib/chat";
import { api, ApiError, formatTime } from "@/lib/support";

type ServiceLink = LinkCard & { id: number; keywords: string; active: boolean; updated_at: string };
type Draft = { title: string; url: string; description: string; keywords: string; active: boolean };
type Preview = { route: Route; links: LinkCard[] };

const EMPTY: Draft = { title: "", url: "", description: "", keywords: "", active: true };
const ROUTE_TEXT: Record<Route, string> = {
  layanan: "Dijawab langsung dengan tautan",
  pengetahuan: "Dijawab dari dokumen",
  eskalasi: "Ditawari bantuan staf",
};

const field = "mt-1 w-full rounded border border-gray-300 bg-white px-2 py-1.5 text-sm font-normal";
const primary = "rounded bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700 disabled:opacity-50";
const secondary = "rounded border border-gray-300 bg-white px-3 py-1.5 text-xs hover:bg-gray-100 disabled:opacity-50";

const keywordList = (k: string) => k.split(",").map((x) => x.trim()).filter(Boolean);

/** Form tambah/ubah tautan. */
function LinkForm({ initial, busy, onSave, onCancel }: {
  initial: Draft;
  busy: boolean;
  onSave: (d: Draft) => void;
  onCancel: () => void;
}) {
  const [d, setD] = useState<Draft>(initial);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSave({ ...d, title: d.title.trim(), url: d.url.trim(), description: d.description.trim() });
  };
  return (
    <form onSubmit={submit} className="space-y-3 rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="block text-xs font-medium text-gray-700">
          Judul
          <input required minLength={2} maxLength={200} value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} className={field} />
        </label>
        <label className="block text-xs font-medium text-gray-700">
          URL
          <input required type="url" maxLength={2048} placeholder="https://..." value={d.url} onChange={(e) => setD({ ...d, url: e.target.value })} className={field} />
        </label>
      </div>
      <label className="block text-xs font-medium text-gray-700">
        Deskripsi <span className="font-normal text-gray-400">(ditampilkan di kartu tautan)</span>
        <textarea rows={2} maxLength={500} value={d.description} onChange={(e) => setD({ ...d, description: e.target.value })} className={field} />
      </label>
      <label className="block text-xs font-medium text-gray-700">
        Kata kunci
        <textarea
          rows={2}
          maxLength={1000}
          placeholder="daftar sempro, seminar proposal, ta 1"
          value={d.keywords}
          onChange={(e) => setD({ ...d, keywords: e.target.value })}
          className={field}
        />
        <span className="mt-1 block font-normal text-gray-500">
          Pisahkan dengan koma. Tautan muncul bila semua kata dari salah satu kata kunci (atau judulnya) ada di pertanyaan.
          Kata umum seperti &quot;link&quot;, &quot;formulir&quot;, dan &quot;aplikasi&quot; diabaikan, jadi tulis kata yang khas,
          mis. &quot;daftar sempro&quot;.
        </span>
      </label>
      <label className="flex items-center gap-2 text-xs text-gray-700">
        <input type="checkbox" checked={d.active} onChange={(e) => setD({ ...d, active: e.target.checked })} />
        Aktif (ditampilkan asisten)
      </label>
      <div className="flex gap-2">
        <button disabled={busy} className={primary}>{busy ? "Menyimpan..." : "Simpan"}</button>
        <button type="button" onClick={onCancel} className={secondary}>Batal</button>
      </div>
    </form>
  );
}

/** Coba satu pertanyaan: jalur yang dipilih asisten (F-07) dan tautan yang cocok. */
function TryQuestion({ fail }: { fail: (e: unknown) => string | null }) {
  const [q, setQ] = useState("");
  const [result, setResult] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (e: FormEvent) => {
    e.preventDefault();
    if (q.trim().length < 2) return;
    try {
      setResult(await api<Preview>("/api/admin/links/preview", { method: "POST", body: JSON.stringify({ question: q.trim() }) }));
      setError(null);
    } catch (err) {
      setError(fail(err));
    }
  };
  return (
    <form onSubmit={run} className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <h2 className="text-sm font-medium">Coba pertanyaan</h2>
      <p className="mt-0.5 text-xs text-gray-500">Lihat bagaimana asisten mengarahkan sebuah pertanyaan, untuk menyetel kata kunci.</p>
      <div className="mt-2 flex flex-wrap gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="mis. link pendaftaran sempro di mana?"
          maxLength={1000}
          className="min-w-[12rem] flex-1 rounded border border-gray-300 bg-white px-2 py-1.5 text-sm"
        />
        <button className={secondary}>Coba</button>
      </div>
      {error && <p className="mt-2 text-xs text-red-700">{error}</p>}
      {result && (
        <div className="mt-3 text-xs">
          <p>
            <span className="text-gray-500">Jalur: </span>
            <span className="font-medium">{ROUTE_TEXT[result.route]}</span>
          </p>
          <p className="mt-1 text-gray-500">
            {result.links.length === 0
              ? "Tidak ada tautan yang cocok."
              : `Tautan ${result.route === "layanan" ? "yang diberikan" : "terkait yang ditampilkan"}: ${result.links.map((l) => l.title).join(", ")}`}
          </p>
        </div>
      )}
    </form>
  );
}

/** Direktori tautan layanan (F-08). Hanya admin/staf. */
export default function LinksPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [links, setLinks] = useState<ServiceLink[] | null>(null);
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    fetchMe().then((me) => {
      if (!me) return router.replace("/login");
      if (!isStaff(me)) return router.replace("/");
      setUser(me);
    });
  }, [router]);

  const fail = useCallback((e: unknown): string | null => {
    if (e instanceof ApiError && e.status === 401) {
      router.replace("/login");
      return null;
    }
    return (e as Error).message;
  }, [router]);

  const load = useCallback(async () => {
    try {
      setLinks(await api<ServiceLink[]>("/api/admin/links"));
    } catch (e) {
      setError(fail(e));
    }
  }, [fail]);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  const act = async (action: () => Promise<unknown>, message: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(message);
      setEditing(null);
      await load();
    } catch (e) {
      setError(fail(e));
    } finally {
      setBusy(false);
    }
  };

  const save = (d: Draft) =>
    act(
      () =>
        editing === "new"
          ? api("/api/admin/links", { method: "POST", body: JSON.stringify(d) })
          : api(`/api/admin/links/${editing}`, { method: "PATCH", body: JSON.stringify(d) }),
      editing === "new" ? `"${d.title}" ditambahkan.` : `"${d.title}" disimpan.`,
    );

  const toggle = (l: ServiceLink) =>
    act(
      () => api(`/api/admin/links/${l.id}`, { method: "PATCH", body: JSON.stringify({ active: !l.active }) }),
      l.active ? `"${l.title}" dinonaktifkan.` : `"${l.title}" diaktifkan.`,
    );

  const remove = (l: ServiceLink) => {
    if (!window.confirm(`Hapus tautan "${l.title}"? Tautan ini tidak akan ditampilkan lagi oleh asisten.`)) return;
    act(() => api(`/api/admin/links/${l.id}`, { method: "DELETE" }), `"${l.title}" dihapus.`);
  };

  if (!user) return <p className="p-8 text-sm text-gray-500">Memuat...</p>;

  return (
    <AppShell user={user} active="tautan">
      <main className="flex min-h-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-200 bg-white px-4 py-3 md:px-6">
          <div>
            <h1 className="text-lg font-semibold">Tautan Layanan</h1>
            <p className="text-xs text-gray-500">
              Tautan resmi (formulir, aplikasi, portal) yang ditampilkan asisten bila kata kuncinya cocok dengan pertanyaan.
            </p>
          </div>
          {editing === null && (
            <button onClick={() => { setEditing("new"); setNotice(null); }} className={`inline-flex items-center gap-1.5 ${primary}`}>
              <IconPlus size={14} /> Tambah tautan
            </button>
          )}
        </header>

        <div className="min-h-0 flex-1 space-y-4 overflow-auto px-4 py-4 md:px-6">
          {notice && <p className="rounded bg-green-50 px-3 py-2 text-xs text-green-800">{notice}</p>}
          {error && <p className="rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}
          {editing === "new" && <LinkForm initial={EMPTY} busy={busy} onSave={save} onCancel={() => setEditing(null)} />}

          <TryQuestion fail={fail} />

          {!links && <p className="text-sm text-gray-500">Memuat tautan...</p>}
          {links?.length === 0 && <p className="text-sm text-gray-500">Belum ada tautan. Tambahkan tautan resmi yang sering ditanyakan mahasiswa.</p>}
          <ul className="space-y-3">
            {links?.map((l) =>
              editing === l.id ? (
                <li key={l.id}>
                  <LinkForm
                    initial={{ title: l.title, url: l.url, description: l.description, keywords: l.keywords, active: l.active }}
                    busy={busy}
                    onSave={save}
                    onCancel={() => setEditing(null)}
                  />
                </li>
              ) : (
                <li key={l.id} className={`rounded-xl border bg-white p-4 shadow-sm ${l.active ? "border-gray-200" : "border-dashed border-gray-300 opacity-75"}`}>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-medium text-gray-900">
                        {l.title}
                        {!l.active && <span className="ml-2 rounded bg-gray-100 px-1.5 py-0.5 text-xs font-normal text-gray-600">Nonaktif</span>}
                      </p>
                      <a href={l.url} target="_blank" rel="noreferrer" className="inline-flex max-w-full items-center gap-1 text-xs text-red-700 underline">
                        <span className="min-w-0 truncate">{l.url}</span> <IconExternal size={12} className="shrink-0" />
                      </a>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button disabled={busy} onClick={() => { setEditing(l.id); setNotice(null); }} className={secondary}>Ubah</button>
                      <button disabled={busy} onClick={() => toggle(l)} className={secondary}>{l.active ? "Nonaktifkan" : "Aktifkan"}</button>
                      <button
                        disabled={busy}
                        onClick={() => remove(l)}
                        className="rounded border border-red-300 bg-white px-3 py-1.5 text-xs text-red-700 hover:bg-red-50 disabled:opacity-50"
                      >
                        Hapus
                      </button>
                    </div>
                  </div>
                  {l.description && <p className="mt-2 text-sm text-gray-700">{l.description}</p>}
                  <div className="mt-2 flex flex-wrap gap-1">
                    {keywordList(l.keywords).map((k) => (
                      <span key={k} className="rounded-full bg-gray-100 px-2 py-0.5 text-[11px] text-gray-700">{k}</span>
                    ))}
                    {keywordList(l.keywords).length === 0 && <span className="text-[11px] text-gray-400">Belum ada kata kunci (hanya judul yang dicocokkan).</span>}
                  </div>
                  <p className="mt-2 text-[11px] text-gray-400">Diubah {formatTime(l.updated_at)}</p>
                </li>
              ),
            )}
          </ul>
        </div>
      </main>
    </AppShell>
  );
}
