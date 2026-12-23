"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import AssistantMessage, { AssistantAvatar } from "@/components/AssistantMessage";
import { IconLock, IconPlus, IconSend, IconTrash } from "@/components/Icons";
import SiaiMascot from "@/components/siai/SiaiMascot";
import QuestionBox from "@/components/QuestionBox";
import { fetchMe, User } from "@/lib/auth";
import { ConversationSummary, fromStored, Message, ModelOption, relativeTime, StoredMessage } from "@/lib/chat";

// Diambil dari backend/app/saran_pertanyaan.txt (sudah diuji terjawab), supaya contoh pertama yang dicoba
// mahasiswa tidak berakhir eskalasi.
const EXAMPLES = [
  { topic: "Tugas Akhir", question: "Apa syarat sidang tugas akhir?" },
  { topic: "Poin TAK", question: "Berapa poin TAK minimal untuk lulus program sarjana reguler?" },
  { topic: "Cuti", question: "Bagaimana cara mengajukan cuti akademik?" },
  { topic: "SKS & IPS", question: "Berapa SKS maksimal yang boleh diambil jika IPS semester lalu di atas 3,00?" },
];

const TIPS = [
  { title: "Tulis pertanyaan lengkap", text: "\"Apa syarat cuti akademik?\" lebih mudah dipahami daripada \"cuti\"." },
  { title: "Sebut jenjang bila perlu", text: "Aturan bisa berbeda untuk D3, S1, dan S2. Bawaannya S1 reguler." },
  { title: "Pilih saran saat mengetik", text: "Saran yang muncul adalah pertanyaan dan topik yang ada di dokumen." },
];

