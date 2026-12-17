"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import QuestionBox from "@/components/QuestionBox";
import { User } from "@/lib/auth";
import { CALENDAR_SOURCE, countdown, formatRange, upcoming } from "@/lib/calendar";
import { api, formatTime, RequestSummary, STATUS_LABEL, STATUS_STYLE } from "@/lib/support";

type Conversation = { id: string; title: string; updated_at: string };

// Pertanyaan di sini dipilih dari set uji yang jawabannya lolos evaluasi, supaya contoh pertama yang
// dicoba mahasiswa tidak berakhir eskalasi.
const TOPICS = [
  { icon: "🎓", title: "Tugas Akhir", question: "Apa prasyarat untuk bisa mengambil mata kuliah Tugas Akhir?" },
  { icon: "🏢", title: "KPPM / KP", question: "Apa syarat mengambil Kerja Praktek dan Pengabdian Masyarakat (KPPM)?" },
  { icon: "⭐", title: "Poin TAK", question: "Berapa poin TAK minimal untuk lulus program sarjana reguler?" },
  { icon: "📚", title: "SKS & IPS", question: "Berapa SKS maksimal yang boleh diambil jika IPS semester lalu di atas 3,00?" },
  { icon: "⏸️", title: "Cuti akademik", question: "Bagaimana cara mengajukan cuti akademik?" },
  { icon: "💬", title: "Komplain nilai", question: "Bagaimana cara menyampaikan komplain soal nilai mata kuliah?" },
];

const askUrl = (q: string) => `/chat#tanya=${encodeURIComponent(q)}`;

export default function StudentHome({ user }: { user: User }) {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [requests, setRequests] = useState<RequestSummary[]>([]);
  const dates = upcoming(new Date(), 4);

  useEffect(() => {
    // Kedua bagian ini pelengkap: bila gagal dimuat, beranda tetap bisa dipakai bertanya.
    api<Conversation[]>("/api/chat/conversations").then(setConversations).catch(() => {});
    api<RequestSummary[]>("/api/support/requests").then(setRequests).catch(() => {});
  }, []);

  const open = requests.filter((r) => r.status !== "selesai");

  function ask(q: string) {
    if (q.trim().length >= 2) router.push(askUrl(q.trim()));
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      {/* Bukan overflow-hidden di section: daftar saran QuestionBox harus bisa keluar dari kotak merah.
          Lingkaran hiasan dipotong di lapisannya sendiri. */}
      <section className="relative rounded-2xl bg-gradient-to-br from-red-700 via-red-700 to-red-900 p-5 text-white shadow-sm md:p-8">
        <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden rounded-2xl">
          <div className="absolute -right-16 -top-20 h-64 w-64 rounded-full bg-white/10" />
          <div className="absolute -bottom-24 right-24 h-48 w-48 rounded-full bg-white/5" />
        </div>
        <p className="relative text-xs font-medium uppercase tracking-wider text-red-100">Asisten Akademik S1 Sistem Informasi</p>
        <h1 className="relative mt-1 text-2xl font-semibold md:text-3xl">Halo, {user.full_name.split(" ")[0]} 👋</h1>
        <p className="relative mt-1 max-w-2xl text-sm text-red-50">Tanya soal akademik dan administrasi. Jawaban disertai dokumen sumber dan halamannya.</p>
        <QuestionBox
          value={question}
          onChange={setQuestion}
          onSubmit={ask}
          placement="below"
          ariaLabel="Pertanyaan"
          placeholder="Tulis pertanyaan, misalnya: Apa syarat cuti akademik?"
          buttonLabel="Tanya"
          className="relative mt-5"
          inputClassName="min-w-0 flex-1 rounded-xl bg-white px-4 py-3 text-[15px] text-gray-900 shadow-sm outline-none placeholder:text-gray-400 focus:ring-4 focus:ring-white/30"
          buttonClassName="shrink-0 rounded-xl bg-gray-900 px-5 py-3 text-sm font-medium text-white shadow-sm transition hover:bg-black"
        />
      </section>

      <section>
        <h2 className="font-semibold text-gray-900">Sering dibutuhkan</h2>
        <div className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-3">
          {TOPICS.map((t) => (
            <Link
              key={t.title}
              href={askUrl(t.question)}
              className="group rounded-xl border border-gray-200 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:border-red-300 hover:shadow"
            >
              <span aria-hidden className="flex h-9 w-9 items-center justify-center rounded-lg bg-red-50 text-lg">{t.icon}</span>
              <p className="mt-2 text-sm font-semibold text-gray-900 group-hover:text-red-800">{t.title}</p>
              <p className="mt-0.5 text-xs leading-relaxed text-gray-500">{t.question}</p>
            </Link>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {dates.length > 0 && (
          <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm md:p-5">
            <h2 className="font-semibold text-gray-900">Tanggal penting</h2>
            <ul className="mt-2 divide-y divide-gray-100">
              {dates.map((d) => (
                <li key={d.title} className="flex items-start justify-between gap-3 py-2 text-sm">
                  <div className="min-w-0">
                    <p>{d.title}</p>
                    <p className="text-xs text-gray-500">{formatRange(d)}{d.note && ` (${d.note})`}</p>
                  </div>
                  <span className={`shrink-0 rounded px-2 py-0.5 text-xs ${d.daysLeft <= 7 ? "bg-red-50 text-red-700" : "bg-gray-100 text-gray-600"}`}>
                    {countdown(d.daysLeft)}
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-gray-500">Sumber: {CALENDAR_SOURCE}, halaman {[...new Set(dates.map((d) => d.page))].join(" dan ")}.</p>
          </section>
        )}

        <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm md:p-5">
          <h2 className="font-semibold text-gray-900">Aktivitas Anda</h2>
          {open.map((r) => (
            <Link key={r.id} href="/bantuan" className="mt-2 flex items-center justify-between gap-3 rounded bg-gray-50 px-3 py-2 text-sm hover:bg-gray-100">
              <span className="min-w-0 truncate">{r.subject}</span>
              <span className={`shrink-0 rounded px-2 py-0.5 text-xs ${STATUS_STYLE[r.status]}`}>{STATUS_LABEL[r.status]}</span>
            </Link>
          ))}
          {conversations.length === 0 && open.length === 0 && (
            <p className="mt-2 text-sm text-gray-500">Belum ada percakapan. Mulai dari salah satu topik di atas.</p>
          )}
          <ul className="mt-2 divide-y divide-gray-100">
            {conversations.slice(0, 4).map((c) => (
              <li key={c.id}>
                <Link href={`/chat#percakapan=${c.id}`} className="flex justify-between gap-3 py-2 text-sm hover:underline">
                  <span className="min-w-0 truncate">{c.title}</span>
                  <span className="shrink-0 text-xs text-gray-500">{formatTime(c.updated_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
