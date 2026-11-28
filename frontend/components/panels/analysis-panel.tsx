"use client";

import type { CSSProperties } from "react";

import { AlertTriangle, Info, Maximize2, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";

import { FooterLinks } from "@/components/layout/footer-links";
import { ModuleCard, ReportCard, StatusBadge } from "@/components/panels/module-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card";
import { Skeleton } from "@/components/ui/skeleton";
import type { AoiFeature, ModuleSummary, Summary } from "@/lib/api";
import { LATER_MODULES } from "@/lib/catalog";
import { formatDate, formatQuantity } from "@/lib/format";
import { useAoi, useDatasetLabel, useErrorMessage, useSummary } from "@/lib/queries";
import { useDashboard } from "@/lib/store";
import { useAppLocale } from "@/lib/use-app-locale";

function AoiHeader({ summary, aoi }: { summary: Summary; aoi: AoiFeature | undefined }) {
  const t = useTranslations();
  const locale = useAppLocale();
  const requestFit = useDashboard((s) => s.requestFit);
  const datasetLabel = useDatasetLabel();
  const area = summary.aoi.area;
  const sums = aoi?.properties.properties.sums ?? [];

  return (
    <section aria-labelledby="aoi-title" className="flex flex-col gap-3 px-4 pt-4 pb-1">
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-1.5">
          <Badge
            variant="outline"
            className="border-brand/30 bg-brand-soft text-brand h-5 w-fit text-[11px]"
          >
            {summary.aoi.is_pilot ? t("analysis.pilot") : t("analysis.selected")}
          </Badge>
          <h2 id="aoi-title" className="text-lg leading-tight font-semibold tracking-tight">
            {summary.aoi.name_mn}
          </h2>
        </div>
        {aoi && (
          <Button
            variant="outline"
            size="icon-sm"
            onClick={() => requestFit(aoi.bbox)}
            aria-label={t("analysis.fit")}
            title={t("analysis.fit")}
          >
            <Maximize2 aria-hidden />
          </Button>
        )}
      </div>

      <div className="flex items-end justify-between gap-3">
        <div className="min-w-0">
          <div className="text-muted-foreground text-xs">{t("analysis.area")}</div>
          <div className="text-[28px] leading-8 font-semibold tracking-tight tabular-nums" data-metric="aoi_area">
            {formatQuantity(area.value, area.unit, locale)}
          </div>
          <div className="text-muted-foreground text-xs tabular-nums">
            {formatQuantity(area.value / 100, "km2", locale)}
          </div>
        </div>
        <HoverCard openDelay={150}>
          <HoverCardTrigger asChild>
            <button
              type="button"
              className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 inline-flex shrink-0 items-center gap-1 rounded pb-0.5 text-xs whitespace-nowrap outline-none focus-visible:ring-3"
            >
              <Info className="size-3.5" aria-hidden />
              {t("analysis.details")}
            </button>
          </HoverCardTrigger>
          <HoverCardContent align="end" className="w-72 text-xs leading-relaxed">
            <p>{t("analysis.areaMethod")}</p>
            {summary.aoi.is_pilot && <p className="mt-2">{t("analysis.aoiMethod")}</p>}
            <p className="text-muted-foreground mt-2">
              {t("analysis.asOf")}: {formatDate(area.as_of, locale)} · {t("analysis.sources")}:{" "}
              {area.sources.map(datasetLabel).join(", ")}
            </p>
          </HoverCardContent>
        </HoverCard>
      </div>

      {sums.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-muted-foreground text-xs">{t("analysis.sums")}:</span>
          {sums.map((s) => (
            <Badge key={s.code} variant="secondary" className="h-5 text-[11px] font-normal">
              {locale === "mn" ? s.name_mn : s.name_en}
            </Badge>
          ))}
        </div>
      )}
    </section>
  );
}

