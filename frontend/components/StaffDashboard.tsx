"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, categoryLabel } from "@/lib/support";

type Stats = {
  days: number;
  questions: number;
  students: number;
  answered: number;
  escalated: number;
  escalated_pct: number;
  feedback_up: number;
  feedback_down: number;
  support_waiting: number;
  support_active: number;
  support_closed: number;
  support_livechat: number;
  support_ticket: number;
  first_reply_median_minutes: number | null;
  by_category: Record<string, number>;
  by_topic: { code: string; label: string; questions: number; escalated: number }[];
  per_day: { date: string; questions: number; escalated: number }[];
  by_route?: Record<"pengetahuan" | "layanan" | "eskalasi", number>;
};

const ROUTE_ROWS: { key: "pengetahuan" | "layanan" | "eskalasi"; label: string }[] = [
  { key: "pengetahuan", label: "Dijawab dari dokumen" },
  { key: "layanan", label: "Diarahkan ke tautan layanan" },
  { key: "eskalasi", label: "Ditawari bantuan staf" },
];

/** F-07: ke mana tiap pertanyaan diarahkan. Tiga angka saja, tidak perlu grafik. */
function RouteSummary({ routes }: { routes: Record<string, number> }) {
  const total = ROUTE_ROWS.reduce((n, r) => n + (routes[r.key] ?? 0), 0);
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <h3 className="text-sm font-medium">Jalur jawaban asisten</h3>
      <dl className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-3">
        {ROUTE_ROWS.map((r) => {
          const n = routes[r.key] ?? 0;
          return (
            <div key={r.key}>
              <dt className="text-xs text-gray-500">{r.label}</dt>
              <dd className="mt-0.5 text-xl font-semibold tabular-nums">
                {n}
                <span className="ml-1.5 text-xs font-normal text-gray-500">{total ? `${Math.round((100 * n) / total)}%` : "-"}</span>
              </dd>
            </div>
          );
        })}
      </dl>
      <p className="mt-2 text-xs text-gray-500">
        Bantuan staf mencakup permintaan langsung bicara dengan staf dan pertanyaan yang jawabannya tidak ditemukan di dokumen.
      </p>
    </div>
  );
}

type ProviderState = { label: string; model: string; role: "utama" | "cadangan" | "lokal"; resting_reason: string | null; seconds_left: number | null };
type LLMStatus = { chain: ProviderState[]; cache_entries: number; cache_hits: number; cache_misses: number };

const ROLE_LABEL = { utama: "Utama", cadangan: "Cadangan", lokal: "Lokal (terakhir)" };

function timeLeft(seconds: number): string {
  if (seconds < 90) return `${seconds} dtk`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} mnt`;
  const hours = Math.floor(minutes / 60);
  return minutes % 60 ? `${hours} jam ${minutes % 60} mnt` : `${hours} jam`;
}

/** Rantai model AI: model yang kena batas kuota diistirahatkan dan pertanyaan dijawab model berikutnya. */
function ModelStatus({ feedbackUp, feedbackDown }: { feedbackUp: number; feedbackDown: number }) {
  const [st, setSt] = useState<LLMStatus | null>(null);
  useEffect(() => {
    api<LLMStatus>("/api/admin/stats/llm").then(setSt).catch(() => setSt(null));
  }, []);
  const rated = feedbackUp + feedbackDown;
  const lookups = st ? st.cache_hits + st.cache_misses : 0;
  return (
    <div className="grid grid-cols-1 gap-3 lg:grid-cols-[2fr_1fr]">
      <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
        <h3 className="text-sm font-medium">Model AI</h3>
        <p className="mt-0.5 text-xs text-gray-500">Dicoba berurutan. Model yang gagal atau kena batas kuota diistirahatkan sementara.</p>
        {!st && <p className="mt-2 text-sm text-gray-400">Memuat status model...</p>}
        <ul className="mt-2 divide-y divide-gray-100">
          {st?.chain.map((p, i) => (
            // Nama model punya lebar minimum: bila barisnya sempit, peran dan status pindah ke baris bawah
            // (rata kanan) alih-alih memotong nama modelnya.
            <li key={`${p.label}-${p.model}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5 text-sm">
              <span className="w-5 text-xs tabular-nums text-gray-400">{i + 1}.</span>
              <span className="min-w-[11rem] flex-1 truncate" title={`${p.label} · ${p.model}`}>
                {p.label} <span className="text-gray-500">· {p.model}</span>
              </span>
              <span className="ml-auto flex items-center gap-2">
                <span className="text-xs text-gray-500">{ROLE_LABEL[p.role]}</span>
                {p.resting_reason ? (
                  <span className="rounded bg-amber-50 px-2 py-0.5 text-xs text-amber-800">
                    {p.resting_reason}, dicoba lagi {timeLeft(p.seconds_left ?? 0)}
                  </span>
                ) : (
                  <span className="rounded bg-green-50 px-2 py-0.5 text-xs text-green-700">siap</span>
                )}
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
        <h3 className="text-sm font-medium">Kualitas & efisiensi</h3>
        <p className="mt-2 text-2xl font-semibold tabular-nums">{rated ? `${Math.round((100 * feedbackUp) / rated)}%` : "-"}</p>
        <p className="text-xs text-gray-500">jawaban dinilai membantu (👍 {feedbackUp} · 👎 {feedbackDown})</p>
        {st && (
          <p className="mt-3 text-xs text-gray-500">
            Cache jawaban: {st.cache_entries} tersimpan, dipakai {st.cache_hits} dari {lookups} kali sejak backend dimulai.
          </p>
        )}
      </div>
    </div>
  );
}

function Card({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <p className="text-xs text-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {note && <p className="mt-0.5 text-xs text-gray-500">{note}</p>}
    </div>
  );
}

