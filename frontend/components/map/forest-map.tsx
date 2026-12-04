"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import { Home, Maximize2, Mountain, MousePointerClick } from "lucide-react";
import * as maplibregl from "maplibre-gl";
import type { ErrorEvent, ExpressionSpecification, MapLayerMouseEvent } from "maplibre-gl";
import { useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import MapGL, {
  AttributionControl,
  Layer,
  NavigationControl,
  ScaleControl,
  Source,
  type MapRef,
} from "react-map-gl/maplibre";
import { toast } from "sonner";
import { create } from "zustand";

import { BrandMark } from "@/components/brand";
import { DrawControl } from "@/components/map/draw-control";
import { LiveFires } from "@/components/map/live-fires";
import { PixelProbe } from "@/components/map/pixel-probe";
import { ANCHORS, RasterLayers } from "@/components/map/raster-layers";
import { TERRAIN_SLUG, useCogBounds, useTerrain } from "@/components/map/terrain";
import { BASE_LAYERS } from "@/components/panels/layer-panel";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { BASEMAPS, INITIAL_VIEW, MARTIN_URL, MONGOLIA_BOUNDS } from "@/lib/config";
import { groupBySlug, pickLayer } from "@/lib/layers";
import { ADMIN_STYLE, AOI_STYLE, FIRMS_POINT } from "@/lib/palettes";
import { useAoi, useErrorMessage, useLayers, usePilotAoi, useSelectAdminUnit } from "@/lib/queries";
import { useDashboard } from "@/lib/store";
import { useAppLocale } from "@/lib/use-app-locale";
import { useReducedMotion } from "@/lib/use-reduced-motion";

const ADMIN_SOURCE = "admin-units";
const ADMIN_LAYER = "admin_unit";
const SUM_FILL = "sum-hit";
const AIMAG_FILL = "aimag-hit";
/** Sums are clickable (and outlined) from this zoom; below it a click selects the aimag. */
const SUM_ZOOM = 5.5;
const isSum: ExpressionSpecification = ["==", ["get", "level"], "sum"];
const isAimag: ExpressionSpecification = ["==", ["get", "level"], "aimag"];

/** Hover tooltip state outside React's map tree, so mouse moves re-render only the tooltip. */
const useHover = create<{ name: string; x: number; y: number } | null>(() => null);

function HoverTooltip() {
  const hover = useHover();
  if (!hover) return null;
  return (
    <div
      className="bg-popover/95 text-popover-foreground pointer-events-none absolute z-10 rounded-md border px-2 py-1 text-xs font-medium shadow-md backdrop-blur"
      style={{ left: hover.x + 12, top: hover.y + 12 }}
    >
      {hover.name}
    </div>
  );
}

/** Context rasters drawn under basemap labels and under data layers. */
const BASE_LAYER_SLUGS = new Set<string>(BASE_LAYERS.map((b) => b.slug));
/** Layers that are not TiTiler rasters (vector or GeoJSON). */
const NON_RASTER = new Set(["active-fires", "live-fires"]);

function firstSymbolLayer(map: maplibregl.Map): string | undefined {
  return map.getStyle().layers?.find((l) => l.type === "symbol")?.id;
}

// Serve MapLibre's worker from public/ (see scripts/copy-maplibre-worker.mjs).
maplibregl.setWorkerUrl(new URL("/maplibre/maplibre-gl-worker.mjs", window.location.href).href);

/** Main MapLibre map: basemap, admin boundaries (Martin MVT), layers, AOI (CLAUDE.md §6.1). */
export default function ForestMap() {
  const t = useTranslations();
  const locale = useAppLocale();
  const { resolvedTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  const reduced = useReducedMotion();
  const mapRef = useRef<MapRef>(null);
  const hoverId = useRef<number | null>(null);
  const tileErrorShown = useRef(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [labelLayerId, setLabelLayerId] = useState<string | undefined>(undefined);
  const [styleKey, setStyleKey] = useState(0);

  usePilotAoi();
  const aoiId = useDashboard((s) => s.aoiId);
  const fit = useDashboard((s) => s.fit);
  const showBoundaries = useDashboard((s) => s.showBoundaries);
  const requestFit = useDashboard((s) => s.requestFit);
  const aoi = useAoi(aoiId);
  const year = useDashboard((s) => s.year);
  const activeSlugs = useDashboard((s) => s.activeLayers);
  const firesOn = activeSlugs.includes("active-fires");
  const liveOn = activeSlugs.includes("live-fires");
  const layers = useLayers();
  const { baseLayers, dataLayers } = useMemo(() => {
    const bySlug = groupBySlug(layers.data ?? []);
    const active = activeSlugs
      .filter((slug) => !NON_RASTER.has(slug))
      .map((slug) => pickLayer(bySlug.get(slug), year).layer)
      .filter((l): l is NonNullable<typeof l> => l !== null);
    return {
      baseLayers: active.filter((l) => BASE_LAYER_SLUGS.has(l.slug)),
      dataLayers: active.filter((l) => !BASE_LAYER_SLUGS.has(l.slug)),
    };
  }, [layers.data, activeSlugs, year]);
  const select = useSelectAdminUnit();
  const errorMessage = useErrorMessage();
  const terrain3d = useDashboard((s) => s.terrain3d);
  const setTerrain3d = useDashboard((s) => s.setTerrain3d);
  const dem = layers.data?.find((l) => l.slug === TERRAIN_SLUG) ?? null;
  const demBounds = useCogBounds(dem?.cog_path ?? null);

  // A basemap that never finishes loading (blocked tiles, WebGL failure) shows an error.
  useEffect(() => {
    if (loaded) return;
    const id = window.setTimeout(() => setFailed(true), 30_000);
    return () => window.clearTimeout(id);
  }, [loaded]);

  // Fit requests from the store (search selection, "fit" buttons, initial pilot).
  useEffect(() => {
    const map = mapRef.current;
    if (!fit || !map || !loaded) return;
    const [minx, miny, maxx, maxy] = fit.bbox;
    const wide = map.getContainer().clientWidth > 640;
    map.fitBounds(
      [
        [minx, miny],
        [maxx, maxy],
      ],
      { padding: wide ? 72 : 32, duration: reduced ? 0 : 1100, maxZoom: 10, essential: true },
    );
  }, [fit, loaded, reduced]);

  // Selected AOI outline "draws itself" (marching dashes) for a moment after selection.
  useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !aoi.data || reduced) return;
    const steps: [number, number, number][] = [
      [0, 4, 3],
      [0.5, 4, 2.5],
      [1, 4, 2],
      [1.5, 4, 1.5],
      [2, 4, 1],
      [2.5, 4, 0.5],
      [3, 4, 0],
      [0, 0.5, 3, 3.5],
      [0, 1, 3, 3],
      [0, 1.5, 3, 2.5],
      [0, 2, 3, 2],
      [0, 2.5, 3, 1.5],
      [0, 3, 3, 1],
      [0, 3.5, 3, 0.5],
    ] as unknown as [number, number, number][];
    let i = 0;
    let frame = 0;
    let last = 0;
    const until = performance.now() + 2200;
    const tick = (now: number) => {
      if (!map.getLayer("aoi-line")) return;
      if (now > until) {
        map.setPaintProperty("aoi-line", "line-dasharray", [1, 0]);
        return;
      }
      frame = requestAnimationFrame(tick);
      if (now - last < 50) return;
      last = now;
      map.setPaintProperty("aoi-line", "line-dasharray", steps[i % steps.length]);
      i += 1;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [aoi.data, reduced, styleKey]);

  const setHoverState = useCallback((id: number | null) => {
    const map = mapRef.current?.getMap();
    if (!map || !map.getSource(ADMIN_SOURCE)) return;
    if (hoverId.current !== null) {
      map.setFeatureState(
        { source: ADMIN_SOURCE, sourceLayer: ADMIN_LAYER, id: hoverId.current },
        { hover: false },
      );
    }
    hoverId.current = id;
    if (id !== null) {
      map.setFeatureState({ source: ADMIN_SOURCE, sourceLayer: ADMIN_LAYER, id }, { hover: true });
    }
  }, []);

  const [probe, setProbe] = useState<{ x: number; y: number; lon: number; lat: number } | null>(null);

  const onMouseMove = useCallback(
    (e: MapLayerMouseEvent) => {
      setProbe({ x: e.point.x, y: e.point.y, lon: e.lngLat.lng, lat: e.lngLat.lat });
      const f = e.features?.[0];
      const canvas = mapRef.current?.getMap().getCanvas();
      if (!f || f.id === undefined) {
        if (hoverId.current !== null) setHoverState(null);
        useHover.setState(null, true);
        if (canvas) canvas.style.cursor = "";
        return;
      }
      const id = Number(f.id);
      if (hoverId.current !== id) setHoverState(id);
      const props = f.properties as { name_mn?: string; name_en?: string };
      useHover.setState(
        { name: (locale === "mn" ? props.name_mn : props.name_en) ?? "", x: e.point.x, y: e.point.y },
        true,
      );
      if (canvas) canvas.style.cursor = "pointer";
    },
    [locale, setHoverState],
  );

  const onMouseLeave = useCallback(() => {
    setProbe(null);
    setHoverState(null);
    useHover.setState(null, true);
  }, [setHoverState]);

  const onClick = useCallback(
    (e: MapLayerMouseEvent) => {
      const f = e.features?.[0];
      if (!f || f.id === undefined) return;
      select.mutate(Number(f.id), {
        onError: (err) => toast.error(t("search.selectError"), { description: errorMessage(err) }),
      });
    },
    [select, t, errorMessage],
  );

  const initialised = useRef(false);
  const init = useCallback((map: maplibregl.Map) => {
    if (initialised.current) return;
    initialised.current = true;
    // Start with the attribution collapsed to its (i) button; it expands on click.
    map.getContainer().querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show");
    setLabelLayerId(firstSymbolLayer(map) ?? "");
    map.on("style.load", () => {
      setLabelLayerId(firstSymbolLayer(map) ?? "");
      setStyleKey((k) => k + 1);
    });
    setLoaded(true);
    setFailed(false);
  }, []);

  const onError = useCallback(
    (e: ErrorEvent & { sourceId?: string }) => {
      if (!loaded) {
        console.warn("map error", e.error);
        return;
      }
      // One toast per session for failing data tiles (basemap glyph/sprite misses are ignored).
      if (e.sourceId && !tileErrorShown.current && !e.sourceId.startsWith("openmaptiles")) {
        tileErrorShown.current = true;
        toast.warning(t("map.tileError"));
      }
    },
    [loaded, t],
  );

  const colors = useMemo(
    () => ({
      aoiLine: dark ? AOI_STYLE.lineDark : AOI_STYLE.line,
      aoiCasing: dark ? AOI_STYLE.casingDark : AOI_STYLE.casing,
      aimag: dark ? ADMIN_STYLE.aimagDark : ADMIN_STYLE.aimag,
      sum: dark ? ADMIN_STYLE.sumDark : ADMIN_STYLE.sum,
      hover: dark ? ADMIN_STYLE.hoverDark : ADMIN_STYLE.hover,
    }),
    [dark],
  );

  const mapLocale = useMemo(
    () => ({
      "NavigationControl.ZoomIn": t("map.zoomIn"),
      "NavigationControl.ZoomOut": t("map.zoomOut"),
      "NavigationControl.ResetBearing": t("map.resetBearing"),
      "AttributionControl.ToggleAttribution": t("map.attribution"),
    }),
    [t],
  );

  const visibility = showBoundaries ? "visible" : "none";
  const anchorsReady = loaded && labelLayerId !== undefined;

  useTerrain(mapRef, {
    ready: anchorsReady,
    enabled: terrain3d,
    cogPath: dem?.cog_path ?? null,
    bounds: demBounds.data,
    attribution: "Copernicus DEM GLO-30 © DLR e.V. / Airbus DS",
    dark,
    reduced,
    beforeId: ANCHORS.base,
    styleKey,
  });

  return (
    <div className="bg-map-surface relative h-full w-full" role="region" aria-label={t("map.label")}>
      <PixelProbe layers={dataLayers} point={probe} />
      <MapGL
        ref={mapRef}
        mapLib={maplibregl}
        initialViewState={INITIAL_VIEW}
        mapStyle={dark ? BASEMAPS.dark : BASEMAPS.light}
        locale={mapLocale}
        maxBounds={[
          MONGOLIA_BOUNDS[0][0] - 15,
          MONGOLIA_BOUNDS[0][1] - 8,
          MONGOLIA_BOUNDS[1][0] + 15,
          MONGOLIA_BOUNDS[1][1] + 6,
        ]}
        minZoom={3}
        maxZoom={15}
        dragRotate={terrain3d}
        pitchWithRotate={terrain3d}
        touchPitch={terrain3d}
        maxPitch={70}
        attributionControl={false}
        interactiveLayerIds={showBoundaries ? [SUM_FILL, AIMAG_FILL] : []}
        onMouseMove={onMouseMove}
        onMouseLeave={onMouseLeave}
        onClick={onClick}
        onLoad={(e) => init(e.target)}
        // Show the map as soon as the style is ready instead of waiting for every tile.
        onStyleData={(e) => {
          if (!loaded && e.target.isStyleLoaded()) init(e.target);
        }}
        onError={onError}
        style={{ width: "100%", height: "100%" }}
      >
        {anchorsReady && (
          <>
            {/* Stacking: basemap < context rasters < data rasters < hatching < labels. */}
            {[ANCHORS.base, ANCHORS.data, ANCHORS.overlay].map((id) => (
              <Layer
                key={`${id}-${styleKey}`}
                id={id}
                type="background"
                layout={{ visibility: "none" }}
                beforeId={labelLayerId || undefined}
              />
            ))}
            <RasterLayers layers={baseLayers} year={year} beforeId={ANCHORS.base} />
            <RasterLayers layers={dataLayers} year={year} beforeId={ANCHORS.data} />
          </>
        )}

        <Source
          id={ADMIN_SOURCE}
          type="vector"
          url={`${MARTIN_URL}/${ADMIN_LAYER}`}
          promoteId="id"
          attribution="geoBoundaries (ODbL / CC BY 3.0 IGO)"
        >
          <Layer
            id={AIMAG_FILL}
            type="fill"
            source-layer={ADMIN_LAYER}
            filter={isAimag}
            maxzoom={SUM_ZOOM}
            layout={{ visibility }}
            paint={{
              "fill-color": colors.hover,
              "fill-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.1, 0],
            }}
          />
          <Layer
            id={SUM_FILL}
            type="fill"
            source-layer={ADMIN_LAYER}
            filter={isSum}
            minzoom={SUM_ZOOM}
            layout={{ visibility }}
            paint={{
              "fill-color": colors.hover,
              "fill-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.1, 0],
            }}
          />
          <Layer
            id="sum-line"
            type="line"
            source-layer={ADMIN_LAYER}
            filter={isSum}
            minzoom={SUM_ZOOM}
            layout={{ visibility, "line-join": "round" }}
            paint={{
              "line-color": colors.sum,
              "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.4, 9, 1],
              "line-dasharray": [3, 2],
            }}
          />
          <Layer
            id="aimag-line"
            type="line"
            source-layer={ADMIN_LAYER}
            filter={isAimag}
            layout={{ visibility, "line-join": "round" }}
            paint={{
              "line-color": colors.aimag,
              "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.6, 9, 1.6],
            }}
          />
          <Layer
            id="admin-hover-line"
            type="line"
            source-layer={ADMIN_LAYER}
            layout={{ visibility }}
            paint={{
              "line-color": colors.hover,
              "line-width": 1.8,
              "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.95, 0],
            }}
          />
        </Source>

        {aoi.data && (
          <Source id="aoi" type="geojson" data={aoi.data}>
            <Layer
              id="aoi-fill"
              type="fill"
              paint={{ "fill-color": colors.aoiLine, "fill-opacity": AOI_STYLE.fillOpacity }}
            />
            <Layer
              id="aoi-casing"
              type="line"
              layout={{ "line-join": "round" }}
              paint={{ "line-color": colors.aoiCasing, "line-width": 5, "line-opacity": 0.9 }}
            />
            <Layer
              id="aoi-line"
              type="line"
              layout={{ "line-join": "round" }}
              paint={{ "line-color": colors.aoiLine, "line-width": 2.25 }}
            />
          </Source>
        )}

        {firesOn && (
          <Source
            id="fires"
            type="vector"
            url={`${MARTIN_URL}/fire_event`}
            attribution="NASA FIRMS (LANCE / EOSDIS)"
          >
            <Layer
              id="fires-points"
              type="circle"
              source-layer="fire_event"
              filter={["==", ["slice", ["to-string", ["get", "acq_datetime"]], 0, 4], String(year)]}
              paint={{
                "circle-color": FIRMS_POINT.color,
                "circle-stroke-color": ["case", ["==", ["get", "in_forest"], true], FIRMS_POINT.stroke, FIRMS_POINT.other],
                "circle-stroke-width": 1.2,
                "circle-opacity": ["case", ["==", ["get", "in_forest"], true], 0.85, 0],
                "circle-radius": [
                  "interpolate",
                  ["linear"],
                  ["zoom"],
                  4,
                  ["interpolate", ["linear"], ["coalesce", ["get", "frp"], 1], 0, 1.8, 100, 3.5, 500, 6],
                  10,
                  ["interpolate", ["linear"], ["coalesce", ["get", "frp"], 1], 0, 4, 100, 7, 500, 11],
                ],
              }}
            />
          </Source>
        )}

        {loaded && <LiveFires visible={liveOn} />}

        <NavigationControl position="top-right" showCompass visualizePitch={terrain3d} />
        <ScaleControl position="bottom-left" unit="metric" maxWidth={120} />
        <AttributionControl position="bottom-right" compact />

        {/* Custom controls under the navigation buttons */}
        <div className="absolute top-[106px] right-[10px] flex flex-col gap-1.5">
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                size="icon-sm"
                variant="outline"
                className="bg-card size-[29px] shadow-sm"
                aria-label={t("map.fit")}
                disabled={!aoi.data}
                onClick={() => aoi.data && requestFit(aoi.data.bbox)}
              >
                <Maximize2 aria-hidden />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="left">{t("map.fit")}</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                size="icon-sm"
                variant="outline"
                className="bg-card size-[29px] shadow-sm"
                aria-label={t("map.home")}
                onClick={() =>
                  requestFit([
                    MONGOLIA_BOUNDS[0][0],
                    MONGOLIA_BOUNDS[0][1],
                    MONGOLIA_BOUNDS[1][0],
                    MONGOLIA_BOUNDS[1][1],
                  ])
                }
              >
                <Home aria-hidden />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="left">{t("map.home")}</TooltipContent>
          </Tooltip>
          {loaded && <DrawControl />}
          {dem && (
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  size="icon-sm"
                  variant={terrain3d ? "default" : "outline"}
                  className={terrain3d ? "size-[29px] shadow-sm" : "bg-card size-[29px] shadow-sm"}
                  aria-label={terrain3d ? t("map.terrainOff") : t("map.terrainOn")}
                  aria-pressed={terrain3d}
                  disabled={!demBounds.data}
                  onClick={() => setTerrain3d(!terrain3d)}
                >
                  <Mountain aria-hidden />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left" className="max-w-56">
                {terrain3d ? t("map.terrainOff") : t("map.terrainOn")}
                <span className="block opacity-80">{t("map.terrainHint")}</span>
              </TooltipContent>
            </Tooltip>
          )}
        </div>
      </MapGL>

      {/* Hint chip */}
      <div className="pointer-events-none absolute top-3 left-1/2 hidden -translate-x-1/2 sm:block">
        <div className="bg-card/90 text-muted-foreground animate-in fade-in-0 slide-in-from-top-2 flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs shadow-sm backdrop-blur duration-700">
          <MousePointerClick className="size-3.5" aria-hidden />
          {t("map.clickHint")}
        </div>
      </div>

      <HoverTooltip />

      {!loaded && (
        <div
          className="bg-map-surface text-muted-foreground absolute inset-0 grid place-items-center"
          role="status"
        >
          <div className="flex flex-col items-center gap-3">
            <span className={failed ? "opacity-60" : "map-loader"} aria-hidden>
              <BrandMark className="size-12" />
            </span>
            <p className="text-sm">{failed ? t("map.loadError") : t("map.loading")}</p>
          </div>
        </div>
      )}
    </div>
  );
}
