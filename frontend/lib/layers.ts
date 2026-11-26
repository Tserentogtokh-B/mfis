/** Choose which registered layer record to show for a slug and the timeline year. */
import type { MapLayer } from "./api";

export type LayerChoice = {
  /** Record to draw, or null when the slug has no data for the selected year. */
  layer: MapLayer | null;
  /** Years available for this slug (empty for timeless layers). */
  years: number[];
};

/** Group layer records by slug (yearly products have one record per year). */
export function groupBySlug(records: readonly MapLayer[]): Map<string, MapLayer[]> {
  const out = new Map<string, MapLayer[]>();
  for (const r of records) out.set(r.slug, [...(out.get(r.slug) ?? []), r]);
  return out;
}

/**
 * Yearly layers (`legend_json.temporal === "yearly"`) show only the exact year — never a
 * neighbouring year silently. Other layers show their single (or latest) record.
 */
export function pickLayer(records: readonly MapLayer[] | undefined, year: number): LayerChoice {
  if (!records || records.length === 0) return { layer: null, years: [] };
  const years = records
    .map((r) => r.year)
    .filter((y): y is number => y !== null)
    .sort((a, b) => a - b);
  const yearly = records.some((r) => r.legend_json.temporal === "yearly");
  if (yearly) {
    return { layer: records.find((r) => r.year === year) ?? null, years };
  }
  const latest = [...records].sort((a, b) => (b.year ?? 0) - (a.year ?? 0))[0];
  return { layer: latest, years };
}

/** "2019–2025" style label for a list of years. */
export function yearRange(years: readonly number[]): string {
  if (years.length === 0) return "";
  return years.length === 1 ? String(years[0]) : `${years[0]}–${years[years.length - 1]}`;
}