function UpcomingModules({ modules }: { modules: ModuleSummary[] }) {
  const t = useTranslations();
  return (
    <section aria-labelledby="upcoming" className="flex flex-col gap-2">
      <div>
        <h3 id="upcoming" className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
          {t("analysis.upcoming")}
        </h3>
        <p className="text-muted-foreground mt-0.5 text-xs">{t("analysis.upcomingHint")}</p>
      </div>
      <ul className="bg-card divide-y rounded-xl border">
        {modules.map((m) => (
          <li key={m.module} className="flex items-center gap-3 px-3 py-2.5">
            <span className="bg-muted text-muted-foreground inline-flex h-5 min-w-7 items-center justify-center rounded-md px-1 text-[11px] font-semibold tabular-nums">
              {m.module.slice(1)}
            </span>
            <div className="min-w-0 flex-1">
              <div className="truncate text-[13px] font-medium">
                {t(`modules.${m.module as "m04"}.name`)}
              </div>
              <div className="text-muted-foreground truncate text-xs">
                {t(`modules.${m.module as "m04"}.question`)}
              </div>
            </div>
            <StatusBadge status={m.status} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function PanelSkeleton() {
  const t = useTranslations("analysis");
  return (
    <div className="flex flex-col gap-3 p-4" aria-busy="true" aria-live="polite">
      <span className="sr-only">{t("loading")}</span>
      <Skeleton className="h-5 w-24" />
      <Skeleton className="h-6 w-3/4" />
      <Skeleton className="h-8 w-1/2" />
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className="h-40 w-full rounded-xl" />
      ))}
    </div>
  );
}

/** Body of the right-hand analysis panel (desktop aside and mobile sheet). */
export function AnalysisPanelContent() {
  const t = useTranslations("analysis");
  const aoiId = useDashboard((s) => s.aoiId);
  const summary = useSummary(aoiId);
  const aoi = useAoi(aoiId);
  const errorMessage = useErrorMessage();

  if (aoiId === null) {
    return <p className="text-muted-foreground p-6 text-center text-sm">{t("empty")}</p>;
  }
  if (summary.isPending) return <PanelSkeleton />;
  if (summary.isError) {
    return (
      <div role="alert" className="m-4 flex flex-col items-start gap-3 rounded-xl border p-4">
        <div className="flex items-center gap-2 font-medium">
          <AlertTriangle className="text-warning size-4" aria-hidden />
          {t("error")}
        </div>
        <p className="text-muted-foreground text-xs">{errorMessage(summary.error)}</p>
        <Button size="sm" variant="outline" onClick={() => summary.refetch()} className="gap-1.5">
          <RefreshCw aria-hidden /> {t("retry")}
        </Button>
      </div>
    );
  }

  const data = summary.data;
  const byId = new Map(data.modules.map((m) => [m.module, m]));
  // MVP modules always get a card; later-phase modules once they have results (m04 …).
  const cards = (["m01", "m02", "m03", "m04", "m06"] as const)
    .map((id) => byId.get(id))
    .filter(
      (m): m is ModuleSummary & { module: "m01" | "m02" | "m03" | "m04" | "m06" } =>
        m !== undefined && (m.mvp || m.status === "ready"),
    );
  const later = LATER_MODULES.map((id) => byId.get(id)).filter(
    (m): m is ModuleSummary => m !== undefined && !cards.some((c) => c.module === m.module),
  );
  const report = byId.get("m07");

  return (
    <div className="flex flex-col gap-4 pb-4">
      <AoiHeader summary={data} aoi={aoi.data} />
      <div className="flex flex-col gap-3 px-4">
        {cards.map((m, i) => (
          <div key={m.module} className="card-rise" style={{ "--stagger": i } as CSSProperties}>
            <ModuleCard summary={m} />
          </div>
        ))}
        {report && (
          <div className="card-rise" style={{ "--stagger": cards.length } as CSSProperties}>
            <ReportCard summary={report} />
          </div>
        )}
        {later.length > 0 && <UpcomingModules modules={later} />}
      </div>
    </div>
  );
}

/** Right-hand analysis panel (CLAUDE.md §6.1, §9.1). */
export function AnalysisPanel() {
  const t = useTranslations();
  return (
    <aside
      id="analysis"
      aria-label={t("analysis.title")}
      className="bg-card relative z-10 hidden w-[384px] shrink-0 flex-col overflow-hidden rounded-3xl border shadow-sm lg:flex"
    >
      <div className="bg-card flex h-11 items-center border-b px-4">
        <h2 className="text-sm font-semibold">{t("analysis.title")}</h2>
      </div>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <AnalysisPanelContent />
      </div>
      <div className="bg-card border-t px-4 py-2.5">
        <FooterLinks />
      </div>
    </aside>
  );
}
