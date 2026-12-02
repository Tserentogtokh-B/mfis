"use client";

import { useEffect, useRef, useState } from "react";

import type { MapLayer } from "@/lib/api";
import { TITILER_URL } from "@/lib/config";
import { type AppLocale, formatNumber } from "@/lib/format";
import { useAppLocale } from "@/lib/use-app-locale";

/** Layers whose pixel value is meaningful on hover (year or a measured quantity). */
export const PROBE_SLUGS = new Set(["burn-year", "canopy-height", "biomass-cci", "loss-year"]);

const DELAY_MS = 200;

/** Text for one pixel value, or null for no data / "no burn" (pure, unit-tested). */
export function probeText(
  layer: MapLayer,
  value: number | null | undefined,
  locale: AppLocale,
): string | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  const legend = layer.legend_json as { value_offset?: number; display_nodata?: number };
  if (legend.display_nodata !== undefined && value === legend.display_nodata) return null;
  if ([255, 65535, -9999].includes(value)) return null;
  if (legend.value_offset !== undefined) {
    if (value <= 0) return null;
    return String(Math.round(value + legend.value_offset));
  }
  const unit = layer.unit === "Mg/ha" ? "Mg/га" : layer.unit === "m" ? "м" : (layer.unit ?? "");
  return `${formatNumber(value, locale)} ${unit}`.trim();
}

/**
 * Value of the top "value" raster under the cursor (TiTiler ``/cog/point``), shown next to the
 * pointer: e.g. the burn year of a GABAM pixel. Debounced; one request per pause of the mouse.
 */
export function PixelProbe({
  layers,
  point,
}: {
  layers: MapLayer[];
  point: { x: number; y: number; lon: number; lat: number } | null;
}) {
  const locale = useAppLocale();
  const [text, setText] = useState<string | null>(null);
  const seq = useRef(0);
  const layer = [...layers].reverse().find((l) => PROBE_SLUGS.has(l.slug)) ?? null;

  useEffect(() => {
    const id = ++seq.current;
    if (!layer || !point) {
      const t = window.setTimeout(() => setText(null), 0);
      return () => window.clearTimeout(t);
    }
    const ctrl = new AbortController();
    const timer = window.setTimeout(async () => {
      const bidx = (layer.legend_json as { bidx?: number }).bidx ?? 1;
      const url = `${TITILER_URL}/cog/point/${point.lon},${point.lat}?url=${encodeURIComponent(`file://${layer.cog_path}`)}&bidx=${bidx}`;
      try {
        const resp = await fetch(url, { signal: ctrl.signal });
        const body = resp.ok ? ((await resp.json()) as { values?: (number | null)[] }) : null;
        const value = body?.values?.[0];
        if (seq.current === id) {
          const shown = probeText(layer, value, locale);
          setText(
            shown
              ? `${locale === "mn" ? layer.title_mn.split(",")[0] : layer.title_en.split(",")[0]}: ${shown}`
              : null,
          );
        }
      } catch {
        if (seq.current === id) setText(null);
      }
    }, DELAY_MS);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [layer, point, locale]);

  if (!text || !point) return null;
  return (
    <div
      role="status"
      className="bg-card/95 pointer-events-none absolute z-20 rounded-md border px-2 py-1 text-xs font-medium tabular-nums shadow-sm"
      style={{ left: point.x + 14, top: point.y + 14 }}
    >
      {text}
    </div>
  );
}
