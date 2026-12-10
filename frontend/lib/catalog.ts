/**
 * Static catalogue of modules and their planned layers / data sources (CLAUDE.md §2, §4).
 * Layer availability comes from the API (`/layers`); this file only defines order, legend
 * styling and the datasets each module relies on.
 */
import type { ModuleId } from "./api";
import {
  ADMIN_STYLE,
  AOI_STYLE,
  COLORMAPS,
  DNBR_SEVERITY,
  FIRE_RISK,
  FIRMS_POINT,
  FOREST_MASK,
  FWI_CLASSES,
  HEALTH_TREND,
  LIVE_FIRE,
  LOW_CONFIDENCE,
  TREE_SHARE,
  HEALTH_Z,
  SUITABILITY,
  TREE_SPECIES,
} from "./palettes";

export type LegendSpec =
  | { kind: "single"; color: string }
  | { kind: "classes"; colors: readonly string[] }
  | { kind: "ramp"; colormap: string }
  | { kind: "point"; color: string };

/** One colour in a layer's info popover; ``labelKey`` is a message key (§9.2). */
export type InfoSwatch = {
  color: string;
  labelKey: string;
  /** Drawn as a filled square (default), outline, solid or dashed line, dot or hatching. */
  shape?: "fill" | "outline" | "line" | "dashed" | "dot" | "ring" | "hatch";
  opacity?: number;
};

export type InfoColors =
  | { kind: "swatches"; items: readonly InfoSwatch[] }
  | {
      kind: "ramp";
      colors: readonly string[];
      lowKey: string;
      highKey: string;
      extra?: readonly InfoSwatch[];
    }
  /** Natural colours (true-colour image): described in words, not as a key. */
  | { kind: "text"; key: string };

/**
 * Plain-language description of a layer for its "?" popover (§9.1: what it means, how sure,
 * where it comes from). Texts are message keys (`layerInfo.items.<slug>`). Values were checked
 * against data/cog/layers.json (products, pixel size, years), the colormaps in palettes.ts and
 * the timeline logic in lib/layers.ts (2026-12-11).
 */
export type LayerInfo = {
  /** Message key: what the layer shows. */
  what: string;
  colors: InfoColors;
  /** "own" = computed by the MFIS pipelines; "ready" = a published product shown as is. */
  sourceType: "own" | "ready";
  /** Message key: product or method. */
  source: string;
  /** Pixel size of the map grid, metres. */
  resolution?: number;
  /** The grid is in degrees (arc-seconds, 0.1°), so the size in metres is approximate. */
  approx?: boolean;
  /** Confidence used by the summary cards / model registry for this product. */
  confidence?: "low" | "medium";
  /** Years covered (digits and dashes only: the same in every language). */
  years?: string;
  /** Timeline slider: shows that year's map, or every change up to the selected year. */
  timeline?: "year" | "upTo";
  /** Message key of an extra note (limits, status). */
  note?: string;
  /** Not computed yet (the menu shows the layer disabled). */
  pending?: boolean;
};

/** Message keys `layerInfo.items.<slug>.<field>`. */
function infoKey(slug: string, field: string): string {
  return `layerInfo.items.${slug}.${field}`;
}

function infoText(slug: string, note = false): Pick<LayerInfo, "what" | "source" | "note"> {
  return {
    what: infoKey(slug, "what"),
    source: infoKey(slug, "source"),
    ...(note ? { note: infoKey(slug, "note") } : {}),
  };
}

function rampInfo(slug: string, colors: readonly string[], extra?: readonly InfoSwatch[]): InfoColors {
  return { kind: "ramp", colors, lowKey: infoKey(slug, "low"), highKey: infoKey(slug, "high"), extra };
}

function classInfo(
  classes: readonly { color: string; labelKey: string }[],
  prefix: string,
  opacity?: number,
): InfoColors {
  return {
    kind: "swatches",
    items: classes.map((c) => ({ color: c.color, labelKey: `${prefix}.${c.labelKey}`, opacity })),
  };
}

const LOW_CONFIDENCE_SWATCH: InfoSwatch = {
  color: LOW_CONFIDENCE.color,
  labelKey: "layerInfo.lowConfidencePixels",
  shape: "hatch",
};

export type LayerSlug =
  | "disturbance-year"
  | "forest-mask"
  | "ndvi-summer"
  | "tree-species"
  | "loss-year"
  | "burn-severity"
  | "fire-susceptibility"
  | "active-fires"
  | "health-z"
  | "health-trend"
  | "suitability"
  | "biomass"
  | "national-tree-cover"
  | "national-loss-year"
  | "burn-year"
  | "canopy-height"
  | "biomass-cci"
  | "fwi-latest"
  | "fire-danger-daily"
  | "live-fires";

