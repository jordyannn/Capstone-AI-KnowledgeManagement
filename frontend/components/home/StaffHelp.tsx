"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRightIcon } from "@/components/HomeIcons";

export default function StaffHelp() {
  const [online, setOnline] = useState<boolean | null>(null);

  useEffect(() => {
    fetch("/api/support/status", { credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data && typeof data.staff_online === "boolean") {
          setOnline(data.staff_online);
        }
      })
      .catch(() => setOnline(null));
  }, []);

  return (
    <section className="rounded-2xl border border-zinc-200/80 bg-white p-6 md:p-8">
      <div className="flex flex-col justify-between gap-6 md:flex-row md:items-start">
        <div className="max-w-2xl space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-lg font-bold tracking-tight text-zinc-900 md:text-xl">
              Butuh bantuan staf?
            </h2>
            {online !== null && (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-600">
                <span
                  className={`h-2 w-2 rounded-full ${
                    online ? "bg-emerald-500" : "bg-zinc-400"
                  }`}
                />
                {online ? "Staf online sekarang" : "Staf sedang offline"}
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <h3 className="text-sm font-semibold text-zinc-900">Livechat</h3>
              <p className="mt-1 text-sm leading-relaxed text-zinc-600">
                Saat ada staf yang online, pesan Anda langsung membuka sesi percakapan real-time.
              </p>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-zinc-900">Tiket</h3>
              <p className="mt-1 text-sm leading-relaxed text-zinc-600">
                Saat staf sedang offline, pesan masuk ke antrean dan dibalas pada jam kerja.
              </p>
            </div>
          </div>
        </div>

        <Link
          href="/bantuan"
          className="inline-flex shrink-0 items-center gap-2 self-start rounded-xl border border-zinc-200 bg-white px-4 py-2.5 text-sm font-semibold text-zinc-900 transition-colors hover:bg-zinc-50"
        >
          <span>Buka Bantuan Staf</span>
          <ArrowRightIcon className="h-4 w-4" />
        </Link>
      </div>
    </section>
  );
}
