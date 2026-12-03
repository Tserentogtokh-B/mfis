"use client";

import { motion, useInView, useScroll, useSpring, useTransform } from "motion/react";
import { useTranslations } from "next-intl";
import { useMemo, useRef, type ReactNode } from "react";

import {
  ChapterLabel,
  CountUp,
  EASE_OUT,
  RevealText,
  Rise,
} from "@/components/landing/motion-primitives";
import type { NationalStats } from "@/lib/api";
import {
  formatDate,
  formatDateTime,
  formatInterval,
  formatNumber,
  formatPercent,
  formatQuantity,
  unitLabel,
} from "@/lib/format";
import { fireRadius, fitProjection, niceTicks, outlinePath } from "@/lib/landing";
import { useDatasetLabel, useFireStatus, useLiveFires } from "@/lib/queries";
import { useAppLocale } from "@/lib/use-app-locale";
import { useReducedMotion } from "@/lib/use-reduced-motion";
import { cn } from "@/lib/utils";

const VERMILLION = "#D55E00"; // Okabe–Ito; FIRMS points (CLAUDE.md §6.3)
const AMBER = "#E69F00";

function Chapter({ id, children, className }: { id: string; children: ReactNode; className?: string }) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className={cn("relative mx-auto w-full max-w-6xl px-5 py-24 sm:px-8 md:py-36", className)}
    >
      {children}
    </section>
  );
}

/** Source, date and confidence line under every number (CLAUDE.md §9.1, rule 13.6). */
function Provenance({
  sources,
  asOf,
  confidence,
}: {
  sources: string[];
  asOf: string;
  confidence: "high" | "medium" | "low";
}) {
  const t = useTranslations("landing");
  const tc = useTranslations("confidence");
  const locale = useAppLocale();
  const label = useDatasetLabel();
  return (
    <p className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
      <span>{t("source", { source: sources.map(label).join(", "), date: formatDate(asOf, locale) })}</span>
      <span
        className={cn(
          "rounded-full border px-2 py-0.5 font-medium",
          confidence === "low" && "hatch-low-confidence text-foreground",
        )}
      >
        {t("confidence", { level: tc(confidence) })}
      </span>
    </p>
  );
}

// ------------------------------------------------------------------ (01) tree cover

/** Ring whose arc is drawn by scrolling: the share of the country with tree cover. */
function ShareRing({ share, label }: { share: number; label: string }) {
  const ref = useRef<HTMLElement>(null);
  const reduced = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start 0.95", "center 0.55"] });
  const drawn = useSpring(useTransform(scrollYProgress, [0, 1], [0, share]), {
    stiffness: 80,
    damping: 24,
  });
  const locale = useAppLocale();
  const r = 120;
  const c = 2 * Math.PI * r;
  const offset = useTransform(drawn, (v) => c * (1 - (reduced ? share : v)));
  return (
    <figure ref={ref} className="relative mx-auto aspect-square w-full max-w-[22rem]">
      <svg viewBox="0 0 300 300" className="h-full w-full -rotate-90" role="img" aria-label={label}>
        <circle cx="150" cy="150" r={r} fill="none" stroke="var(--border)" strokeWidth="2" />
        <circle
          cx="150"
          cy="150"
          r={r + 16}
          fill="none"
          stroke="var(--border)"
          strokeWidth="1"
          strokeDasharray="1 7"
        />
        <motion.circle
          cx="150"
          cy="150"
          r={r}
          fill="none"
          stroke="var(--brand)"
          strokeWidth="18"
          strokeLinecap="round"
          strokeDasharray={c}
          style={{ strokeDashoffset: offset }}
        />
      </svg>
      <figcaption className="absolute inset-0 grid place-items-center text-center">
        <span>
          <CountUp
            value={share * 100}
            format={(v) => `${formatNumber(v, locale, 1)}%`}
            className="font-display block text-6xl leading-none sm:text-7xl"
          />
        </span>
      </figcaption>
    </figure>
  );
}

