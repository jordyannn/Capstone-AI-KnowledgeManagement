"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { completeTour, resetTour, User } from "@/lib/auth";
import { STAFF_STEPS, STUDENT_STEPS, TourStep } from "./tourSteps";

export type TourMode = "tour" | "icon" | "hidden";

type TourContextValue = {
  mode: TourMode;
  stepIndex: number;
  steps: TourStep[];
  currentStep: TourStep | null;
  next: () => void;
  prev: () => void;
  skip: () => void;
  minimize: () => void;
  restartTour: () => void;
  closeBot: () => void;
  openFromMenu: () => void;
};

const TourContext = createContext<TourContextValue | null>(null);

const SESSION_KEY = "siai-tour-step";
const HIDDEN_KEY = "siai-bot-hidden";
const STAFF_ROLES = ["admin", "staf"];

export function useTour(): TourContextValue {
  const ctx = useContext(TourContext);
  if (!ctx) throw new Error("useTour must be used inside TourProvider");
  return ctx;
}

export function TourProvider({ user, children }: { user: User; children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const staff = STAFF_ROLES.includes(user.role.code);
  const steps = useMemo(() => (staff ? STAFF_STEPS : STUDENT_STEPS), [staff]);

  const [mode, setMode] = useState<TourMode>("hidden");
  const [stepIndex, setStepIndex] = useState(0);
  const initialized = useRef(false);

  // Determine initial mode once per mount
  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;

    try {
      const savedStep = sessionStorage.getItem(SESSION_KEY);
      if (savedStep !== null) {
        const parsed = Number.parseInt(savedStep, 10);
        if (!Number.isNaN(parsed) && parsed >= 0 && parsed < steps.length) {
          setStepIndex(parsed);
          setMode("tour");
          return;
        }
      }
      if (user.tour_done === false) {
        sessionStorage.setItem(SESSION_KEY, "0");
        setStepIndex(0);
        setMode("tour");
        return;
      }
      if (localStorage.getItem(HIDDEN_KEY) === "1") {
        setMode("hidden");
        return;
      }
    } catch {
      // Storage unavailable: fail safely to icon mode
    }
    setMode("icon");
  }, [user.tour_done, steps.length]);

  const currentStep = mode === "tour" ? (steps[stepIndex] ?? null) : null;

  // Cross-page navigation when step requires another route
  useEffect(() => {
    if (mode !== "tour" || !currentStep?.route) return;
    if (currentStep.route !== pathname) {
      router.push(currentStep.route);
    }
  }, [mode, currentStep, pathname, router]);

  const finishTour = useCallback(() => {
    try {
      sessionStorage.removeItem(SESSION_KEY);
    } catch {
      // ignore
    }
    setMode("icon");
    completeTour().catch(() => {});
  }, []);

  const next = useCallback(() => {
    if (stepIndex >= steps.length - 1) {
      finishTour();
      return;
    }
    const targetIdx = stepIndex + 1;
    try {
      sessionStorage.setItem(SESSION_KEY, String(targetIdx));
    } catch {
      // ignore
    }
    setStepIndex(targetIdx);
  }, [stepIndex, steps.length, finishTour]);

  const prev = useCallback(() => {
    const targetIdx = Math.max(0, stepIndex - 1);
    try {
      sessionStorage.setItem(SESSION_KEY, String(targetIdx));
    } catch {
      // ignore
    }
    setStepIndex(targetIdx);
  }, [stepIndex]);

  const minimize = useCallback(() => {
    try {
      sessionStorage.removeItem(SESSION_KEY);
    } catch {
      // ignore
    }
    setMode("icon");
    // Minimizing after first-time prompt marks tour as seen so it doesn't pop up on every reload
    if (user.tour_done === false) {
      completeTour().catch(() => {});
    }
  }, [user.tour_done]);

  const closeBot = useCallback(() => {
    try {
      sessionStorage.removeItem(SESSION_KEY);
      localStorage.setItem(HIDDEN_KEY, "1");
    } catch {
      // ignore
    }
    setMode("hidden");
    completeTour().catch(() => {});
  }, []);

  const restartTour = useCallback(() => {
    try {
      localStorage.removeItem(HIDDEN_KEY);
      sessionStorage.setItem(SESSION_KEY, "0");
    } catch {
      // ignore
    }
    setStepIndex(0);
    setMode("tour");
    resetTour().catch(() => {});
    if (pathname !== "/") {
      router.push("/");
    }
  }, [pathname, router]);

  const openFromMenu = useCallback(() => {
    restartTour();
  }, [restartTour]);

  const value = useMemo<TourContextValue>(
    () => ({
      mode,
      stepIndex,
      steps,
      currentStep,
      next,
      prev,
      skip: finishTour,
      minimize,
      restartTour,
      closeBot,
      openFromMenu,
    }),
    [mode, stepIndex, steps, currentStep, next, prev, finishTour, minimize, restartTour, closeBot, openFromMenu]
  );

  return <TourContext.Provider value={value}>{children}</TourContext.Provider>;
}
