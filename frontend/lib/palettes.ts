/**
 * Map layer palettes — the single source of truth for data colours (CLAUDE.md §6.3).
 * No red–green pairs; every class also carries a text label (§6.5).
 */

export type ClassBreak = {
  /** Lower bound (inclusive) of the class in the layer's unit. */
  min: number;
  color: string;
  /** i18n key under `legend.*`. */
  labelKey: string;
};

export const UI_COLORS = {
  primary: "#166534",
  warning: "#B45309",
  error: "#B91C1C",
} as const;

/** Okabe–Ito palette for categorical data (colour-blind safe). */
export const OKABE_ITO = [
  "#E69F00",
  "#56B4E9",
  "#009E73",
  "#F0E442",
  "#0072B2",
  "#D55E00",
  "#CC79A7",
] as const;

export const FOREST_MASK = { color: "#2E7D32", opacity: 0.7 } as const;

/** Tree species of module 01 — fixed order so a species keeps its colour everywhere. */
export const TREE_SPECIES = [
  { key: "larch", color: OKABE_ITO[0] },
  { key: "scots_pine", color: OKABE_ITO[1] },
  { key: "siberian_pine", color: OKABE_ITO[2] },
  { key: "spruce_fir", color: OKABE_ITO[4] },
  { key: "birch", color: OKABE_ITO[6] },
] as const;

/** dNBR burn severity (Key & Benson, 2006) — thresholds mirror pipelines/config/mfis.yaml. */
export const DNBR_SEVERITY: readonly ClassBreak[] = [
  { min: -Infinity, color: "#D9D9D9", labelKey: "dnbr.unburned" },
  { min: 0.1, color: "#FECC5C", labelKey: "dnbr.low" },
  { min: 0.27, color: "#FD8D3C", labelKey: "dnbr.moderateLow" },
  { min: 0.44, color: "#F03B20", labelKey: "dnbr.moderateHigh" },
  { min: 0.66, color: "#BD0026", labelKey: "dnbr.high" },
];

/** Fire susceptibility (0–1), five quantile classes (§7.4). */
export const FIRE_RISK: readonly ClassBreak[] = [
  { min: 0, color: "#FFFFB2", labelKey: "risk.veryLow" },
  { min: 0.2, color: "#FECC5C", labelKey: "risk.low" },
  { min: 0.4, color: "#FD8D3C", labelKey: "risk.moderate" },
  { min: 0.6, color: "#F03B20", labelKey: "risk.high" },
  { min: 0.8, color: "#BD0026", labelKey: "risk.veryHigh" },
];

/** Health z-score, diverging BrBG centred on 0 (brown = stress). */
export const HEALTH_Z = [
  "#8C510A",
  "#D8B365",
  "#F6E8C3",
  "#F5F5F5",
  "#C7EAE5",
  "#5AB4AC",
  "#01665E",
] as const;

/** Reforestation suitability, sequential Greens. */
export const SUITABILITY = ["#EDF8E9", "#BAE4B3", "#74C476", "#31A354", "#006D2C"] as const;

/** TiTiler colormap names for continuous layers. */
export const COLORMAPS = {
  lossYear: "magma",
  biomass: "viridis",
} as const;

export const FIRMS_POINT = { color: "#D55E00", stroke: "#FFFFFF", other: "#E69F00" } as const;

/** Live (NRT) detections: same vermillion, brighter halo for the last 24 hours. */
export const LIVE_FIRE = { color: "#D55E00", fresh: "#FF7A1A", halo: "#FDBA74" } as const;

/** National tree-cover share (WorldCover): sparse and dense classes of the forest colour. */
export const TREE_SHARE = [
  { min: 10, max: 49, color: "#81C784", labelKey: "tree.sparse", opacity: 0.6 },
  { min: 50, max: 100, color: FOREST_MASK.color, labelKey: "tree.dense", opacity: 0.75 },
] as const;

/** FWI danger classes (EFFIS/GWIS, top two merged) on the YlOrRd ramp of the risk layer. */
export const FWI_CLASSES = [
  { value: 1, color: "#FFFFB2", labelKey: "fwi.low" },
  { value: 2, color: "#FECC5C", labelKey: "fwi.moderate" },
  { value: 3, color: "#FD8D3C", labelKey: "fwi.high" },
  { value: 4, color: "#F03B20", labelKey: "fwi.veryHigh" },
  { value: 5, color: "#BD0026", labelKey: "fwi.extreme" },
] as const;

