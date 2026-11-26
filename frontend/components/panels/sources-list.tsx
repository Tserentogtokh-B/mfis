"use client";

import { CheckCircle2, CircleDashed } from "lucide-react";
import { useTranslations } from "next-intl";

import { PageShell } from "@/components/layout/page-shell";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { useErrorMessage, useSources } from "@/lib/queries";

/** "Эх сурвалж" page body: every dataset with licence and mandatory attribution (§4.3). */
export function SourcesList() {
  const t = useTranslations("sourcesPage");
  const sources = useSources();
  const errorMessage = useErrorMessage();

  return (
    <PageShell title={t("title")} intro={t("intro")} nav="sources">
      {sources.isPending && (
        <div className="grid gap-3" aria-busy="true">
          <span className="sr-only">{t("loading")}</span>
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-28 rounded-xl" />
          ))}
        </div>
      )}
      {sources.isError && (
        <p role="alert" className="text-destructive">
          {t("error")} {errorMessage(sources.error)}
        </p>
      )}
      {sources.data && (
        <ul className="grid gap-3">
          {sources.data.sources.map((s) => (
            <li key={s.slug} className="bg-card flex flex-col gap-2 rounded-xl border p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="text-[15px] font-semibold">{s.title}</h2>
                  {s.provider && (
                    <p className="text-muted-foreground text-xs">
                      {t("provider")}: {s.provider}
                    </p>
                  )}
                </div>
                <span className="text-muted-foreground flex items-center gap-1.5 text-xs">
                  {s.verified ? (
                    <CheckCircle2 className="text-brand size-3.5" aria-hidden />
                  ) : (
                    <CircleDashed className="size-3.5" aria-hidden />
                  )}
                  {s.verified ? t("verified") : t("notVerified")}
                </span>
              </div>
              {s.attribution && (
                <blockquote className="bg-muted/60 rounded-md border-l-2 px-3 py-2 text-[13px] leading-relaxed">
                  <span className="text-muted-foreground mb-0.5 block text-[11px] font-medium">
                    {t("attribution")}
                  </span>
                  {s.attribution}
                </blockquote>
              )}
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                {s.license && (
                  <Badge variant="outline" className="h-5 text-[11px]">
                    {t("license")}: {s.license}
                  </Badge>
                )}
                {s.modules.map((m) => (
                  <Badge key={m} variant="secondary" className="h-5 text-[11px] font-normal">
                    {m}
                  </Badge>
                ))}
              </div>
            </li>
          ))}
        </ul>
      )}
    </PageShell>
  );
}
