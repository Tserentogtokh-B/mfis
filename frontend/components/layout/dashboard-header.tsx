"use client";

import { ChevronDown, FileDown, Layers, PanelRightOpen, Search } from "lucide-react";
import { useTranslations } from "next-intl";

import { SiteHeader, navControl } from "@/components/layout/site-header";
import { LayerPanelContent } from "@/components/panels/layer-panel";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { YEAR_RANGE } from "@/lib/config";
import { useDashboard } from "@/lib/store";
import { cn } from "@/lib/utils";

const YEARS = Array.from(
  { length: YEAR_RANGE.max - YEAR_RANGE.min + 1 },
  (_, i) => YEAR_RANGE.max - i,
);

function LayersMenu() {
  const t = useTranslations();
  const active = useDashboard((s) => s.activeLayers);
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" className={cn(navControl, "data-[state=open]:bg-[var(--nav-hover)]")}>
          <Layers className="size-4" aria-hidden />
          {t("nav.layers")}
          {active.length > 0 && (
            <span className="rounded-full bg-emerald-400/90 px-1.5 text-[11px] font-semibold text-emerald-950 tabular-nums">
              {active.length}
            </span>
          )}
          <ChevronDown className="size-3.5 opacity-70" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        sideOffset={12}
        className="scroll-thin max-h-[min(70vh,640px)] w-[min(92vw,720px)] overflow-y-auto rounded-2xl p-1"
      >
        <LayerPanelContent details={false} className="grid gap-x-6 gap-y-4 sm:grid-cols-2" />
      </PopoverContent>
    </Popover>
  );
}

function YearSelect() {
  const t = useTranslations("topbar");
  const year = useDashboard((s) => s.year);
  const setYear = useDashboard((s) => s.setYear);
  return (
    <Select value={String(year)} onValueChange={(v) => setYear(Number(v))}>
      <SelectTrigger
        size="sm"
        aria-label={t("yearAria")}
        className="h-10 w-[96px] rounded-full border-[var(--nav-border)] bg-transparent text-[var(--nav-foreground)] tabular-nums hover:bg-[var(--nav-hover)] dark:bg-transparent [&_svg]:text-[var(--nav-muted)]"
      >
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

/** Dashboard header: site navigation plus layers menu, region search, year and PDF. */
export function DashboardHeader() {
  const t = useTranslations();
  const setSearchOpen = useDashboard((s) => s.setSearchOpen);
  const setMobileAnalysisOpen = useDashboard((s) => s.setMobileAnalysisOpen);
  return (
    <SiteHeader
      active="dashboard"
      stripRight={t("nav.pilot")}
      navExtra={<LayersMenu />}
      mobileExtra={<LayerPanelContent />}
      actions={
        <>
          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            className={cn(navControl, "border border-[var(--nav-border)] xl:min-w-56")}
            aria-haspopup="dialog"
            aria-label={t("topbar.search")}
          >
            <Search className="size-4" aria-hidden />
            <span className="hidden xl:inline">{t("topbar.search")}</span>
            <kbd className="ml-auto hidden rounded bg-white/10 px-1.5 text-[10px] xl:inline">Ctrl K</kbd>
          </button>
          <div className="hidden md:block">
            <YearSelect />
          </div>
          <Tooltip>
            <TooltipTrigger asChild>
              {/* span keeps the tooltip reachable while the button is disabled */}
              <span tabIndex={0} className="hidden rounded-full sm:inline-flex">
                <button
                  type="button"
                  disabled
                  className={cn(
                    navControl,
                    "bg-emerald-500/90 text-emerald-950 hover:bg-emerald-500 disabled:opacity-60",
                  )}
                >
                  <FileDown className="size-4" aria-hidden />
                  <span className="hidden 2xl:inline">{t("topbar.pdf")}</span>
                </button>
              </span>
            </TooltipTrigger>
            <TooltipContent>{t("topbar.pdfSoon")}</TooltipContent>
          </Tooltip>
          <button
            type="button"
            className={cn(navControl, "size-10 justify-center px-0 lg:hidden")}
            aria-label={t("topbar.analysis")}
            onClick={() => setMobileAnalysisOpen(true)}
          >
            <PanelRightOpen className="size-4" aria-hidden />
          </button>
        </>
      }
    />
  );
}
