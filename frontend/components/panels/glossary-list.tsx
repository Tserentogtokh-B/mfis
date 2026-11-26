"use client";

import { useTranslations } from "next-intl";

import { PageShell } from "@/components/layout/page-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { useErrorMessage, useGlossary } from "@/lib/queries";
import { useAppLocale } from "@/lib/use-app-locale";

/** Glossary page body (CLAUDE.md §9.3): definition, range, meaning of high values. */
export function GlossaryList() {
  const t = useTranslations("glossaryPage");
  const locale = useAppLocale();
  const glossary = useGlossary();
  const errorMessage = useErrorMessage();

  return (
    <PageShell title={t("title")} intro={t("intro")} nav="glossary">
      {glossary.isPending && (
        <div className="grid gap-3 sm:grid-cols-2" aria-busy="true">
          <span className="sr-only">{t("loading")}</span>
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-40 rounded-xl" />
          ))}
        </div>
      )}
      {glossary.isError && (
        <p role="alert" className="text-destructive">
          {t("error")} {errorMessage(glossary.error)}
        </p>
      )}
      {glossary.data && (
        <dl className="grid gap-3 sm:grid-cols-2">
          {glossary.data.terms.map((term) => (
            <div key={term.key} id={term.key} className="bg-card flex flex-col gap-2 rounded-xl border p-4">
              <dt className="text-[15px] font-semibold">
                {locale === "mn" ? term.term_mn : term.term_en}
              </dt>
              <dd className="flex flex-col gap-2 text-[13px] leading-relaxed">
                <p>{locale === "mn" ? term.definition_mn : term.definition_en}</p>
                <p>
                  <span className="text-muted-foreground">{t("range")}: </span>
                  <span className="tabular-nums">{locale === "mn" ? term.range_mn : term.range_en}</span>
                </p>
                <p>
                  <span className="text-muted-foreground">{t("highMeans")}: </span>
                  {locale === "mn" ? term.high_means_mn : term.high_means_en}
                </p>
              </dd>
            </div>
          ))}
        </dl>
      )}
    </PageShell>
  );
}
