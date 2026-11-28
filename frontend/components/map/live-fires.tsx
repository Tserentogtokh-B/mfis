"use client";

import type { ExpressionSpecification, MapLayerMouseEvent } from "maplibre-gl";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { Layer, Popup, Source, useMap } from "react-map-gl/maplibre";

import type { LiveFires as LiveFiresData } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { LIVE_FIRE } from "@/lib/palettes";
import { useLiveFires } from "@/lib/queries";
import { useAppLocale } from "@/lib/use-app-locale";
import { useReducedMotion } from "@/lib/use-reduced-motion";

export const LIVE_SOURCE = "live-fires";
const POINTS = "live-fires-points";
const PULSE = "live-fires-pulse";
const LIVE_HOURS = 7 * 24;
const FRESH_HOURS = 24;
const PULSE_MS = 1800;

type Picked = LiveFiresData["features"][number] | null;

/** Detections of the last 7 days from the NRT feed; the last 24 hours pulse (§9, live). */
export function LiveFires({ visible }: { visible: boolean }) {
  const t = useTranslations("live");
  const locale = useAppLocale();
  const { current: mapRef } = useMap();
  const reduced = useReducedMotion();
  const fires = useLiveFires(LIVE_HOURS, visible);
  const [picked, setPicked] = useState<Picked>(null);

  const data = useMemo(() => fires.data ?? { type: "FeatureCollection" as const, features: [] }, [fires.data]);

  // Pulse: grow and fade a halo around fresh detections (static halo with reduced motion).
  useEffect(() => {
    const map = mapRef?.getMap();
    if (!map || !visible || reduced) return;
    let frame = 0;
    let last = 0;
    const tick = (now: number) => {
      frame = requestAnimationFrame(tick);
      if (now - last < 33 || !map.getLayer(PULSE)) return; // ~30 fps is enough
      last = now;
      const phase = (now % PULSE_MS) / PULSE_MS;
      map.setPaintProperty(PULSE, "circle-radius", 5 + 16 * phase);
      map.setPaintProperty(PULSE, "circle-opacity", 0.55 * (1 - phase));
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [mapRef, visible, reduced]);

  // Click a point for its details; pointer cursor while hovering points.
  useEffect(() => {
    const map = mapRef?.getMap();
    if (!map || !visible) return;
    const onClick = (e: MapLayerMouseEvent) => {
      const id = e.features?.[0]?.id;
      setPicked(data.features.find((f) => f.id === id) ?? null);
    };
    const enter = () => (map.getCanvas().style.cursor = "pointer");
    const leave = () => (map.getCanvas().style.cursor = "");
    map.on("click", POINTS, onClick);
    map.on("mouseenter", POINTS, enter);
    map.on("mouseleave", POINTS, leave);
    return () => {
      map.off("click", POINTS, onClick);
      map.off("mouseenter", POINTS, enter);
      map.off("mouseleave", POINTS, leave);
    };
  }, [mapRef, visible, data]);

  if (!visible) return null;
  const fresh: ExpressionSpecification = ["<", ["get", "age_h"], FRESH_HOURS];
  return (
    <>
      <Source id={LIVE_SOURCE} type="geojson" data={data} attribution="NASA FIRMS (LANCE / EOSDIS)">
        <Layer
          id={PULSE}
          type="circle"
          filter={fresh}
          paint={{
            "circle-color": LIVE_FIRE.halo,
            "circle-radius": reduced ? 10 : 6,
            "circle-opacity": reduced ? 0.35 : 0.5,
            "circle-blur": 0.35,
          }}
        />
        <Layer
          id={POINTS}
          type="circle"
          paint={{
            "circle-color": ["case", fresh, LIVE_FIRE.fresh, LIVE_FIRE.color],
            "circle-stroke-color": "#FFFFFF",
            "circle-stroke-width": ["case", fresh, 1.4, 0.8],
            "circle-opacity": ["case", fresh, 1, 0.7],
            "circle-radius": [
              "interpolate",
              ["linear"],
              ["zoom"],
              4,
              ["interpolate", ["linear"], ["coalesce", ["get", "frp"], 1], 0, 3, 100, 5, 500, 7],
              10,
              ["interpolate", ["linear"], ["coalesce", ["get", "frp"], 1], 0, 5, 100, 9, 500, 13],
            ],
          }}
        />
      </Source>
      {picked && (
        <Popup
          longitude={picked.geometry.coordinates[0]}
          latitude={picked.geometry.coordinates[1]}
          onClose={() => setPicked(null)}
          closeButton
          closeOnClick={false}
          maxWidth="260px"
          className="mfis-popup"
        >
          <div className="flex flex-col gap-1 text-xs">
            <p className="text-sm font-semibold">{t("popupTitle")}</p>
            <p>
              <span className="text-muted-foreground">{t("popupTime")}: </span>
              {formatDateTime(picked.properties.acq_datetime, locale)}
            </p>
            <p className="tabular-nums">
              <span className="text-muted-foreground">{t("popupFrp")}: </span>
              {picked.properties.frp === null ? "—" : `${formatNumber(picked.properties.frp, locale, 1)} MW`}
            </p>
            <p>
              <span className="text-muted-foreground">{t("popupConf")}: </span>
              {t(`conf.${picked.properties.confidence as "n"}`)}
            </p>
            <p>
              <span className="text-muted-foreground">{t("popupForest")}: </span>
              {picked.properties.in_forest ? t("yes") : t("no")}
            </p>
            <p className="text-muted-foreground border-t pt-1">{picked.properties.source}</p>
          </div>
        </Popup>
      )}
    </>
  );
}