export type LayerSpec = { slug: LayerSlug; legend: LegendSpec; temporal: boolean; info: LayerInfo };

export type ModuleSpec = {
  id: ModuleId;
  layers: LayerSpec[];
  /** Dataset slugs from pipelines/config/datasets.yaml. */
  datasets: string[];
};

const MAGMA = ["#000004", "#3b0f70", "#8c2981", "#de4968", "#fe9f6d", "#fcfdbf"] as const;
const VIRIDIS = ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"] as const;

export const RAMPS: Record<string, readonly string[]> = {
  [COLORMAPS.lossYear]: MAGMA,
  [COLORMAPS.biomass]: VIRIDIS,
};

export const MODULE_CATALOG: readonly ModuleSpec[] = [
  {
    id: "m01",
    layers: [
      {
        slug: "national-tree-cover",
        legend: { kind: "classes", colors: TREE_SHARE.map((c) => c.color) },
        temporal: false,
        info: {
          ...infoText("national-tree-cover", true),
          colors: classInfo(TREE_SHARE, "legend"),
          sourceType: "ready",
          resolution: 30,
          confidence: "low",
          years: "2021",
        },
      },
      {
        slug: "forest-mask",
        legend: { kind: "single", color: FOREST_MASK.color },
        temporal: true,
        info: {
          ...infoText("forest-mask", true),
          colors: {
            kind: "swatches",
            items: [
              { color: FOREST_MASK.color, labelKey: "legend.forest", opacity: FOREST_MASK.opacity },
              LOW_CONFIDENCE_SWATCH,
            ],
          },
          sourceType: "own",
          resolution: 30,
          confidence: "medium",
          years: "2025",
        },
      },
      {
        slug: "ndvi-summer",
        legend: { kind: "ramp", colormap: COLORMAPS.biomass },
        temporal: true,
        info: {
          ...infoText("ndvi-summer", true),
          colors: rampInfo("ndvi-summer", VIRIDIS, [LOW_CONFIDENCE_SWATCH]),
          sourceType: "own",
          resolution: 30,
          years: "2017–2025",
          timeline: "year",
        },
      },
      {
        slug: "tree-species",
        legend: { kind: "classes", colors: TREE_SPECIES.map((s) => s.color) },
        temporal: false,
        info: {
          ...infoText("tree-species", true),
          colors: {
            kind: "swatches",
            items: TREE_SPECIES.map((s) => ({ color: s.color, labelKey: `legend.species.${s.key}` })),
          },
          sourceType: "own",
          pending: true,
        },
      },
    ],
    datasets: ["sentinel2_l2a", "copernicus_dem_glo30", "esa_worldcover"],
  },
  {
    id: "m02",
    layers: [
      {
        slug: "national-loss-year",
        legend: { kind: "ramp", colormap: COLORMAPS.lossYear },
        temporal: true,
        info: {
          ...infoText("national-loss-year", true),
          colors: rampInfo("national-loss-year", MAGMA),
          sourceType: "ready",
          resolution: 30,
          confidence: "low",
          years: "2001–2025",
          timeline: "upTo",
        },
      },
      {
        slug: "disturbance-year",
        legend: { kind: "ramp", colormap: COLORMAPS.lossYear },
        temporal: true,
        info: {
          ...infoText("disturbance-year", true),
          colors: rampInfo("disturbance-year", MAGMA),
          sourceType: "own",
          resolution: 30,
          years: "2000–2025",
          timeline: "upTo",
        },
      },
      {
        slug: "loss-year",
        legend: { kind: "ramp", colormap: COLORMAPS.lossYear },
        temporal: true,
        info: {
          ...infoText("loss-year", true),
          colors: rampInfo("loss-year", MAGMA),
          sourceType: "ready",
          resolution: 30,
          confidence: "low",
          years: "2001–2025",
          timeline: "upTo",
        },
      },
      {
        slug: "burn-year",
        legend: { kind: "ramp", colormap: COLORMAPS.lossYear },
        temporal: true,
        info: {
          ...infoText("burn-year", true),
          colors: rampInfo("burn-year", MAGMA),
          sourceType: "ready",
          resolution: 90,
          approx: true,
          confidence: "low",
          years: "2001–2021",
          timeline: "upTo",
        },
      },
      {
        slug: "burn-severity",
        legend: { kind: "classes", colors: DNBR_SEVERITY.map((c) => c.color) },
        temporal: true,
        info: {
          ...infoText("burn-severity", true),
          colors: classInfo(DNBR_SEVERITY, "legend"),
          sourceType: "own",
          resolution: 30,
          years: "2002, 2006–2009, 2015, 2017, 2019, 2025",
          timeline: "year",
        },
      },
    ],
    datasets: ["landsat_c2_l2", "sentinel2_l2a", "hansen_gfc", "gabam"],
  },
  {
    id: "m03",
    layers: [
      {
        slug: "live-fires",
        legend: { kind: "point", color: LIVE_FIRE.color },
        temporal: false,
        info: {
          ...infoText("live-fires", true),
          colors: {
            kind: "swatches",
            items: [
              { color: LIVE_FIRE.fresh, labelKey: "legend.live.new", shape: "dot" },
              { color: LIVE_FIRE.color, labelKey: "legend.live.recent", shape: "dot", opacity: 0.7 },
            ],
          },
          sourceType: "ready",
          resolution: 375,
          confidence: "medium",
        },
      },
      {
        slug: "fwi-latest",
        legend: { kind: "classes", colors: FWI_CLASSES.map((c) => c.color) },
        temporal: false,
        info: {
          ...infoText("fwi-latest", true),
          colors: classInfo(FWI_CLASSES, "legend", 0.8),
          sourceType: "own",
          resolution: 10000,
          approx: true,
          confidence: "medium",
        },
      },
      {
        slug: "fire-danger-daily",
        legend: { kind: "classes", colors: FIRE_RISK.map((c) => c.color) },
        temporal: false,
        info: {
          ...infoText("fire-danger-daily", true),
          colors: classInfo(FIRE_RISK, "legend", 0.9),
          sourceType: "own",
          resolution: 30,
          confidence: "low",
        },
      },
      {
        slug: "fire-susceptibility",
        legend: { kind: "classes", colors: FIRE_RISK.map((c) => c.color) },
        temporal: false,
        info: {
          ...infoText("fire-susceptibility", true),
          colors: classInfo(FIRE_RISK, "legend"),
          sourceType: "own",
          resolution: 30,
          confidence: "low",
          years: "2001–2023",
        },
      },
      {
        slug: "active-fires",
        legend: { kind: "point", color: FIRMS_POINT.color },
        temporal: true,
        info: {
          ...infoText("active-fires"),
          colors: {
            kind: "swatches",
            items: [
              { color: FIRMS_POINT.color, labelKey: "landing.fires.legendForest", shape: "dot" },
              { color: FIRMS_POINT.other, labelKey: "landing.fires.legendOther", shape: "ring" },
            ],
          },
          sourceType: "ready",
          resolution: 375,
          confidence: "medium",
          years: "2012–2026",
          timeline: "year",
        },
      },
    ],
    datasets: ["firms_viirs", "era5_land", "osm"],
  },
  {
    id: "m04",
    layers: [
      {
        slug: "health-z",
        legend: { kind: "classes", colors: HEALTH_Z },
        temporal: true,
        info: {
          ...infoText("health-z", true),
          colors: {
            kind: "swatches",
            items: HEALTH_Z.map((color, i) => ({ color, labelKey: `legend.health.bin${i + 1}` })),
          },
          sourceType: "own",
          resolution: 60,
          confidence: "medium",
          years: "2019–2025",
          timeline: "year",
        },
      },
      {
        slug: "health-trend",
        legend: { kind: "classes", colors: HEALTH_TREND.map((c) => c.color) },
        temporal: false,
        info: {
          ...infoText("health-trend"),
          colors: classInfo(HEALTH_TREND, "legend"),
          sourceType: "own",
          resolution: 30,
          years: "2019–2025",
        },
      },
    ],
    datasets: ["sentinel2_l2a", "era5_land"],
  },
  {
    id: "m05",
    layers: [
      {
        slug: "suitability",
        legend: { kind: "classes", colors: SUITABILITY },
        temporal: false,
        info: {
          ...infoText("suitability", true),
          colors: rampInfo("suitability", SUITABILITY),
          sourceType: "own",
          pending: true,
        },
      },
    ],
    datasets: ["soilgrids", "era5_land", "copernicus_dem_glo30"],
  },
  {
    id: "m06",
    layers: [
      {
        slug: "biomass",
        legend: { kind: "ramp", colormap: COLORMAPS.biomass },
        temporal: false,
        info: {
          ...infoText("biomass", true),
          colors: rampInfo("biomass", VIRIDIS),
          sourceType: "own",
          resolution: 30,
          confidence: "medium",
          years: "2025",
        },
      },
      {
        slug: "biomass-cci",
        legend: { kind: "ramp", colormap: COLORMAPS.biomass },
        temporal: false,
        info: {
          ...infoText("biomass-cci", true),
          colors: rampInfo("biomass-cci", VIRIDIS),
          sourceType: "ready",
          resolution: 90,
          approx: true,
          confidence: "low",
          years: "2022",
        },
      },
      {
        slug: "canopy-height",
        legend: { kind: "ramp", colormap: COLORMAPS.biomass },
        temporal: false,
        info: {
          ...infoText("canopy-height", true),
          colors: rampInfo("canopy-height", VIRIDIS),
          sourceType: "ready",
          resolution: 90,
          approx: true,
          confidence: "low",
          years: "2020",
        },
      },
    ],
    datasets: ["gedi", "sentinel2_l2a", "soilgrids", "esa_cci_biomass", "canopy_height_eth"],
  },
  { id: "m07", layers: [], datasets: [] },
];

