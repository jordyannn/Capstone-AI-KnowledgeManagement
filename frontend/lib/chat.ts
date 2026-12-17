// Tipe dan pembantu halaman chat asisten (lihat backend app/api/chat.py).
import type { Suggestion } from "@/components/QuestionBox";

export type Source = { number: number; title: string; page: number; url: string; score: number; snippet: string };
export type Feedback = "membantu" | "tidak" | null;
/** F-07: jalur jawaban. "layanan" = dijawab dengan tautan resmi, "eskalasi" = mahasiswa meminta staf. */
export type Route = "pengetahuan" | "layanan" | "eskalasi";
/** F-08: tautan layanan resmi (salinan saat jawaban dibuat). */
export type LinkCard = { title: string; url: string; description: string };

export type Reply = {
  answer: string;
  sources: Source[];
  escalate: boolean;
  reason?: string | null;
  conversation_id?: string;
  message_id?: string;
  masked?: string[];
  llm_used?: string | null;
  llm_note?: string | null;
  // Pertanyaan lanjutan yang sudah dilengkapi dari percakapan sebelumnya.
  interpreted_as?: string | null;
  // "Mungkin maksud Anda" (bila dieskalasi) atau "Pertanyaan terkait" (bila pertanyaannya hanya kata kunci).
  suggestions?: Suggestion[];
  // Jawaban diambil dari cache (pertanyaan dan dokumen yang sama pernah dijawab).
  cached?: boolean;
  feedback?: Feedback;
  // Salah ketik yang dikoreksi saat mencari, mis. { yudisum: "yudisium" }.
  spelling?: Record<string, string>;
  route?: Route | null;
  links?: LinkCard[];
};

export type ModelOption = { code: string; label: string; model: string; local: boolean; default?: boolean };
export type Message = { role: "user" | "assistant"; text: string; reply?: Reply; ms?: number; firstMs?: number };
export type ConversationSummary = { id: string; title: string; updated_at: string };
export type StoredMessage = {
  id: string;
  sender: "mahasiswa" | "asisten";
  content: string;
  sources: Source[];
  escalated: boolean;
  reason: string | null;
  feedback?: Feedback;
  llm_used?: string | null;
  route?: Route | null;
  links?: LinkCard[];
};

export const MASK_LABEL: Record<string, string> = {
  NOMOR_IDENTITAS: "nomor identitas (NIM/NIK)",
  TELEPON: "nomor telepon",
  SUREL: "alamat surel",
};

export function shorten(text: string, max = 60): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

export function fromStored(m: StoredMessage): Message {
  if (m.sender === "mahasiswa") return { role: "user", text: m.content };
  return {
    role: "assistant",
    text: m.content,
    reply: {
      answer: m.content,
      sources: m.sources,
      escalate: m.escalated,
      reason: m.reason,
      message_id: m.id,
      llm_used: m.llm_used,
      feedback: m.feedback ?? null,
      route: m.route ?? null,
      links: m.links ?? [],
    },
  };
}

export async function sendFeedback(messageId: string, value: Feedback): Promise<boolean> {
  const res = await fetch(`/api/chat/messages/${messageId}/feedback`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value }),
  });
  return res.ok;
}

// Waktu relatif singkat untuk daftar riwayat ("baru saja", "5 mnt", "kemarin", "12 Des").
export function relativeTime(iso: string, now = new Date()): string {
  const t = new Date(iso);
  const minutes = Math.round((now.getTime() - t.getTime()) / 60000);
  if (minutes < 1) return "baru saja";
  if (minutes < 60) return `${minutes} mnt`;
  const hours = Math.round(minutes / 60);
  if (hours < 24 && t.getDate() === now.getDate()) return `${hours} jam`;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (t.toDateString() === yesterday.toDateString()) return "kemarin";
  return t.toLocaleDateString("id-ID", { day: "numeric", month: "short" });
}
