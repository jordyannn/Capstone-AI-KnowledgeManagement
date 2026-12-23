"use client";

import Link from "next/link";
import { PointerEvent, useEffect, useRef, useState } from "react";
import { ArrowRightIcon, ChevronLeftIcon, ChevronRightIcon } from "@/components/HomeIcons";

type Slide = {
  image: string;
  alt: string;
  title: string;
  description: string;
  ctaLabel: string;
  ctaHref: string;
};

const SLIDES: Slide[] = [
  {
    image: "/beranda/slide-1.webp",
    alt: "Ilustrasi asisten akademik SIAI",
    title: "Kenalan dengan SIAI",
    description:
      "Asisten yang menjawab pertanyaan akademik dari dokumen resmi kampus, lengkap dengan sumbernya.",
    ctaLabel: "Mulai bertanya",
    ctaHref: "/chat",
  },
  {
    image: "/beranda/slide-2.webp",
    alt: "Ilustrasi jawaban disertai sumber dokumen",
    title: "Jawaban disertai sumber",
    description:
      "Setiap jawaban menunjuk halaman dokumen asal, jadi bisa dicek sendiri.",
    ctaLabel: "Coba sekarang",
    ctaHref: "/chat",
  },
  {
    image: "/beranda/slide-3.webp",
    alt: "Ilustrasi bantuan staf kampus",
    title: "Tidak terjawab? Ada staf",
    description:
      "Kalau SIAI belum yakin, pertanyaan bisa diteruskan ke staf lewat livechat atau tiket.",
    ctaLabel: "Lihat Bantuan Staf",
    ctaHref: "/bantuan",
  },
];

export default function HeroCarousel() {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const dragStartX = useRef<number | null>(null);

  const next = () => setIndex((i) => (i + 1) % SLIDES.length);
  const prev = () => setIndex((i) => (i - 1 + SLIDES.length) % SLIDES.length);

  useEffect(() => {
    if (paused) return;
    const timer = setInterval(() => {
      setIndex((i) => (i + 1) % SLIDES.length);
    }, 6000);
    return () => clearInterval(timer);
  }, [paused]);

  function onPointerDown(e: PointerEvent<HTMLElement>) {
    dragStartX.current = e.clientX;
  }

  function onPointerUp(e: PointerEvent<HTMLElement>) {
    if (dragStartX.current === null) return;
    const diff = e.clientX - dragStartX.current;
    dragStartX.current = null;
    if (Math.abs(diff) < 40) return;
    if (diff < 0) next();
    else prev();
  }

  const slide = SLIDES[index];

  return (
    <section
      data-tour="carousel"
      aria-roledescription="carousel"
      aria-label="Informasi SIAI"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocusCapture={() => setPaused(true)}
      onBlurCapture={() => setPaused(false)}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") next();
        if (e.key === "ArrowLeft") prev();
      }}
      onPointerDown={onPointerDown}
      onPointerUp={onPointerUp}
      tabIndex={0}
      className="relative overflow-hidden rounded-2xl border border-zinc-200/80 bg-white focus:outline-none focus-visible:ring-2 focus-visible:ring-[#e11d2e]"
    >
      <div
        key={index}
        className="animate-fade-slide grid grid-cols-1 items-center md:grid-cols-12"
      >
        <div className="order-2 flex flex-col items-start justify-center p-6 md:order-1 md:col-span-6 md:p-10">
          <h2 className="text-2xl font-bold tracking-tight text-zinc-900 md:text-3xl">
            {slide.title}
          </h2>
          <p className="mt-3 max-w-md text-sm leading-relaxed text-zinc-600 md:text-base">
            {slide.description}
          </p>
          <Link
            href={slide.ctaHref}
            className="mt-6 inline-flex items-center gap-2 rounded-xl bg-[#e11d2e] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#be1222]"
          >
            <span>{slide.ctaLabel}</span>
            <ArrowRightIcon className="h-4 w-4" />
          </Link>
        </div>

        <div className="order-1 aspect-[16/9] w-full overflow-hidden bg-white md:order-2 md:col-span-6">
          <img
            src={slide.image}
            alt={slide.alt}
            className="h-full w-full object-cover select-none"
            draggable={false}
          />
        </div>
      </div>

      {/* Navigasi bawah: titik slide + panah */}
      <div className="flex items-center justify-between border-t border-zinc-100 px-6 py-3 md:px-10">
        <div className="flex items-center gap-2" role="tablist" aria-label="Pilih slide">
          {SLIDES.map((s, i) => (
            <button
              key={s.title}
              type="button"
              role="tab"
              aria-selected={i === index}
              aria-label={`Slide ${i + 1}: ${s.title}`}
              onClick={() => setIndex(i)}
              className={`h-2 rounded-full transition-all ${
                i === index ? "w-6 bg-[#e11d2e]" : "w-2 bg-zinc-200 hover:bg-zinc-300"
              }`}
            />
          ))}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={prev}
            aria-label="Slide sebelumnya"
            className="flex min-h-[40px] min-w-[40px] items-center justify-center rounded-lg border border-zinc-200 p-2 text-zinc-600 transition-colors hover:bg-zinc-50 hover:text-zinc-900"
          >
            <ChevronLeftIcon className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={next}
            aria-label="Slide berikutnya"
            className="flex min-h-[40px] min-w-[40px] items-center justify-center rounded-lg border border-zinc-200 p-2 text-zinc-600 transition-colors hover:bg-zinc-50 hover:text-zinc-900"
          >
            <ChevronRightIcon className="h-4 w-4" />
          </button>
        </div>
      </div>
    </section>
  );
}
