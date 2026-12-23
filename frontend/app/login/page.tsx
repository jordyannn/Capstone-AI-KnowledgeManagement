"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { Brand } from "@/components/AppShell";
import { IconCheck } from "@/components/Icons";
import SiaiMascot from "@/components/siai/SiaiMascot";
import { fetchMe, fetchSsoEnabled, login } from "@/lib/auth";

// Kode `?error=` dari alur SSO. Yang ditampilkan hanya teks di sini, tidak pernah teks dari URL,
// sehingga tautan buatan orang lain tidak bisa memunculkan pesan sembarang di halaman ini.
const SSO_ERRORS: Record<string, string> = {
  dibatalkan: "Login dengan akun Telkom University dibatalkan.",
  sesi_kedaluwarsa: "Sesi login kedaluwarsa. Silakan coba lagi.",
  akun_tidak_diizinkan:
    "Akun ini tidak diizinkan. Gunakan akun Telkom University (@telkomuniversity.ac.id atau @student.telkomuniversity.ac.id).",
  belum_terdaftar: "Akun belum terdaftar, hubungi admin prodi.",
  akun_nonaktif: "Akun Anda dinonaktifkan. Hubungi admin prodi.",
  gagal: "Login dengan akun Telkom University gagal. Coba lagi, atau masuk dengan email dan kata sandi.",
};

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [ssoEnabled, setSsoEnabled] = useState(false);

  useEffect(() => {
    // Sudah punya sesi aktif: tidak perlu login lagi.
    fetchMe()
      .then((user) => user && router.replace("/"))
      .catch(() => {});
    fetchSsoEnabled().then(setSsoEnabled);

    const code = new URLSearchParams(window.location.search).get("error");
    if (code) {
      setError(SSO_ERRORS[code] ?? SSO_ERRORS.gagal);
      window.history.replaceState(null, "", "/login"); // muat ulang halaman tidak menampilkan error lagi
    }
  }, [router]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Terjadi kesalahan.");
      setSubmitting(false);
    }
  }

  return (
    <main className="grid grid-cols-1 min-h-screen lg:grid-cols-2">
      <section className="relative hidden overflow-hidden bg-gradient-to-br from-red-700 via-red-800 to-red-950 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div aria-hidden className="pointer-events-none absolute -right-24 -top-24 h-96 w-96 rounded-full bg-white/10" />
        <div aria-hidden className="pointer-events-none absolute -bottom-32 -left-16 h-80 w-80 rounded-full bg-white/5" />
        <div className="relative flex items-center gap-3.5">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-white shadow-md">
            <SiaiMascot size={46} pose="wave" animated label="Maskot SIAI" />
          </div>
          <div className="leading-tight">
            <div className="text-lg font-bold tracking-tight">SIAI</div>
            <div className="text-sm text-red-100">S1 Sistem Informasi · Telkom University Jakarta</div>
          </div>
        </div>
        <div className="relative max-w-md">
          <h2 className="text-3xl font-semibold leading-tight">Tanya aturan akademik, dapat jawaban beserta sumbernya.</h2>
          <ul className="mt-8 space-y-4 text-sm text-red-50">
            {FEATURES.map((f) => (
              <li key={f.title} className="flex gap-3">
                <span aria-hidden className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-white/15">
                  <IconCheck size={14} />
                </span>
                <span>
                  <span className="block font-medium text-white">{f.title}</span>
                  {f.text}
                </span>
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-red-200">AI Knowledge Management System</p>
      </section>

      <div className="flex items-center justify-center px-4 py-10">
        <form onSubmit={onSubmit} className="w-full max-w-sm space-y-5">
          <div className="lg:hidden">
            <Brand />
          </div>
          <div>
            <h1 className="text-2xl font-semibold text-gray-900">Masuk</h1>
            <p className="mt-1 text-sm text-gray-500">Gunakan akun kampus untuk mulai bertanya.</p>
          </div>

          {error && (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {error}
            </p>
          )}

          {ssoEnabled && (
            <>
              {/* Tautan biasa, bukan fetch: alur OIDC memakai redirect browser penuh ke Microsoft. */}
              <a
                href="/api/auth/sso/login"
                className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl border border-gray-300 bg-white px-4 py-2.5 text-center text-sm font-medium text-gray-800 shadow-sm transition hover:bg-gray-50"
              >
                <MicrosoftMark />
                Masuk dengan akun Telkom University
              </a>
              <div className="flex items-center gap-3 text-xs text-gray-400">
                <span className="h-px flex-1 bg-gray-200" />
                atau dengan email
                <span className="h-px flex-1 bg-gray-200" />
              </div>
            </>
          )}

          <label className="block text-sm font-medium text-gray-700">
            Email
            <input
              type="email"
              required
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-xl border border-gray-300 bg-white px-3.5 py-2.5 text-sm shadow-sm outline-none transition focus:border-red-400 focus:ring-4 focus:ring-red-100"
            />
          </label>

          <label className="block text-sm font-medium text-gray-700">
            Kata sandi
            <input
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 min-h-[44px] w-full rounded-xl border border-gray-300 bg-white px-3.5 py-2.5 text-sm shadow-sm outline-none transition focus:border-red-400 focus:ring-4 focus:ring-red-100"
            />
          </label>

          <button
            type="submit"
            disabled={submitting}
            className="min-h-[44px] w-full rounded-xl bg-red-700 px-4 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-red-800 disabled:opacity-60"
          >
            {submitting ? "Memproses..." : "Masuk"}
          </button>
          <p className="text-center text-xs text-gray-400">Lupa kata sandi atau belum punya akun? Hubungi admin program studi.</p>
        </form>
      </div>
    </main>
  );
}

const FEATURES = [
  { title: "Bersumber dokumen resmi", text: "Setiap jawaban menyebut dokumen dan halamannya, jadi bisa diperiksa." },
  { title: "Saran saat mengetik", text: "Pertanyaan dan topik yang dikenali sistem muncul sebelum Anda mengirim." },
  { title: "Terhubung ke staf prodi", text: "Bila jawabannya tidak ada, lanjutkan lewat livechat atau tiket." },
];

// Logo empat kotak Microsoft (bentuk umum tombol "Sign in with Microsoft").
function MicrosoftMark() {
  return (
    <svg width="16" height="16" viewBox="0 0 21 21" aria-hidden="true">
      <rect x="1" y="1" width="9" height="9" fill="#f25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7fba00" />
      <rect x="1" y="11" width="9" height="9" fill="#00a4ef" />
      <rect x="11" y="11" width="9" height="9" fill="#ffb900" />
    </svg>
  );
}