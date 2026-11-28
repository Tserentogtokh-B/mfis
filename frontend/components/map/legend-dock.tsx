"use client";

import { ChevronDown, X } from "lucide-react";
import { useTranslations } from "next-intl";

import {
  FIRES_SLUG,
  FiresDetail,
  LayerDetail,
  LIVE_SLUG,
  LiveFiresDetail,
} from "@/components/panels/layer-panel";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { groupBySlug, pickLayer } from "@/lib/layers";
import { useLayers } from "@/lib/queries";
import { useDashboard } from "@/lib/store";

/** Floating legends of the switched-on data layers (desktop), newest first. */
export function LegendDock({ hidden }: { hidden: ReadonlySet<string> }) {
  const t = useTranslations();
  const active = useDashboard((s) => s.activeLayers);
  const toggleLayer = useDashboard((s) => s.toggleLayer);
  const year = useDashboard((s) => s.year);
  const layers = useLayers();
  const bySlug = groupBySlug(layers.data ?? []);
  const shown = active.filter((slug) => !hidden.has(slug)).reverse();
  if (shown.length === 0) return null;

  return (
    <section
      aria-label={t("nav.legends")}
      className="scroll-thin pointer-events-auto absolute bottom-10 left-3 z-10 hidden max-h-[calc(100%-5rem)] w-80 flex-col gap-2 overflow-y-auto lg:flex"
    >
      {shown.map((slug) => {
        const choice = pickLayer(bySlug.get(slug), year);
        const title = t(`layers.items.${slug as "forest-mask"}`);
        return (
          <Collapsible
            key={slug}
            defaultOpen
            className="bg-card/95 animate-in fade-in-0 slide-in-from-left-3 rounded-2xl border shadow-lg backdrop-blur duration-300"
          >
            <div className="flex items-center gap-1 py-1.5 pr-1.5 pl-3">
              <CollapsibleTrigger className="group flex min-w-0 flex-1 items-center gap-1.5 text-left text-[13px] font-semibold outline-none">
                <ChevronDown className="size-3.5 shrink-0 transition-transform group-data-[state=closed]:-rotate-90" aria-hidden />
                <span className="truncate">{title}</span>
              </CollapsibleTrigger>
              <button
                type="button"
                onClick={() => toggleLayer(slug)}
                className="text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:ring-ring/50 rounded-full p-1 outline-none focus-visible:ring-3"
                aria-label={`${t("nav.hide")}: ${title}`}
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </div>
            <CollapsibleContent className="collapsible-anim px-1 pb-1">
              {slug === FIRES_SLUG ? (
                <FiresDetail />
              ) : slug === LIVE_SLUG ? (
                <LiveFiresDetail />
              ) : (
                <LayerDetail layer={choice.layer} years={choice.years} />
              )}
            </CollapsibleContent>
          </Collapsible>
        );
      })}
    </section>
  );
}
