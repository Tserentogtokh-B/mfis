"use client";

import { useTranslations } from "next-intl";

import { Link } from "@/i18n/navigation";
import { API_URL, REFERENCE_ENABLED } from "@/lib/config";
import { cn } from "@/lib/utils";

const API_DOCS = API_URL.replace(/\/api\/v1\/?$/, "/api/docs/");

/** Disclaimer (§9.5) plus links to sources, glossary and API docs. */
export function FooterLinks({ className }: { className?: string }) {
  const t = useTranslations("footer");
  return (
    <div className={cn("text-muted-foreground flex flex-col gap-1 text-[11px] leading-snug", className)}>
      <p>{t("disclaimer")}</p>
      <nav className="flex flex-wrap gap-x-3 gap-y-0.5" aria-label={t("sources")}>
        <Link href="/sources" className="hover:text-foreground underline-offset-4 hover:underline">
          {t("sources")}
        </Link>
        <Link href="/glossary" className="hover:text-foreground underline-offset-4 hover:underline">
          {t("glossary")}
        </Link>
        {REFERENCE_ENABLED && (
          <Link href="/reference" className="hover:text-foreground underline-offset-4 hover:underline">
            {t("reference")}
          </Link>
        )}
        <a
          href={API_DOCS}
          target="_blank"
          rel="noreferrer"
          className="hover:text-foreground underline-offset-4 hover:underline"
        >
          {t("api")}
        </a>
      </nav>
    </div>
  );
}
