import { describe, expect, it } from "vitest";

import type { MapLayer } from "@/lib/api";
import { groupBySlug, pickLayer, yearRange } from "@/lib/layers";

function rec(slug: string, year: number | null, temporal?: string): MapLayer {
  return {
    id: Math.round(Math.random() * 1e6),
    module: "m01",
    slug,
    title_mn: slug,
    title_en: slug,
    unit: "",
    year,
    date_start: null,
    date_end: null,
    cog_path: `/data/cog/${slug}_${year}.tif`,
    dataset_version: "v",
    source_attribution: "a",
    license: "l",
    palette: "viridis",
    legend_json: temporal ? { temporal } : {},
  };
}

describe("pickLayer", () => {
  const ndvi = [2019, 2020, 2025].map((y) => rec("ndvi-summer", y, "yearly"));

  it("returns the exact year for yearly layers", () => {
    expect(pickLayer(ndvi, 2020).layer?.year).toBe(2020);
    expect(pickLayer(ndvi, 2020).years).toEqual([2019, 2020, 2025]);
  });

  it("never substitutes a neighbouring year", () => {
    expect(pickLayer(ndvi, 2010).layer).toBeNull();
    expect(pickLayer(ndvi, 2022).layer).toBeNull();
  });

  it("uses the latest record for non-yearly layers", () => {
    const tc = [rec("s2-truecolor", 2024), rec("s2-truecolor", 2025)];
    expect(pickLayer(tc, 2003).layer?.year).toBe(2025);
    expect(pickLayer([rec("hillshade", null)], 2003).layer?.slug).toBe("hillshade");
  });

  it("handles missing slugs", () => {
    expect(pickLayer(undefined, 2025)).toEqual({ layer: null, years: [] });
  });
});

describe("groupBySlug / yearRange", () => {
  it("groups records and formats ranges", () => {
    const g = groupBySlug([rec("a", 2019, "yearly"), rec("a", 2020, "yearly"), rec("b", null)]);
    expect(g.get("a")).toHaveLength(2);
    expect(yearRange([2019, 2020, 2025])).toBe("2019–2025");
    expect(yearRange([2025])).toBe("2025");
    expect(yearRange([])).toBe("");
  });
});
