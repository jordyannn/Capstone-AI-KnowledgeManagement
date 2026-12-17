"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import AppShell, { isStaff } from "@/components/AppShell";
import { IconCheck, IconCopy, IconPlus, IconSearch } from "@/components/Icons";
import { fetchMe, User } from "@/lib/auth";
import { api, ApiError, formatTime } from "@/lib/support";

type Login = "sso" | "sandi" | "keduanya";
type UserRow = {
  id: number;
  email: string;
  full_name: string;
  role: string;
  role_name: string;
  is_staff: boolean;
  is_active: boolean;
  login: Login;
  sso_linked: boolean;
  created_at: string;
  last_login_at: string | null;
};
type UserList = { items: UserRow[]; total: number; counts: Record<string, number>; roles: Record<string, string> };
type Created = { user: UserRow; password: string | null };
type Secret = { email: string; password: string; reason: "baru" | "reset" };
type Fail = (e: unknown) => string | null;

const PAGE = 50;
const SSO_DOMAINS = ["telkomuniversity.ac.id", "student.telkomuniversity.ac.id"];
const isCampusEmail = (email: string) => SSO_DOMAINS.includes(email.trim().toLowerCase().split("@")[1] ?? "");

const field = "mt-1 w-full rounded border border-gray-300 bg-white px-2 py-1.5 text-sm font-normal";
const primary = "rounded bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700 disabled:opacity-50";
const secondary = "rounded border border-gray-300 bg-white px-3 py-1.5 text-xs hover:bg-gray-100 disabled:opacity-50";
const filterSelect = "rounded-lg border border-gray-300 bg-white px-2 py-2 text-sm";

function loginText(u: UserRow): string {
  if (u.login === "sandi") return "Sandi lokal";
  if (u.login === "keduanya") return "SSO + sandi lokal";
  return u.sso_linked ? "Microsoft SSO" : "Microsoft SSO (belum pernah masuk)";
}

/** Sandi yang baru dibuat sistem. Hanya ditampilkan sekali; tidak bisa dilihat lagi setelah ditutup. */
function SecretBox({ secret, onClose }: { secret: Secret; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(secret.password);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div role="status" className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm shadow-sm">
      <p className="font-medium text-amber-900">
        {secret.reason === "baru" ? "Akun dibuat." : "Sandi baru dibuat."} Sandi untuk <span className="break-all">{secret.email}</span>:
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <code className="select-all rounded border border-amber-200 bg-white px-3 py-1.5 font-mono text-base tracking-wide text-gray-900">
          {secret.password}
        </code>
        <button onClick={copy} className={`inline-flex items-center gap-1.5 ${secondary}`}>
          {copied ? <IconCheck size={14} /> : <IconCopy size={14} />} {copied ? "Tersalin" : "Salin"}
        </button>
      </div>
      <p className="mt-2 text-xs text-amber-900">
        Catat atau teruskan sekarang: sandi ini tidak akan ditampilkan lagi. Kirim lewat pesan pribadi, bukan grup.
        Tanda hubung termasuk bagian sandi.
      </p>
      <button onClick={onClose} className={`mt-3 ${secondary}`}>Sudah dicatat, tutup</button>
    </div>
  );
}

