import { describe, expect, it } from "vitest";

import type { ReferenceSample } from "@/lib/api";
import { chipUrl, imageryLinks, nextUnlabelled } from "@/lib/reference";

function s(id: string, label: ReferenceSample["label"]): ReferenceSample {
  return {
    sample_id: id,
    lon: 110.68,
    lat: 48.24,
    footprint: null,
    chips: [],
    info: {},
    label,
    tree_cover_pct: null,
    imagery: "",
    notes: "",
    updated_at: null,
  };
}

describe("reference labelling helpers", () => {
  it("finds the next unlabelled sample, wrapping around", () => {
    const list = [s("1", null), s("2", "1"), s("3", null), s("4", "0")];
    expect(nextUnlabelled(list, 0)).toBe(2);
    expect(nextUnlabelled(list, 2)).toBe(0);
    expect(nextUnlabelled([s("1", "1"), s("2", "x")], 0)).toBe(-1);
  });

  it("links to the interpreter's own imagery viewers at the sample centre", () => {
    const links = imageryLinks({ lat: 48.2374793, lon: 110.6803473 });
    expect(links.maps).toContain("@48.237479,110.680347");
    expect(links.earth).toContain("@48.237479,110.680347");
  });
});

describe("reference chips", () => {
  it("serves chips from the API origin", () => {
    expect(chipUrl("/api/v1/reference/m01-national/chips/N0001_summer.png")).toBe(
      "http://localhost:8100/api/v1/reference/m01-national/chips/N0001_summer.png",
    );
  });
});
