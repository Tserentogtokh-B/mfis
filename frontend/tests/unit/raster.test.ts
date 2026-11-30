import { describe, expect, it } from "vitest";

import { tileUrl } from "@/components/map/raster-layers";
import type { MapLayer } from "@/lib/api";
import { discreteColormap, sampleRamp } from "@/lib/palettes";

const lossYear: MapLayer = {
  id: 1,
  module: "m02",
  slug: "loss-year",
  title_mn: "Ой хорогдсон он",
  title_en: "Year of forest loss",
  unit: "year",
  year: null,
  date_start: "2001-01-01",
  date_end: "2025-12-31",
  cog_path: "/data/cog/m02/hansen_lossyear_v1.13.tif",
  dataset_version: "Hansen GFC v1.13",
  source_attribution: "Hansen et al. (2013)",
  license: "CC BY 4.0",
  palette: "magma",
  legend_json: { colormap: "magma", rescale: [1, 25], value_offset: 2000, temporal: "cumulative" },
};

describe("sampleRamp", () => {
  it("returns n colours with the ramp ends preserved", () => {
    const c = sampleRamp(["#000000", "#ffffff"], 3);
    expect(c).toEqual(["#000000", "#808080", "#ffffff"]);
  });
});

describe("discreteColormap", () => {
  it("makes classes above the visible maximum transparent", () => {
    const cm = discreteColormap(["#ff0000", "#00ff00", "#0000ff"], 1, 2);
    expect(cm).toEqual({ "1": [255, 0, 0, 255], "2": [0, 255, 0, 255], "3": [0, 0, 0, 0] });
  });
});

describe("tileUrl", () => {
  it("builds a TiTiler XYZ URL whose colormap follows the timeline", () => {
    const url = tileUrl(lossYear, 2010).replace("{z}/{x}/{y}", "1/2/3");
    const u = new URL(url);
    expect(u.pathname).toBe("/cog/tiles/WebMercatorQuad/1/2/3.png");
    expect(u.searchParams.get("url")).toBe("file:///data/cog/m02/hansen_lossyear_v1.13.tif");
    const cm = JSON.parse(u.searchParams.get("colormap") ?? "{}") as Record<string, number[]>;
    const visible = Object.entries(cm).filter(([, v]) => v[3] > 0).map(([k]) => Number(k));
    expect(visible).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    expect(Object.keys(cm)).toHaveLength(25);
  });

  it("falls back to colormap_name + rescale for continuous layers", () => {
    const biomass: MapLayer = {
      ...lossYear,
      slug: "biomass",
      palette: "viridis",
      legend_json: { colormap: "unknown", rescale: [0, 300.5] },
    };
    const u = new URL(tileUrl(biomass, 2025).replace("{z}/{x}/{y}", "0/0/0"));
    expect(u.searchParams.get("colormap_name")).toBe("viridis");
    expect(u.searchParams.get("rescale")).toBe("0,300.5");
  });

  it("renders greyscale layers (hillshade) without any colormap", () => {
    const hillshade: MapLayer = { ...lossYear, slug: "hillshade", palette: "none", legend_json: {} };
    const u = new URL(tileUrl(hillshade, 2025).replace("{z}/{x}/{y}", "0/0/0"));
    expect(u.searchParams.has("colormap")).toBe(false);
    expect(u.searchParams.has("colormap_name")).toBe(false);
  });
});

describe("tileUrl for continuous global products", () => {
  it("draws an integer range continuously and makes 0 (no trees) transparent", () => {
    const height: MapLayer = {
      ...lossYear,
      slug: "canopy-height",
      unit: "m",
      cog_path: "/data/cog/national/canopy_height_eth_2020.tif",
      palette: "viridis",
      legend_json: {
        type: "ramp",
        colormap: "viridis",
        bidx: 1,
        rescale: [0, 30],
        continuous: true,
        display_nodata: 0,
        temporal: "static",
      },
    };
    const url = new URL(tileUrl(height, 2025).replace("{z}/{x}/{y}", "0/0/0"));
    expect(url.searchParams.get("colormap_name")).toBe("viridis");
    expect(url.searchParams.get("rescale")).toBe("0,30");
    expect(url.searchParams.get("nodata")).toBe("0");
    expect(url.searchParams.get("colormap")).toBeNull();
  });
});
