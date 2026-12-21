"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import AppShell, { isStaff } from "@/components/AppShell";
import StaffDashboard from "@/components/StaffDashboard";
import AskGuide from "@/components/home/AskGuide";
import HeroCarousel from "@/components/home/HeroCarousel";
import QuickAsk from "@/components/home/QuickAsk";
import ShortcutGrid from "@/components/home/ShortcutGrid";
import StaffHelp from "@/components/home/StaffHelp";
import { fetchMe, User } from "@/lib/auth";

export default function HomePage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchMe()
      .then((me) => (me ? setUser(me) : router.replace("/login")))
      .catch(() => setError("Gagal memuat sesi. Muat ulang halaman."));
  }, [router]);

  if (error) return <p className="p-8 text-sm text-red-700">{error}</p>;
  if (!user) return <p className="p-8 text-sm text-zinc-500">Memuat...</p>;

  const firstName = user.full_name.trim().split(/\s+/)[0] || user.full_name;
  const staff = isStaff(user);

  return (
    <AppShell user={user} active="home">
      <main className="flex-1 overflow-y-auto px-4 py-6 md:px-10 md:py-10">
        <div className="mx-auto max-w-5xl space-y-8">
          <h1 className="text-2xl font-bold tracking-tight text-zinc-900 md:text-3xl">
            Halo, {firstName}.
          </h1>

          <HeroCarousel />
          <QuickAsk />
          <ShortcutGrid staff={staff} />
          <AskGuide />
          {!staff && <StaffHelp />}
          {staff && <StaffDashboard />}
        </div>
      </main>
    </AppShell>
  );
}