/** Basemap-context layers of the menu (not COG modules): their "?" descriptions. */
export const CONTEXT_LAYER_INFO: Record<
  "aoi" | "boundaries" | "s2-truecolor" | "hillshade",
  LayerInfo
> = {
  aoi: {
    ...infoText("aoi"),
    colors: {
      kind: "swatches",
      items: [{ color: AOI_STYLE.line, labelKey: infoKey("aoi", "line"), shape: "outline" }],
    },
    sourceType: "own",
  },
  boundaries: {
    ...infoText("boundaries"),
    colors: {
      kind: "swatches",
      items: [
        { color: ADMIN_STYLE.aimag, labelKey: infoKey("boundaries", "aimag"), shape: "line" },
        { color: ADMIN_STYLE.sum, labelKey: infoKey("boundaries", "sum"), shape: "dashed" },
      ],
    },
    sourceType: "ready",
  },
  "s2-truecolor": {
    ...infoText("s2-truecolor"),
    colors: { kind: "text", key: infoKey("s2-truecolor", "colors") },
    sourceType: "own",
    resolution: 10,
    years: "2025",
  },
  hillshade: {
    ...infoText("hillshade"),
    colors: rampInfo("hillshade", ["#18181B", "#FAFAFA"]),
    sourceType: "own",
    resolution: 30,
  },
};

