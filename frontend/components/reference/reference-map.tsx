"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import * as maplibregl from "maplibre-gl";
import type { StyleSpecification } from "maplibre-gl";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef } from "react";
import MapGL, { Layer, NavigationControl, ScaleControl, Source, type MapRef } from "react-map-gl/maplibre";

import { tileUrl } from "@/components/map/raster-layers";
import type { MapLayer, ReferenceSample } from "@/lib/api";
import { BASEMAPS } from "@/lib/config";
import { REFERENCE_SQUARE } from "@/lib/palettes";

maplibregl.setWorkerUrl(new URL("/maplibre/maplibre-gl-worker.mjs", window.location.href).href);

export type ReferenceBasemap = "imagery" | "s2" | "osm";

/** Esri World Imagery (sub-metre where available): display only, for visual interpretation. */
const IMAGERY_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    imagery: {
      type: "raster",
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
      tileSize: 256,
      maxzoom: 19,
      attribution: "Imagery © Esri, Maxar, Earthstar Geographics, and the GIS User Community",
    },
  },
  layers: [
    { id: "bg", type: "background", paint: { "background-color": "#1f2933" } },
    { id: "imagery", type: "raster", source: "imagery" },
  ],
};

/** Square of a sample as GeoJSON (falls back to ±15 m around the centre). */
export function footprintFeature(sample: ReferenceSample): GeoJSON.Feature<GeoJSON.Polygon> {
  let ring = sample.footprint;
  if (!ring) {
    const dLat = 15 / 111_320;
    const dLon = 15 / (111_320 * Math.cos((sample.lat * Math.PI) / 180));
    ring = [
      [sample.lon - dLon, sample.lat + dLat],
      [sample.lon + dLon, sample.lat + dLat],
      [sample.lon + dLon, sample.lat - dLat],
      [sample.lon - dLon, sample.lat - dLat],
      [sample.lon - dLon, sample.lat + dLat],
    ];
  }
  return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [ring] } };
}

function s2Style(layer: MapLayer): StyleSpecification {
  return {
    version: 8,
    sources: {
      s2: {
        type: "raster",
        tiles: [tileUrl(layer, layer.year ?? 2025)],
        tileSize: 256,
        maxzoom: 15,
        attribution: layer.source_attribution,
      },
    },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": "#1f2933" } },
      { id: "s2", type: "raster", source: "s2", paint: { "raster-resampling": "nearest" } },
    ],
  };
}

/** Map centred on one reference square, on Sentinel-2 true colour or the OSM basemap. */
export default function ReferenceMap({
  sample,
  basemap,
  truecolor,
}: {
  sample: ReferenceSample;
  basemap: ReferenceBasemap;
  truecolor: MapLayer | null;
}) {
  const t = useTranslations("reference");
  const mapRef = useRef<MapRef>(null);
  const feature = useMemo(() => footprintFeature(sample), [sample]);
  const style =
    basemap === "imagery"
      ? IMAGERY_STYLE
      : basemap === "s2" && truecolor
        ? s2Style(truecolor)
        : BASEMAPS.light;

  useEffect(() => {
    mapRef.current?.flyTo({ center: [sample.lon, sample.lat], zoom: 16, duration: 600 });
  }, [sample.lon, sample.lat]);

  return (
    <MapGL
      ref={mapRef}
      mapLib={maplibregl}
      initialViewState={{ longitude: sample.lon, latitude: sample.lat, zoom: 16 }}
      mapStyle={style}
      style={{ width: "100%", height: "100%" }}
      maxZoom={18}
      attributionControl={{ compact: true }}
      aria-label={t("mapLabel", { id: sample.sample_id })}
    >
      <NavigationControl position="top-right" showCompass={false} />
      <ScaleControl position="bottom-left" unit="metric" />
      <Source id="square" type="geojson" data={feature}>
        <Layer
          id="square-halo"
          type="line"
          paint={{ "line-color": REFERENCE_SQUARE.halo, "line-width": 5, "line-opacity": 0.6 }}
        />
        <Layer
          id="square-line"
          type="line"
          paint={{ "line-color": REFERENCE_SQUARE.line, "line-width": 2.5 }}
        />
      </Source>
    </MapGL>
  );
}
