"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Link } from "@/i18n/navigation";
import { MarkdownLite, formatCi, formatValidation } from "@/components/panels/model-brief-utils";
import { api, type ModelBrief } from "@/lib/api";
import { formatDate, formatNumber } from "@/lib/format";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

const CONFIDENCE_STYLE: Record<ModelBrief["confidence"], string> = {
  high: "border-transparent bg-brand-soft text-brand",
  medium: "border-transparent bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  low: "hatch-low-confidence border-border text-foreground",
};

function ModelCardDialog({ module, title }: { module: string; title: string }) {
  const t = useTranslations("model");
  const card = useQuery({
    queryKey: ["model-card", module],
    queryFn: ({ signal }) => api.modelCard(module, signal),
    staleTime: 5 * 60_000,
  });
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="w-fit gap-1.5">
          <FileText aria-hidden />
          {t("card")}
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{t("cardHint")}</DialogDescription>
        </DialogHeader>
        {card.isPending && (
          <div className="flex flex-col gap-2" aria-busy="true">
            <span className="sr-only">{t("loading")}</span>
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
          </div>
        )}
        {card.isError && (
          <p role="alert" className="text-destructive text-sm">
            {t("error")}
          </p>
        )}
        {card.data && <MarkdownLite source={card.data.card_md} />}
      </DialogContent>
    </Dialog>
  );
}

/** Model validation block of a module card: confidence, headline metrics, target, card. */
export function ModelBriefBlock({ module, brief }: { module: string; brief: ModelBrief }) {
  const t = useTranslations();
  const locale = useAppLocale();
  const targetState =
    brief.meets_target === null ? "pending" : brief.meets_target ? "met" : "notMet";
  return (
    <section
      aria-label={t("model.title")}
      className="bg-muted/40 flex flex-col gap-2 rounded-lg border p-3 text-[13px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">
          {t("model.title")}: <span className="font-mono text-xs">{brief.name} {brief.version}</span>
        </span>
        <Badge variant="outline" className={cn("h-5 text-[11px]", CONFIDENCE_STYLE[brief.confidence])}>
          {t("confidence.label")}: {t(`confidence.${brief.confidence}`)}
        </Badge>
      </div>
      <dl className="flex flex-col gap-1.5">
        {brief.validation.map((item) => {
          const ci = formatCi(item, locale);
          return (
            <div key={item.key} className="flex items-baseline justify-between gap-3" data-validation={item.key}>
              <dt className="text-muted-foreground">{t(`model.validation.${item.key as "loyo_roc_auc"}`)}</dt>
              <dd className="text-right font-semibold tabular-nums">
                {formatValidation(item, locale)}
                {ci && <span className="text-muted-foreground ml-1 text-xs font-normal">({ci})</span>}
                {item.n !== null && (
                  <span className="text-muted-foreground block text-[11px] font-normal">
                    {t("model.n", { n: formatNumber(item.n, locale) })}
                  </span>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
      {brief.target && (
        <p className={cn(targetState === "notMet" && "text-warning font-medium")}>
          {t("model.target", {
            target: t(`model.targetValue.${brief.target.key as "holdout_roc_auc"}`, {
              value: formatValidation({ key: brief.target.key, value: brief.target.value }, locale),
            }),
          })}{" "}
          — {t(`model.targetState.${targetState}`)}
        </p>
      )}
      {brief.reference_sample && brief.reference_sample.planned > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="tabular-nums">
            {t("model.reference", {
              labelled: formatNumber(brief.reference_sample.labelled, locale),
              planned: formatNumber(brief.reference_sample.planned, locale),
            })}
          </p>
          <Link
            href="/reference"
            className="text-brand text-xs font-medium underline-offset-4 hover:underline"
          >
            {t("reference.open")} →
          </Link>
        </div>
      )}
      {brief.pilot_warning && <PilotWarning warning={brief.pilot_warning} />}
      {!brief.map_published && (
        <p className="border-warning/40 bg-warning/10 rounded-md border px-2 py-1.5 leading-snug" role="note">
          {t("model.notPublished")}
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <span className="text-muted-foreground text-xs">
          {t("model.trained", { date: formatDate(brief.trained_at.slice(0, 10), locale) })}
        </span>
        <ModelCardDialog module={module} title={`${brief.name} ${brief.version}`} />
      </div>
    </section>
  );
}

/** Warning shown with the m03 map: in the pilot the holdout ranks fires below chance. */
export function PilotWarning({ warning }: { warning: NonNullable<ModelBrief["pilot_warning"]> }) {
  const t = useTranslations("model");
  const locale = useAppLocale();
  return (
    <p
      className="border-destructive/40 bg-destructive/10 text-foreground rounded-md border px-2 py-1.5 text-xs leading-snug"
      role="alert"
    >
      <span className="font-semibold">{t("pilotWarningTitle")} </span>
      {t("pilotWarning", {
        auc: formatNumber(warning.roc_auc, locale, 2),
        lo: formatNumber(warning.ci95[0], locale, 2),
        hi: formatNumber(warning.ci95[1], locale, 2),
        n: formatNumber(warning.positives, locale),
        from: warning.years[0],
        to: warning.years[1],
      })}
    </p>
  );
}