/** Siapkan akun baru: SSO Microsoft (tanpa sandi) atau sandi lokal (dibuat sistem). */
function AddUser({ fail, roles, onCreated, onClose }: {
  fail: Fail;
  roles: Record<string, string>;
  onCreated: (c: Created) => void;
  onClose: () => void;
}) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("mahasiswa");
  const [method, setMethod] = useState<"sso" | "sandi">("sandi");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const methodTouched = useRef(false);

  const changeEmail = (value: string) => {
    setEmail(value);
    // Metode mengikuti domain email, kecuali admin sudah memilih sendiri.
    if (!methodTouched.current) setMethod(isCampusEmail(value) ? "sso" : "sandi");
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onCreated(await api<Created>("/api/admin/users", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), full_name: name.trim(), role, method }),
      }));
    } catch (err) {
      setError(fail(err));
    } finally {
      setBusy(false);
    }
  };

  const option = (value: "sso" | "sandi", title: string, help: string) => (
    <label className={`flex cursor-pointer gap-2 rounded-lg border p-3 text-xs ${method === value ? "border-red-300 bg-red-50/40" : "border-gray-200"}`}>
      <input
        type="radio"
        name="method"
        value={value}
        checked={method === value}
        onChange={() => { methodTouched.current = true; setMethod(value); }}
        className="mt-0.5"
      />
      <span>
        <span className="block font-medium text-gray-800">{title}</span>
        <span className="mt-0.5 block text-gray-600">{help}</span>
      </span>
    </label>
  );

  return (
    <form onSubmit={submit} className="space-y-3 rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-medium">Tambah pengguna</h2>
        <button type="button" onClick={onClose} className="text-xs text-gray-500 underline">Batal</button>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="block text-xs font-medium text-gray-700">
          Email
          <input required type="email" maxLength={255} value={email} onChange={(e) => changeEmail(e.target.value)} className={field} />
        </label>
        <label className="block text-xs font-medium text-gray-700">
          Nama lengkap
          <input required minLength={2} maxLength={255} value={name} onChange={(e) => setName(e.target.value)} className={field} />
        </label>
      </div>
      <label className="block text-xs font-medium text-gray-700 sm:w-1/2">
        Peran
        <select value={role} onChange={(e) => setRole(e.target.value)} className={field}>
          {Object.entries(roles).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
        </select>
      </label>
      <fieldset className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <legend className="mb-1 text-xs font-medium text-gray-700">Cara masuk</legend>
        {option("sso", "Microsoft SSO", "Untuk akun @telkomuniversity.ac.id atau @student.telkomuniversity.ac.id. Tanpa sandi; peran berlaku saat ia pertama kali masuk.")}
        {option("sandi", "Sandi lokal", "Untuk email lain, mis. penguji UAT. Sistem membuat sandi awal yang ditampilkan sekali setelah disimpan.")}
      </fieldset>
      {error && <p className="text-xs text-red-700">{error}</p>}
      <button disabled={busy} className={primary}>{busy ? "Menyimpan..." : "Simpan pengguna"}</button>
    </form>
  );
}

