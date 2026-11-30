"use client";

import { useQuery } from "@tanstack/react-query";
import { memo, useEffect, useState } from "react";
import { Layer, Source } from "react-map-gl/maplibre";

import { hatchUrl, registerHatchProtocol } from "@/components/map/hatch-protocol";
import type { MapLayer } from "@/lib/api";
import { CLASS_LEGENDS, RAMPS, RANGE_LEGENDS } from "@/lib/catalog";
import { TITILER_URL } from "@/lib/config";
import { classColormap, discreteColormap, rangeColormap, sampleRamp } from "@/lib/palettes";
import { useReducedMotion } from "@/lib/use-reduced-motion";

/** Group anchors (invisible background layers) that keep rasters in a fixed stacking order. */
export const ANCHORS = { base: "anchor-base", data: "anchor-data", overlay: "anchor-overlay" } as const;

const FADE_MS = 450;

function tilesBase(params: URLSearchParams): string {
  return `${TITILER_URL}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?${params.toString()}`;
}

/** Build a TiTiler XYZ tile URL for a registered COG layer (CLAUDE.md §3, §6.3). */
export function tileUrl(layer: MapLayer, year: number): string {
  const params = new URLSearchParams({ url: `file://${layer.cog_path}` });
  const legend = layer.legend_json;
  if (legend.bidx) params.set("bidx", String(legend.bidx));
  if (legend.display_nodata !== undefined) params.set("nodata", String(legend.display_nodata));
  const [min, max] = legend.rescale ?? [0, 1];
  const ramp = RAMPS[legend.colormap ?? layer.palette];
  const classes = CLASS_LEGENDS[layer.slug];
  const ranges = RANGE_LEGENDS[layer.slug];
  if (legend.type === "classes" && classes) {
    params.set("colormap", JSON.stringify(classColormap(classes.classes, classes.opacity)));
  } else if (legend.type === "ranges" && ranges) {
    params.set("colormap", JSON.stringify(rangeColormap(ranges)));
  } else if (layer.palette === "none" || layer.palette === "rgb") {
    // Single-band greyscale (e.g. hillshade): TiTiler renders it as-is.
  } else if (
    ramp &&
    !legend.continuous &&
    Number.isInteger(min) &&
    Number.isInteger(max) &&
    max - min < 256
  ) {
    // Discrete classes: one colour per integer value; cumulative layers follow the timeline.
    const colors = sampleRamp(ramp, max - min + 1);
    const visibleMax =
      legend.temporal === "cumulative" ? year - (legend.value_offset ?? 0) : Number.POSITIVE_INFINITY;
    params.set("colormap", JSON.stringify(discreteColormap(colors, min, visibleMax)));
  } else {
    params.set("colormap_name", layer.palette);
    params.set("rescale", `${min},${max}`);
  }
  return tilesBase(params);
}

/** Low-confidence band (`legend_json.low_confidence_bidx`, value 1) drawn as grey hatching. */
export function lowConfidenceUrl(layer: MapLayer): string | null {
  const bidx = layer.legend_json.low_confidence_bidx;
  if (typeof bidx !== "number") return null;
  const params = new URLSearchParams({ url: `file://${layer.cog_path}`, bidx: String(bidx) });
  params.set("colormap", JSON.stringify(classColormap([{ value: 1, color: "#52525B" }], 1)));
  return hatchUrl(tilesBase(params));
}

type Bbox = [number, number, number, number];

/** Geographic extent of a COG from TiTiler (keeps MapLibre from requesting empty tiles). */
function useCogBounds(cogPath: string) {
  return useQuery({
    queryKey: ["cog-bounds", cogPath],
    queryFn: async ({ signal }): Promise<Bbox> => {
      const url = `${TITILER_URL}/cog/info.geojson?url=${encodeURIComponent(`file://${cogPath}`)}`;
      const resp = await fetch(url, { signal });
      if (!resp.ok) throw new Error(`TiTiler info ${resp.status}`);
      const body = (await resp.json()) as { bbox: Bbox };
      return body.bbox;
    },
    staleTime: Number.POSITIVE_INFINITY,
  });
}

type Frame = { url: string; key: number };

/**
 * One raster that cross-fades when its tile URL changes (year, colormap): the new source is
 * added with opacity 0 and fades in while the previous one fades out and is then removed.
 * Keying sources by URL also guarantees the map never keeps showing the previous year's tiles.
 */
function CogRaster({
  layer,
  year,
  beforeId,
  opacity,
}: {
  layer: MapLayer;
  year: number;
  beforeId: string;
  opacity: number;
}) {
  const bounds = useCogBounds(layer.cog_path);
  const reduced = useReducedMotion();
  const url = tileUrl(layer, year);
  const [frames, setFrames] = useState<Frame[]>([{ url, key: 0 }]);
  const [shown, setShown] = useState(0);

  if (frames[frames.length - 1].url !== url) {
    const key = frames[frames.length - 1].key + 1;
    setFrames(reduced ? [{ url, key }] : [...frames.slice(-1), { url, key }]);
  }
  const newest = frames[frames.length - 1].key;

  useEffect(() => {
    const raf = requestAnimationFrame(() => setShown(newest));
    if (frames.length < 2) return () => cancelAnimationFrame(raf);
    const timer = window.setTimeout(() => setFrames((f) => f.slice(-1)), FADE_MS + 100);
    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(timer);
    };
  }, [newest, frames.length]);

  if (!bounds.data) return null;
  return (
    <>
      {frames.map((frame) => {
        const id = `raster-${layer.slug}-${frame.key}`;
        const target = frame.key === newest ? (shown === newest ? opacity : 0) : 0;
        return (
          <Source
            key={id}
            id={id}
            type="raster"
            tiles={[frame.url]}
            tileSize={256}
            minzoom={4}
            maxzoom={14}
            bounds={bounds.data}
            attribution={layer.source_attribution}
          >
            <Layer
              id={id}
              type="raster"
              beforeId={beforeId}
              paint={{
                "raster-opacity": reduced ? opacity : target,
                "raster-opacity-transition": { duration: reduced ? 0 : FADE_MS, delay: 0 },
                "raster-fade-duration": reduced ? 0 : 250,
                "raster-resampling": "nearest",
              }}
            />
          </Source>
        );
      })}
    </>
  );
}

function LowConfidenceRaster({ layer }: { layer: MapLayer }) {
  const bounds = useCogBounds(layer.cog_path);
  const url = lowConfidenceUrl(layer);
  useEffect(registerHatchProtocol, []);
  if (!bounds.data || !url) return null;
  const id = `raster-${layer.slug}-lowconf`;
  return (
    <Source id={id} type="raster" tiles={[url]} tileSize={256} minzoom={4} maxzoom={14} bounds={bounds.data}>
      <Layer id={id} type="raster" beforeId={ANCHORS.overlay} paint={{ "raster-resampling": "nearest" }} />
    </Source>
  );
}

/** Active COG layers as MapLibre raster sources, stacked below the group anchor ``beforeId``. */
export const RasterLayers = memo(function RasterLayers({
  layers,
  year,
  beforeId,
  opacity = 1,
}: {
  layers: MapLayer[];
  year: number;
  beforeId: string;
  opacity?: number;
}) {
  return (
    <>
      {layers.map((layer) => (
        <CogRaster key={layer.slug} layer={layer} year={year} beforeId={beforeId} opacity={opacity} />
      ))}
      {layers.map((layer) => (
        <LowConfidenceRaster key={`${layer.slug}-lowconf`} layer={layer} />
      ))}
    </>
  );
});
