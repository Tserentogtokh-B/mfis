"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import { Home, Maximize2, MousePointerClick } from "lucide-react";
import * as maplibregl from "maplibre-gl";
import type { ExpressionSpecification, MapLayerMouseEvent } from "maplibre-gl";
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

import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { BASEMAPS, INITIAL_VIEW, MARTIN_URL, MONGOLIA_BOUNDS } from "@/lib/config";
import { AOI_STYLE, FIRMS_POINT } from "@/lib/palettes";
import { RasterLayers } from "@/components/map/raster-layers";
import { BASE_LAYERS } from "@/components/panels/layer-panel";
import { groupBySlug, pickLayer } from "@/lib/layers";
import { useAoi, useErrorMessage, useLayers, usePilotAoi, useSelectAdminUnit } from "@/lib/queries";
import { useDashboard } from "@/lib/store";
import { useAppLocale } from "@/lib/use-app-locale";

const ADMIN_SOURCE = "admin-units";
const ADMIN_LAYER = "admin_unit";
const SUM_FILL = "sum-hit";
const isSum: ExpressionSpecification = ["==", ["get", "level"], "sum"];
const isAimag: ExpressionSpecification = ["==", ["get", "level"], "aimag"];

type Hover = { id: number; name: string; x: number; y: number } | null;

/** Context rasters drawn under basemap labels and under data layers. */
const BASE_LAYER_SLUGS = new Set<string>(BASE_LAYERS.map((b) => b.slug));

function firstSymbolLayer(map: maplibregl.Map): string | undefined {
  return map.getStyle().layers?.find((l) => l.type === "symbol")?.id;
}

// Serve MapLibre's worker from public/ (see scripts/copy-maplibre-worker.mjs).
maplibregl.setWorkerUrl(new URL("/maplibre/maplibre-gl-worker.mjs", window.location.href).href);

