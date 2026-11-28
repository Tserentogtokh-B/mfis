"use client";

import { PanelRightOpen } from "lucide-react";
import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";

import { DashboardHeader } from "@/components/layout/dashboard-header";
import { FooterLinks } from "@/components/layout/footer-links";
import { RegionSearch } from "@/components/layout/region-search";
import { LegendDock } from "@/components/map/legend-dock";
import { AnalysisPanel, AnalysisPanelContent } from "@/components/panels/analysis-panel";
import { BASE_LAYERS } from "@/components/panels/layer-panel";
import { YearTimeline } from "@/components/timeline/year-timeline";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { useDashboard } from "@/lib/store";

const ForestMap = dynamic(() => import("@/components/map/forest-map"), {
  ssr: false,
  loading: () => <div className="bg-map-surface h-full w-full" />,
});

const BASE_SLUGS: ReadonlySet<string> = new Set(BASE_LAYERS.map((b) => b.slug));

/** Map-centred analyst dashboard under the floating site header (CLAUDE.md §6.1). */
export function Dashboard() {
  const t = useTranslations();
  const mobileAnalysisOpen = useDashboard((s) => s.mobileAnalysisOpen);
  const setMobileAnalysisOpen = useDashboard((s) => s.setMobileAnalysisOpen);

  return (
    <div className="route-enter flex h-dvh flex-col overflow-hidden">
      <a
        href="#map"
        className="bg-primary text-primary-foreground sr-only z-50 rounded-md px-3 py-2 focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        {t("app.skipToMap")}
      </a>
      <DashboardHeader />
      <div className="relative flex min-h-0 flex-1 gap-3 px-3 pb-2 sm:px-4">
        <main
          id="map"
          className="relative min-w-0 flex-1 overflow-hidden rounded-3xl border shadow-sm"
          tabIndex={-1}
        >
          <ForestMap />
          <LegendDock hidden={BASE_SLUGS} />
          <Button
            className="absolute bottom-10 left-1/2 z-10 -translate-x-1/2 gap-2 rounded-full shadow-lg lg:hidden"
            onClick={() => setMobileAnalysisOpen(true)}
          >
            <PanelRightOpen aria-hidden />
            {t("topbar.analysis")}
          </Button>
        </main>
        <AnalysisPanel />
      </div>
      <YearTimeline />

      <RegionSearch />

      <Sheet open={mobileAnalysisOpen} onOpenChange={setMobileAnalysisOpen}>
        <SheetContent side="bottom" className="max-h-[85dvh] gap-0 rounded-t-2xl p-0">
          <SheetHeader className="border-b">
            <SheetTitle>{t("analysis.title")}</SheetTitle>
            <SheetDescription className="sr-only">{t("analysis.title")}</SheetDescription>
          </SheetHeader>
          <div className="min-h-0 flex-1 overflow-y-auto">
            <AnalysisPanelContent />
            <FooterLinks className="border-t px-4 py-3" />
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
