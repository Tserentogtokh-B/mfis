"use client";

import { useQuery } from "@tanstack/react-query";
import type * as maplibregl from "maplibre-gl";
import type { SkySpecification } from "maplibre-gl";
import { useEffect, useRef, type RefObject } from "react";
import type { MapRef } from "react-map-gl/maplibre";
import { z } from "zod";

import { TITILER_URL } from "@/lib/config";

/**
 * 3D relief for the dashboard map (user decision 2026-11-29: MapLibre terrain is allowed;
 * Three.js / Cesium stay out). The national 90 m Copernicus DEM COG
 * (`pipelines/layers/terrain.py`) is served by TiTiler as Terrarium-encoded tiles and drives
 * both `setTerrain` and a soft hillshade layer; a sky with fog frames the horizon.
 */
export const TERRAIN_SLUG = "terrain-dem";
export const TERRAIN_EXAGGERATION = 1.5;
export const TERRAIN_PITCH = 60;
export const TERRAIN_MAX_ZOOM = 11; // ~90 m cells; MapLibre over-zooms beyond this

const DEM_SOURCE = "terrain-dem";
const SHADE_SOURCE = "terrain-shade";
const SHADE_LAYER = "terrain-hillshade";

/** Terrarium tile URL of a DEM COG; masked cells are encoded as 0 m. */
export function terrainTileUrl(cogPath: string): string {
  const params = new URLSearchParams({
    url: `file://${cogPath}`,
    algorithm: "terrarium",
    algorithm_params: JSON.stringify({ nodata_height: 0 }),
  });
  return `${TITILER_URL}/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?${params.toString()}`;
}

const CogInfoSchema = z.object({ bounds: z.tuple([z.number(), z.number(), z.number(), z.number()]) });

/** Bounds of a COG from TiTiler (so MapLibre never requests tiles outside the DEM). */
export function useCogBounds(cogPath: string | null) {
  return useQuery({
    queryKey: ["cog-bounds", cogPath],
    enabled: cogPath !== null,
    staleTime: Infinity,
    queryFn: async ({ signal }) => {
      const params = new URLSearchParams({ url: `file://${cogPath}` });
      const resp = await fetch(`${TITILER_URL}/cog/info?${params.toString()}`, { signal });
      if (!resp.ok) throw new Error(`cog info ${resp.status}`);
      return CogInfoSchema.parse(await resp.json()).bounds;
    },
  });
}

function sky(dark: boolean): SkySpecification {
  return dark
    ? {
        "sky-color": "#0b1428",
        "horizon-color": "#23344f",
        "fog-color": "#16233a",
        "sky-horizon-blend": 0.6,
        "horizon-fog-blend": 0.7,
        "fog-ground-blend": 0.35,
        "atmosphere-blend": 0.6,
      }
    : {
        "sky-color": "#9fd0f5",
        "horizon-color": "#eaf4ee",
        "fog-color": "#e3efe7",
        "sky-horizon-blend": 0.5,
        "horizon-fog-blend": 0.6,
        "fog-ground-blend": 0.3,
        "atmosphere-blend": 0.8,
      };
}

type TerrainOptions = {
  ready: boolean;
  enabled: boolean;
  cogPath: string | null;
  bounds: [number, number, number, number] | undefined;
  attribution: string;
  dark: boolean;
  reduced: boolean;
  beforeId: string | undefined;
  /** Bumped when the basemap style reloads (sources and layers must be re-added). */
  styleKey: number;
};

/** Switch the map between flat 2D and 3D relief; camera eases only when the mode changes. */
export function useTerrain(mapRef: RefObject<MapRef | null>, o: TerrainOptions): void {
  const wasOn = useRef(false);
  const { ready, enabled, cogPath, bounds, attribution, dark, reduced, beforeId, styleKey } = o;
  useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !ready) return;
    const opts = { ready, enabled, cogPath, bounds, attribution, dark, reduced, beforeId, styleKey };
    try {
      apply(map, opts, wasOn);
    } catch (err) {
      // The basemap style is still (re)loading; the styleKey bump after "style.load" retries.
      console.warn("terrain", err);
    }
  }, [mapRef, ready, enabled, cogPath, bounds, attribution, dark, reduced, beforeId, styleKey]);
}

function apply(map: maplibregl.Map, o: TerrainOptions, wasOn: { current: boolean }): void {
  const duration = o.reduced ? 0 : 1300;
  if (o.enabled && o.cogPath && o.bounds) {
    const source = {
      type: "raster-dem" as const,
      tiles: [terrainTileUrl(o.cogPath)],
      tileSize: 256,
      encoding: "terrarium" as const,
      maxzoom: TERRAIN_MAX_ZOOM,
      bounds: o.bounds,
      attribution: o.attribution,
    };
    if (!map.getSource(DEM_SOURCE)) map.addSource(DEM_SOURCE, source);
    if (!map.getSource(SHADE_SOURCE)) map.addSource(SHADE_SOURCE, { ...source, attribution: "" });
    if (!map.getLayer(SHADE_LAYER)) {
      map.addLayer(
        {
          id: SHADE_LAYER,
          type: "hillshade",
          source: SHADE_SOURCE,
          paint: {
            "hillshade-exaggeration": 0.35,
            "hillshade-shadow-color": o.dark ? "#000000" : "#20402c",
            "hillshade-highlight-color": "#ffffff",
            "hillshade-accent-color": o.dark ? "#000000" : "#20402c",
          },
        },
        o.beforeId && map.getLayer(o.beforeId) ? o.beforeId : undefined,
      );
    }
    map.setTerrain({ source: DEM_SOURCE, exaggeration: TERRAIN_EXAGGERATION });
    map.setSky(sky(o.dark));
    if (!wasOn.current) map.easeTo({ pitch: TERRAIN_PITCH, duration, essential: true });
    wasOn.current = true;
    return;
  }
  if (map.getTerrain()) map.setTerrain(null);
  if (map.getLayer(SHADE_LAYER)) map.removeLayer(SHADE_LAYER);
  for (const id of [SHADE_SOURCE, DEM_SOURCE]) if (map.getSource(id)) map.removeSource(id);
  if (wasOn.current) map.easeTo({ pitch: 0, bearing: 0, duration, essential: true });
  wasOn.current = false;
}