/** Ringkasan pemakaian untuk admin/staf (UC-07). Data dari percakapan mahasiswa saja. */
export default function StaffDashboard() {
  const [days, setDays] = useState(30);
  const [s, setS] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Stats>(`/api/admin/stats?days=${days}`).then(setS).catch((e) => setError((e as Error).message));
  }, [days]);

  if (error) return <p className="mt-6 text-sm text-red-700">{error}</p>;
  if (!s) return <p className="mt-6 text-sm text-gray-500">Memuat ringkasan...</p>;

  const max = Math.max(1, ...s.per_day.map((d) => d.questions));
  const minutes = s.first_reply_median_minutes;
  const maxTopic = Math.max(1, ...s.by_topic.map((t) => t.questions));

  return (
    <section className="mt-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Ringkasan pemakaian</h2>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-gray-300 bg-white px-2 py-1 text-sm">
          <option value={7}>7 hari terakhir</option>
          <option value={30}>30 hari terakhir</option>
          <option value={90}>90 hari terakhir</option>
        </select>
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card label="Pertanyaan ke asisten" value={s.questions} note={`dari ${s.students} mahasiswa`} />
        <Card label="Dieskalasi" value={`${s.escalated_pct}%`} note={`${s.escalated} dari ${s.answered + s.escalated} jawaban`} />
        <Card
          label="Bantuan staf terbuka"
          value={s.support_waiting + s.support_active}
          note={`${s.support_waiting} menunggu · ${s.support_closed} selesai`}
        />
        <Card
          label="Balasan staf pertama"
          value={minutes === null ? "-" : minutes < 60 ? `${minutes} mnt` : `${(minutes / 60).toFixed(1)} jam`}
          note={`median · ${s.support_livechat} livechat, ${s.support_ticket} tiket`}
        />
      </div>
      {s.by_route && <RouteSummary routes={s.by_route} />}
      <ModelStatus feedbackUp={s.feedback_up} feedbackDown={s.feedback_down} />
      <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
        <h3 className="text-sm font-medium">Topik yang paling sering ditanyakan</h3>
        <p className="mt-0.5 flex flex-wrap gap-x-4 text-xs text-gray-600">
          <span><span aria-hidden className="mr-1 inline-block h-2 w-2 rounded-sm bg-gray-700" />terjawab</span>
          <span><span aria-hidden className="mr-1 inline-block h-2 w-2 rounded-sm bg-red-500" />tidak terjawab (mahasiswa ditawari bantuan staf)</span>
        </p>
        {s.by_topic.length === 0 && <p className="mt-2 text-sm text-gray-500">Belum ada pertanyaan pada periode ini.</p>}
        <ul className="mt-3 space-y-2">
          {s.by_topic.map((t) => (
            <li
              key={t.code}
              title={`${t.label}: ${t.questions} pertanyaan, ${t.escalated} tidak terjawab`}
              className="grid grid-cols-[8rem_minmax(0,1fr)_auto] items-center gap-3 text-xs sm:grid-cols-[12rem_minmax(0,1fr)_auto]"
            >
              <span className="truncate text-gray-700">{t.label}</span>
              <span className="flex h-3 gap-0.5">
                {t.questions > t.escalated && <span className="rounded-r bg-gray-700" style={{ width: `${(100 * (t.questions - t.escalated)) / maxTopic}%` }} />}
                {t.escalated > 0 && <span className="rounded-r bg-red-500" style={{ width: `${(100 * t.escalated) / maxTopic}%` }} />}
              </span>
              <span className="w-32 text-right tabular-nums text-gray-700">
                {t.questions}{t.escalated > 0 && ` (${t.escalated} tak terjawab)`}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-gray-500">
          Topik ditentukan dari kata kunci pertanyaan. Topik dengan banyak bagian merah menandakan dokumennya perlu dilengkapi.
        </p>
      </div>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-medium text-gray-600">Pertanyaan per hari (merah = dieskalasi)</p>
          {s.per_day.length === 0 && <p className="mt-2 text-sm text-gray-400">Belum ada data.</p>}
          <ul className="mt-2 space-y-1">
            {s.per_day.slice(-14).map((d) => (
              <li key={d.date} className="flex items-center gap-2 text-xs">
                <span className="w-16 shrink-0 text-gray-500">{new Date(d.date).toLocaleDateString("id-ID", { day: "numeric", month: "short" })}</span>
                <span className="flex h-3 flex-1 overflow-hidden rounded bg-gray-100">
                  <span className="bg-gray-700" style={{ width: `${(100 * (d.questions - d.escalated)) / max}%` }} />
                  <span className="bg-red-500" style={{ width: `${(100 * d.escalated) / max}%` }} />
                </span>
                <span className="w-6 text-right tabular-nums">{d.questions}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
          <p className="text-xs font-medium text-gray-600">Kategori bantuan staf</p>
          {Object.keys(s.by_category).length === 0 && <p className="mt-2 text-sm text-gray-400">Belum ada permintaan bantuan.</p>}
          <ul className="mt-2 space-y-1 text-sm">
            {Object.entries(s.by_category).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
              <li key={k} className="flex justify-between"><span>{categoryLabel(k)}</span><span className="tabular-nums">{v}</span></li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-gray-500">
            Umpan balik jawaban: 👍 {s.feedback_up} · 👎 {s.feedback_down}
          </p>
          <Link href="/admin" className="mt-3 inline-block text-xs underline">Buka antrean bantuan</Link>
        </div>
      </div>
      <p className="text-xs text-gray-400">Dihitung dari percakapan mahasiswa saja; uji coba oleh akun admin/staf tidak ikut dihitung.</p>
    </section>
  );
}