/** Manajemen pengguna (F-03). Hanya admin/staf. */
export default function UsersPage() {
  const router = useRouter();
  const [me, setMe] = useState<User | null>(null);
  const [data, setData] = useState<UserList | null>(null);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);
  const [secret, setSecret] = useState<Secret | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchMe().then((user) => {
      if (!user) return router.replace("/login");
      if (!isStaff(user)) return router.replace("/");
      setMe(user);
    });
  }, [router]);

  const fail = useCallback<Fail>((e) => {
    if (e instanceof ApiError && e.status === 401) {
      router.replace("/login");
      return null;
    }
    return (e as Error).message;
  }, [router]);

  // Pencarian menunggu ketikan berhenti sebentar.
  useEffect(() => {
    const t = setTimeout(() => { setQuery(q.trim()); setOffset(0); }, 300);
    return () => clearTimeout(t);
  }, [q]);

  const load = useCallback(async () => {
    const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (query) qs.set("q", query);
    if (role) qs.set("role", role);
    if (status) qs.set("status", status);
    try {
      setData(await api<UserList>(`/api/admin/users?${qs}`));
    } catch (e) {
      setError(fail(e));
    }
  }, [query, role, status, offset, fail]);

  useEffect(() => {
    if (me) load();
  }, [me, load]);

  const act = async (u: UserRow, action: () => Promise<unknown>, message: string) => {
    setBusy(u.id);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(message);
      await load();
    } catch (e) {
      setError(fail(e));
    } finally {
      setBusy(null);
    }
  };

  const changeRole = (u: UserRow, next: string) => {
    const label = data?.roles[next] ?? next;
    const warning = next === "mahasiswa"
      ? `Ubah ${u.full_name} menjadi Mahasiswa? Aksesnya ke halaman admin langsung dicabut.`
      : `Jadikan ${u.full_name} ${label}? Ia akan bisa membuka semua halaman admin, termasuk data pengguna dan log audit.`;
    if (!window.confirm(warning)) return;
    act(u, () => api(`/api/admin/users/${u.id}`, { method: "PATCH", body: JSON.stringify({ role: next }) }), `Peran ${u.full_name} sekarang ${label}.`);
  };

  const toggleActive = (u: UserRow) => {
    if (u.is_active && !window.confirm(`Nonaktifkan akun ${u.full_name}? Ia langsung keluar dan tidak bisa masuk sampai diaktifkan kembali. Riwayatnya tetap tersimpan.`)) return;
    act(
      u,
      () => api(`/api/admin/users/${u.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !u.is_active }) }),
      u.is_active ? `Akun ${u.full_name} dinonaktifkan.` : `Akun ${u.full_name} diaktifkan kembali.`,
    );
  };

  const resetPassword = (u: UserRow) => {
    if (!window.confirm(`Buat sandi baru untuk ${u.full_name}? Sandi lamanya langsung tidak berlaku.`)) return;
    act(u, async () => {
      const r = await api<{ password: string }>(`/api/admin/users/${u.id}/password`, { method: "POST" });
      setSecret({ email: u.email, password: r.password, reason: "reset" });
    }, `Sandi baru untuk ${u.full_name} dibuat.`);
  };

  const created = (c: Created) => {
    setAdding(false);
    setNotice(`${c.user.full_name} ditambahkan sebagai ${c.user.role_name}.`);
    if (c.password) setSecret({ email: c.user.email, password: c.password, reason: "baru" });
    load();
  };

  if (!me) return <p className="p-8 text-sm text-gray-500">Memuat...</p>;

  const roleSelect = (u: UserRow, roles: Record<string, string>) => {
    const self = u.id === me.id;
    const value = u.is_staff ? "admin" : u.role in roles ? u.role : "";
    return (
      <select
        aria-label={`Peran ${u.full_name}`}
        value={value}
        disabled={self || busy !== null}
        title={self ? "Peran akun sendiri tidak bisa diubah di sini" : undefined}
        onChange={(e) => changeRole(u, e.target.value)}
        className="rounded border border-gray-300 bg-white px-1.5 py-1 text-xs disabled:opacity-60"
      >
        {!value && <option value="">{u.role_name}</option>}
        {Object.entries(roles).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
      </select>
    );
  };

  const rowActions = (u: UserRow) => {
    const self = u.id === me.id;
    return (
      <>
        {u.login !== "sso" && (
          <button disabled={busy !== null} onClick={() => resetPassword(u)} className={secondary}>Sandi baru</button>
        )}
        <button
          disabled={self || busy !== null}
          title={self ? "Akun sendiri tidak bisa dinonaktifkan" : undefined}
          onClick={() => toggleActive(u)}
          className={u.is_active ? "rounded border border-red-300 bg-white px-3 py-1.5 text-xs text-red-700 hover:bg-red-50 disabled:opacity-50" : secondary}
        >
          {busy === u.id ? "..." : u.is_active ? "Nonaktifkan" : "Aktifkan"}
        </button>
      </>
    );
  };

  const counts = data?.counts;
  const chips: { label: string; n?: number; on: boolean; apply: () => void }[] = [
    { label: "Semua", n: counts?.semua, on: !role && !status, apply: () => { setRole(""); setStatus(""); } },
    { label: "Aktif", n: counts?.aktif, on: status === "aktif" && !role, apply: () => { setRole(""); setStatus("aktif"); } },
    { label: "Nonaktif", n: counts?.nonaktif, on: status === "nonaktif" && !role, apply: () => { setRole(""); setStatus("nonaktif"); } },
    { label: "Admin/Staf", n: counts?.staf, on: role === "staf" && !status, apply: () => { setRole("staf"); setStatus(""); } },
    { label: "Mahasiswa", n: counts?.mahasiswa, on: role === "mahasiswa" && !status, apply: () => { setRole("mahasiswa"); setStatus(""); } },
  ];

  return (
    <AppShell user={me} active="pengguna">
      <main className="flex min-h-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-200 bg-white px-4 py-3 md:px-6">
          <div>
            <h1 className="text-lg font-semibold">Pengguna</h1>
            <p className="text-xs text-gray-500">
              Kelola peran dan status akun. Mahasiswa yang masuk lewat SSO kampus terdaftar otomatis sebagai Mahasiswa.
            </p>
          </div>
          {!adding && (
            <button onClick={() => { setAdding(true); setNotice(null); }} className={`inline-flex items-center gap-1.5 ${primary}`}>
              <IconPlus size={14} /> Tambah pengguna
            </button>
          )}
        </header>

        <div className="min-h-0 flex-1 space-y-4 overflow-auto px-4 py-4 md:px-6">
          {secret && <SecretBox secret={secret} onClose={() => setSecret(null)} />}
          {notice && <p className="rounded bg-green-50 px-3 py-2 text-xs text-green-800">{notice}</p>}
          {error && <p className="rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}
          {adding && data && <AddUser fail={fail} roles={data.roles} onCreated={created} onClose={() => setAdding(false)} />}

          <div className="flex flex-wrap gap-2 text-xs" aria-label="Saring cepat">
            {chips.map((c) => (
              <button
                key={c.label}
                onClick={() => { c.apply(); setOffset(0); }}
                aria-pressed={c.on}
                className={`rounded-full border px-3 py-1 ${c.on ? "border-red-300 bg-red-50 text-red-800" : "border-gray-200 bg-white text-gray-700 hover:bg-gray-50"}`}
              >
                {c.label}{c.n !== undefined && <span className="ml-1 tabular-nums text-gray-500">{c.n}</span>}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-2">
            <label className="relative min-w-[14rem] flex-1">
              <span className="sr-only">Cari nama atau email</span>
              <IconSearch size={16} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Cari nama atau email"
                className="w-full rounded-lg border border-gray-300 bg-white py-2 pl-8 pr-2 text-sm"
              />
            </label>
            <select aria-label="Saring peran" value={role} onChange={(e) => { setRole(e.target.value); setOffset(0); }} className={filterSelect}>
              <option value="">Semua peran</option>
              <option value="staf">Admin/Staf</option>
              <option value="mahasiswa">Mahasiswa</option>
            </select>
            <select aria-label="Saring status" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }} className={filterSelect}>
              <option value="">Semua status</option>
              <option value="aktif">Aktif</option>
              <option value="nonaktif">Nonaktif</option>
            </select>
          </div>

          <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white">
            <table className="w-full text-left text-sm lg:min-w-[860px]">
              <thead className="border-b border-gray-100 text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-3 py-2">Pengguna</th>
                  <th className="hidden px-3 sm:table-cell">Peran</th>
                  <th className="hidden px-3 lg:table-cell">Cara masuk</th>
                  <th className="hidden px-3 md:table-cell">Status</th>
                  <th className="hidden px-3 lg:table-cell">Terakhir masuk</th>
                  <th className="hidden px-3 text-right sm:table-cell">Aksi</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {!data && <tr><td colSpan={6} className="px-3 py-6 text-gray-500">Memuat pengguna...</td></tr>}
                {data?.items.length === 0 && <tr><td colSpan={6} className="px-3 py-6 text-gray-500">Tidak ada pengguna yang cocok.</td></tr>}
                {data?.items.map((u) => {
                  const self = u.id === me.id;
                  return (
                    <tr key={u.id} className={`align-top ${u.is_active ? "" : "bg-gray-50 text-gray-500"}`}>
                      <td className="max-w-[18rem] px-3 py-2">
                        <div className="font-medium text-gray-900">
                          {u.full_name}
                          {self && <span className="ml-1.5 rounded bg-gray-100 px-1.5 py-0.5 text-[11px] font-normal text-gray-600">Anda</span>}
                        </div>
                        <div className="break-all text-xs text-gray-500">{u.email}</div>
                        <div className="mt-0.5 text-xs text-gray-500 lg:hidden">
                          {loginText(u)}
                          <span className="md:hidden"> · {u.is_active ? "Aktif" : "Nonaktif"}</span>
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-1.5 sm:hidden">
                          {roleSelect(u, data.roles)}
                          {rowActions(u)}
                        </div>
                      </td>
                      <td className="hidden px-3 py-2 sm:table-cell">{roleSelect(u, data.roles)}</td>
                      <td className="hidden px-3 py-2 text-xs lg:table-cell">{loginText(u)}</td>
                      <td className="hidden px-3 py-2 md:table-cell">
                        <span className={`rounded px-1.5 py-0.5 text-xs ${u.is_active ? "bg-green-50 text-green-800" : "bg-gray-200 text-gray-700"}`}>
                          {u.is_active ? "Aktif" : "Nonaktif"}
                        </span>
                      </td>
                      <td className="hidden whitespace-nowrap px-3 py-2 text-xs lg:table-cell">
                        {u.last_login_at ? formatTime(u.last_login_at) : "Belum pernah"}
                      </td>
                      <td className="hidden px-3 py-2 sm:table-cell">
                        <div className="flex flex-wrap justify-end gap-1.5">{rowActions(u)}</div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {data && data.total > PAGE && (
            <div className="flex items-center justify-between text-xs text-gray-600">
              <span>{offset + 1}-{Math.min(offset + PAGE, data.total)} dari {data.total}</span>
              <div className="flex gap-2">
                <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className={secondary}>Sebelumnya</button>
                <button disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)} className={secondary}>Berikutnya</button>
              </div>
            </div>
          )}
        </div>
      </main>
    </AppShell>
  );
}
