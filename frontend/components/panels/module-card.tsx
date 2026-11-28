"use client";

import { BookOpen, ChevronDown, Database } from "lucide-react";
import { useTranslations } from "next-intl";

import { MetricChart } from "@/components/charts/metric-chart";
import { PdfButton } from "@/components/layout/pdf-button";
import { MetricValue } from "@/components/panels/metric-value";
import { ModelBriefBlock } from "@/components/panels/model-brief";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Skeleton } from "@/components/ui/skeleton";
import { Link } from "@/i18n/navigation";
import type { ModuleSummary } from "@/lib/api";
import { MODULE_CATALOG } from "@/lib/catalog";
import { useDatasetLabel } from "@/lib/queries";
import { cn } from "@/lib/utils";

type CardModule = "m01" | "m02" | "m03" | "m04" | "m06";

const STATUS_STYLE: Record<ModuleSummary["status"], string> = {
  ready: "border-transparent bg-brand-soft text-brand",
  running: "border-transparent bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200",
  failed: "border-transparent bg-destructive/10 text-destructive",
  not_computed: "text-muted-foreground",
  planned: "text-muted-foreground",
  outside: "text-muted-foreground border-dashed",
};

export function StatusBadge({ status }: { status: ModuleSummary["status"] }) {
  const t = useTranslations("status");
  return (
    <Badge variant="outline" className={cn("h-5 shrink-0 text-[11px]", STATUS_STYLE[status])}>
      {t(status)}
    </Badge>
  );
}

function ModuleKicker({ id }: { id: string }) {
  const t = useTranslations();
  return (
    <div className="text-muted-foreground flex items-center gap-2 text-xs font-medium">
      <span className="bg-muted text-foreground inline-flex h-5 min-w-7 items-center justify-center rounded-md px-1 text-[11px] font-semibold tabular-nums">
        {id.slice(1)}
      </span>
      {t(`modules.${id as CardModule}.name`)}
    </div>
  );
}

/** Analysis card with the fixed §9.1 structure: question, number, sentence, confidence, sources. */
export function ModuleCard({ summary }: { summary: ModuleSummary & { module: CardModule } }) {
  const t = useTranslations();
  const datasetLabel = useDatasetLabel();
  const spec = MODULE_CATALOG.find((m) => m.id === summary.module);
  const [metric, ...more] = summary.metrics;
  const headingId = `card-${summary.module}`;

  return (
    <Card
      className="hover:border-brand/30 gap-3 py-4 shadow-none transition-[border-color,box-shadow] duration-300 hover:shadow-md"
      aria-labelledby={headingId}
      role="region"
    >
      <CardHeader className="gap-2 px-4">
        <div className="flex items-center justify-between gap-2">
          <ModuleKicker id={summary.module} />
          <StatusBadge status={summary.status} />
        </div>
        <h3 id={headingId} className="text-[15px] leading-snug font-semibold">
          {t(`modules.${summary.module}.question`)}
        </h3>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 px-4">
        {metric ? (
          <div className="flex flex-col gap-4">
            <MetricValue metric={metric} />
            {metric.series && <MetricChart metricKey={metric.key} series={metric.series} />}
            {more.map((m) => (
              <div key={m.key} className="flex flex-col gap-3 border-t pt-3">
                <MetricValue metric={m} size="md" />
                {m.series && <MetricChart metricKey={m.key} series={m.series} />}
              </div>
            ))}
          </div>
        ) : (
          <div className="bg-muted/60 flex flex-col gap-1.5 rounded-lg border border-dashed p-3">
            <span className="text-muted-foreground text-[28px] leading-8 font-semibold" aria-hidden>
              —
            </span>
            <p className="text-muted-foreground text-xs font-medium">
              {summary.pending ? t("analysis.computing") : t("analysis.noValue")}
            </p>
            {summary.pending ? (
              <Skeleton className="h-4 w-3/4" aria-hidden />
            ) : summary.status === "outside" ? (
              <p className="text-[13px] leading-snug">{t("analysis.outside")}</p>
            ) : (
              <p className="text-[13px] leading-snug">{t(`modules.${summary.module}.pending`)}</p>
            )}
          </div>
        )}

        {summary.model && <ModelBriefBlock module={summary.module} brief={summary.model} />}

        <Collapsible>
          <CollapsibleTrigger asChild>
            <Button
              variant="ghost"
              size="sm"
              className="group text-muted-foreground -mx-2 w-[calc(100%+1rem)] justify-between"
            >
              <span className="flex items-center gap-1.5">
                <Database aria-hidden />
                {t("analysis.details")}
              </span>
              <ChevronDown className="transition-transform group-data-[state=open]:rotate-180" aria-hidden />
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent className="collapsible-anim flex flex-col gap-2 pt-2 text-[13px]">
            <div>
              <div className="text-muted-foreground mb-1 text-xs">{t("analysis.dataSources")}</div>
              <ul className="flex flex-wrap gap-1.5">
                {spec?.datasets.map((d) => (
                  <li key={d}>
                    <Badge variant="secondary" className="h-5 text-[11px] font-normal">
                      {datasetLabel(d)}
                    </Badge>
                  </li>
                ))}
              </ul>
            </div>
            {metric && (
              <p>
                <span className="text-muted-foreground">{t("analysis.method")}: </span>
                {metric.method}
              </p>
            )}
            <Link
              href="/glossary"
              className="text-brand inline-flex items-center gap-1.5 text-xs font-medium underline-offset-4 hover:underline"
            >
              <BookOpen className="size-3.5" aria-hidden />
              {t("analysis.whatMeans")}
            </Link>
          </CollapsibleContent>
        </Collapsible>
      </CardContent>
    </Card>
  );
}

export function ReportCard({ summary }: { summary: ModuleSummary }) {
  const t = useTranslations();
  return (
    <Card className="gap-3 py-4 shadow-none" role="region" aria-labelledby="card-m07">
      <CardHeader className="gap-2 px-4">
        <div className="flex items-center justify-between gap-2">
          <ModuleKicker id="m07" />
          <StatusBadge status={summary.status} />
        </div>
        <h3 id="card-m07" className="text-[15px] leading-snug font-semibold">
          {t("modules.m07.question")}
        </h3>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 px-4">
        <p className="text-muted-foreground text-[13px] leading-snug">{t("report.hint")}</p>
        <PdfButton variant="card" />
      </CardContent>
    </Card>
  );
}