export function CoverChapter({ data }: { data: NationalStats }) {
  const t = useTranslations("landing");
  const locale = useAppLocale();
  const tree = data.tree_cover;
  const wc = data.accuracy?.products.find((p) => p.key === "worldcover");
  const max = Math.max(1, ...data.top_aimags.map((a) => a.tree_cover_ha));
  return (
    <Chapter id="cover">
      <ChapterLabel n={1} label={t("cover.kicker")} />
      {tree ? (
        <div className="mt-10 grid items-center gap-14 md:grid-cols-[1.15fr_1fr]">
          <div className="flex flex-col gap-7">
            <RevealText
              text={`${t("cover.titleBefore")} ${formatPercent(tree.share, locale)} ${t("cover.titleAfter")}`}
              emphasis={[formatPercent(tree.share, locale)]}
              className="font-display text-4xl leading-[1.05] font-light tracking-tight sm:text-6xl"
            />
            <Rise className="flex flex-col gap-4 text-base leading-relaxed sm:text-lg">
              <p>{t("cover.body", { area: formatQuantity(tree.value, "ha", locale) })}</p>
              {wc && (
                <p className="text-muted-foreground text-sm">
                  {t("cover.note", { pa: formatPercent(wc.pa_forest, locale, 0) })}
                </p>
              )}
              <Provenance sources={tree.sources} asOf={tree.as_of} confidence={tree.confidence} />
            </Rise>
            <Rise delay={0.1}>
              <h3 className="text-muted-foreground mb-3 text-xs font-semibold tracking-[0.18em] uppercase">
                {t("cover.top")}
              </h3>
              <ol className="flex flex-col gap-3.5">
                {data.top_aimags.map((a, i) => (
                  <li key={a.name_en} className="flex flex-col gap-1.5 text-sm">
                    <span className="flex items-baseline justify-between gap-3">
                      <span className="truncate font-medium">{locale === "mn" ? a.name_mn : a.name_en}</span>
                      <span className="text-muted-foreground shrink-0 text-xs tabular-nums">
                        {formatQuantity(a.tree_cover_ha, "ha", locale)} ·{" "}
                        {t("cover.share", { share: formatPercent(a.tree_share, locale, 0) })}
                      </span>
                    </span>
                    <span className="bg-muted relative h-2 overflow-hidden rounded-full">
                      <motion.span
                        className="bg-brand absolute inset-y-0 left-0 rounded-full"
                        initial={{ width: 0 }}
                        whileInView={{ width: `${(a.tree_cover_ha / max) * 100}%` }}
                        viewport={{ once: true }}
                        transition={{ duration: 1.1, ease: EASE_OUT, delay: 0.1 + i * 0.08 }}
                      />
                    </span>
                  </li>
                ))}
              </ol>
            </Rise>
          </div>
          <ShareRing share={tree.share} label={t("cover.ring")} />
        </div>
      ) : (
        <p className="text-muted-foreground mt-8">{t("unavailable")}</p>
      )}
    </Chapter>
  );
}

// ------------------------------------------------------------------ (02) loss

