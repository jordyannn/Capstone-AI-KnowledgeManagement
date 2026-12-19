"use client";

import { FormEvent, KeyboardEvent, ReactNode, useEffect, useId, useState } from "react";

// Saran dari server (backend app/suggest.py): pertanyaan contoh yang sudah diuji terjawab, atau topik
// (judul dokumen/bagian) dari basis pengetahuan. `text` yang dikirim, `label` yang ditampilkan.
export type Suggestion = { text: string; label: string; kind: "pertanyaan" | "topik"; source?: string | null };

const DEBOUNCE_MS = 200;
const MIN_CHARS = 2;

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (question: string) => void;
  // Selagi menunggu jawaban, saran yang dipilih hanya mengisi kotak (tidak langsung dikirim).
  busy?: boolean;
  placement?: "above" | "below";
  placeholder?: string;
  ariaLabel?: string;
  buttonLabel: ReactNode;
  // Nama tombol untuk pembaca layar bila labelnya berupa ikon.
  buttonAriaLabel?: string;
  className?: string;
  inputClassName: string;
  buttonClassName: string;
};

// Kotak tanya dengan saran selagi mengetik (pola combobox ARIA: ↑/↓ memilih, Enter mengirim, Esc menutup).
// Tujuannya mahasiswa memakai kalimat yang dikenali sistem sebelum mengirim. Bila tidak ada saran yang cocok,
// kotak ini diam saja: tidak ada saran bukan berarti tidak ada jawaban.
export default function QuestionBox({
  value,
  onChange,
  onSubmit,
  busy = false,
  placement = "below",
  placeholder,
  ariaLabel,
  buttonLabel,
  buttonAriaLabel,
  className,
  inputClassName,
  buttonClassName,
}: Props) {
  const listId = useId();
  const [items, setItems] = useState<Suggestion[]>([]);
  const [active, setActive] = useState(-1);
  const [focused, setFocused] = useState(false);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (value.trim().length < MIN_CHARS) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      // POST supaya teks yang sedang diketik tidak tercatat di log akses server.
      fetch("/api/chat/suggest", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q: value.slice(0, 300), limit: 6 }),
        signal: controller.signal,
      })
        .then((r) => (r.ok ? r.json() : []))
        .then((list: Suggestion[]) => {
          setItems(list);
          setActive(-1);
        })
        .catch(() => {}); // saran hanya pelengkap; gagal dimuat tidak mengganggu bertanya
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [value]);

  const open = focused && !dismissed && items.length > 0 && value.trim().length >= MIN_CHARS;

  function pick(s: Suggestion) {
    setItems([]);
    setActive(-1);
    setDismissed(true);
    if (busy) onChange(s.text);
    else onSubmit(s.text);
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "ArrowDown" && items.length > 0 && value.trim().length >= MIN_CHARS) {
      e.preventDefault();
      setDismissed(false);
      setActive((a) => (a + 1) % items.length);
    } else if (e.key === "ArrowUp" && open) {
      e.preventDefault();
      setActive((a) => (a <= 0 ? items.length - 1 : a - 1));
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setDismissed(true);
      setActive(-1);
    } else if (e.key === "Enter" && open && active >= 0) {
      e.preventDefault();
      pick(items[active]);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    // Server menolak pertanyaan di bawah 2 karakter; jangan dikirim supaya tidak muncul sebagai pesan gagal.
    if (value.trim().length < MIN_CHARS) return;
    setDismissed(true);
    onSubmit(value);
  }

  return (
    <form onSubmit={submit} className={className}>
      <div className="relative flex gap-2">
        <input
          value={value}
          onChange={(e) => {
            onChange(e.target.value);
            setDismissed(false);
          }}
          onKeyDown={onKeyDown}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
          aria-label={ariaLabel}
          placeholder={placeholder}
          maxLength={1000}
          autoComplete="off"
          className={inputClassName}
        />
        <button disabled={busy} className={buttonClassName} aria-label={buttonAriaLabel}>
          {buttonLabel}
        </button>
        {open && (
          <div
            className={`absolute left-0 right-0 z-20 overflow-hidden rounded-lg border border-gray-200 bg-white text-left text-gray-900 shadow-lg ${
              placement === "above" ? "bottom-full mb-1" : "top-full mt-1"
            }`}
          >
            <p className="border-b border-gray-100 px-3 py-1.5 text-[11px] text-gray-500">
              Saran pertanyaan yang dikenali sistem
              <span className="hidden sm:inline"> · ↑↓ pilih · Enter kirim · Esc tutup</span>
            </p>
            <ul id={listId} role="listbox" aria-label="Saran pertanyaan" className="max-h-72 overflow-y-auto py-1">
              {items.map((s, i) => (
                <li
                  key={s.text}
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  onMouseDown={(e) => e.preventDefault()} // jangan sampai kotak kehilangan fokus sebelum klik
                  onClick={() => pick(s)}
                  onMouseEnter={() => setActive(i)}
                  className={`flex cursor-pointer items-start gap-2 px-3 py-2 text-sm ${i === active ? "bg-red-50" : ""}`}
                >
                  <span
                    className={`mt-0.5 shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                      s.kind === "pertanyaan" ? "bg-gray-100 text-gray-600" : "bg-amber-50 text-amber-800"
                    }`}
                  >
                    {s.kind === "pertanyaan" ? "Pertanyaan" : "Topik"}
                  </span>
                  <span className="min-w-0">
                    <span className="block">{s.label}</span>
                    {s.source && <span className="block truncate text-xs text-gray-500">{s.source}</span>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </form>
  );
}
