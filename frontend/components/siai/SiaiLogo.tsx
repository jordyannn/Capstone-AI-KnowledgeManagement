"use client";

import SiaiMascot from "./SiaiMascot";

type Props = {
  compact?: boolean;
};

/**
 * Lockup logo SIAI: maskot robot kepala statis + teks "SIAI".
 * Dipakai di sidebar kiri atas, bar atas mobile, dan halaman login.
 */
export default function SiaiLogo({ compact = false }: Props) {
  return (
    <div className="flex items-center gap-2.5">
      <div
        aria-hidden
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-zinc-200 bg-white shadow-sm"
      >
        <SiaiMascot size={30} pose="idle" animated={false} cropHead />
      </div>
      <div className="min-w-0 leading-tight">
        <div className="truncate text-sm font-bold tracking-tight text-zinc-900">SIAI</div>
        {!compact && (
          <div className="truncate text-[11px] text-zinc-500">
            S1 Sistem Informasi · Tel-U Jakarta
          </div>
        )}
      </div>
    </div>
  );
}
