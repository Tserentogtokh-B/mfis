"use client";

import { REFERENCE_ENABLED } from "@/lib/config";

import { Globe, Laptop, Menu, Moon, Sun } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import { useState, useSyncExternalStore, useTransition, type ReactNode } from "react";

import { BrandMark } from "@/components/brand";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Link, usePathname, useRouter } from "@/i18n/navigation";
import { LiveStatus } from "@/components/layout/live-status";
import { formatToday } from "@/lib/format";
import { useAppLocale } from "@/lib/use-app-locale";
import { cn } from "@/lib/utils";

const noSubscribe = () => () => {};

/** Today's date, computed on the client only (prerendered HTML must not embed a clock). */
function useToday(locale: "mn" | "en"): string {
  return useSyncExternalStore(
    noSubscribe,
    () => formatToday(new Date(), locale),
    () => "",
  );
}

export type NavKey = "dashboard" | "reference" | "sources" | "glossary";

const NAV: { key: NavKey; href: string }[] = [
  { key: "dashboard", href: "/dashboard" },
  { key: "reference", href: "/reference" },
  { key: "sources", href: "/sources" },
  { key: "glossary", href: "/glossary" },
].filter((n) => REFERENCE_ENABLED || n.key !== "reference") as { key: NavKey; href: string }[];

/** Pill-shaped control on the navy header (white text, subtle hover). */
export const navControl =
  "inline-flex min-h-10 items-center gap-1.5 rounded-full px-3.5 text-sm font-medium whitespace-nowrap text-[var(--nav-muted)] outline-none transition-colors hover:bg-[var(--nav-hover)] hover:text-[var(--nav-foreground)] focus-visible:ring-3 focus-visible:ring-white/40";

export function LocaleSwitch() {
  const t = useTranslations("topbar");
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const [pending, startTransition] = useTransition();
  const next = locale === "mn" ? "en" : "mn";
  return (
    <button
      type="button"
      aria-label={t("language")}
      title={t("language")}
      disabled={pending}
      onClick={() => startTransition(() => router.replace(pathname, { locale: next }))}
      className={cn(navControl, "border border-[var(--nav-border)] px-3 font-semibold tracking-wide")}
    >
      <Globe className="size-4" aria-hidden />
      {locale === "mn" ? "MN" : "EN"}
    </button>
  );
}

export function ThemeMenu() {
  const t = useTranslations("topbar");
  const { theme, setTheme } = useTheme();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label={t("theme")}
          title={t("theme")}
          className={cn(navControl, "size-10 justify-center border border-[var(--nav-border)] px-0")}
        >
          <Sun className="size-4 dark:hidden" aria-hidden />
          <Moon className="hidden size-4 dark:block" aria-hidden />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-44">
        <DropdownMenuRadioGroup value={theme ?? "system"} onValueChange={setTheme}>
          <DropdownMenuRadioItem value="light">
            <Sun aria-hidden /> {t("themeLight")}
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="dark">
            <Moon aria-hidden /> {t("themeDark")}
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="system">
            <Laptop aria-hidden /> {t("themeSystem")}
          </DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/**
 * Site header: a thin date strip and a floating navy navigation pill (logo, pages, page
 * actions, language, theme). ``navExtra`` adds page-specific menus after the page links
 * (e.g. the dashboard's layers menu); ``mobileExtra`` is shown in the mobile menu sheet.
 */
export function SiteHeader({
  active,
  navExtra,
  actions,
  mobileExtra,
  stripRight,
}: {
  active: NavKey;
  navExtra?: ReactNode;
  actions?: ReactNode;
  mobileExtra?: ReactNode;
  stripRight?: ReactNode;
}) {
  const t = useTranslations();
  const locale = useAppLocale();
  const [menuOpen, setMenuOpen] = useState(false);
  const today = useToday(locale);

  const links = NAV.map(({ key, href }) => (
    <Link
      key={key}
      href={href}
      aria-current={key === active ? "page" : undefined}
      className={cn(
        navControl,
        key === active && "bg-[var(--nav-hover)] text-[var(--nav-foreground)]",
        // Between lg and xl only the dashboard link fits beside the page actions; the other
        // pages stay reachable from the menu button.
        key !== "dashboard" && "hidden xl:inline-flex",
      )}
    >
      {t(`nav.${key}`)}
    </Link>
  ));

  return (
    <div className="bg-background/95 relative z-30 shrink-0 px-3 pt-1.5 pb-2 backdrop-blur-xl sm:px-4">
      <div className="text-muted-foreground flex h-7 items-center justify-between gap-3 px-2 text-xs sm:px-4">
        <span className="tabular-nums">{today}</span>
        <span className="truncate">{stripRight ?? t("app.tagline")}</span>
      </div>
      <header className="nav-pill flex h-[58px] items-center gap-2 rounded-full pr-2 pl-2 sm:pl-3">
        <button
          type="button"
          className={cn(navControl, "size-10 justify-center px-0 xl:hidden")}
          aria-label={t("topbar.menu")}
          onClick={() => setMenuOpen(true)}
        >
          <Menu className="size-5" aria-hidden />
        </button>
        <Link href="/" className="flex shrink-0 items-center gap-2.5 rounded-full pr-2 outline-none focus-visible:ring-3 focus-visible:ring-white/40">
          <BrandMark />
          <span className="hidden flex-col leading-tight sm:flex">
            <span className="text-[15px] font-bold tracking-wide uppercase">{t("app.name")}</span>
            <span className="text-[11px] font-medium text-emerald-300">{t("app.short")}</span>
          </span>
        </Link>
        <nav
          aria-label={t("nav.label")}
          className="ml-2 hidden min-w-0 flex-1 items-center gap-0.5 overflow-hidden lg:flex"
        >
          {links[0]}
          {navExtra}
          {links.slice(1)}
        </nav>
        <div className="flex flex-1 items-center justify-end gap-1.5 lg:flex-none">
          <LiveStatus className="hidden md:inline-flex" />
          {actions}
          <LocaleSwitch />
          <ThemeMenu />
        </div>
      </header>

      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent side="left" className="w-[88vw] max-w-sm gap-0 p-0">
          <SheetHeader className="border-b">
            <SheetTitle>{t("topbar.menu")}</SheetTitle>
            <SheetDescription className="sr-only">{t("nav.label")}</SheetDescription>
          </SheetHeader>
          <nav aria-label={t("nav.label")} className="flex flex-col gap-1 border-b p-3">
            {NAV.map(({ key, href }) => (
              <Button
                key={key}
                asChild
                variant={key === active ? "secondary" : "ghost"}
                className="justify-start"
                onClick={() => setMenuOpen(false)}
              >
                <Link href={href} aria-current={key === active ? "page" : undefined}>
                  {t(`nav.${key}`)}
                </Link>
              </Button>
            ))}
          </nav>
          {mobileExtra && <div className="min-h-0 flex-1 overflow-y-auto">{mobileExtra}</div>}
        </SheetContent>
      </Sheet>
    </div>
  );
}

/** Pill tooltip helper for header actions. */
export function NavTooltip({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}
