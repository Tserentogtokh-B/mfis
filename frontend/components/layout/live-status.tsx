"use client";

import { useTranslations } from "next-intl";
import { useSyncExternalStore } from "react";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatAgo, formatDateTime, formatNumber } from "@/lib/format";
import { useFireStatus } from "@/lib/queries";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

/** Minutes after which the feed counts as delayed (three scheduler intervals). */
const STALE_MIN = 45;

const TICK_MS = 30_000;

function subscribeClock(onTick: () => void): () => void {
  const id = window.setInterval(onTick, TICK_MS);
  return () => window.clearInterval(id);
}

/** Current time quantised to 30 s (stable snapshots; 0 during prerender, never Date.now()). */
function useNow(): number {
  return useSyncExternalStore(
    subscribeClock,
    () => Math.floor(Date.now() / TICK_MS) * TICK_MS,
    () => 0,
  );
}

/**
 * "Live" pill: health of the near-real-time FIRMS feed with a pulsing dot, the last update
 * and the 24-hour count; the tooltip holds the full counts and the newest detection.
 */
export function LiveStatus({ className }: { className?: string }) {
  const t = useTranslations("live");
  const locale = useAppLocale();
  const status = useFireStatus();
  const now = useNow();
  const firms = status.data?.firms;
  const fetched = firms?.fetched_at ?? null;
  const ageMin = fetched && now ? (now - Date.parse(fetched)) / 60_000 : Infinity;
  const state = !firms || firms.ok === false ? "offline" : ageMin > STALE_MIN ? "stale" : "ok";
  const ago = fetched && now
    ? formatAgo(fetched, now, {
        justNow: t("justNow"),
        minutes: (n) => t("minutesAgo", { n }),
        hours: (n) => t("hoursAgo", { n }),
      })
    : "—";
  const counts = status.data?.counts;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className={cn(
            "inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-2.5 py-1 text-[11px] font-medium text-white/90 outline-none focus-visible:ring-2 focus-visible:ring-white/60",
            className,
          )}
          data-state={state}
          aria-live="polite"
        >
          <span className="relative flex size-2" aria-hidden>
            {state === "ok" && (
              <span className="live-ping absolute inline-flex size-full rounded-full bg-emerald-400" />
            )}
            <span
              className={cn(
                "relative inline-flex size-2 rounded-full",
                state === "ok" ? "bg-emerald-400" : state === "stale" ? "bg-amber-400" : "bg-zinc-400",
              )}
            />
          </span>
          <span className="tracking-wide uppercase">{t("label")}</span>
          <span className="text-white/70 tabular-nums">
            {state === "offline" ? t("offline") : t("updated", { ago })}
          </span>
          {counts && (
            <span className="hidden text-white/70 tabular-nums 2xl:inline">
              · {t("day", { n: formatNumber(counts.day_forest, locale) })}
            </span>
          )}
        </span>
      </TooltipTrigger>
      <TooltipContent side="bottom" className="max-w-72 text-xs leading-snug">
        {state === "stale" && <p className="mb-1 font-semibold">{t("stale")}</p>}
        {counts &&
          t("tooltip", {
            latest: status.data?.latest_detection
              ? formatDateTime(status.data.latest_detection, locale)
              : "—",
            day: formatNumber(counts.day, locale),
            dayForest: formatNumber(counts.day_forest, locale),
            week: formatNumber(counts.week, locale),
            weekForest: formatNumber(counts.week_forest, locale),
          })}
        {firms?.error && <p className="text-destructive mt-1">{firms.error}</p>}
      </TooltipContent>
    </Tooltip>
  );
}