export function LossChapter({ data }: { data: NationalStats }) {
  const t = useTranslations("landing");
  const locale = useAppLocale();
  const loss = data.loss;
  const ref = useRef<SVGSVGElement>(null);
  const inView = useInView(ref, { once: true, margin: "0px 0px -15% 0px" });
  const reduced = useReducedMotion();
  if (!loss) {
    return (
      <Chapter id="loss">
        <ChapterLabel n={2} label={t("loss.kicker")} />
        <p className="text-muted-foreground mt-8">{t("unavailable")}</p>
      </Chapter>
    );
  }
  const ticks = niceTicks(Math.max(...loss.values_ha));
  const top = ticks[ticks.length - 1] || 1;
  const W = 760;
  const H = 300;
  const left = 72;
  const bottom = 28;
  const band = (W - left) / loss.years.length;
  const y = (v: number) => (H - bottom) * (1 - v / top);
  const peakShare = loss.peak_ha && loss.value ? loss.peak_ha / loss.value : 0;
  return (
    <Chapter id="loss">
      <ChapterLabel n={2} label={t("loss.kicker")} />
      <RevealText
        text={loss.peak_year ? t("loss.title", { year: loss.peak_year }) : t("loss.titleNone")}
        emphasis={loss.peak_year ? [String(loss.peak_year)] : []}
        className="font-display mt-10 max-w-4xl text-4xl leading-[1.05] font-light tracking-tight sm:text-6xl"
      />
      <div className="mt-12 grid gap-12 lg:grid-cols-[1fr_2fr]">
        <Rise className="flex flex-col gap-4 text-base leading-relaxed sm:text-lg">
          {loss.peak_year && loss.peak_ha !== null && (
            <p>
              {t("loss.body", {
                total: formatQuantity(loss.value, "ha", locale),
                year: loss.peak_year,
                peak: formatQuantity(loss.peak_ha, "ha", locale),
                share: formatPercent(peakShare, locale, 0),
              })}
            </p>
          )}
          <p className="text-muted-foreground text-sm">{t("loss.note")}</p>
          <Provenance sources={loss.sources} asOf={loss.as_of} confidence={loss.confidence} />
        </Rise>
        <figure>
          <svg ref={ref} viewBox={`0 0 ${W} ${H}`} className="w-full overflow-visible" role="img" aria-label={t("loss.chart")}>
            {ticks.map((v) => (
              <g key={v}>
                <line x1={left} x2={W} y1={y(v)} y2={y(v)} stroke="var(--border)" strokeDasharray={v ? "2 4" : undefined} />
                <text x={left - 8} y={y(v) + 4} textAnchor="end" className="fill-muted-foreground text-[20px] tabular-nums md:text-[11px]">
                  {formatNumber(v, locale)}
                </text>
              </g>
            ))}
            <text x={left - 8} y={-10} textAnchor="end" className="fill-muted-foreground text-[20px] md:text-[11px]">
              {t("loss.axis")}
            </text>
            {loss.years.map((year, i) => {
              const v = loss.values_ha[i];
              const h = H - bottom - y(v);
              const peak = year === loss.peak_year;
              return (
                <g key={year}>
                  <motion.rect
                    x={left + i * band + band * 0.18}
                    width={band * 0.64}
                    y={y(v)}
                    height={Math.max(h, v > 0 ? 1 : 0)}
                    rx={2}
                    fill={peak ? VERMILLION : "var(--muted-foreground)"}
                    fillOpacity={peak ? 1 : 0.38}
                    style={{ originY: 1, transformBox: "fill-box" }}
                    initial={reduced ? false : { scaleY: 0 }}
                    animate={inView || reduced ? { scaleY: 1 } : undefined}
                    transition={{ duration: 0.9, ease: EASE_OUT, delay: i * 0.035 }}
                  >
                    <title>{`${year}: ${formatQuantity(v, "ha", locale)}`}</title>
                  </motion.rect>
                  {(i % 4 === 0 || peak) && (
                    <text
                      x={left + i * band + band / 2}
                      y={H - 8}
                      textAnchor="middle"
                      className={cn("text-[20px] tabular-nums md:text-[11px]", peak ? "fill-foreground font-semibold" : "fill-muted-foreground")}
                    >
                      {year}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
          <figcaption className="sr-only">{t("loss.chart")}</figcaption>
        </figure>
      </div>
    </Chapter>
  );
}

// ------------------------------------------------------------------ (03) live fires

export function FiresChapter({ data }: { data: NationalStats }) {
  const t = useTranslations("landing");
  const locale = useAppLocale();
  const status = useFireStatus();
  const fires = useLiveFires(168, true);
  const reduced = useReducedMotion();
  const outline = data.outline;
  const { projection, path } = useMemo(() => {
    const polygons = outline?.coordinates ?? [];
    const proj = fitProjection(polygons, 800);
    return { projection: proj, path: outlinePath(polygons, proj) };
  }, [outline]);
  const feed = status.data?.firms;
  const age = feed?.fetched_at && status.data
    ? Date.parse(status.data.now) - Date.parse(feed.fetched_at)
    : NaN;
  const counts = !status.isError && feed?.ok && age >= 0 && age <= 45 * 60_000
    ? status.data?.counts
    : undefined;
  const forestWeek = counts && formatNumber(counts.week_forest, locale);
  const features = fires.data?.features ?? [];
  return (
    <Chapter id="fires">
      <ChapterLabel n={3} label={t("fires.kicker")} />
      <RevealText
        text={counts ? t("fires.title", { n: counts.week_forest }) : t("fires.unavailable")}
        emphasis={forestWeek ? [forestWeek] : []}
        className="font-display mt-10 max-w-4xl text-4xl leading-[1.05] font-light tracking-tight sm:text-6xl"
      />
      <div className="mt-12 grid items-center gap-12 lg:grid-cols-[1fr_1.7fr]">
        <Rise className="flex flex-col gap-4 text-base leading-relaxed sm:text-lg">
          {counts && (
            <p>
              {t("fires.body", {
                day: formatNumber(counts.day_forest, locale),
                forest: formatNumber(counts.week_forest, locale),
              })}
            </p>
          )}
          {status.data?.latest_detection && (
            <p className="text-muted-foreground flex items-center gap-2 text-sm">
              <span className="relative inline-flex size-2.5" aria-hidden>
                <span className="live-ping absolute inset-0 rounded-full" style={{ background: VERMILLION }} />
                <span className="relative size-2.5 rounded-full" style={{ background: VERMILLION }} />
              </span>
              {t("fires.updated", { time: formatDateTime(status.data.latest_detection, locale) })}
            </p>
          )}
          {counts && feed?.fetched_at && <Provenance sources={["firms_viirs"]} asOf={feed.fetched_at} confidence="medium" />}
          <ul className="text-muted-foreground flex gap-5 text-xs">
            <li className="flex items-center gap-2">
              <span className="size-3 rounded-full border-2 border-white" style={{ background: VERMILLION }} aria-hidden />
              {t("fires.legendForest")}
            </li>
            <li className="flex items-center gap-2">
              <span className="size-3 rounded-full border-2" style={{ borderColor: AMBER }} aria-hidden />
              {t("fires.legendOther")}
            </li>
          </ul>
        </Rise>
        <figure className="relative">
          {projection.height > 0 && (
            <svg viewBox={`0 0 ${projection.width} ${projection.height}`} className="w-full" role="img" aria-label={t("fires.map")}>
              <motion.path
                d={path}
                fill="color-mix(in oklch, var(--brand-soft) 55%, transparent)"
                stroke="var(--brand)"
                strokeWidth={1.4}
                strokeLinejoin="round"
                initial={reduced ? false : { pathLength: 0, fillOpacity: 0 }}
                whileInView={{ pathLength: 1, fillOpacity: 1 }}
                viewport={{ once: true }}
                transition={{ duration: 2.2, ease: "easeInOut" }}
              />
              {features.map((f, i) => {
                const [x, y] = projection.project(...f.geometry.coordinates);
                const r = fireRadius(f.properties.frp);
                const fresh = f.properties.age_h <= 24;
                const forest = f.properties.in_forest;
                return (
                  <motion.g
                    key={f.id}
                    initial={reduced ? false : { opacity: 0, scale: 0 }}
                    whileInView={{ opacity: 1, scale: 1 }}
                    viewport={{ once: true }}
                    transition={{ duration: 0.5, delay: 1.2 + Math.min(i, 120) * 0.012 }}
                    style={{ transformOrigin: `${x}px ${y}px` }}
                  >
                    {fresh && !reduced && (
                      <circle cx={x} cy={y} r={r} fill={VERMILLION} className="svg-ping" style={{ transformOrigin: `${x}px ${y}px` }} />
                    )}
                    <circle
                      cx={x}
                      cy={y}
                      r={r}
                      fill={forest ? VERMILLION : "transparent"}
                      stroke={forest ? "#ffffff" : AMBER}
                      strokeWidth={forest ? 1 : 1.6}
                    />
                  </motion.g>
                );
              })}
            </svg>
          )}
        </figure>
      </div>
    </Chapter>
  );
}

// ------------------------------------------------------------------ (04) confidence

export function TrustChapter({ data }: { data: NationalStats }) {
  const t = useTranslations("landing");
  const locale = useAppLocale();
  const acc = data.accuracy;
  const ours = acc?.products.find((p) => p.key === "mfis_rf");
  return (
    <Chapter id="trust">
      <ChapterLabel n={4} label={t("trust.kicker")} />
      <RevealText
        text={t("trust.title")}
        emphasis={[t("trust.title").split(" ").at(-1) ?? ""]}
        className="font-display mt-10 max-w-4xl text-4xl leading-[1.05] font-light tracking-tight sm:text-6xl"
      />
      {acc && ours ? (
        <div className="mt-12 grid items-start gap-14 lg:grid-cols-[1fr_1.4fr]">
          <Rise className="flex flex-col gap-5 text-base leading-relaxed sm:text-lg">
            <p>
              {t("trust.body", {
                region: locale === "mn" ? acc.region_mn : acc.region_en,
                n: formatNumber(acc.n, locale),
                oa: formatPercent(ours.oa, locale),
                lo: ours.oa_ci95 ? formatPercent(ours.oa_ci95[0], locale) : "—",
                hi: ours.oa_ci95 ? formatPercent(ours.oa_ci95[1], locale) : "—",
                area: formatQuantity(acc.forest_area.value, "ha", locale),
                ci: `${formatInterval(acc.forest_area.ci95, locale)} ${unitLabel("ha", locale)}`,
              })}
            </p>
            <p className="text-muted-foreground text-sm">{t("trust.note")}</p>
            <Provenance sources={["sentinel2_l2a", "copernicus_dem_glo30"]} asOf={acc.as_of} confidence={acc.confidence} />
          </Rise>
          <Rise delay={0.1} className="flex flex-col gap-8">
            <div className="flex items-baseline gap-4">
              <CountUp
                value={ours.oa * 100}
                format={(v) => `${formatNumber(v, locale, 1)}%`}
                className="font-display text-brand text-7xl leading-none font-light sm:text-8xl"
              />
              <span className="text-muted-foreground max-w-48 text-sm">{t("trust.ring")}</span>
            </div>
            <div>
              <h3 className="text-muted-foreground mb-4 text-xs font-semibold tracking-[0.18em] uppercase">
                {t("trust.bars")}
              </h3>
              <ul className="flex flex-col gap-5">
                {acc.products.map((p, i) => {
                  const mine = p.key === "mfis_rf";
                  return (
                    <li key={p.key} className="flex flex-col gap-1.5">
                      <div className="flex items-baseline justify-between gap-3 text-sm">
                        <span className={cn(mine && "font-semibold")}>{t(`trust.products.${p.key}`)}</span>
                        <span className="tabular-nums">
                          <span className={cn("text-base", mine && "text-brand font-semibold")}>
                            {formatPercent(p.pa_forest, locale, 0)}
                          </span>
                          {p.pa_forest_ci95 && (
                            <span className="text-muted-foreground ml-2 text-xs">
                              {formatPercent(p.pa_forest_ci95[0], locale, 0)}–{formatPercent(p.pa_forest_ci95[1], locale, 0)}
                            </span>
                          )}
                        </span>
                      </div>
                      <div className="bg-muted relative h-3 rounded-full">
                        {p.pa_forest_ci95 && (
                          <span
                            className={cn("absolute inset-y-0 rounded-full", mine ? "bg-brand/25" : "bg-muted-foreground/20")}
                            style={{
                              left: `${p.pa_forest_ci95[0] * 100}%`,
                              width: `${(p.pa_forest_ci95[1] - p.pa_forest_ci95[0]) * 100}%`,
                            }}
                            aria-hidden
                          />
                        )}
                        <motion.span
                          className={cn("absolute inset-y-0.5 left-0 rounded-full", mine ? "bg-brand" : "bg-muted-foreground/60")}
                          initial={{ width: 0 }}
                          whileInView={{ width: `${p.pa_forest * 100}%` }}
                          viewport={{ once: true }}
                          transition={{ duration: 1.2, ease: EASE_OUT, delay: 0.15 + i * 0.12 }}
                        />
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          </Rise>
        </div>
      ) : (
        <p className="text-muted-foreground mt-8">{t("unavailable")}</p>
      )}
    </Chapter>
  );
}
