"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AnswerText from "@/components/AnswerText";
import AppShell, { isStaff } from "@/components/AppShell";
import { IconDoc, IconExternal, IconSearch, IconThumbDown, IconThumbUp } from "@/components/Icons";
import { fetchMe, User } from "@/lib/auth";
import { LinkCard, Route } from "@/lib/chat";
import { api, ApiError, formatTime } from "@/lib/support";

type Item = {
  id: string;
  title: string;
  student: string;
  student_key: string;
  created_at: string;
  updated_at: string;
  questions: number;
  escalated: number;
  helpful: number;
  unhelpful: number;
  routes: Partial<Record<Route, number>>;
};
type List = { items: Item[]; total: number };
type Source = { number: number; title: string; page: number; url: string };
type StoredMessage = {
  id: string;
  sender: "mahasiswa" | "asisten";
  content: string;
  sources: Source[];
  escalated: boolean;
  reason: string | null;
  feedback: "membantu" | "tidak" | null;
  llm_used: string | null;
  route: Route | null;
  links: LinkCard[];
  created_at: string;
};
type Detail = Omit<Item, "questions" | "escalated" | "helpful" | "unhelpful" | "routes"> & { messages: StoredMessage[] };

const PAGE = 30;
const ROUTE_LABEL: Record<Route, string> = { pengetahuan: "Dari dokumen", layanan: "Tautan layanan", eskalasi: "Ke staf" };
const filterSelect = "rounded-lg border border-gray-300 bg-white px-2 py-2 text-sm";
const chip = (on: boolean) =>
  `rounded-full border px-3 py-1 text-xs ${on ? "border-red-300 bg-red-50 text-red-800" : "border-gray-200 bg-white text-gray-700 hover:bg-gray-50"}`;

const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};

