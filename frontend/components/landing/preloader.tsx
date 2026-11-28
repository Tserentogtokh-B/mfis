"use client";

import { AnimatePresence, motion } from "motion/react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { EASE_OUT } from "@/components/landing/motion-primitives";
import { useReducedMotion } from "@/lib/use-reduced-motion";

const MIN_MS = 1100;
const MAX_MS = 2600;

/**
 * Opening curtain: a larch draws itself and "grows" while the hero photo loads, then the
 * curtain lifts. Calls `onDone` once (at once under reduced motion). A CSS fallback hides the
 * curtain after a few seconds even if scripts stall.
 */
export function Preloader({ src, onDone }: { src: string; onDone: () => void }) {
  const t = useTranslations("landing");
  const reduced = useReducedMotion();
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    if (reduced) {
      onDone();
      return;
    }
    const started = performance.now();
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      const wait = Math.max(0, MIN_MS - (performance.now() - started));
      window.setTimeout(() => {
        setVisible(false);
        onDone();
      }, wait);
    };
    const img = new Image();
    img.onload = finish;
    img.onerror = finish;
    img.src = src;
    if (img.complete) finish();
    const cap = window.setTimeout(finish, MAX_MS);
    return () => window.clearTimeout(cap);
  }, [reduced, src, onDone]);

  return (
    <AnimatePresence>
      {visible && !reduced && (
        <motion.div
          key="preloader"
          className="preloader fixed inset-0 z-[100] grid place-items-center bg-[#0b1f16] text-emerald-50"
          exit={{ clipPath: "inset(0 0 100% 0)" }}
          initial={{ clipPath: "inset(0 0 0% 0)" }}
          transition={{ duration: 0.95, ease: [0.76, 0, 0.24, 1] }}
          role="status"
          aria-live="polite"
        >
          <div className="flex flex-col items-center gap-5">
            <svg viewBox="0 0 64 80" className="h-24 w-20" aria-hidden="true">
              <motion.path
                d="M32 6 18 26h7L13 42h10l-7 12h17v14h-2v4h6v-4h-2V54h17l-7-12h10L39 26h7L32 6Z"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinejoin="round"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 1.2, ease: "easeInOut" }}
              />
              <motion.path
                d="M32 6 18 26h7L13 42h10l-7 12h17v14h-2v4h6v-4h-2V54h17l-7-12h10L39 26h7L32 6Z"
                fill="#4ade80"
                initial={{ opacity: 0, scale: 0.6 }}
                animate={{ opacity: 0.9, scale: 1 }}
                style={{ originY: 1, originX: 0.5 }}
                transition={{ duration: 0.9, ease: EASE_OUT, delay: 0.6 }}
              />
            </svg>
            <p className="font-display text-2xl tracking-wide">MFIS</p>
            <p className="text-xs tracking-[0.3em] text-emerald-200/80 uppercase">{t("loading")}</p>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
