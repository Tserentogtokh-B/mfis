"use client";

import { ArrowDown, ArrowRight } from "lucide-react";
import { motion, useScroll, useTransform } from "motion/react";
import { useTranslations } from "next-intl";
import { useLayoutEffect, useRef } from "react";

import { EASE_OUT } from "@/components/landing/motion-primitives";
import { Link } from "@/i18n/navigation";
import { coverBox, HERO, HERO_TALL_QUERY, offsetWithin } from "@/lib/landing";
import { useReducedMotion } from "@/lib/use-reduced-motion";

/**
 * Full-bleed hero: the Terelj photograph with a giant headline whose letters are windows of
 * frosted glass onto the same landscape (each letter clips the photo, aligned to the
 * backdrop, under a white veil). On scroll the photo slowly zooms while the title drifts up.
 */
export function Hero({ ready }: { ready: boolean }) {
  const t = useTranslations("landing.hero");
  const photoCaption = t("photo");
  const reduced = useReducedMotion();
  const heroRef = useRef<HTMLElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const { scrollYProgress } = useScroll({ target: heroRef, offset: ["start start", "end start"] });
  const photoScale = useTransform(scrollYProgress, [0, 1], [1, reduced ? 1 : 1.15]);
  const titleY = useTransform(scrollYProgress, [0, 1], ["0%", reduced ? "0%" : "-38%"]);
  const fade = useTransform(scrollYProgress, [0, 0.55], [1, 0]);

  // Align every letter's copy of the photo with the backdrop (cover geometry + offsets).
  useLayoutEffect(() => {
    const hero = heroRef.current;
    const title = titleRef.current;
    if (!hero || !title) return;
    const layout = () => {
      const photo = window.matchMedia(HERO_TALL_QUERY).matches ? HERO.tall : HERO.wide;
      const box = coverBox(hero.offsetWidth, hero.offsetHeight, photo.aspect, photo.focusX, 0.5);
      hero.style.setProperty("--bw", `${box.width}px`);
      hero.style.setProperty("--bh", `${box.height}px`);
      hero.style.setProperty("--bx", `${box.x}px`);
      hero.style.setProperty("--by", `${box.y}px`);
      for (const letter of title.querySelectorAll<HTMLElement>("[data-letter]")) {
        const { left, top } = offsetWithin(letter, hero);
        letter.style.setProperty("--lx", `${left}px`);
        letter.style.setProperty("--ly", `${top}px`);
      }
      hero.dataset.measured = "";
    };
    layout();
    const observer = new ResizeObserver(layout);
    observer.observe(hero);
    observer.observe(title);
    void document.fonts?.ready.then(layout);
    return () => observer.disconnect();
  }, []);

  const words = t("title").split(" ");
  let index = 0;

  return (
    <section
      ref={heroRef}
      className="landing-hero relative isolate flex h-[100svh] min-h-[560px] flex-col overflow-hidden text-white"
      aria-labelledby="hero-title"
    >
      <motion.div
        className="hero-photo absolute inset-0 -z-20 will-change-transform"
        style={{ scale: photoScale }}
        role={photoCaption ? "img" : undefined}
        aria-label={photoCaption || undefined}
        aria-hidden={!photoCaption}
      />
      <div className="absolute inset-0 -z-10 bg-gradient-to-b from-black/40 via-black/5 to-black/65" aria-hidden />

      <motion.p
        className="mx-auto mt-28 px-6 text-center text-xs font-semibold tracking-[0.35em] text-white/90 uppercase sm:mt-32"
        style={{ opacity: fade }}
        initial={reduced ? false : { opacity: 0, y: 12 }}
        animate={ready ? { opacity: 1, y: 0 } : undefined}
        transition={{ duration: 0.9, ease: EASE_OUT, delay: 0.2 }}
      >
        {t("eyebrow")}
      </motion.p>

      <motion.h1
        ref={titleRef}
        id="hero-title"
        className="hero-title absolute inset-x-0 top-[37%] flex flex-wrap justify-center gap-x-[0.22em] px-[3vw] text-center leading-[0.86] sm:top-[33%]"
        style={{ y: titleY }}
      >
        <span className="sr-only">{t("title")}</span>
        {words.map((word) => (
          <span key={word} className="inline-flex whitespace-nowrap" aria-hidden="true">
            {[...word].map((ch) => {
              const i = index++;
              return (
                <motion.span
                  key={`${ch}-${i}`}
                  data-letter
                  className="glass-letter inline-block"
                  initial={reduced ? false : { opacity: 0, y: "0.28em", filter: "blur(14px)" }}
                  animate={ready ? { opacity: 1, y: "0em", filter: "blur(0px)" } : undefined}
                  transition={{ duration: 1.3, ease: EASE_OUT, delay: 0.15 + i * 0.06 }}
                >
                  {ch}
                </motion.span>
              );
            })}
          </span>
        ))}
      </motion.h1>

      <motion.div
        className="mt-auto flex flex-col items-center gap-5 px-6 pb-16 text-center sm:pb-20"
        style={{ opacity: fade }}
        initial={reduced ? false : { opacity: 0, y: 18 }}
        animate={ready ? { opacity: 1, y: 0 } : undefined}
        transition={{ duration: 1, ease: EASE_OUT, delay: 0.9 }}
      >
        <p className="max-w-xl text-[15px] leading-relaxed text-white [text-shadow:0_1px_12px_rgb(0_0_0/0.55)] sm:text-base">
          {t("subtitle")}
        </p>
        <Link
          href="/dashboard"
          className="group inline-flex min-h-11 items-center gap-2 rounded-full border border-white/40 bg-white/15 px-5 text-sm font-semibold tracking-wide backdrop-blur-md transition-colors outline-none hover:bg-white hover:text-emerald-950 focus-visible:ring-3 focus-visible:ring-white/60"
        >
          {t("cta")}
          <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
        </Link>
      </motion.div>

      <div className="pointer-events-none absolute inset-x-0 bottom-5 flex items-end justify-between px-6 text-[11px] tracking-[0.2em] text-white/80 uppercase sm:px-10">
        {photoCaption && <span className="hidden sm:inline">{photoCaption}</span>}
        <span className="ml-auto inline-flex items-center gap-2">
          {t("scroll")}
          <ArrowDown className="scroll-cue size-3.5" aria-hidden />
        </span>
      </div>
    </section>
  );
}
