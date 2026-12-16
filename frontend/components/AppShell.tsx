"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ReactNode, useState } from "react";
import { IconChat, IconHome, IconInbox, IconLifebuoy, IconLogout, IconMenu, IconShield, IconSparkle } from "@/components/Icons";
import { logout, User } from "@/lib/auth";

type Props = {
  user: User;
  active: "home" | "chat" | "bantuan" | "admin" | "audit";
  /** Isi tambahan di bawah menu, mis. daftar riwayat percakapan. Menerima fungsi penutup drawer ponsel. */
  sidebarExtra?: (close: () => void) => ReactNode;
  children: ReactNode;
};

const STAFF_ROLES = ["admin", "staf"];
export const isStaff = (user: User) => STAFF_ROLES.includes(user.role.code);

function navFor(user: User) {
  const nav = [
    { key: "home", href: "/", label: "Beranda", icon: IconHome },
    { key: "chat", href: "/chat", label: "Chat Asisten", icon: IconChat },
    { key: "bantuan", href: "/bantuan", label: "Bantuan Staf", icon: IconLifebuoy },
  ];
  // Staf melayani antrean; menu "Bantuan Staf" (permintaan milik sendiri) tidak relevan bagi mereka.
  return isStaff(user)
    ? [
        ...nav.slice(0, 2),
        { key: "admin", href: "/admin", label: "Antrean Bantuan", icon: IconInbox },
        { key: "audit", href: "/admin/audit", label: "Log Audit", icon: IconShield },
      ]
    : nav;
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
}

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div aria-hidden className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-red-600 to-red-800 text-white shadow-sm">
        <IconSparkle size={18} />
      </div>
      <div className="min-w-0 leading-tight">
        <div className="truncate text-sm font-semibold text-gray-900">Asisten Akademik</div>
        {!compact && <div className="truncate text-[11px] text-gray-500">S1 Sistem Informasi · Tel-U Jakarta</div>}
      </div>
    </div>
  );
}

/**
 * Kerangka halaman: sidebar tetap di layar lebar (md ke atas), dan bilah atas + menu geser di ponsel
 * (NFR kegunaan: dapat dipakai di lebar 360 px tanpa gulir horizontal).
 */
export default function AppShell({ user, active, sidebarExtra, children }: Props) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);

  const sidebar = (
    <div className="flex h-full flex-col justify-between gap-4">
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto">
        <Brand />
        <nav className="space-y-0.5 text-sm" aria-label="Menu utama">
          {navFor(user).map((n) => {
            const Icon = n.icon;
            const current = active === n.key;
            return (
              <Link
                key={n.key}
                href={n.href}
                onClick={close}
                aria-current={current ? "page" : undefined}
                className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 transition ${
                  current ? "bg-red-50 font-medium text-red-800" : "text-gray-600 hover:bg-gray-100 hover:text-gray-900"
                }`}
              >
                <Icon size={18} className={current ? "text-red-700" : "text-gray-400"} />
                {n.label}
              </Link>
            );
          })}
        </nav>
        {sidebarExtra?.(close)}
      </div>
      <div className="flex items-center gap-2.5 border-t border-gray-100 pt-3">
        <div aria-hidden className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gray-100 text-xs font-semibold text-gray-600">
          {initials(user.full_name)}
        </div>
        <div className="min-w-0 flex-1 text-sm leading-tight">
          <div className="truncate font-medium text-gray-900">{user.full_name}</div>
          <div className="truncate text-xs text-gray-500">{user.role.name}</div>
        </div>
        <button
          onClick={async () => { await logout(); router.replace("/login"); }}
          title="Keluar"
          aria-label="Keluar"
          className="rounded-lg p-2 text-gray-400 transition hover:bg-gray-100 hover:text-red-700"
        >
          <IconLogout size={18} />
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex h-dvh overflow-hidden bg-gray-50">
      <aside className="hidden w-64 shrink-0 border-r border-gray-200 bg-white p-4 md:block">{sidebar}</aside>

      {open && (
        <div className="fixed inset-0 z-40 md:hidden">
          <button aria-label="Tutup menu" className="absolute inset-0 bg-black/30 backdrop-blur-[1px]" onClick={close} />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] bg-white p-4 shadow-xl">{sidebar}</aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-3 border-b border-gray-200 bg-white px-3 py-2 md:hidden">
          <button
            aria-label="Buka menu"
            onClick={() => setOpen(true)}
            className="rounded-lg border border-gray-200 p-1.5 text-gray-600"
          >
            <IconMenu size={18} />
          </button>
          <Brand compact />
        </div>
        {children}
      </div>
    </div>
  );
}
