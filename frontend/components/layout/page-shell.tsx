"use client";

import { ChevronRight } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { FooterLinks } from "@/components/layout/footer-links";
import { SiteHeader, type NavKey } from "@/components/layout/site-header";
import { Link } from "@/i18n/navigation";

/** Scrolling shell for text pages (sources, glossary): site header, breadcrumb, content. */
export function PageShell({
  title,
  intro,
  nav,
  children,
}: {
  title: string;
  intro: string;
  nav: NavKey;
  children: ReactNode;
}) {
  const t = useTranslations();
  return (
    <div className="bg-survey h-dvh overflow-y-auto">
      <div className="sticky top-0 z-30">
        <SiteHeader active={nav} />
      </div>
      <main className="mx-auto flex max-w-5xl flex-col gap-6 px-4 py-8 sm:px-8">
        <nav aria-label={t("nav.label")} className="flex items-center gap-2 text-xs font-semibold tracking-[0.18em] uppercase">
          <Link href="/" className="text-muted-foreground hover:text-foreground">
            {t("nav.home")}
          </Link>
          <ChevronRight className="text-muted-foreground size-3.5" aria-hidden />
          <span
            aria-current="page"
            className="border-brand/30 bg-brand-soft text-brand inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5"
          >
            <span className="bg-brand size-1.5 rounded-full" aria-hidden />
            {t(`nav.${nav}`)}
          </span>
        </nav>
        <div className="flex flex-col gap-2">
          <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
          <p className="text-muted-foreground max-w-2xl text-[15px] leading-relaxed">{intro}</p>
        </div>
        {children}
        <FooterLinks className="border-t pt-4" />
      </main>
    </div>
  );
}
