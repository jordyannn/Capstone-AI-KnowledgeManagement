"use client";

import { Fragment, ReactNode } from "react";

// Menampilkan jawaban asisten (teks polos dari server) dengan struktur yang mudah dibaca: paragraf, daftar
// bernomor (nomornya dipertahankan persis seperti di dokumen), daftar butir, sub-butir huruf (a., b.), tautan,
// dan nomor sumber [1] sebagai tombol kecil yang menyorot sumbernya. Tidak memakai HTML dari server, jadi
// aman dari injeksi markup.

type Item = { marker: string; text: string; sub: { marker: string; text: string }[] };
type Block = { kind: "p"; lines: string[] } | { kind: "ol" | "ul"; items: Item[] };

const ORDERED = /^(\d{1,3})[.)]\s+(.*)$/;
const BULLET = /^[-*•]\s+(.*)$/;
const LETTER = /^([a-z])[.)]\s+(.*)$/;

// Sama dengan _normalize di backend (app/api/chat.py). Jawaban final sudah dirapikan server, tetapi selama
// streaming teksnya masih mentah dari model: **tebal** dan sitasi gaya 【4】 atau 【4†sumber】.
export function tidy(text: string): string {
  return text.replace(/\s*【(\d+)(?:†[^】]*)?】/g, " [$1]").replace(/\*\*/g, "");
}

export function parseBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  let current: Block | null = null;
  const close = () => {
    if (current) blocks.push(current);
    current = null;
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) {
      close();
      continue;
    }
    const ordered = ORDERED.exec(line);
    const bullet = BULLET.exec(line);
    const letter = LETTER.exec(line);
    const list = current as Block | null;
    if (ordered || bullet) {
      const kind = ordered ? "ol" : "ul";
      const item: Item = { marker: ordered ? ordered[1] : "", text: (ordered ? ordered[2] : bullet![1]).trim(), sub: [] };
      // Butir "-" di bawah daftar bernomor = sub-butir (gaya Gemini menulis rincian syarat).
      if (bullet && list?.kind === "ol" && /^\s+/.test(raw)) {
        list.items[list.items.length - 1].sub.push({ marker: "", text: item.text });
      } else if (list?.kind === kind) {
        list.items.push(item);
      } else {
        close();
        current = { kind, items: [item] };
      }
    } else if (letter && list && list.kind !== "p") {
      list.items[list.items.length - 1].sub.push({ marker: letter[1], text: letter[2].trim() });
    } else if (list && list.kind !== "p" && /^\s+/.test(raw)) {
      // Baris lanjutan yang menjorok: bagian dari butir terakhir.
      const last = list.items[list.items.length - 1];
      if (last.sub.length) last.sub[last.sub.length - 1].text += ` ${line}`;
      else last.text += ` ${line}`;
    } else if (list?.kind === "p") {
      list.lines.push(line);
    } else {
      close();
      current = { kind: "p", lines: [line] };
    }
  }
  close();
  return blocks;
}

const INLINE = /(\[\d{1,2}\])|(https?:\/\/[^\s<>"')\]]+[^\s<>"')\].,;:!?])/g;

type Props = {
  text: string;
  /** Nomor sumber yang benar-benar ada di daftar sumber; nomor lain ditampilkan sebagai teks biasa. */
  sources?: number[];
  onCite?: (n: number) => void;
};

export default function AnswerText({ text, sources = [], onCite }: Props) {
  const inline = (s: string): ReactNode[] => {
    const out: ReactNode[] = [];
    let last = 0;
    for (const m of s.matchAll(INLINE)) {
      const at = m.index ?? 0;
      if (at > last) out.push(s.slice(last, at));
      if (m[1]) {
        const n = Number(m[1].slice(1, -1));
        out.push(
          sources.includes(n) ? (
            <button
              key={`c${at}`}
              type="button"
              onClick={() => onCite?.(n)}
              title={`Lihat sumber [${n}]`}
              className="mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px items-center justify-center rounded-md bg-red-50 px-1 align-middle text-[10px] font-semibold text-red-700 ring-1 ring-red-200 transition hover:bg-red-100"
            >
              {n}
            </button>
          ) : (
            <Fragment key={`c${at}`}>{m[1]}</Fragment>
          ),
        );
      } else {
        out.push(
          <a key={`u${at}`} href={m[2]} target="_blank" rel="noreferrer" className="break-all text-red-700 underline underline-offset-2 hover:text-red-800">
            {m[2]}
          </a>,
        );
      }
      last = at + m[0].length;
    }
    if (last < s.length) out.push(s.slice(last));
    return out;
  };

  return (
    <div className="space-y-2.5 leading-relaxed">
      {parseBlocks(tidy(text)).map((b, i) => {
        if (b.kind === "p") {
          return (
            <p key={i}>
              {b.lines.map((l, j) => (
                <Fragment key={j}>
                  {j > 0 && <br />}
                  {inline(l)}
                </Fragment>
              ))}
            </p>
          );
        }
        const List = b.kind === "ol" ? "ol" : "ul";
        return (
          <List key={i} className={`space-y-1.5 pl-6 ${b.kind === "ol" ? "list-decimal" : "list-disc"} marker:text-gray-400`}>
            {b.items.map((it, j) => (
              <li key={j} value={b.kind === "ol" ? Number(it.marker) : undefined} className="pl-1">
                {inline(it.text)}
                {it.sub.length > 0 && (
                  <ul className="mt-1 space-y-1 pl-1">
                    {it.sub.map((s, k) => (
                      <li key={k} className="flex gap-2">
                        <span className="shrink-0 text-gray-400">{s.marker ? `${s.marker}.` : "–"}</span>
                        <span>{inline(s.text)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