export default function ChatPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [history, setHistory] = useState<ConversationSummary[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null); // mis. "Mencari lagi dengan istilah lain..."
  // Indeks pesan asisten yang sedang dibuka form eskalasinya (F-10).
  const [escalating, setEscalating] = useState<number | null>(null);
  // Pilihan model (seperti proyek KP). Pemilih hanya tampil bila admin mengaktifkan model komersial.
  const [models, setModels] = useState<ModelOption[]>([]);
  // null = belum dipilih/daftar belum dimuat: server memakai model bawaannya. Jangan diisi "lokal", karena
  // pertanyaan dari beranda bisa terkirim sebelum daftar model tiba.
  const [model, setModel] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const autoAsked = useRef(false);

  function questionBefore(index: number): string {
    for (let j = index - 1; j >= 0; j--) if (messages[j].role === "user") return messages[j].text;
    return "";
  }

  const loadHistory = useCallback(async () => {
    const res = await fetch("/api/chat/conversations", { credentials: "same-origin" });
    if (res.ok) setHistory(await res.json());
  }, []);

  useEffect(() => {
    fetchMe().then((me) => (me ? setUser(me) : router.replace("/login")));
    loadHistory();
    fetch("/api/chat/models", { credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : []))
      .then((list: ModelOption[]) => {
        setModels(list);
        const preferred = list.find((m) => m.default);
        if (preferred) setModel((m) => m ?? preferred.code);
      })
      .catch(() => setModels([]));
  }, [router, loadHistory]);

  useEffect(() => {
    if (!user || autoAsked.current) return;
    const params = new URLSearchParams(window.location.search);
    const q = params.get("q")?.trim();
    if (!q) return;
    autoAsked.current = true;
    window.history.replaceState(null, "", "/chat");
    void ask(q);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  // Pakai blok: di Chromium terbaru scrollIntoView mengembalikan Promise, dan nilai kembalian
  // useEffect yang bukan fungsi membuat React gagal saat cleanup ("i is not a function").
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  // Percakapan aktif dicatat di hash alamat, supaya muat ulang halaman membukanya lagi. Hanya id yang ditulis,
  // dan hash tidak dikirim ke server.
  function rememberConversation(id: string | null) {
    setConversationId(id);
    // Jawaban bisa selesai setelah mahasiswa pindah halaman; alamat halaman lain tidak boleh diubah.
    if (window.location.pathname !== "/chat") return;
    window.history.replaceState(null, "", window.location.pathname + (id ? `#percakapan=${id}` : ""));
  }

  async function openConversation(id: string) {
    if (busy) return;
    const res = await fetch(`/api/chat/conversations/${id}`, { credentials: "same-origin" });
    if (res.status === 401) return router.replace("/login");
    if (!res.ok) return;
    const data = await res.json();
    rememberConversation(id);
    setEscalating(null);
    setMessages((data.messages as StoredMessage[]).map(fromStored));
  }

  function newConversation() {
    if (busy) return;
    rememberConversation(null);
    setEscalating(null);
    setMessages([]);
  }

  async function deleteConversation(id: string) {
    if (busy || !confirm("Hapus percakapan ini dari riwayat?")) return;
    const res = await fetch(`/api/chat/conversations/${id}`, { method: "DELETE", credentials: "same-origin" });
    if (res.ok || res.status === 404) {
      if (id === conversationId) newConversation();
      loadHistory();
    }
  }

  // Ubah pesan asisten terakhir (yang sedang ditulis).
  function updateLast(change: (m: Message) => Message) {
    setMessages((all) => [...all.slice(0, -1), change(all[all.length - 1])]);
  }

  // fresh: tanyakan sebagai topik baru di percakapan baru, tanpa memori percakapan (dipakai bila tafsiran
  // "Dipahami sebagai" keliru mencampur topik lama).
  async function ask(question: string, fresh = false) {
    if (!question.trim() || busy) return;
    const turn: Message[] = [{ role: "user", text: question }, { role: "assistant", text: "" }];
    setMessages((m) => (fresh ? turn : [...m, ...turn]));
    if (fresh) {
      rememberConversation(null);
      setEscalating(null);
    }
    setInput("");
    setBusy(true);
    setStatus(null);
    const started = performance.now();
    try {
      // Server-Sent Events lewat fetch (EventSource tidak mendukung POST).
      const res = await fetch("/api/chat/stream", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, conversation_id: fresh ? null : conversationId, model }),
      });
      if (res.status === 401) return router.replace("/login");
      if (!res.ok || !res.body) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail ?? "Terjadi kesalahan.");
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let cut;
        while ((cut = buffer.indexOf("\n\n")) >= 0) {
          const block = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          const event = /^event: (.*)$/m.exec(block)?.[1];
          const data = JSON.parse(/^data: (.*)$/m.exec(block)?.[1] ?? "{}");
          if (event === "status") {
            setStatus(data.text);
          } else if (event === "token") {
            updateLast((m) => ({ ...m, text: m.text + data.text, firstMs: m.firstMs ?? performance.now() - started }));
          } else if (event === "done") {
            // Teks final dari server: sama dengan yang di-stream, atau pesan eskalasi.
            updateLast((m) => ({ ...m, text: data.answer, reply: data, ms: performance.now() - started }));
            if (data.conversation_id) rememberConversation(data.conversation_id);
          } else if (event === "error") {
            throw new Error(data.detail ?? "Terjadi kesalahan.");
          }
        }
      }
    } catch (e) {
      updateLast((m) => ({ ...m, text: (e as Error).message, reply: { answer: (e as Error).message, sources: [], escalate: true } }));
    } finally {
      setBusy(false);
      setStatus(null);
      loadHistory();
    }
  }

  // Dari beranda: /chat#tanya=... langsung bertanya, /chat#percakapan=<id> membuka riwayat. Memakai hash,
  // bukan query string, supaya isi pertanyaan tidak tercatat di log server. Hash dihapus dulu agar muat
  // ulang halaman tidak mengirim pertanyaan yang sama dua kali; setelah percakapan terbuka, id-nya ditulis lagi.
  useEffect(() => {
    if (!user) return;
    const params = new URLSearchParams(window.location.hash.slice(1));
    const question = params.get("tanya") ?? params.get("q");
    const conversation = params.get("percakapan");
    if (!question && !conversation) return;
    window.history.replaceState(null, "", window.location.pathname);
    if (question) ask(question);
    else if (conversation) openConversation(conversation);
    // Hanya sekali, setelah sesi dipastikan ada.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  if (!user) return <p className="p-8 text-sm text-gray-500">Memuat...</p>;

  const historyPanel = (close: () => void) => (
    <div data-tour="chat-history" className="space-y-2 border-t border-gray-100 pt-4">
      <button
        onClick={() => { newConversation(); close(); }}
        className="flex w-full items-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-left text-sm font-medium text-gray-700 shadow-sm transition hover:border-red-300 hover:text-red-700"
      >
        <IconPlus size={16} /> Percakapan baru
      </button>
      <p className="px-2 pt-2 text-[11px] font-semibold uppercase tracking-wide text-gray-400">Riwayat</p>
      {history.length === 0 && <p className="px-2 text-xs text-gray-400">Belum ada percakapan.</p>}
      <ul className="space-y-0.5">
        {history.map((c) => (
          <li key={c.id} className="group flex items-center gap-1">
            <button
              onClick={() => { openConversation(c.id); close(); }}
              title={c.title}
              className={`min-w-0 flex-1 rounded-lg px-2 py-1.5 text-left text-sm transition ${c.id === conversationId ? "bg-red-50 font-medium text-red-800" : "text-gray-700 hover:bg-gray-100"}`}
            >
              <span className="block truncate">{c.title}</span>
              <span className="block text-[10px] font-normal text-gray-400">{relativeTime(c.updated_at)}</span>
            </button>
            <button
              onClick={() => deleteConversation(c.id)}
              aria-label={`Hapus percakapan ${c.title}`}
              className="shrink-0 rounded-md p-1 text-gray-400 transition hover:bg-gray-100 hover:text-red-600 md:opacity-0 md:group-hover:opacity-100 md:focus:opacity-100"
            >
              <IconTrash size={14} />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );

  const last = messages[messages.length - 1];
  const waiting = busy && last?.role === "assistant" && !last.text;
  const current = models.find((m) => m.code === model);

  return (
    <AppShell user={user} active="chat" sidebarExtra={historyPanel}>
      <main className="flex min-h-0 flex-1 flex-col bg-gray-50">
        <header className="border-b border-gray-200 bg-white/90 px-4 py-3 backdrop-blur md:px-8">
          <div className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <h1 className="text-base font-semibold text-gray-900">Chat Asisten</h1>
              <p className="flex items-center gap-1 text-xs text-gray-500">
                <IconLock size={12} /> NIM, telepon, dan surel otomatis disamarkan
              </p>
            </div>
          </div>
          {current && !current.local && (
            <p className="mx-auto mt-2 max-w-3xl rounded-lg bg-amber-50 px-2.5 py-1 text-[11px] text-amber-800">
              Model cloud: pertanyaan dan potongan dokumen dikirim ke penyedia luar. Pertanyaan yang memuat data pribadi tetap dijawab model lokal.
            </p>
          )}
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 md:px-8" aria-live="polite">
          <div className="mx-auto max-w-3xl space-y-5">
            {messages.length === 0 && (
              <div className="pt-4 md:pt-10">
                <div className="text-center">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-zinc-200 bg-white shadow-sm">
                    <SiaiMascot size={40} pose="wave" animated cropHead />
                  </div>
                  <h2 className="mt-3 text-xl font-semibold text-gray-900">Ada yang bisa dibantu, {user.full_name.split(" ")[0]}?</h2>
                  <p className="mx-auto mt-1 max-w-md text-sm text-gray-500">
                    Jawaban disusun dari dokumen resmi program studi dan kampus, lengkap dengan sumber dan halamannya.
                  </p>
                </div>
                <div className="mt-6 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {EXAMPLES.map((e) => (
                    <button
                      key={e.question}
                      onClick={() => ask(e.question)}
                      className="group rounded-xl border border-gray-200 bg-white p-3 text-left shadow-sm transition hover:-translate-y-0.5 hover:border-red-300 hover:shadow"
                    >
                      <span className="text-[11px] font-semibold uppercase tracking-wide text-red-700">{e.topic}</span>
                      <span className="mt-0.5 block text-sm text-gray-700">{e.question}</span>
                    </button>
                  ))}
                </div>
                <div className="mt-6 rounded-xl border border-dashed border-gray-300 bg-white/60 p-4">
                  <p className="text-xs font-semibold text-gray-600">Tips agar jawabannya tepat</p>
                  <ul className="mt-2 grid grid-cols-1 gap-3 text-xs text-gray-500 sm:grid-cols-3">
                    {TIPS.map((t) => (
                      <li key={t.title}>
                        <span className="block font-medium text-gray-700">{t.title}</span>
                        {t.text}
                      </li>
                    ))}
                  </ul>
                  <p className="mt-3 text-[11px] text-gray-400">
                    Percakapan dapat ditinjau staf bila Anda meminta bantuan. Jangan menulis data pribadi.
                  </p>
                </div>
              </div>
            )}

            {messages.map((m, i) => {
              if (m.role === "user") {
                return (
                  <div key={i} className="flex justify-end">
                    <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-tr-sm bg-red-600 px-4 py-2.5 text-[15px] text-white shadow-sm md:max-w-xl">
                      {m.text}
                    </div>
                  </div>
                );
              }
              if (!m.text) return null;
              const isLast = i === messages.length - 1;
              return (
                <AssistantMessage
                  key={i}
                  message={m}
                  question={questionBefore(i)}
                  busy={busy}
                  streaming={busy && isLast && !m.reply}
                  conversationId={conversationId}
                  escalating={escalating === i}
                  onEscalate={() => setEscalating(i)}
                  onCancelEscalate={() => setEscalating(null)}
                  onAsk={ask}
                />
              );
            })}

            {waiting && (
              <div className="flex items-start gap-3" role="status">
                <AssistantAvatar />
                <div className="rounded-2xl rounded-tl-sm border border-gray-200 bg-white px-4 py-3 shadow-sm">
                  <div className="flex items-center gap-2 text-sm text-gray-500">
                    <span className="flex gap-1" aria-hidden>
                      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-red-500 [animation-delay:-0.3s]" />
                      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-red-500 [animation-delay:-0.15s]" />
                      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-red-500" />
                    </span>
                    {status ?? "Mencari di dokumen kampus..."}
                  </div>
                </div>
              </div>
            )}
            <div ref={bottom} />
          </div>
        </div>

        <div data-tour="chat-input" className="border-t border-gray-200 bg-white px-4 pb-[calc(0.75rem+env(safe-area-inset-bottom))] pt-3 md:px-8">
          <div className="mx-auto flex max-w-3xl flex-col gap-2 sm:flex-row sm:items-center">
            {models.length > 1 && (
              <select
                data-tour="model-picker"
                aria-label="Pilih model AI"
                value={model ?? ""}
                onChange={(e) => setModel(e.target.value)}
                disabled={busy}
                title={current ? `${current.label} · ${current.model}` : undefined}
                className="min-h-[44px] w-full rounded-xl border border-gray-300 bg-white px-3 py-2 text-xs text-gray-700 shadow-sm outline-none transition focus:border-red-400 focus:ring-4 focus:ring-red-100 disabled:opacity-50 sm:w-auto sm:max-w-[14rem] sm:shrink-0"
              >
                {models.map((m) => (
                  <option key={m.code} value={m.code}>
                    {m.local ? "Lokal (server kampus)" : `${m.label} (cloud)`} · {m.model}
                  </option>
                ))}
              </select>
            )}
            <QuestionBox
              value={input}
              onChange={setInput}
              onSubmit={ask}
              busy={busy}
              placement="above"
              placeholder="Tulis pertanyaan tentang akademik atau administrasi..."
              ariaLabel="Pertanyaan"
              buttonLabel={<><IconSend size={16} /><span className="hidden sm:inline">Kirim</span></>}
              buttonAriaLabel="Kirim pertanyaan"
              className="min-w-0 flex-1"
              inputClassName="min-w-0 flex-1 rounded-xl border border-gray-300 bg-white px-4 py-2.5 text-[15px] shadow-sm outline-none transition placeholder:text-gray-400 focus:border-red-400 focus:ring-4 focus:ring-red-100"
              buttonClassName="inline-flex min-h-[44px] shrink-0 items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-red-700 disabled:opacity-50"
            />
          </div>
          <p className="mx-auto mt-1.5 max-w-3xl text-center text-[11px] text-gray-400">
            Asisten AI bisa keliru. Periksa sumbernya, atau hubungi staf untuk keputusan resmi.
          </p>
        </div>
      </main>
    </AppShell>
  );
}
