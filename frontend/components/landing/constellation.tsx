"use client";

import { ArrowRight } from "lucide-react";
import { motion, useScroll, useTransform, type MotionValue } from "motion/react";
import { useTranslations } from "next-intl";
import { useRef } from "react";

import { Link } from "@/i18n/navigation";
import { useReducedMotion } from "@/lib/use-reduced-motion";
import { cn } from "@/lib/utils";

/**
 * Photos placed in depth around the centre (x, y in % of the stage, z in px). While the
 * section is pinned, scrolling flies the camera through them (CSS 3D transforms, no WebGL).
 */
export const PHOTOS = [
  { key: "taiga", src: "/images/landing/ai-taiga.webp", x: -30, y: -16, z: 0, w: 28 },
  { key: "pine", src: "/images/landing/ai-pine.webp", x: 29, y: -20, z: -450, w: 17 },
  { key: "smoke", src: "/images/landing/ai-smoke.webp", x: -4, y: 28, z: -900, w: 26 },
  { key: "birch", src: "/images/landing/ai-birch.webp", x: 33, y: 18, z: -1350, w: 16 },
  { key: "ranger", src: "/images/landing/ai-ranger.webp", x: -33, y: 20, z: -1800, w: 16 },
  { key: "seedling", src: "/images/landing/ai-seedling.webp", x: 8, y: -28, z: -2250, w: 24 },
  { key: "snow", src: "/images/landing/ai-snow.webp", x: -22, y: -4, z: -2700, w: 26 },
  { key: "river", src: "/images/landing/ai-river.webp", x: 24, y: 6, z: -3150, w: 26 },
] as const;

const TRAVEL = 3900; // px the camera moves through the field (the last photo passes it)

type Photo = (typeof PHOTOS)[number];

function FlyingPhoto({ photo, progress, alt }: { photo: Photo; progress: MotionValue<number>; alt: string }) {
  const z = useTransform(progress, [0, 1], [photo.z - 600, photo.z + TRAVEL]);
  // Fade in from the fog, fade out just before passing the camera.
  const opacity = useTransform(z, [-2600, -1400, 250, 650], [0, 1, 1, 0]);
  return (
    <motion.figure
      className="absolute top-1/2 left-1/2 overflow-hidden rounded-xl shadow-[0_30px_60px_-30px_rgb(0_0_0/0.55)]"
      style={{
        width: `${photo.w}vw`,
        x: `calc(-50% + ${photo.x}vw)`,
        y: `calc(-50% + ${photo.y}vh)`,
        z,
        opacity,
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- CSS 3D layer; sizes are static */}
      <img src={photo.src} alt={alt} loading="lazy" decoding="async" className="block h-auto w-full" />
    </motion.figure>
  );
}

/** Closing section: the photo field, then the call to action into the dashboard. */
export function Constellation({ onEnter }: { onEnter: (href: string) => void }) {
  const t = useTranslations("landing.gallery");
  const credit = t("credit");
  const reduced = useReducedMotion();
  const ref = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end end"] });
  const textOpacity = useTransform(scrollYProgress, [0.55, 0.8], [0, 1]);
  const textScale = useTransform(scrollYProgress, [0.55, 0.85], [0.94, 1]);
  const textEvents = useTransform(scrollYProgress, (v) => (v > 0.6 ? "auto" : "none"));

  const cta = (
    <div className="flex flex-col items-center gap-6 text-center">
      <h2 id="gallery-title" className="font-display max-w-3xl text-4xl leading-[1.05] font-light tracking-tight sm:text-6xl">
        {t("title")}
      </h2>
      <p className="text-muted-foreground max-w-xl text-base leading-relaxed sm:text-lg">{t("body")}</p>
      <div className="flex flex-wrap items-center justify-center gap-3">
        <Link
          href="/dashboard"
          onClick={(e) => {
            if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
            e.preventDefault();
            onEnter("/dashboard");
          }}
          className="bg-primary text-primary-foreground group inline-flex min-h-12 items-center gap-2 rounded-full px-6 text-[15px] font-semibold shadow-lg transition-transform outline-none hover:scale-[1.03] focus-visible:ring-3 focus-visible:ring-[var(--ring)]"
        >
          {t("cta")}
          <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
        </Link>
        <Link href="/sources" className="hover:bg-muted inline-flex min-h-12 items-center rounded-full border px-5 text-sm font-medium">
          {t("sources")}
        </Link>
        <Link href="/glossary" className="hover:bg-muted inline-flex min-h-12 items-center rounded-full border px-5 text-sm font-medium">
          {t("glossary")}
        </Link>
      </div>
      {credit && <p className="text-muted-foreground text-[11px]">{credit}</p>}
    </div>
  );

  if (reduced) {
    return (
      <section ref={ref} id="gallery" aria-labelledby="gallery-title" className="mx-auto flex max-w-6xl flex-col gap-12 px-5 py-24 sm:px-8">
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {PHOTOS.slice(0, 4).map((p) => (
            <li key={p.key} className="overflow-hidden rounded-xl">
              {/* eslint-disable-next-line @next/next/no-img-element -- static gallery */}
              <img src={p.src} alt={t(`alt.${p.key}`)} loading="lazy" className="aspect-[4/3] w-full object-cover" />
            </li>
          ))}
        </ul>
        {cta}
      </section>
    );
  }

  return (
    <section ref={ref} id="gallery" aria-labelledby="gallery-title" className="relative h-[420vh]">
      <div className="sticky top-0 h-[100svh] overflow-hidden">
        <div className="absolute inset-0 [perspective:900px] [transform-style:preserve-3d]">
          {PHOTOS.map((p) => (
            <FlyingPhoto key={p.key} photo={p} progress={scrollYProgress} alt={t(`alt.${p.key}`)} />
          ))}
        </div>
        <motion.div
          className={cn("relative z-10 grid h-full place-items-center px-5")}
          style={{ opacity: textOpacity, scale: textScale, pointerEvents: textEvents }}
        >
          {cta}
        </motion.div>
      </div>
    </section>
  );
}
