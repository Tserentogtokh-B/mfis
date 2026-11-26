/**
 * Static catalogue of modules and their planned layers / data sources (CLAUDE.md §2, §4).
 * Layer availability comes from the API (`/layers`); this file only defines order, legend
 * styling and the datasets each module relies on.
 */
import type { ModuleId } from "./api";
import {
  COLORMAPS,
  DNBR_SEVERITY,
  FIRE_RISK,
  FIRMS_POINT,
  FOREST_MASK,
  HEALTH_TREND,
  HEALTH_Z,
  SUITABILITY,
  TREE_SPECIES,
} from "./palettes";

export type LegendSpec =
  | { kind: "single"; color: string }
  | { kind: "classes"; colors: readonly string[] }
  | { kind: "ramp"; colormap: string }
  | { kind: "point"; color: string };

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
  | "biomass";

export type LayerSpec = { slug: LayerSlug; legend: LegendSpec; temporal: boolean };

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
      { slug: "forest-mask", legend: { kind: "single", color: FOREST_MASK.color }, temporal: true },
      { slug: "ndvi-summer", legend: { kind: "ramp", colormap: COLORMAPS.biomass }, temporal: true },
      {
        slug: "tree-species",
        legend: { kind: "classes", colors: TREE_SPECIES.map((s) => s.color) },
        temporal: false,
      },
    ],
    datasets: ["sentinel2_l2a", "copernicus_dem_glo30", "esa_worldcover"],
  },
  {
    id: "m02",
    layers: [
      {
        slug: "disturbance-year",
        legend: { kind: "ramp", colormap: COLORMAPS.lossYear },
        temporal: true,
      },
      { slug: "loss-year", legend: { kind: "ramp", colormap: COLORMAPS.lossYear }, temporal: true },
      {
        slug: "burn-severity",
        legend: { kind: "classes", colors: DNBR_SEVERITY.map((c) => c.color) },
        temporal: true,
      },
    ],
    datasets: ["landsat_c2_l2", "sentinel2_l2a", "hansen_gfc"],
  },
  {
    id: "m03",
    layers: [
      {
        slug: "fire-susceptibility",
        legend: { kind: "classes", colors: FIRE_RISK.map((c) => c.color) },
        temporal: false,
      },
      { slug: "active-fires", legend: { kind: "point", color: FIRMS_POINT.color }, temporal: true },
    ],
    datasets: ["firms_viirs", "era5_land", "osm"],
  },
  {
    id: "m04",
    layers: [
      { slug: "health-z", legend: { kind: "classes", colors: HEALTH_Z }, temporal: true },
      {
        slug: "health-trend",
        legend: { kind: "classes", colors: HEALTH_TREND.map((c) => c.color) },
        temporal: false,
      },
    ],
    datasets: ["sentinel2_l2a", "era5_land"],
  },
  {
    id: "m05",
    layers: [
      { slug: "suitability", legend: { kind: "classes", colors: SUITABILITY }, temporal: false },
    ],
    datasets: ["soilgrids", "era5_land", "copernicus_dem_glo30"],
  },
  {
    id: "m06",
    layers: [
      { slug: "biomass", legend: { kind: "ramp", colormap: COLORMAPS.biomass }, temporal: false },
    ],
    datasets: ["gedi", "sentinel2_l2a", "soilgrids"],
  },
  { id: "m07", layers: [], datasets: [] },
];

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
};

export const MVP_MODULES: readonly ModuleId[] = ["m01", "m02", "m03"];
export const LATER_MODULES: readonly ModuleId[] = ["m04", "m05", "m06"];