/** Main MapLibre map: basemap, admin boundaries (Martin MVT), selected AOI (CLAUDE.md §6.1). */
export default function ForestMap() {
  const t = useTranslations();
  const locale = useAppLocale();
  const { resolvedTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  const mapRef = useRef<MapRef>(null);
  const hoverId = useRef<number | null>(null);
  const [hover, setHover] = useState<Hover>(null);
  const [loaded, setLoaded] = useState(false);

  usePilotAoi();
  const aoiId = useDashboard((s) => s.aoiId);
  const fit = useDashboard((s) => s.fit);
  const showBoundaries = useDashboard((s) => s.showBoundaries);
  const requestFit = useDashboard((s) => s.requestFit);
  const aoi = useAoi(aoiId);
  const year = useDashboard((s) => s.year);
  const activeSlugs = useDashboard((s) => s.activeLayers);
  const firesOn = activeSlugs.includes("active-fires");
  const layers = useLayers();
  const bySlug = groupBySlug(layers.data ?? []);
  const activeLayers = activeSlugs
    .map((slug) => pickLayer(bySlug.get(slug), year).layer)
    .filter((l): l is NonNullable<typeof l> => l !== null);
  const baseLayers = activeLayers.filter((l) => BASE_LAYER_SLUGS.has(l.slug));
  const dataLayers = activeLayers.filter((l) => !BASE_LAYER_SLUGS.has(l.slug));
  const [labelLayerId, setLabelLayerId] = useState<string | undefined>(undefined);
  const [mapInstance, setMapInstance] = useState<maplibregl.Map | null>(null);
  const anchorBelowLabels =
    labelLayerId && mapInstance?.getLayer(labelLayerId) ? labelLayerId : SUM_FILL;
  const firstDataId = dataLayers.length > 0 ? `raster-${dataLayers[0].slug}` : undefined;
  // Only anchor to layers that already exist (data rasters appear once their bounds load).
  const anchorBelowData =
    firstDataId && mapInstance?.getLayer(firstDataId) ? firstDataId : anchorBelowLabels;
  const select = useSelectAdminUnit();
  const errorMessage = useErrorMessage();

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
      { padding: wide ? 72 : 32, duration: 900, maxZoom: 10 },
    );
  }, [fit, loaded]);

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

  const onMouseMove = useCallback(
    (e: MapLayerMouseEvent) => {
      const f = e.features?.[0];
      if (!f || f.id === undefined) {
        setHoverState(null);
        setHover(null);
        return;
      }
      const id = Number(f.id);
      if (hoverId.current !== id) setHoverState(id);
      const props = f.properties as { name_mn?: string; name_en?: string };
      setHover({
        id,
        name: (locale === "mn" ? props.name_mn : props.name_en) ?? "",
        x: e.point.x,
        y: e.point.y,
      });
    },
    [locale, setHoverState],
  );

  const onMouseLeave = useCallback(() => {
    setHoverState(null);
    setHover(null);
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

  const colors = useMemo(
    () => ({
      aoiLine: dark ? AOI_STYLE.lineDark : AOI_STYLE.line,
      aoiCasing: dark ? AOI_STYLE.casingDark : AOI_STYLE.casing,
      aimag: dark ? "#a1a1aa" : "#52525b",
      sum: dark ? "#71717a" : "#a1a1aa",
      hover: dark ? "#4ade80" : "#166534",
    }),
    [dark],
  );

  const visibility = showBoundaries ? "visible" : "none";

  return (
    <div className="bg-map-surface relative h-full w-full" role="region" aria-label={t("map.label")}>
      <MapGL
        ref={mapRef}
        mapLib={maplibregl}
        initialViewState={INITIAL_VIEW}
        mapStyle={dark ? BASEMAPS.dark : BASEMAPS.light}
        maxBounds={[
          MONGOLIA_BOUNDS[0][0] - 15,
          MONGOLIA_BOUNDS[0][1] - 8,
          MONGOLIA_BOUNDS[1][0] + 15,
          MONGOLIA_BOUNDS[1][1] + 6,
        ]}
        minZoom={3}
        maxZoom={15}
        dragRotate={false}
        pitchWithRotate={false}
        attributionControl={false}
        interactiveLayerIds={showBoundaries ? [SUM_FILL] : []}
        onMouseMove={onMouseMove}
        onMouseLeave={onMouseLeave}
        onClick={onClick}
        onLoad={(e) => {
          // Start with the attribution collapsed to its (i) button; it expands on click.
          e.target
            .getContainer()
            .querySelector(".maplibregl-ctrl-attrib")
            ?.classList.remove("maplibregl-compact-show");
          setMapInstance(e.target);
          setLabelLayerId(firstSymbolLayer(e.target));
          e.target.on("style.load", () => setLabelLayerId(firstSymbolLayer(e.target)));
          setLoaded(true);
        }}
        onError={(e) => {
          if (!loaded) console.warn("map error", e.error);
        }}
        cursor={hover ? "pointer" : "grab"}
        style={{ width: "100%", height: "100%" }}
      >
        <Source
          id={ADMIN_SOURCE}
          type="vector"
          url={`${MARTIN_URL}/${ADMIN_LAYER}`}
          promoteId="id"
          attribution="geoBoundaries (ODbL / CC BY 3.0 IGO)"
        >
          <Layer
            id={SUM_FILL}
            type="fill"
            source-layer={ADMIN_LAYER}
            filter={isSum}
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
            minzoom={5}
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
            id="sum-hover-line"
            type="line"
            source-layer={ADMIN_LAYER}
            filter={isSum}
            layout={{ visibility }}
            paint={{
              "line-color": colors.hover,
              "line-width": 1.6,
              "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.9, 0],
            }}
          />
        </Source>

        {loaded && (
          <>
            <RasterLayers
              layers={baseLayers.filter((l) => l.slug === "s2-truecolor")}
              year={year}
              opacity={1}
              beforeId={
                mapInstance?.getLayer("raster-hillshade") ? "raster-hillshade" : anchorBelowData
              }
            />
            <RasterLayers
              layers={baseLayers.filter((l) => l.slug === "hillshade")}
              year={year}
              opacity={dark ? 0.5 : 0.4}
              beforeId={anchorBelowData}
            />
            <RasterLayers layers={dataLayers} year={year} beforeId={SUM_FILL} />
          </>
        )}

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
                "circle-stroke-color": FIRMS_POINT.stroke,
                "circle-stroke-width": 0.8,
                "circle-opacity": 0.9,
                "circle-radius": [
                  "interpolate",
                  ["linear"],
                  ["coalesce", ["get", "frp"], 1],
                  0,
                  2.5,
                  20,
                  4,
                  100,
                  7,
                  500,
                  10,
                ],
              }}
            />
          </Source>
        )}

        <NavigationControl position="top-right" showCompass visualizePitch={false} />
        <ScaleControl position="bottom-left" unit="metric" maxWidth={120} />
        <AttributionControl
          position="bottom-right"
          compact
          customAttribution="Hansen et al. (2013) UMD/Google/USGS/NASA"
        />
      </MapGL>

      {/* Custom controls */}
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
      </div>

      {/* Hint chip */}
      <div className="pointer-events-none absolute top-3 left-1/2 hidden -translate-x-1/2 sm:block">
        <div className="bg-card/90 text-muted-foreground flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs shadow-sm backdrop-blur">
          <MousePointerClick className="size-3.5" aria-hidden />
          {t("map.clickHint")}
        </div>
      </div>

      {hover && (
        <div
          className="bg-popover text-popover-foreground pointer-events-none absolute z-10 rounded-md border px-2 py-1 text-xs font-medium shadow-md"
          style={{ left: hover.x + 12, top: hover.y + 12 }}
        >
          {hover.name}
        </div>
      )}

      {!loaded && (
        <div className="bg-map-surface text-muted-foreground absolute inset-0 grid place-items-center text-sm">
          {t("map.loading")}
        </div>
      )}
    </div>
  );
}
