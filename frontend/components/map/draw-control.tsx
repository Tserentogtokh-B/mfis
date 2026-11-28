"use client";

import turfArea from "@turf/area";
import type { Feature, Polygon } from "geojson";
import { PenLine, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";
import { useMap } from "react-map-gl/maplibre";
import { toast } from "sonner";
import { TerraDraw, TerraDrawPolygonMode } from "terra-draw";
import { TerraDrawMapLibreGLAdapter } from "terra-draw-maplibre-gl-adapter";

import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { AOI_MAX_KM2 } from "@/lib/config";
import { formatNumber } from "@/lib/format";
import { UI_COLORS } from "@/lib/palettes";
import { useCreateDrawnAoi, useErrorMessage } from "@/lib/queries";
import { useAppLocale } from "@/lib/use-app-locale";

type HexColor = `#${string}`;

/** Area of a polygon feature in km² (geodesic, @turf/area). */
export function polygonKm2(feature: Feature<Polygon>): number {
  return turfArea(feature) / 1e6;
}

/**
 * "Draw area" tool (CLAUDE.md §2 scenario 1): Terra Draw polygon mode on the MapLibre map.
 * The live area is shown while drawing; on close the polygon becomes the selected AOI
 * (validated, repaired and area-limited again by the API).
 */
export function DrawControl() {
  const t = useTranslations();
  const locale = useAppLocale();
  const { current: mapRef } = useMap();
  const drawRef = useRef<TerraDraw | null>(null);
  const [drawing, setDrawing] = useState(false);
  const [km2, setKm2] = useState<number | null>(null);
  const create = useCreateDrawnAoi();
  const errorMessage = useErrorMessage();

  const stop = useCallback(() => {
    const draw = drawRef.current;
    drawRef.current = null;
    if (draw) {
      draw.clear();
      draw.stop();
    }
    setDrawing(false);
    setKm2(null);
  }, []);

  useEffect(() => stop, [stop]);

  const start = useCallback(() => {
    const map = mapRef?.getMap();
    if (!map || drawRef.current) return;
    const brand = UI_COLORS.primary as HexColor;
    const draw = new TerraDraw({
      adapter: new TerraDrawMapLibreGLAdapter({ map }),
      modes: [
        new TerraDrawPolygonMode({
          styles: {
            fillColor: brand,
            fillOpacity: 0.12,
            outlineColor: brand,
            outlineWidth: 2.5,
            closingPointColor: "#FFFFFF" as HexColor,
            closingPointOutlineColor: brand,
            closingPointWidth: 6,
            closingPointOutlineWidth: 2,
          },
        }),
      ],
    });
    draw.start();
    draw.setMode("polygon");
    draw.on("change", () => {
      const current = draw.getSnapshot().find((f) => f.geometry.type === "Polygon");
      const ring = (current?.geometry as Polygon | undefined)?.coordinates[0];
      setKm2(ring && ring.length >= 4 ? polygonKm2(current as Feature<Polygon>) : null);
    });
    draw.on("finish", (id) => {
      const feature = draw.getSnapshotFeature(id) as Feature<Polygon> | undefined;
      stop();
      if (!feature) return;
      const area = polygonKm2(feature);
      if (area > AOI_MAX_KM2) {
        toast.error(t("draw.tooLarge", { max: `${formatNumber(AOI_MAX_KM2, locale)} км²` }));
        return;
      }
      toast.message(t("draw.created"));
      create.mutate(
        { geometry: feature.geometry, name: t("draw.name") },
        { onError: (err) => toast.error(t("draw.error"), { description: errorMessage(err) }) },
      );
    });
    drawRef.current = draw;
    setDrawing(true);
  }, [mapRef, stop, create, t, locale, errorMessage]);

  const tooLarge = km2 !== null && km2 > AOI_MAX_KM2;
  return (
    <>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            size="icon-sm"
            variant={drawing ? "default" : "outline"}
            className="bg-card data-[active=true]:bg-primary size-[29px] shadow-sm"
            data-active={drawing}
            aria-pressed={drawing}
            aria-label={drawing ? t("draw.cancel") : t("draw.start")}
            onClick={drawing ? stop : start}
          >
            {drawing ? <X aria-hidden /> : <PenLine aria-hidden />}
          </Button>
        </TooltipTrigger>
        <TooltipContent side="left">{drawing ? t("draw.cancel") : t("draw.start")}</TooltipContent>
      </Tooltip>
      {drawing && (
        <div
          role="status"
          className="animate-in fade-in-0 slide-in-from-bottom-2 bg-card/95 pointer-events-none fixed bottom-24 left-1/2 z-20 flex -translate-x-1/2 flex-col items-center gap-0.5 rounded-xl border px-3 py-2 text-xs shadow-lg backdrop-blur"
        >
          <span className="font-medium">{t("draw.hint")}</span>
          {km2 !== null && (
            <span className={tooLarge ? "text-destructive font-semibold tabular-nums" : "text-muted-foreground tabular-nums"}>
              {t("draw.area", { area: `${formatNumber(km2, locale, km2 < 100 ? 1 : 0)} км²` })}
              {tooLarge && ` · ${t("draw.tooLarge", { max: `${formatNumber(AOI_MAX_KM2, locale)} км²` })}`}
            </span>
          )}
        </div>
      )}
    </>
  );
}