/** Satu jawaban asisten, hanya baca: teks, sumber, tautan, jalur, model, dan penilaian mahasiswa. */
function AnswerView({ m }: { m: StoredMessage }) {
  return (
    <div className={`rounded-xl border bg-white p-3 text-sm shadow-sm ${m.escalated ? "border-amber-300" : "border-gray-200"}`}>
      <AnswerText text={m.content} sources={m.sources.map((s) => s.number)} />
      {m.sources.length > 0 && (
        <ul className="mt-2 space-y-1 border-t border-gray-100 pt-2 text-xs text-gray-600">
          {m.sources.map((s) => (
            <li key={s.number} className="flex items-start gap-1.5">
              <span className="mt-px inline-flex h-4 min-w-4 items-center justify-center rounded border border-gray-300 px-1 text-[10px]">{s.number}</span>
              <IconDoc size={13} className="mt-0.5 shrink-0 text-gray-400" />
              <span>{s.title} · hal. {s.page}</span>
            </li>
          ))}
        </ul>
      )}
      {m.links.length > 0 && (
        <ul className="mt-2 space-y-1 border-t border-gray-100 pt-2 text-xs">
          {m.links.map((l) => (
            <li key={l.url}>
              <a href={l.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-red-700 underline">
                <IconExternal size={12} /> {l.title} <span className="text-gray-400 no-underline">({host(l.url)})</span>
              </a>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-gray-100 pt-2 text-[11px] text-gray-500">
        {m.route && <span>Jalur: {ROUTE_LABEL[m.route]}</span>}
        {m.escalated && <span className="text-amber-700">Ditawari bantuan staf{m.reason ? ` (${m.reason})` : ""}</span>}
        {m.llm_used && <span>Model: {m.llm_used}</span>}
        {m.feedback === "membantu" && <span className="inline-flex items-center gap-1 text-green-700"><IconThumbUp size={12} /> Dinilai membantu</span>}
        {m.feedback === "tidak" && <span className="inline-flex items-center gap-1 text-red-700"><IconThumbDown size={12} /> Dinilai tidak membantu</span>}
        <span>{formatTime(m.created_at)}</span>
      </div>
    </div>
  );
}

/** Isi satu percakapan (hanya baca). Membukanya tercatat di log audit. */
function Thread({ id, fail, onClose, onStudent }: {
  id: string;
  fail: (e: unknown) => string | null;
  onClose: () => void;
  onStudent: (key: string) => void;
}) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Detail>(`/api/admin/conversations/${id}`).then(setDetail).catch((e) => setError(fail(e)));
  }, [id, fail]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button aria-label="Tutup percakapan" className="absolute inset-0 bg-black/30" onClick={onClose} />
      <aside role="dialog" aria-modal="true" aria-labelledby="thread-title" className="relative flex h-full w-full max-w-2xl flex-col bg-gray-50 shadow-xl">
        <header className="flex items-start justify-between gap-3 border-b border-gray-200 bg-white px-4 py-3">
          <div className="min-w-0">
            <h2 id="thread-title" className="font-semibold">{detail?.title ?? "Memuat..."}</h2>
            {detail && (
              <p className="text-xs text-gray-500">
                <button onClick={() => onStudent(detail.student_key)} className="underline hover:text-red-700">{detail.student}</button>
                {" · "}dimulai {formatTime(detail.created_at)}
              </p>
            )}
          </div>
          <button onClick={onClose} className="rounded border border-gray-300 bg-white px-3 py-1.5 text-xs hover:bg-gray-100">Tutup</button>
        </header>
        <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-4">
          {error && <p className="text-sm text-red-700">{error}</p>}
          {detail?.messages.map((m) =>
            m.sender === "mahasiswa" ? (
              <div key={m.id} className="flex justify-end">
                <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-tr-sm bg-gray-800 px-3 py-2 text-sm text-white">{m.content}</p>
              </div>
            ) : (
              <AnswerView key={m.id} m={m} />
            ),
          )}
        </div>
        <p className="border-t border-gray-200 bg-white px-4 py-2 text-[11px] text-gray-500">
          Identitas disamarkan; NIM, telepon, dan surel sudah disamarkan sejak pesan disimpan. Akses ini tercatat di log audit.
        </p>
      </aside>
    </div>
  );
}

/** Pemantauan percakapan mahasiswa dengan asisten (F-13), untuk evaluasi jawaban. Hanya admin/staf. */
export default function MonitoringPage() {
  const router = useRouter();
  const [me, setMe] = useState<User | null>(null);
  const [data, setData] = useState<List | null>(null);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [days, setDays] = useState("30");
  const [route, setRoute] = useState("");
  const [escalatedOnly, setEscalatedOnly] = useState(false);
  const [unhelpfulOnly, setUnhelpfulOnly] = useState(false);
  const [student, setStudent] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchMe().then((user) => {
      if (!user) return router.replace("/login");
      if (!isStaff(user)) return router.replace("/");
      setMe(user);
    });
  }, [router]);

  const fail = useCallback((e: unknown): string | null => {
    if (e instanceof ApiError && e.status === 401) {
      router.replace("/login");
      return null;
    }
    return (e as Error).message;
  }, [router]);

  useEffect(() => {
    const t = setTimeout(() => { setQuery(q.trim()); setOffset(0); }, 300);
    return () => clearTimeout(t);
  }, [q]);

  const load = useCallback(async () => {
    const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (query) qs.set("q", query);
    if (days) qs.set("days", days);
    if (route) qs.set("route", route);
    if (escalatedOnly) qs.set("escalated", "true");
    if (unhelpfulOnly) qs.set("feedback", "tidak");
    if (student) qs.set("student", student);
    try {
      setData(await api<List>(`/api/admin/conversations?${qs}`));
      setError(null);
    } catch (e) {
      setError(fail(e));
    }
  }, [query, days, route, escalatedOnly, unhelpfulOnly, student, offset, fail]);

  useEffect(() => {
    if (me) load();
  }, [me, load]);

  const closeThread = useCallback(() => setOpen(null), []);
  const pickStudent = useCallback((key: string) => {
    setStudent(key);
    setOffset(0);
    setOpen(null);
  }, []);

  if (!me) return <p className="p-8 text-sm text-gray-500">Memuat...</p>;

  return (
    <AppShell user={me} active="pemantauan">
      <main className="flex min-h-0 flex-1 flex-col">
        <header className="border-b border-gray-200 bg-white px-4 py-3 md:px-6">
          <h1 className="text-lg font-semibold">Pemantauan Percakapan</h1>
          <p className="text-xs text-gray-500">
            Riwayat percakapan mahasiswa dengan asisten, untuk mengevaluasi jawaban. Identitas mahasiswa disamarkan, dan setiap
            percakapan yang dibuka tercatat di log audit.
          </p>
        </header>

        <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-4 md:px-6">
          {error && <p className="rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}

          <div className="flex flex-wrap gap-2">
            <label className="relative min-w-[14rem] flex-1">
              <span className="sr-only">Cari isi percakapan</span>
              <IconSearch size={16} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Cari isi pertanyaan atau jawaban"
                className="w-full rounded-lg border border-gray-300 bg-white py-2 pl-8 pr-2 text-sm"
              />
            </label>
            <select aria-label="Periode" value={days} onChange={(e) => { setDays(e.target.value); setOffset(0); }} className={filterSelect}>
              <option value="7">7 hari terakhir</option>
              <option value="30">30 hari terakhir</option>
              <option value="90">90 hari terakhir</option>
              <option value="">Semua waktu</option>
            </select>
            <select aria-label="Jalur jawaban" value={route} onChange={(e) => { setRoute(e.target.value); setOffset(0); }} className={filterSelect}>
              <option value="">Semua jalur</option>
              <option value="pengetahuan">Dijawab dari dokumen</option>
              <option value="layanan">Diarahkan ke tautan layanan</option>
              <option value="eskalasi">Minta bicara dengan staf</option>
            </select>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button aria-pressed={escalatedOnly} onClick={() => { setEscalatedOnly(!escalatedOnly); setOffset(0); }} className={chip(escalatedOnly)}>
              Ditawari bantuan staf
            </button>
            <button aria-pressed={unhelpfulOnly} onClick={() => { setUnhelpfulOnly(!unhelpfulOnly); setOffset(0); }} className={chip(unhelpfulOnly)}>
              Dinilai tidak membantu
            </button>
            {student && (
              <button onClick={() => { setStudent(null); setOffset(0); }} className={chip(true)} aria-label={`Hapus saringan Mahasiswa #${student}`}>
                Mahasiswa #{student} ✕
              </button>
            )}
            {data && <span className="ml-auto text-xs text-gray-500">{data.total} percakapan</span>}
          </div>

          {!data && <p className="text-sm text-gray-500">Memuat percakapan...</p>}
          {data?.items.length === 0 && <p className="text-sm text-gray-500">Tidak ada percakapan yang cocok.</p>}
          <ul className="space-y-2">
            {data?.items.map((c) => (
              <li key={c.id} className="rounded-xl border border-gray-200 bg-white shadow-sm">
                <button onClick={() => setOpen(c.id)} className="block w-full px-4 py-3 text-left hover:bg-gray-50">
                  <span className="block font-medium text-gray-900">{c.title}</span>
                  <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-500">
                    <span>{c.student}</span>
                    <span>{formatTime(c.updated_at)}</span>
                    <span>{c.questions} pertanyaan</span>
                    {(Object.keys(ROUTE_LABEL) as Route[]).filter((r) => c.routes[r]).map((r) => (
                      <span key={r}>{ROUTE_LABEL[r]}: {c.routes[r]}</span>
                    ))}
                    {c.escalated > 0 && <span className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-800">{c.escalated} ditawari staf</span>}
                    {c.helpful > 0 && <span className="inline-flex items-center gap-1 text-green-700"><IconThumbUp size={12} /> {c.helpful}</span>}
                    {c.unhelpful > 0 && <span className="inline-flex items-center gap-1 text-red-700"><IconThumbDown size={12} /> {c.unhelpful}</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          {data && data.total > PAGE && (
            <div className="flex items-center justify-between text-xs text-gray-600">
              <span>{offset + 1}-{Math.min(offset + PAGE, data.total)} dari {data.total}</span>
              <div className="flex gap-2">
                <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="rounded border border-gray-300 bg-white px-3 py-1.5 disabled:opacity-50">Sebelumnya</button>
                <button disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)} className="rounded border border-gray-300 bg-white px-3 py-1.5 disabled:opacity-50">Berikutnya</button>
              </div>
            </div>
          )}
        </div>
      </main>
      {open && <Thread id={open} fail={fail} onClose={closeThread} onStudent={pickStudent} />}
    </AppShell>
  );
}
