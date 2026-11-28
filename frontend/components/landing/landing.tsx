"use client";

import "lenis/dist/lenis.css";

import Lenis from "lenis";
import { ArrowRight } from "lucide-react";
import { AnimatePresence, motion, useScroll, useTransform } from "motion/react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { preload } from "react-dom";

import { BrandMark } from "@/components/brand";
import { CoverChapter, FiresChapter, LossChapter, TrustChapter } from "@/components/landing/chapters";
import { Constellation } from "@/components/landing/constellation";
import { Hero } from "@/components/landing/hero";
import { Preloader } from "@/components/landing/preloader";
import { LocaleSwitch, navControl, ThemeMenu } from "@/components/layout/site-header";
import { Link, useRouter } from "@/i18n/navigation";
import { HERO, HERO_TALL_QUERY } from "@/lib/landing";
import { useNationalStats } from "@/lib/queries";
import { useReducedMotion } from "@/lib/use-reduced-motion";
import { cn } from "@/lib/utils";

function subscribeHero(onChange: () => void): () => void {
  const mql = window.matchMedia(HERO_TALL_QUERY);
  mql.addEventListener("change", onChange);
  return () => mql.removeEventListener("change", onChange);
}

/** The hero photo this screen shows (the preloader waits for it). */
function useHeroSrc(): string {
  return useSyncExternalStore(
    subscribeHero,
    () => (window.matchMedia(HERO_TALL_QUERY).matches ? HERO.tall.src : HERO.wide.src),
    () => HERO.wide.src,
  );
}

/** Lenis smooth, inertial scrolling for the landing page only (off under reduced motion). */
function useSmoothScroll(enabled: boolean): void {
  useEffect(() => {
    if (!enabled) return;
    const lenis = new Lenis({ autoRaf: true, lerp: 0.085, anchors: true });
    return () => lenis.destroy();
  }, [enabled]);
}

/** Floating navigation pill; turns solid once the hero has scrolled away. */
function LandingNav({ onEnter }: { onEnter: (href: string) => void }) {
  const t = useTranslations();
  const { scrollY } = useScroll();
  const solid = useTransform(scrollY, [40, 320], [0, 1]);
  return (
    <motion.header
      className="fixed inset-x-0 top-3 z-50 flex justify-center px-3"
      initial={{ y: -80, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1], delay: 0.4 }}
    >
      <nav
        aria-label={t("nav.label")}
        className="landing-nav relative isolate flex h-14 w-full max-w-5xl items-center gap-1 rounded-full pr-2 pl-2 text-[var(--nav-foreground)]"
      >
        <motion.span className="nav-pill absolute inset-0 -z-10 rounded-full" style={{ opacity: solid }} aria-hidden />
        <Link href="/" className="flex shrink-0 items-center gap-2.5 rounded-full pr-3 outline-none focus-visible:ring-3 focus-visible:ring-white/40">
          <BrandMark className="size-9" />
          <span className="hidden text-[15px] font-bold tracking-wide sm:inline">{t("app.name")}</span>
        </Link>
        <div className="ml-auto flex items-center gap-1">
          <Link href="/sources" className={cn(navControl, "hidden md:inline-flex")}>
            {t("landing.menu.sources")}
          </Link>
          <Link href="/glossary" className={cn(navControl, "hidden md:inline-flex")}>
            {t("landing.menu.glossary")}
          </Link>
          <LocaleSwitch />
          <ThemeMenu />
          <Link
            href="/dashboard"
            onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
              e.preventDefault();
              onEnter("/dashboard");
            }}
            className="ml-1 inline-flex min-h-10 items-center gap-1.5 rounded-full bg-emerald-400 px-4 text-sm font-semibold text-emerald-950 transition-colors outline-none hover:bg-emerald-300 focus-visible:ring-3 focus-visible:ring-white/60"
          >
            {t("landing.menu.dashboard")}
            <ArrowRight className="size-4" aria-hidden />
          </Link>
        </div>
      </nav>
    </motion.header>
  );
}

