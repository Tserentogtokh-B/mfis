"use client";

import { Layer, Source } from "react-map-gl/maplibre";

import type { MapLayer } from "@/lib/api";
import { RAMPS } from "@/lib/catalog";
import { TITILER_URL } from "@/lib/config";
import { discreteColormap, sampleRamp } from "@/lib/palettes";

/** Build a TiTiler XYZ tile URL for a registered COG layer (CLAUDE.md §3, §6.3). */
export function tileUrl(layer: MapLayer, year: number): string {
  const params = new URLSearchParams({ url: `file://${layer.cog_path}` });
  const legend = layer.legend_json;
  const [min, max] = legend.rescale ?? [0, 1];
  const ramp = RAMPS[legend.colormap ?? layer.palette];
  if (ramp && Number.isInteger(min) && Number.isInteger(max) && max - min < 256) {
    // Discrete classes: one colour per integer value; cumulative layers follow the timeline.
    const colors = sampleRamp(ramp, max - min + 1);
    const visibleMax =
      legend.temporal === "cumulative" ? year - (legend.value_offset ?? 0) : Number.POSITIVE_INFINITY;
    params.set("colormap", JSON.stringify(discreteColormap(colors, min, visibleMax)));
  } else {
    params.set("colormap_name", layer.palette);
    params.set("rescale", `${min},${max}`);
  }
  return `${TITILER_URL}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?${params.toString()}`;
}

/** Active COG layers as MapLibre raster sources, drawn beneath the AOI outline. */
export function RasterLayers({
  layers,
  year,
  beforeId,
  bounds,
}: {
  layers: MapLayer[];
  year: number;
  beforeId?: string;
  bounds?: [number, number, number, number];
}) {
  return (
    <>
      {layers.map((layer) => {
        const url = tileUrl(layer, year);
        return (
          <Source
            key={layer.slug}
            id={`raster-${layer.slug}`}
            type="raster"
            tiles={[url]}
            tileSize={256}
            minzoom={4}
            maxzoom={14}
            bounds={bounds}
            attribution={layer.source_attribution}
          >
            <Layer
              id={`raster-${layer.slug}`}
              type="raster"
              beforeId={beforeId}
              paint={{ "raster-opacity": 0.9, "raster-resampling": "nearest" }}
            />
          </Source>
        );
      })}
    </>
  );
}
