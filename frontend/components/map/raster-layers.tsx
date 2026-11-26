"use client";

import { useQuery } from "@tanstack/react-query";
import { Layer, Source } from "react-map-gl/maplibre";

import type { MapLayer } from "@/lib/api";
import { CLASS_LEGENDS, RAMPS } from "@/lib/catalog";
import { TITILER_URL } from "@/lib/config";
import { LOW_CONFIDENCE, classColormap, discreteColormap, sampleRamp } from "@/lib/palettes";

function tilesBase(params: URLSearchParams): string {
  return `${TITILER_URL}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?${params.toString()}`;
}

/** Build a TiTiler XYZ tile URL for a registered COG layer (CLAUDE.md §3, §6.3). */
export function tileUrl(layer: MapLayer, year: number): string {
  const params = new URLSearchParams({ url: `file://${layer.cog_path}` });
  const legend = layer.legend_json;
  if (legend.bidx) params.set("bidx", String(legend.bidx));
  const [min, max] = legend.rescale ?? [0, 1];
  const ramp = RAMPS[legend.colormap ?? layer.palette];
  const classes = CLASS_LEGENDS[layer.slug];
  if (legend.type === "classes" && classes) {
    params.set("colormap", JSON.stringify(classColormap(classes.classes, classes.opacity)));
  } else if (layer.palette === "none" || layer.palette === "rgb") {
    // Single-band greyscale (e.g. hillshade): TiTiler renders it as-is.
  } else if (ramp && Number.isInteger(min) && Number.isInteger(max) && max - min < 256) {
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

/** Grey overlay of the low-confidence band (`legend_json.low_confidence_bidx`, value 1). */
export function lowConfidenceUrl(layer: MapLayer): string | null {
  const bidx = layer.legend_json.low_confidence_bidx;
  if (typeof bidx !== "number") return null;
  const params = new URLSearchParams({ url: `file://${layer.cog_path}`, bidx: String(bidx) });
  const colormap = classColormap([{ value: 1, color: LOW_CONFIDENCE.color }], LOW_CONFIDENCE.opacity);
  params.set("colormap", JSON.stringify(colormap));
  return tilesBase(params);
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

function CogRaster({
  layer,
  year,
  beforeId,
  opacity,
}: {
  layer: MapLayer;
  year: number;
  beforeId?: string;
  opacity: number;
}) {
  const bounds = useCogBounds(layer.cog_path);
  if (!bounds.data) return null;
  return (
    <Source
      id={`raster-${layer.slug}`}
      type="raster"
      tiles={[tileUrl(layer, year)]}
      tileSize={256}
      minzoom={4}
      maxzoom={14}
      bounds={bounds.data}
      attribution={layer.source_attribution}
    >
      <Layer
        id={`raster-${layer.slug}`}
        type="raster"
        beforeId={beforeId}
        paint={{ "raster-opacity": opacity, "raster-resampling": "nearest" }}
      />
    </Source>
  );
}

function LowConfidenceRaster({ layer, beforeId }: { layer: MapLayer; beforeId?: string }) {
  const bounds = useCogBounds(layer.cog_path);
  const url = lowConfidenceUrl(layer);
  if (!bounds.data || !url) return null;
  return (
    <Source
      id={`raster-${layer.slug}-lowconf`}
      type="raster"
      tiles={[url]}
      tileSize={256}
      minzoom={4}
      maxzoom={14}
      bounds={bounds.data}
    >
      <Layer
        id={`raster-${layer.slug}-lowconf`}
        type="raster"
        beforeId={beforeId}
        paint={{ "raster-opacity": 1, "raster-resampling": "nearest" }}
      />
    </Source>
  );
}

/** Active COG layers as MapLibre raster sources (TiTiler tiles, clipped to each COG's extent). */
export function RasterLayers({
  layers,
  year,
  beforeId,
  opacity = 0.9,
}: {
  layers: MapLayer[];
  year: number;
  beforeId?: string;
  opacity?: number;
}) {
  return (
    <>
      {layers.map((layer) => (
        <CogRaster key={layer.slug} layer={layer} year={year} beforeId={beforeId} opacity={opacity} />
      ))}
      {layers.map((layer) => (
        <LowConfidenceRaster key={`${layer.slug}-lowconf`} layer={layer} beforeId={beforeId} />
      ))}
    </>
  );
}
