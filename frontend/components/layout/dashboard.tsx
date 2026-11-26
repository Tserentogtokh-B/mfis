"use client";

import { PanelRightOpen } from "lucide-react";
import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";

import { FooterLinks } from "@/components/layout/footer-links";
import { RegionSearch } from "@/components/layout/region-search";
import { TopBar } from "@/components/layout/top-bar";
import { AnalysisPanel, AnalysisPanelContent } from "@/components/panels/analysis-panel";
import { LayerPanel, LayerPanelContent } from "@/components/panels/layer-panel";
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

/** Map-centred analyst dashboard (CLAUDE.md §6.1). */
export function Dashboard() {
  const t = useTranslations();
  const mobileLayersOpen = useDashboard((s) => s.mobileLayersOpen);
  const setMobileLayersOpen = useDashboard((s) => s.setMobileLayersOpen);
  const mobileAnalysisOpen = useDashboard((s) => s.mobileAnalysisOpen);
  const setMobileAnalysisOpen = useDashboard((s) => s.setMobileAnalysisOpen);

  return (
    <div className="flex h-dvh flex-col">
      <a
        href="#map"
        className="bg-primary text-primary-foreground sr-only z-50 rounded-md px-3 py-2 focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        {t("app.skipToMap")}
      </a>
      <TopBar />
      <div className="relative flex min-h-0 flex-1">
        <LayerPanel />
        <main id="map" className="relative min-w-0 flex-1" tabIndex={-1}>
          <ForestMap />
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

      <Sheet open={mobileLayersOpen} onOpenChange={setMobileLayersOpen}>
        <SheetContent side="left" className="w-[88vw] max-w-sm gap-0 p-0">
          <SheetHeader className="border-b">
            <SheetTitle>{t("layers.title")}</SheetTitle>
            <SheetDescription className="sr-only">{t("layers.title")}</SheetDescription>
          </SheetHeader>
          <div className="min-h-0 flex-1 overflow-y-auto">
            <LayerPanelContent />
          </div>
        </SheetContent>
      </Sheet>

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
