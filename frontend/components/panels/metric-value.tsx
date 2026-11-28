"use client";

import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import type { Metric } from "@/lib/api";
import { formatDate, formatInterval, formatQuantity } from "@/lib/format";
import { useAppLocale } from "@/lib/use-app-locale";
import { useCountUp } from "@/lib/use-reduced-motion";
import { cn } from "@/lib/utils";

const CONFIDENCE_STYLE: Record<Metric["confidence"], string> = {
  high: "border-transparent bg-brand-soft text-brand",
  medium: "border-transparent bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  low: "hatch-low-confidence border-border text-foreground",
};

/**
 * A number with its unit, 95 % interval, confidence, date and sources — the
 * "Тоо бүр толиотой" rule (CLAUDE.md §9.1, §13.6). Never renders a bare number.
 */
export function MetricValue({ metric, size = "lg" }: { metric: Metric; size?: "lg" | "md" }) {
  const t = useTranslations();
  const locale = useAppLocale();
  const explanation = locale === "mn" ? metric.explanation_mn : metric.explanation_en;
  // Count up to the value once (the exact value is always in the accessible text).
  const shown = useCountUp(metric.value, size === "lg" ? 900 : 600);

  return (
    <div className="flex flex-col gap-2" data-metric={metric.key}>
      {t.has(`metricKeys.${metric.key}` as "metricKeys.forest_fire_detections") && (
        <span className="text-muted-foreground text-xs">
          {t(`metricKeys.${metric.key}` as "metricKeys.forest_fire_detections")}
        </span>
      )}
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span
          className={cn(
            "font-semibold tracking-tight tabular-nums",
            size === "lg" ? "text-[28px] leading-8" : "text-xl",
          )}
        >
          {shown === metric.value ? (
            formatQuantity(metric.value, metric.unit, locale)
          ) : (
            <>
              <span aria-hidden>{formatQuantity(shown, metric.unit, locale)}</span>
              <span className="sr-only">{formatQuantity(metric.value, metric.unit, locale)}</span>
            </>
          )}
        </span>
        {metric.ci95 && (
          <span className="text-muted-foreground text-xs tabular-nums">
            {t("analysis.ci")}: {formatInterval(metric.ci95, locale)}
          </span>
        )}
        {!metric.ci95 && metric.interval && (
          <span className="text-muted-foreground text-xs tabular-nums">
            {t("analysis.interval", { level: Math.round(metric.interval.level * 100) })}:{" "}
            {formatInterval(metric.interval.bounds, locale)}
          </span>
        )}
      </div>
      {explanation && <p className="text-[14px] leading-snug">{explanation}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline" className={cn("h-5 text-[11px]", CONFIDENCE_STYLE[metric.confidence])}>
          {t("confidence.label")}: {t(`confidence.${metric.confidence}`)}
        </Badge>
        <span className="text-muted-foreground text-xs">
          {t("analysis.asOf")}: {formatDate(metric.as_of, locale)}
        </span>
      </div>
    </div>
  );
}
