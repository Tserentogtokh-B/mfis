"use client";

import { FileDown, Languages, Laptop, Menu, Moon, PanelRightOpen, Search, Sun } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import { useTransition } from "react";

import { BrandMark } from "@/components/brand";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Kbd } from "@/components/ui/kbd";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { usePathname, useRouter } from "@/i18n/navigation";
import { YEAR_RANGE } from "@/lib/config";
import { useDashboard } from "@/lib/store";

const YEARS = Array.from(
  { length: YEAR_RANGE.max - YEAR_RANGE.min + 1 },
  (_, i) => YEAR_RANGE.max - i,
);

function LocaleSwitch() {
  const t = useTranslations("topbar");
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const [pending, startTransition] = useTransition();
  const next = locale === "mn" ? "en" : "mn";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="sm"
          aria-label={t("language")}
          disabled={pending}
          onClick={() => startTransition(() => router.replace(pathname, { locale: next }))}
          className="gap-1.5 font-semibold tabular-nums"
        >
          <Languages aria-hidden />
          <span>{locale === "mn" ? "МН" : "EN"}</span>
        </Button>
      </TooltipTrigger>
      <TooltipContent>{t("language")}</TooltipContent>
    </Tooltip>
  );
}

function ThemeMenu() {
  const t = useTranslations("topbar");
  const { theme, setTheme } = useTheme();
  return (
    <DropdownMenu>
      <Tooltip>
        <TooltipTrigger asChild>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label={t("theme")}>
              <Sun className="dark:hidden" aria-hidden />
              <Moon className="hidden dark:block" aria-hidden />
            </Button>
          </DropdownMenuTrigger>
        </TooltipTrigger>
        <TooltipContent>{t("theme")}</TooltipContent>
      </Tooltip>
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

function YearSelect() {
  const t = useTranslations("topbar");
  const year = useDashboard((s) => s.year);
  const setYear = useDashboard((s) => s.setYear);
  return (
    <Select value={String(year)} onValueChange={(v) => setYear(Number(v))}>
      <SelectTrigger size="sm" aria-label={t("yearAria")} className="w-[92px] tabular-nums">
        <SelectValue />
      </SelectTrigger>
      <SelectContent position="popper" className="max-h-72">
        {YEARS.map((y) => (
          <SelectItem key={y} value={String(y)} className="tabular-nums">
            {y}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** Top bar (CLAUDE.md §6.1): brand, region search, year, language, theme, PDF. */
export function TopBar() {
  const t = useTranslations();
  const setSearchOpen = useDashboard((s) => s.setSearchOpen);
  const setMobileLayersOpen = useDashboard((s) => s.setMobileLayersOpen);

  return (
    <header className="bg-card relative z-20 flex h-14 shrink-0 items-center gap-2 border-b px-2 sm:gap-3 sm:px-3">
      <Button
        variant="ghost"
        size="icon"
        className="lg:hidden"
        aria-label={t("topbar.layers")}
        onClick={() => setMobileLayersOpen(true)}
      >
        <Menu aria-hidden />
      </Button>

      <div className="flex shrink-0 items-center gap-2.5">
        <BrandMark />
        <div className="hidden min-w-0 flex-col leading-tight md:flex">
          <span className="text-[15px] font-bold tracking-tight">{t("app.name")}</span>
          <span className="text-muted-foreground truncate text-xs">{t("app.tagline")}</span>
        </div>
      </div>

      <div className="flex min-w-0 flex-1 justify-center px-1">
        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          className="border-input bg-background text-muted-foreground hover:bg-accent focus-visible:ring-ring/50 flex h-9 w-full max-w-md items-center gap-2 rounded-lg border px-3 text-left shadow-xs outline-none focus-visible:ring-3"
          aria-haspopup="dialog"
        >
          <Search className="size-4 shrink-0" aria-hidden />
          <span className="flex-1 truncate">{t("topbar.search")}</span>
          <Kbd className="hidden sm:inline-flex">Ctrl K</Kbd>
        </button>
      </div>

      <div className="flex items-center gap-1">
        <div className="hidden items-center gap-2 md:flex">
          <span className="text-muted-foreground text-xs font-medium">{t("topbar.year")}</span>
          <YearSelect />
        </div>
        <LocaleSwitch />
        <ThemeMenu />
        <Tooltip>
          <TooltipTrigger asChild>
            {/* span keeps the tooltip reachable while the button is disabled */}
            <span tabIndex={0} className="hidden rounded-lg sm:inline-flex">
              <Button size="sm" disabled className="gap-1.5">
                <FileDown aria-hidden />
                {t("topbar.pdf")}
              </Button>
            </span>
          </TooltipTrigger>
          <TooltipContent>{t("topbar.pdfSoon")}</TooltipContent>
        </Tooltip>
        <Button
          variant="ghost"
          size="icon"
          className="lg:hidden"
          aria-label={t("topbar.analysis")}
          onClick={() => useDashboard.getState().setMobileAnalysisOpen(true)}
        >
          <PanelRightOpen aria-hidden />
        </Button>
      </div>
    </header>
  );
}
