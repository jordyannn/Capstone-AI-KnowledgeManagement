"use client";

import { usePathname } from "next/navigation";
import { PointerEvent, useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import SiaiMascot, { MascotPose } from "./SiaiMascot";
import { useTour } from "./TourProvider";

const POS_KEY = "siai-bot-pos";
const EDGE_MARGIN = 16;
const IDLE_SLEEP_MS = 30_000;
const MOBILE_BREAKPOINT = 640;

type BotPos = { side: "left" | "right"; y: number };
type Rect = { top: number; left: number; width: number; height: number };

function clamp(v: number, min: number, max: number) {
  return Math.max(min, Math.min(max, v));
}

function readSavedPos(): BotPos {
  try {
    const raw = localStorage.getItem(POS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<BotPos>;
      if ((parsed.side === "left" || parsed.side === "right") && typeof parsed.y === "number") {
        return { side: parsed.side, y: parsed.y };
      }
    }
  } catch {
    // ignore
  }
  return { side: "right", y: typeof window !== "undefined" ? window.innerHeight - 96 : 520 };
}

function savePos(pos: BotPos) {
  try {
    localStorage.setItem(POS_KEY, JSON.stringify(pos));
  } catch {
    // ignore
  }
}

export default function SiaiNavigator() {
  const { mode, stepIndex, steps, currentStep, next, prev, skip, minimize, restartTour, closeBot } = useTour();
  const pathname = usePathname();

  const [mounted, setMounted] = useState(false);
  const [vw, setVw] = useState(1280);
  const [vh, setVh] = useState(800);
  const isMobile = vw < MOBILE_BREAKPOINT;

  // Icon mode state
  const [botPos, setBotPos] = useState<BotPos>({ side: "right", y: 520 });
  const [dragXY, setDragXY] = useState<{ x: number; y: number } | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [sleeping, setSleeping] = useState(false);
  const [hopping, setHopping] = useState(false);
  const dragRef = useRef<{ pointerId: number; startX: number; startY: number; origX: number; origY: number; moved: boolean } | null>(null);
  const sleepTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Tour mode state
  const [targetRect, setTargetRect] = useState<Rect | null>(null);
  const [botFlyPos, setBotFlyPos] = useState<{ x: number; y: number }>({ x: 640, y: 320 });
  const [flyDir, setFlyDir] = useState<"left" | "right" | null>(null);
  const flyTargetRef = useRef<{ x: number; y: number }>({ x: 640, y: 320 });
  const flyCurrentRef = useRef<{ x: number; y: number }>({ x: 640, y: 320 });
  const nextBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setMounted(true);
    setVw(window.innerWidth);
    setVh(window.innerHeight);
    setBotPos(readSavedPos());
    const onResize = () => {
      setVw(window.innerWidth);
      setVh(window.innerHeight);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // Sleep timer in icon mode
  const wakeUp = useCallback(() => {
    setSleeping(false);
    if (sleepTimer.current) clearTimeout(sleepTimer.current);
    sleepTimer.current = setTimeout(() => setSleeping(true), IDLE_SLEEP_MS);
  }, []);

  useEffect(() => {
    if (mode !== "icon") return;
    wakeUp();
    window.addEventListener("pointermove", wakeUp, { passive: true });
    return () => {
      window.removeEventListener("pointermove", wakeUp);
      if (sleepTimer.current) clearTimeout(sleepTimer.current);
    };
  }, [mode, wakeUp]);

  // Resolve target element rect during tour mode (with short polling after route change)
  useEffect(() => {
    if (mode !== "tour" || !currentStep) {
      setTargetRect(null);
      return;
    }
    if (currentStep.route && currentStep.route !== pathname) {
      setTargetRect(null);
      return;
    }
    if (!currentStep.target) {
      setTargetRect(null);
      return;
    }

    let cancelled = false;
    let attempts = 0;
    let pollTimer: ReturnType<typeof setTimeout> | null = null;
    let resizeObs: ResizeObserver | null = null;
    let observedEl: Element | null = null;

    const measure = (el: Element) => {
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) {
        setTargetRect(null);
        return false;
      }
      setTargetRect({ top: r.top, left: r.left, width: r.width, height: r.height });
      return true;
    };

    const locate = () => {
      if (cancelled) return;
      const el = document.querySelector(currentStep.target!);
      if (el) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          if (r.top < 0 || r.bottom > window.innerHeight || r.left < 0 || r.right > window.innerWidth) {
            el.scrollIntoView({ behavior: "smooth", block: "center" });
          }
          observedEl = el;
          measure(el);
          resizeObs = new ResizeObserver(() => measure(el));
          resizeObs.observe(el);
          return;
        }
      }
      attempts += 1;
      if (attempts < 12) {
        pollTimer = setTimeout(locate, 200);
      } else {
        setTargetRect(null);
      }
    };

    locate();

    const onScrollOrResize = () => {
      if (observedEl) measure(observedEl);
    };
    window.addEventListener("scroll", onScrollOrResize, true);
    window.addEventListener("resize", onScrollOrResize);

    return () => {
      cancelled = true;
      if (pollTimer) clearTimeout(pollTimer);
      if (resizeObs) resizeObs.disconnect();
      window.removeEventListener("scroll", onScrollOrResize, true);
      window.removeEventListener("resize", onScrollOrResize);
    };
  }, [mode, currentStep, pathname]);

  // Keyboard shortcuts during tour
  useEffect(() => {
    if (mode !== "tour") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") minimize();
      else if (e.key === "ArrowRight") next();
      else if (e.key === "ArrowLeft") prev();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mode, minimize, next, prev]);

  // Move focus to primary button when step changes
  useEffect(() => {
    if (mode === "tour") {
      const t = setTimeout(() => nextBtnRef.current?.focus(), 120);
      return () => clearTimeout(t);
    }
  }, [mode, stepIndex]);

  // Compute desktop fly target position beside spotlight
  useEffect(() => {
    if (mode !== "tour" || isMobile) return;
    const botW = 84;
    const botH = 98;
    let tx = (vw - botW) / 2;
    let ty = vh / 2 - 48 - botH - 12;

    if (targetRect) {
      const spaceRight = vw - (targetRect.left + targetRect.width);
      const spaceLeft = targetRect.left;
      if (spaceRight >= 340) {
        tx = targetRect.left + targetRect.width + 18;
        ty = clamp(targetRect.top + targetRect.height / 2 - botH / 2, 24, vh - botH - 24);
      } else if (spaceLeft >= 340) {
        tx = targetRect.left - botW - 18;
        ty = clamp(targetRect.top + targetRect.height / 2 - botH / 2, 24, vh - botH - 24);
      } else if (targetRect.top + targetRect.height + 220 < vh) {
        tx = clamp(targetRect.left + 12, 20, vw - 360);
        ty = targetRect.top + targetRect.height + 16;
      } else {
        tx = clamp(targetRect.left + 12, 20, vw - 360);
        ty = clamp(targetRect.top - botH - 18, 20, vh - 220);
      }
    }

    flyTargetRef.current = { x: clamp(tx, 16, vw - botW - 16), y: clamp(ty, 16, vh - botH - 16) };
  }, [mode, isMobile, targetRect, vw, vh]);

  // Spring fly animation loop (critically damped, smooth)
  useEffect(() => {
    if (mode !== "tour" || isMobile) {
      setFlyDir(null);
      return;
    }
    let raf = 0;
    let lastTime = performance.now();

    const stepFrame = (now: number) => {
      const dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;
      const cur = flyCurrentRef.current;
      const tgt = flyTargetRef.current;
      const dx = tgt.x - cur.x;
      const dy = tgt.y - cur.y;
      const dist = Math.hypot(dx, dy);

      if (dist > 1) {
        const k = 1 - Math.exp(-9 * dt);
        cur.x += dx * k;
        cur.y += dy * k;
        setBotFlyPos({ x: cur.x, y: cur.y });
        setFlyDir(Math.abs(dx) > 10 ? (dx > 0 ? "right" : "left") : null);
      } else {
        cur.x = tgt.x;
        cur.y = tgt.y;
        setFlyDir(null);
      }
      raf = requestAnimationFrame(stepFrame);
    };
    raf = requestAnimationFrame(stepFrame);
    return () => cancelAnimationFrame(raf);
  }, [mode, isMobile]);

  if (!mounted || mode === "hidden") return null;

  // --- ICON MODE ---
  if (mode === "icon") {
    const iconSize = isMobile ? 48 : 56;
    const clampedY = clamp(botPos.y, EDGE_MARGIN, vh - iconSize - EDGE_MARGIN);
    const restingX = botPos.side === "left" ? EDGE_MARGIN : vw - iconSize - EDGE_MARGIN;
    const displayX = dragXY ? dragXY.x : restingX;
    const displayY = dragXY ? dragXY.y : clampedY;
    const onLeft = (dragXY ? dragXY.x + iconSize / 2 < vw / 2 : botPos.side === "left");

    const onPointerDown = (e: PointerEvent<HTMLButtonElement>) => {
      e.currentTarget.setPointerCapture(e.pointerId);
      setMenuOpen(false);
      wakeUp();
      dragRef.current = {
        pointerId: e.pointerId,
        startX: e.clientX,
        startY: e.clientY,
        origX: restingX,
        origY: clampedY,
        moved: false,
      };
    };

    const onPointerMove = (e: PointerEvent<HTMLButtonElement>) => {
      const d = dragRef.current;
      if (!d || d.pointerId !== e.pointerId) return;
      const dx = e.clientX - d.startX;
      const dy = e.clientY - d.startY;
      if (!d.moved && Math.hypot(dx, dy) > 6) d.moved = true;
      if (d.moved) {
        setDragXY({
          x: clamp(d.origX + dx, EDGE_MARGIN, vw - iconSize - EDGE_MARGIN),
          y: clamp(d.origY + dy, EDGE_MARGIN, vh - iconSize - EDGE_MARGIN),
        });
      }
    };

    const onPointerUp = (e: PointerEvent<HTMLButtonElement>) => {
      const d = dragRef.current;
      if (!d || d.pointerId !== e.pointerId) return;
      dragRef.current = null;

      if (d.moved) {
        const finalX = clamp(d.origX + (e.clientX - d.startX), EDGE_MARGIN, vw - iconSize - EDGE_MARGIN);
        const finalY = clamp(d.origY + (e.clientY - d.startY), EDGE_MARGIN, vh - iconSize - EDGE_MARGIN);
        const side: "left" | "right" = finalX + iconSize / 2 < vw / 2 ? "left" : "right";
        const nextPos = { side, y: finalY };
        setBotPos(nextPos);
        savePos(nextPos);
        setDragXY(null);
      } else {
        setDragXY(null);
        setHopping(true);
        setTimeout(() => setHopping(false), 900);
        setMenuOpen((o) => !o);
      }
    };

    const pose: MascotPose = hopping ? "happy" : sleeping ? "sleep" : "idle";

    return createPortal(
      <div
        className="fixed z-50"
        style={{
          left: displayX,
          top: displayY,
          transition: dragXY ? "none" : "left 240ms cubic-bezier(0.22, 1, 0.36, 1), top 240ms cubic-bezier(0.22, 1, 0.36, 1)",
        }}
      >
        {menuOpen && (
          <div
            role="menu"
            className={`absolute bottom-full mb-2 w-40 overflow-hidden rounded-xl border border-zinc-200 bg-white shadow-lg ${
              onLeft ? "left-0" : "right-0"
            }`}
          >
            <button
              role="menuitem"
              onClick={() => {
                setMenuOpen(false);
                restartTour();
              }}
              className="flex min-h-[44px] w-full items-center px-3.5 text-left text-sm font-medium text-zinc-800 hover:bg-zinc-50"
            >
              Ulangi tur
            </button>
            <button
              role="menuitem"
              onClick={() => {
                setMenuOpen(false);
                closeBot();
              }}
              className="flex min-h-[44px] w-full items-center border-t border-zinc-100 px-3.5 text-left text-sm text-zinc-600 hover:bg-zinc-50 hover:text-red-700"
            >
              Tutup bot
            </button>
          </div>
        )}
        <button
          type="button"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          aria-label="Buka menu panduan SIAI"
          title="Panduan SIAI (seret untuk memindahkan)"
          className="flex touch-none items-center justify-center rounded-full border border-zinc-200 bg-white shadow-md transition-shadow hover:shadow-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600"
          style={{ width: iconSize, height: iconSize }}
        >
          <SiaiMascot size={isMobile ? 36 : 42} pose={pose} animated />
        </button>
      </div>,
      document.body
    );
  }

  // --- TOUR MODE ---
  if (!currentStep) return null;

  const isFirst = stepIndex === 0;
  const isLast = stepIndex === steps.length - 1;

  // Adjust pointing pose toward the highlighted element on desktop
  let effectivePose: MascotPose = currentStep.pose;
  if (!isMobile && targetRect && (currentStep.pose === "point-left" || currentStep.pose === "point-right")) {
    const targetCenterX = targetRect.left + targetRect.width / 2;
    effectivePose = targetCenterX < botFlyPos.x + 42 ? "point-left" : "point-right";
  }

  const controls = (
    <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
      <button
        type="button"
        onClick={skip}
        className="min-h-[40px] px-1 text-xs font-medium text-zinc-500 hover:text-zinc-900"
      >
        Lewati
      </button>
      <div className="flex items-center gap-2">
        {!isFirst && (
          <button
            type="button"
            onClick={prev}
            className="min-h-[40px] rounded-lg border border-zinc-200 px-3 text-xs font-medium text-zinc-700 hover:bg-zinc-50"
          >
            Kembali
          </button>
        )}
        <button
          ref={nextBtnRef}
          type="button"
          onClick={next}
          className="min-h-[40px] rounded-lg bg-[#e11d2e] px-3.5 text-xs font-semibold text-white hover:bg-[#be1222]"
        >
          {isLast ? "Selesai" : "Lanjut"}
        </button>
      </div>
    </div>
  );

  // Desktop speech card position beside the flying bot
  const cardW = 300;
  let cardLeft = (vw - cardW) / 2;
  let cardTop = vh / 2 - 48;
  if (!isMobile && targetRect) {
    const botCenterX = botFlyPos.x + 42;
    const placeCardRight = botCenterX + 42 + 12 + cardW < vw - 16;
    cardLeft = placeCardRight ? botFlyPos.x + 96 : botFlyPos.x - cardW - 12;
    cardLeft = clamp(cardLeft, 16, vw - cardW - 16);
    cardTop = clamp(botFlyPos.y, 16, vh - 210);
  }

  return createPortal(
    <div className="fixed inset-0 z-50" aria-live="polite">
      {/* Backdrop: either spotlight cutout or full subtle dim */}
      {targetRect ? (
        <div
          aria-hidden
          className="pointer-events-none fixed rounded-xl transition-all duration-200"
          style={{
            top: Math.max(4, targetRect.top - 6),
            left: Math.max(4, targetRect.left - 6),
            width: targetRect.width + 12,
            height: targetRect.height + 12,
            boxShadow: "0 0 0 9999px rgba(9, 9, 11, 0.48), 0 0 0 2px #e11d2e",
          }}
        />
      ) : (
        <div aria-hidden className="fixed inset-0 bg-zinc-950/45" />
      )}

      {/* Click blocker on dim area so user interacts intentionally */}
      <button
        type="button"
        aria-label="Perkecil panduan"
        onClick={minimize}
        className="fixed inset-0 cursor-default bg-transparent"
      />

      {isMobile ? (
        /* Mobile bottom sheet with bot perched cleanly above */
        <div className="fixed inset-x-0 bottom-0 z-10">
          <div className="pointer-events-none flex justify-center -mb-3">
            <div className="rounded-full border border-zinc-200 bg-white p-1.5 shadow-md">
              <SiaiMascot size={48} pose={effectivePose} animated />
            </div>
          </div>
          <div
            role="dialog"
            aria-modal="true"
            aria-label={currentStep.title}
            className="rounded-t-2xl border-t border-zinc-200 bg-white px-4 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-5 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-[11px] font-medium text-zinc-400 tabular-nums">
                  {stepIndex + 1} / {steps.length}
                </p>
                <h2 className="mt-0.5 text-base font-bold text-zinc-900">{currentStep.title}</h2>
              </div>
              <button
                type="button"
                onClick={minimize}
                aria-label="Perkecil panduan"
                className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg text-zinc-500 hover:bg-zinc-100"
              >
                <span aria-hidden className="text-lg leading-none">−</span>
              </button>
            </div>
            <p className="mt-1.5 text-sm leading-relaxed text-zinc-600">{currentStep.body}</p>
            {controls}
          </div>
        </div>
      ) : (
        /* Desktop flying bot + anchored speech card */
        <>
          <div
            aria-hidden
            className="pointer-events-none fixed z-10"
            style={{ left: botFlyPos.x, top: botFlyPos.y }}
          >
            <SiaiMascot size={84} pose={effectivePose} flying={flyDir} animated />
          </div>

          <div
            role="dialog"
            aria-modal="true"
            aria-label={currentStep.title}
            className="fixed z-10 rounded-2xl border border-zinc-200 bg-white p-4 shadow-xl"
            style={{ left: cardLeft, top: cardTop, width: cardW }}
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-[11px] font-medium text-zinc-400 tabular-nums">
                  {stepIndex + 1} / {steps.length}
                </p>
                <h2 className="mt-0.5 text-sm font-bold text-zinc-900">{currentStep.title}</h2>
              </div>
              <button
                type="button"
                onClick={minimize}
                aria-label="Perkecil panduan"
                title="Perkecil"
                className="flex h-8 w-8 items-center justify-center rounded-lg text-zinc-500 hover:bg-zinc-100"
              >
                <span aria-hidden className="text-base leading-none">−</span>
              </button>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-600">{currentStep.body}</p>
            {controls}
          </div>
        </>
      )}
    </div>,
    document.body
  );
}