function LandingFooter() {
  const t = useTranslations();
  return (
    <footer className="bg-[#0b1f16] text-emerald-50">
      <div className="mx-auto flex max-w-6xl flex-col gap-10 px-5 py-16 sm:px-8">
        <p className="font-display text-[18vw] leading-[0.8] font-light tracking-tight text-emerald-100/90 sm:text-[11rem]">
          MFIS
        </p>
        <div className="grid gap-8 text-sm md:grid-cols-[1.4fr_1fr]">
          <div className="flex flex-col gap-3">
            <p className="font-semibold">{t("landing.footer.title")}</p>
            <p className="max-w-xl text-emerald-100/80">{t("footer.disclaimer")}</p>
            <p className="max-w-xl text-xs text-emerald-100/60">{t("landing.footer.attribution")}</p>
          </div>
          <nav aria-label={t("footer.sources")} className="flex flex-col gap-2 md:items-end">
            <Link href="/dashboard" className="underline-offset-4 hover:underline">
              {t("landing.menu.dashboard")}
            </Link>
            <Link href="/sources" className="underline-offset-4 hover:underline">
              {t("footer.sources")}
            </Link>
            <Link href="/glossary" className="underline-offset-4 hover:underline">
              {t("footer.glossary")}
            </Link>
            <Link href="/reference" className="underline-offset-4 hover:underline">
              {t("footer.reference")}
            </Link>
          </nav>
        </div>
      </div>
    </footer>
  );
}

/**
 * Landing page (`/`): a scroll story of Mongolia's forests told with the API's numbers —
 * hero, four chapters (tree cover, loss, live fires, confidence), a photo field and the
 * way into the dashboard. Smooth scrolling and motion follow `prefers-reduced-motion`.
 */
export function Landing() {
  const t = useTranslations("landing");
  const reduced = useReducedMotion();
  const router = useRouter();
  const stats = useNationalStats();
  const [ready, setReady] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const heroSrc = useHeroSrc();
  preload(HERO.wide.src, { as: "image", fetchPriority: "high", media: `not all and ${HERO_TALL_QUERY}` });
  preload(HERO.tall.src, { as: "image", fetchPriority: "high", media: HERO_TALL_QUERY });
  useSmoothScroll(!reduced);
  const onReady = useCallback(() => setReady(true), []);

  // Page transition into the dashboard: a forest-green curtain rises, then the route changes.
  const enter = useCallback(
    (href: string) => {
      if (reduced) {
        router.push(href);
        return;
      }
      setLeaving(true);
      router.prefetch(href);
      const root = document.documentElement;
      window.setTimeout(() => {
        root.dataset.routeEnter = "";
        router.push(href);
        window.setTimeout(() => delete root.dataset.routeEnter, 1800);
      }, 650);
    },
    [reduced, router],
  );

  return (
    <div className="landing paper-grain relative overflow-x-clip">
      <a
        href="#cover"
        className="bg-primary text-primary-foreground sr-only z-[60] rounded-md px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        {t("skip")}
      </a>
      <Preloader src={heroSrc} onDone={onReady} />
      <LandingNav onEnter={enter} />
      <main>
        <Hero ready={ready} />
        {stats.data ? (
          <>
            <CoverChapter data={stats.data} />
            <LossChapter data={stats.data} />
            <FiresChapter data={stats.data} />
            <TrustChapter data={stats.data} />
          </>
        ) : (
          <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-24 sm:px-8" aria-busy={stats.isPending}>
            {stats.isError ? (
              <p className="text-muted-foreground">{t("unavailable")}</p>
            ) : (
              [0, 1, 2].map((i) => <div key={i} className="skeleton-shimmer h-48 rounded-3xl" />)
            )}
          </div>
        )}
        <Constellation onEnter={enter} />
      </main>
      <LandingFooter />
      <AnimatePresence>
        {leaving && (
          <motion.div
            key="curtain"
            className="fixed inset-0 z-[90] bg-[#0b1f16]"
            initial={{ clipPath: "inset(100% 0 0 0)" }}
            animate={{ clipPath: "inset(0% 0 0 0)" }}
            transition={{ duration: 0.6, ease: [0.76, 0, 0.24, 1] }}
            aria-hidden
          />
        )}
      </AnimatePresence>
    </div>
  );
}
