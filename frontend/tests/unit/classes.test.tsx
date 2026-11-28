import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { lowConfidenceUrl, tileUrl } from "@/components/map/raster-layers";
import { MarkdownLite, formatValidation } from "@/components/panels/model-brief-utils";
import type { MapLayer } from "@/lib/api";
import { CLASS_LEGENDS } from "@/lib/catalog";
import { DNBR_SEVERITY, FOREST_MASK, classColormap } from "@/lib/palettes";

const forestMask: MapLayer = {
  id: 2,
  module: "m01",
  slug: "forest-mask",
  title_mn: "Ойн маск, 2025",
  title_en: "Forest mask, 2025",
  unit: "",
  year: 2025,
  date_start: "2025-05-01",
  date_end: "2025-10-10",
  cog_path: "/data/cog/m01/forest_2025.tif",
  dataset_version: "m01_rf_forest v1",
  source_attribution: "Contains modified Copernicus Sentinel data [2025]",
  license: "Copernicus",
  palette: "forest",
  legend_json: { type: "classes", bidx: 1, values: [1], low_confidence_bidx: 3, temporal: "static" },
};

function colormapOf(url: string): Record<string, number[]> {
  const plain = url.startsWith("hatch://") ? decodeURIComponent(url.slice("hatch://".length)) : url;
  const params = new URL(plain.replace("{z}/{x}/{y}", "0/0/0")).searchParams;
  return JSON.parse(params.get("colormap") ?? "{}") as Record<string, number[]>;
}

describe("class layers", () => {
  it("bakes the layer opacity into the alpha channel", () => {
    expect(classColormap([{ value: 1, color: "#2E7D32" }], 0.7)).toEqual({ "1": [46, 125, 50, 179] });
  });

  it("colours the forest mask from palettes.ts, band 1 only", () => {
    const url = tileUrl(forestMask, 2025);
    expect(url).toContain("bidx=1");
    expect(colormapOf(url)).toEqual(classColormap([{ value: 1, color: FOREST_MASK.color }], FOREST_MASK.opacity));
  });

  it("draws the low-confidence band as a hatched overlay (custom protocol)", () => {
    const url = lowConfidenceUrl(forestMask);
    expect(url?.startsWith("hatch://")).toBe(true);
    expect(decodeURIComponent(url ?? "")).toContain("bidx=3");
    expect(Object.keys(colormapOf(url ?? ""))).toEqual(["1"]);
    expect(lowConfidenceUrl({ ...forestMask, legend_json: { type: "classes" } })).toBeNull();
  });

  it("maps dNBR classes 0-4 to the five severity colours", () => {
    const sev = CLASS_LEGENDS["burn-severity"];
    expect(sev?.classes.map((c) => c.value)).toEqual([0, 1, 2, 3, 4]);
    expect(sev?.classes.map((c) => c.color)).toEqual(DNBR_SEVERITY.map((c) => c.color));
  });
});

describe("model brief", () => {
  it("formats accuracies as percent and AUC as a score", () => {
    expect(formatValidation({ key: "oa_vs_silver_labels", value: 0.9917 }, "en")).toBe("99.2%");
    expect(formatValidation({ key: "holdout_roc_auc", value: 0.3118 }, "en")).toBe("0.31");
  });

  it("renders headings and bullets of a model card", () => {
    render(<MarkdownLite source={"# Card\n\n## Хэмжуур\n- OA 0.99,\n  F1 0.99\n- κ 0.98\nТекст"} />);
    expect(screen.getByRole("heading", { name: "Хэмжуур" })).toBeTruthy();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["OA 0.99, F1 0.99", "κ 0.98"]);
    expect(screen.queryByText("Card")).toBeNull();
    expect(screen.getByText("Текст")).toBeTruthy();
  });
});
