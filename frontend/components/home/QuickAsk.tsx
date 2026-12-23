"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { SendIcon } from "@/components/HomeIcons";

const QUICK_EXAMPLES = [
  "Apa syarat mendaftar sidang tugas akhir?",
  "Berapa poin TAK minimal untuk lulus S1?",
  "Bagaimana cara mengajukan cuti akademik?",
];

export default function QuickAsk() {
  const router = useRouter();
  const [question, setQuestion] = useState("");

  function submitQuestion(text: string) {
    const clean = text.trim();
    if (!clean) return;
    router.push(`/chat?tanya=${encodeURIComponent(clean)}`);
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    submitQuestion(question);
  }

  return (
    <section data-tour="quick-ask" aria-label="Tanya cepat ke SIAI" className="space-y-3">
      <form
        onSubmit={onSubmit}
        className="flex items-center gap-2 rounded-2xl border border-zinc-200 bg-white p-2 focus-within:border-zinc-400"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Tulis pertanyaan untuk SIAI…"
          aria-label="Tulis pertanyaan untuk SIAI"
          className="min-w-0 flex-1 bg-transparent px-3 py-2 text-sm text-zinc-900 placeholder:text-zinc-400 focus:outline-none md:text-base"
        />
        <button
          type="submit"
          disabled={!question.trim()}
          aria-label="Kirim pertanyaan"
          className="inline-flex min-h-[44px] shrink-0 items-center gap-2 rounded-xl bg-zinc-900 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <span className="hidden sm:inline">Tanya</span>
          <SendIcon className="h-4 w-4" />
        </button>
      </form>

      <div className="flex flex-wrap items-center gap-2">
        {QUICK_EXAMPLES.map((ex) => (
          <button
            key={ex}
            type="button"
            onClick={() => submitQuestion(ex)}
            className="rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-left text-xs text-zinc-600 transition-colors hover:border-zinc-300 hover:bg-zinc-50 hover:text-zinc-900"
          >
            {ex}
          </button>
        ))}
      </div>
    </section>
  );
}
