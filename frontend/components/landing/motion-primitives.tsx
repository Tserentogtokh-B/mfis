"use client";

import { motion, useInView } from "motion/react";
import { Fragment, useRef, type ReactNode } from "react";

import { useCountUp, useReducedMotion } from "@/lib/use-reduced-motion";
import { cn } from "@/lib/utils";

export const EASE_OUT = [0.16, 1, 0.3, 1] as const;

/**
 * Heading whose words rise out of a mask one after another when scrolled into view (the
 * line-reveal of editorial sites). `children` is plain text; `emphasis` words are set in
 * italics. Reduced motion shows the text at once.
 */
export function RevealText({
  text,
  emphasis = [],
  className,
  as: Tag = "h2",
  delay = 0,
}: {
  text: string;
  emphasis?: readonly string[];
  className?: string;
  as?: "h1" | "h2" | "h3" | "p";
  delay?: number;
}) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLElement>(null);
  const inView = useInView(ref, { once: true, margin: "0px 0px -12% 0px" });
  const words = text.split(/\s+/).filter(Boolean);
  return (
    <Tag ref={ref as never} className={className}>
      <span className="sr-only">{text}</span>
      <span aria-hidden="true">
        {words.map((word, i) => (
          <Fragment key={`${word}-${i}`}>
            <span className="inline-block overflow-hidden pb-[0.12em] align-bottom">
              <motion.span
                className={cn("inline-block", emphasis.includes(word) && "text-brand italic")}
                initial={reduced ? false : { y: "110%", rotate: 3 }}
                animate={inView || reduced ? { y: "0%", rotate: 0 } : undefined}
                transition={{ duration: 0.9, ease: EASE_OUT, delay: delay + i * 0.045 }}
              >
                {word}
              </motion.span>
            </span>
            {i < words.length - 1 ? " " : null}
          </Fragment>
        ))}
      </span>
    </Tag>
  );
}

/** Children fade and rise in once when scrolled into view. */
export function Rise({
  children,
  className,
  delay = 0,
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
}) {
  const reduced = useReducedMotion();
  return (
    <motion.div
      className={className}
      initial={reduced ? false : { opacity: 0, y: 28 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "0px 0px -10% 0px" }}
      transition={{ duration: 0.9, ease: EASE_OUT, delay }}
    >
      {children}
    </motion.div>
  );
}

/** A number that counts up once it is visible; `format` renders the animated value. */
export function CountUp({
  value,
  format,
  className,
}: {
  value: number;
  format: (v: number) => string;
  className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true, margin: "0px 0px -10% 0px" });
  const shown = useCountUp(inView ? value : 0, 1400);
  return (
    <span ref={ref} className={cn("tabular-nums", className)}>
      <span className="sr-only">{format(value)}</span>
      <span aria-hidden="true">{format(inView ? shown : 0)}</span>
    </span>
  );
}

/** Chapter label in the editorial style: "( 01 ) — Ойн бүрхэвч". */
export function ChapterLabel({ n, label, className }: { n: number; label: string; className?: string }) {
  return (
    <p
      className={cn(
        "text-muted-foreground flex items-center gap-3 text-xs font-semibold tracking-[0.22em] uppercase",
        className,
      )}
    >
      <span className="font-display text-foreground text-base tracking-normal tabular-nums">
        ( {String(n).padStart(2, "0")} )
      </span>
      <span className="bg-border h-px w-10" aria-hidden />
      {label}
    </p>
  );
}
