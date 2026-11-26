"use client";

import { ArrowLeft } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { BrandMark } from "@/components/brand";
import { FooterLinks } from "@/components/layout/footer-links";
import { Button } from "@/components/ui/button";
import { Link } from "@/i18n/navigation";

/** Simple scrolling shell for text pages (sources, glossary). */
export function PageShell({
  title,
  intro,
  children,
}: {
  title: string;
  intro: string;
  children: ReactNode;
}) {
  const t = useTranslations();
  return (
    <div className="h-dvh overflow-y-auto">
      <header className="bg-card sticky top-0 z-10 border-b">
        <div className="mx-auto flex h-14 max-w-4xl items-center gap-3 px-4">
          <Link href="/" className="flex items-center gap-2.5" aria-label={t("sourcesPage.back")}>
            <BrandMark />
            <span className="font-bold tracking-tight">{t("app.name")}</span>
          </Link>
          <div className="flex-1" />
          <Button asChild variant="ghost" size="sm" className="gap-1.5">
            <Link href="/">
              <ArrowLeft aria-hidden />
              {t("sourcesPage.back")}
            </Link>
          </Button>
        </div>
      </header>
      <main className="mx-auto flex max-w-4xl flex-col gap-6 px-4 py-8">
        <div className="flex flex-col gap-2">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="text-muted-foreground max-w-2xl text-[15px] leading-relaxed">{intro}</p>
        </div>
        {children}
        <FooterLinks className="border-t pt-4" />
      </main>
    </div>
  );
}