/** TiTiler colormap for integer ranges (e.g. 0-100 % shares): every value gets its range colour. */
export function rangeColormap(
  ranges: readonly { min: number; max: number; color: string; opacity: number }[],
): Record<string, [number, number, number, number]> {
  const out: Record<string, [number, number, number, number]> = {};
  for (const r of ranges) {
    const [red, green, blue] = [1, 3, 5].map((k) => parseInt(r.color.slice(k, k + 2), 16));
    const alpha = Math.round(Math.min(1, Math.max(0, r.opacity)) * 255);
    for (let v = r.min; v <= r.max; v += 1) out[String(v)] = [red, green, blue, alpha];
  }
  return out;
}

/** Overlay styling for the selected AOI on the map. */
export const AOI_STYLE = {
  line: UI_COLORS.primary,
  lineDark: "#4ADE80",
  casing: "#FFFFFF",
  casingDark: "#09090B",
  fillOpacity: 0.07,
} as const;

/** Admin boundary and hover colours on the basemap (zinc greys, forest-green hover). */
export const ADMIN_STYLE = {
  aimag: "#52525B",
  aimagDark: "#A1A1AA",
  sum: "#A1A1AA",
  sumDark: "#71717A",
  hover: UI_COLORS.primary,
  hoverDark: "#4ADE80",
} as const;

/** Return the class a value falls into (classes sorted by ascending `min`). */
export function classify(value: number, classes: readonly ClassBreak[]): ClassBreak {
  let current = classes[0];
  for (const c of classes) {
    if (value >= c.min) current = c;
  }
  return current;
}

/** WCAG relative luminance of a #RRGGBB colour. */
export function luminance(hex: string): number {
  const n = hex.replace("#", "");
  const channels = [0, 2, 4].map((i) => parseInt(n.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio between two #RRGGBB colours. */
export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** Interpolate `n` evenly spaced colours along a ramp of #RRGGBB stops. */
export function sampleRamp(stops: readonly string[], n: number): string[] {
  const rgb = stops.map((h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)));
  return Array.from({ length: n }, (_, k) => {
    const t = n === 1 ? 0 : (k / (n - 1)) * (rgb.length - 1);
    const i = Math.min(Math.floor(t), rgb.length - 2);
    const f = t - i;
    const c = rgb[i].map((v, j) => Math.round(v + (rgb[i + 1][j] - v) * f));
    return `#${c.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
  });
}

/**
 * TiTiler discrete colormap ({value: [r, g, b, a]}) for integer classes `min..max`.
 * Values above `visibleMax` are fully transparent (used to filter loss years by the timeline).
 */
/** NDVI trend classes (§7.5): BrBG ends for decline / increase, neutral grey for no trend. */
export const HEALTH_TREND = [
  { value: 1, color: "#8C510A", labelKey: "trend.decline" },
  { value: 2, color: "#BDBDBD", labelKey: "trend.none" },
  { value: 3, color: "#01665E", labelKey: "trend.increase" },
] as const;

/** Outline of a reference-sample square on imagery (high contrast on forest and steppe). */
export const REFERENCE_SQUARE = { line: "#FDE047", halo: "#111827" } as const;

/** Pixels flagged as low confidence (§6.3, §9.4): grey overlay drawn above class layers. */
export const LOW_CONFIDENCE = { color: "#52525B", opacity: 0.55 } as const;

/** One RGBA entry per class value; `opacity` (0-1) is baked into the alpha channel. */
export function classColormap(
  classes: readonly { value: number; color: string }[],
  opacity = 1,
): Record<string, [number, number, number, number]> {
  const alpha = Math.round(Math.min(1, Math.max(0, opacity)) * 255);
  return Object.fromEntries(
    classes.map(({ value, color }) => {
      const [r, g, b] = [1, 3, 5].map((k) => parseInt(color.slice(k, k + 2), 16));
      return [String(value), [r, g, b, alpha] as [number, number, number, number]];
    }),
  );
}

export function discreteColormap(
  colors: readonly string[],
  min: number,
  visibleMax: number = Number.POSITIVE_INFINITY,
): Record<string, [number, number, number, number]> {
  const out: Record<string, [number, number, number, number]> = {};
  colors.forEach((hex, i) => {
    const value = min + i;
    const [r, g, b] = [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
    out[String(value)] = value <= visibleMax ? [r, g, b, 255] : [0, 0, 0, 0];
  });
  return out;
}
