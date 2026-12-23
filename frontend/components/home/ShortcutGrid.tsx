import Link from "next/link";
import { ReactNode } from "react";
import {
  BookIcon,
  ChatIcon,
  ClockIcon,
  HeadsetIcon,
  InboxIcon,
  ShieldCheckIcon,
} from "@/components/HomeIcons";

type Shortcut = {
  label: string;
  href: string;
  icon: ReactNode;
};

const STUDENT_SHORTCUTS: Shortcut[] = [
  {
    label: "Tanya SIAI",
    href: "/chat",
    icon: <ChatIcon className="h-5 w-5" />,
  },
  {
    label: "Riwayat",
    href: "/chat?riwayat=1",
    icon: <ClockIcon className="h-5 w-5" />,
  },
  {
    label: "Bantuan Staf",
    href: "/bantuan",
    icon: <HeadsetIcon className="h-5 w-5" />,
  },
  {
    label: "Panduan",
    href: "#panduan-siai",
    icon: <BookIcon className="h-5 w-5" />,
  },
];

const STAFF_SHORTCUTS: Shortcut[] = [
  {
    label: "Tanya SIAI",
    href: "/chat",
    icon: <ChatIcon className="h-5 w-5" />,
  },
  {
    label: "Antrean Bantuan",
    href: "/admin",
    icon: <InboxIcon className="h-5 w-5" />,
  },
  {
    label: "Log Audit",
    href: "/admin/audit",
    icon: <ShieldCheckIcon className="h-5 w-5" />,
  },
  {
    label: "Panduan",
    href: "#panduan-siai",
    icon: <BookIcon className="h-5 w-5" />,
  },
];

export default function ShortcutGrid({ staff }: { staff: boolean }) {
  const items = staff ? STAFF_SHORTCUTS : STUDENT_SHORTCUTS;

  return (
    <section data-tour="shortcuts" aria-label="Pintasan utama">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {items.map((item) => (
          <Link
            key={item.label}
            href={item.href}
            className="group flex flex-col items-start gap-3 rounded-xl border border-zinc-200/80 bg-white p-4 transition-colors hover:border-zinc-300 hover:bg-zinc-50/70"
          >
            <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-zinc-100 text-zinc-700 transition-colors group-hover:bg-[#e11d2e]/10 group-hover:text-[#e11d2e]">
              {item.icon}
            </span>
            <span className="text-sm font-semibold text-zinc-900">{item.label}</span>
          </Link>
        ))}
      </div>
    </section>
  );
}