export type ClassEntry = { value: number; color: string; labelKey: string };

/**
 * Raster value -> colour and legend label for class layers (`legend_json.type === "classes"`).
 * Colours live in palettes.ts (§6.3); the pipelines only publish the class values.
 */
export const CLASS_LEGENDS: Partial<
  Record<string, { classes: readonly ClassEntry[]; opacity: number }>
> = {
  "forest-mask": {
    classes: [{ value: 1, color: FOREST_MASK.color, labelKey: "forest" }],
    opacity: FOREST_MASK.opacity,
  },
  "burn-severity": {
    classes: DNBR_SEVERITY.map((c, i) => ({ value: i, color: c.color, labelKey: c.labelKey })),
    opacity: 1,
  },
  "health-z": {
    classes: HEALTH_Z.map((color, i) => ({ value: i + 1, color, labelKey: `health.bin${i + 1}` })),
    opacity: 1,
  },
  "health-trend": {
    classes: HEALTH_TREND.map((c) => ({ value: c.value, color: c.color, labelKey: c.labelKey })),
    opacity: 1,
  },
  "fire-susceptibility": {
    classes: FIRE_RISK.map((c, i) => ({ value: i + 1, color: c.color, labelKey: c.labelKey })),
    opacity: 1,
  },
  "fire-danger-daily": {
    classes: FIRE_RISK.map((c, i) => ({ value: i + 1, color: c.color, labelKey: c.labelKey })),
    opacity: 0.9,
  },
  "fwi-latest": {
    classes: FWI_CLASSES.map((c) => ({ value: c.value, color: c.color, labelKey: c.labelKey })),
    opacity: 0.8,
  },
};

/** Share layers drawn with `rangeColormap` (`legend_json.type === "ranges"`). */
export const RANGE_LEGENDS: Partial<Record<string, typeof TREE_SHARE>> = {
  "national-tree-cover": TREE_SHARE,
};

/** Layers fed by the API rather than TiTiler (vector / GeoJSON). */
export const VECTOR_LAYERS = new Set(["active-fires", "live-fires"]);

export const MVP_MODULES: readonly ModuleId[] = ["m01", "m02", "m03"];
export const LATER_MODULES: readonly ModuleId[] = ["m04", "m05", "m06"];
