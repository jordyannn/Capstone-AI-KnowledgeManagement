"use client";

import { Fragment, ReactNode, useRef, useState } from "react";
import AnswerText from "@/components/AnswerText";
import EscalationPanel from "@/components/EscalationPanel";
import { IconBolt, IconCheck, IconCopy, IconDoc, IconExternal, IconInfo, IconLock, IconSparkle, IconThumbDown, IconThumbUp } from "@/components/Icons";
import { Feedback, LinkCard, MASK_LABEL, Message, sendFeedback, shorten } from "@/lib/chat";

type Props = {
  message: Message;
  /** Pertanyaan mahasiswa tepat sebelum jawaban ini. */
  question: string;
  busy: boolean;
  /** Jawaban terakhir yang sedang ditulis (streaming). */
  streaming: boolean;
  conversationId: string | null;
  escalating: boolean;
  onEscalate: () => void;
  onCancelEscalate: () => void;
  onAsk: (question: string, fresh?: boolean) => void;
};

const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};

/** Tautan layanan resmi (F-08): jawaban utama untuk jalur "layanan", atau pelengkap jawaban dari dokumen. */
function ServiceLinks({ links, primary }: { links: LinkCard[]; primary: boolean }) {
  return (
    <div className={primary ? "mt-2.5" : "mt-3 border-t border-gray-100 pt-2.5"}>
      {!primary && <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-gray-400">Tautan terkait</p>}
      <ul className="space-y-1.5">
        {links.map((l) => (
          <li key={l.url}>
            <a
              href={l.url}
              target="_blank"
              rel="noreferrer"
              className="group flex items-start gap-2.5 rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs shadow-sm transition hover:border-red-300 hover:bg-red-50/50"
            >
              <IconExternal size={15} className="mt-0.5 shrink-0 text-red-700" />
              <span className="min-w-0 flex-1">
                <span className="block font-medium text-gray-800 group-hover:text-red-800">{l.title}</span>
                {l.description && <span className="mt-0.5 block text-gray-600">{l.description}</span>}
                <span className="mt-0.5 block truncate text-[11px] text-gray-400">{host(l.url)}</span>
              </span>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AssistantAvatar() {
  return (
    <div aria-hidden className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-red-600 to-red-800 text-white shadow-sm">
      <IconSparkle size={16} />
    </div>
  );
}

export default function AssistantMessage({
  message: m,
  question,
  busy,
  streaming,
  conversationId,
  escalating,
  onEscalate,
  onCancelEscalate,
  onAsk,
}: Props) {
  const reply = m.reply;
  const [feedback, setFeedback] = useState<Feedback>(reply?.feedback ?? null);
  const [copied, setCopied] = useState(false);
  const [open, setOpen] = useState<number | null>(null); // sumber yang dibuka kutipannya
  const sourcesRef = useRef<HTMLDivElement>(null);
  const sourceNumbers = reply?.sources.map((s) => s.number) ?? [];
  const done = Boolean(reply) && !streaming;

  // Keterangan di bawah jawaban; titik pemisah hanya di antara bagian yang ada (eskalasi tidak punya nama model).
  const details: ReactNode[] = [];
  if (reply?.cached)
    details.push(
      <span className="inline-flex items-center gap-0.5 text-amber-600" title="Pertanyaan yang sama pernah dijawab dari dokumen yang sama">
        <IconBolt size={12} /> jawaban tersimpan
      </span>,
    );
  if (reply?.llm_used) details.push(<span>{reply.llm_used}</span>);
  if (m.ms !== undefined) details.push(<span>{(m.ms / 1000).toFixed(1)} dtk</span>);

  async function rate(value: Feedback) {
    if (!reply?.message_id) return;
    const next = feedback === value ? null : value;
    const before = feedback;
    setFeedback(next);
    if (!(await sendFeedback(reply.message_id, next))) setFeedback(before);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(m.text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard bisa ditolak browser (mis. bukan https); abaikan
    }
  }

  function cite(n: number) {
    setOpen(n);
    sourcesRef.current?.querySelector(`[data-source="${n}"]`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  return (
    <div className="flex items-start gap-3">
      <AssistantAvatar />
      <div className="min-w-0 max-w-[calc(100%-2.75rem)] flex-1 md:max-w-2xl">
        <div className={`rounded-2xl rounded-tl-sm border bg-white px-4 py-3 text-[15px] text-gray-800 shadow-sm ${reply?.escalate ? "border-amber-200" : "border-gray-200"}`}>
          {reply?.interpreted_as && (
            <p className="mb-2.5 rounded-lg bg-gray-50 px-2.5 py-1.5 text-xs text-gray-500">
              <span className="font-medium text-gray-600">Dipahami sebagai:</span> {reply.interpreted_as}
              {!busy && question && (
                <>
                  {" · "}
                  <button onClick={() => onAsk(question, true)} className="font-medium text-red-700 underline-offset-2 hover:underline">
                    Bukan itu? Tanyakan &quot;{shorten(question, 50)}&quot; sebagai topik baru
                  </button>
                </>
              )}
            </p>
          )}

          {/* Hanya bila koreksi ejaan ikut membantu menemukan jawaban; saat dieskalasi koreksi itu tidak berguna. */}
          {reply?.spelling && !reply.escalate && Object.keys(reply.spelling).length > 0 && (
            <p className="mb-2.5 text-xs text-gray-500">
              Dicari juga sebagai:{" "}
              {Object.entries(reply.spelling).map(([typo, fixed], k) => (
                <span key={typo}>
                  {k > 0 && ", "}
                  <span className="text-gray-400 line-through">{typo}</span> → <span className="font-medium text-gray-700">{fixed}</span>
                </span>
              ))}
            </p>
          )}

          {reply?.escalate ? (
            <div className="flex gap-2">
              <IconInfo size={18} className="mt-0.5 shrink-0 text-amber-600" />
              <p className="leading-relaxed">{m.text}</p>
            </div>
          ) : (
            <AnswerText text={m.text} sources={sourceNumbers} onCite={cite} />
          )}
          {streaming && <span aria-hidden className="ml-0.5 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-red-600/70 align-middle" />}

          {reply && reply.sources.length > 0 && (
            <div ref={sourcesRef} className="mt-3 border-t border-gray-100 pt-2.5">
              <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-gray-400">Sumber</p>
              <ul className="space-y-1.5">
                {reply.sources.map((s) => (
                  <li
                    key={s.number}
                    data-source={s.number}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs transition ${open === s.number ? "border-red-200 bg-red-50/60" : "border-gray-100 bg-gray-50/60"}`}
                  >
                    <div className="flex items-start gap-2">
                      <span className="mt-px inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-md bg-white px-1 text-[10px] font-semibold text-red-700 ring-1 ring-red-200">
                        {s.number}
                      </span>
                      <IconDoc size={14} className="mt-0.5 shrink-0 text-gray-400" />
                      <div className="min-w-0 flex-1">
                        <span className="font-medium text-gray-700">{s.title}</span>
                        <span className="text-gray-500"> · hal. {s.page}</span>
                        <div className="mt-0.5 flex flex-wrap gap-x-3">
                          <button onClick={() => setOpen(open === s.number ? null : s.number)} className="text-gray-500 hover:text-red-700">
                            {open === s.number ? "Tutup kutipan" : "Lihat kutipan"}
                          </button>
                          {s.url && (
                            <a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-gray-500 hover:text-red-700">
                              Buka dokumen <IconExternal size={12} />
                            </a>
                          )}
                        </div>
                        {open === s.number && (
                          <p className="mt-1.5 whitespace-pre-line border-l-2 border-red-200 pl-2 text-[12px] leading-relaxed text-gray-600">
                            {s.snippet}
                            {s.snippet.length >= 280 && "…"}
                          </p>
                        )}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {reply?.links && reply.links.length > 0 && (
            <ServiceLinks links={reply.links} primary={reply.route === "layanan"} />
          )}

          {reply?.suggestions && reply.suggestions.length > 0 && (
            <div className="mt-3 border-t border-gray-100 pt-2.5">
              <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-gray-400">
                {reply.escalate ? "Mungkin maksud Anda" : "Pertanyaan terkait"}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {reply.suggestions.map((s) => (
                  <button
                    key={s.text}
                    onClick={() => onAsk(s.text)}
                    disabled={busy}
                    className="max-w-full rounded-xl border border-gray-200 bg-white px-3 py-1.5 text-left text-xs text-gray-700 shadow-sm transition hover:border-red-300 hover:bg-red-50 disabled:opacity-50"
                  >
                    {s.label}
                    {s.source && <span className="block text-[10px] text-gray-500">{s.source}</span>}
                  </button>
                ))}
              </div>
            </div>
          )}

          {reply?.masked && reply.masked.length > 0 && (
            <p className="mt-3 flex items-start gap-1.5 rounded-lg bg-gray-50 px-2.5 py-1.5 text-[11px] text-gray-500">
              <IconLock size={13} className="mt-px shrink-0" />
              Demi privasi, {reply.masked.map((k) => MASK_LABEL[k] ?? k).join(", ")} di pertanyaan Anda disamarkan sebelum diproses dan disimpan.
            </p>
          )}

          {reply?.escalate && !busy && !escalating && (
            <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-gray-100 pt-2.5">
              <button onClick={onEscalate} className="rounded-lg bg-red-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm hover:bg-red-700">
                Hubungi Admin
              </button>
              <span className="text-[11px] text-gray-500">Staf program studi akan membantu lewat livechat atau tiket.</span>
            </div>
          )}
          {escalating && !busy && (
            <EscalationPanel question={question} answer={m.text} conversationId={conversationId} onCancel={onCancelEscalate} />
          )}
        </div>

        {done && (
          <div className="mt-1.5 flex flex-wrap items-center gap-x-1 gap-y-1 pl-1 text-[11px] text-gray-400">
            {!reply!.escalate && reply!.message_id && (
              <>
                <button
                  onClick={() => rate("membantu")}
                  aria-pressed={feedback === "membantu"}
                  title="Jawaban membantu"
                  className={`rounded-md p-1 transition hover:bg-gray-100 ${feedback === "membantu" ? "text-green-600" : "hover:text-gray-600"}`}
                >
                  <IconThumbUp size={15} />
                </button>
                <button
                  onClick={() => rate("tidak")}
                  aria-pressed={feedback === "tidak"}
                  title="Jawaban tidak membantu"
                  className={`rounded-md p-1 transition hover:bg-gray-100 ${feedback === "tidak" ? "text-red-600" : "hover:text-gray-600"}`}
                >
                  <IconThumbDown size={15} />
                </button>
                <button onClick={copy} title="Salin jawaban" className="rounded-md p-1 transition hover:bg-gray-100 hover:text-gray-600">
                  {copied ? <IconCheck size={15} className="text-green-600" /> : <IconCopy size={15} />}
                </button>
                <span className="mx-1 h-3 w-px bg-gray-200" />
              </>
            )}
            {details.map((d, i) => (
              <Fragment key={i}>
                {i > 0 && <span aria-hidden>·</span>}
                {d}
              </Fragment>
            ))}
          </div>
        )}
        {done && feedback === "tidak" && !reply!.escalate && (
          <div className="mt-2 rounded-xl border border-gray-200 bg-white px-3 py-2 text-xs text-gray-600 shadow-sm">
            Terima kasih atas penilaiannya. Coba tulis ulang pertanyaan dengan istilah lain, atau{" "}
            {escalating ? (
              "isi formulir di atas."
            ) : (
              <button onClick={onEscalate} className="font-medium text-red-700 underline-offset-2 hover:underline">
                minta bantuan staf
              </button>
            )}
            .
          </div>
        )}
        {done && reply!.llm_note && (
          <p className="mt-1 pl-1 text-[11px] text-amber-700">ⓘ {reply!.llm_note}</p>
        )}
      </div>
    </div>
  );
}
