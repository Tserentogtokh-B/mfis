import { describe, expect, it } from "vitest";

import {
  DNBR_SEVERITY,
  FIRE_RISK,
  HEALTH_Z,
  OKABE_ITO,
  TREE_SPECIES,
  UI_COLORS,
  classify,
  contrastRatio,
} from "@/lib/palettes";

describe("palettes (CLAUDE.md §6.3)", () => {
  it("uses the specified UI colours", () => {
    expect(UI_COLORS).toEqual({ primary: "#166534", warning: "#B45309", error: "#B91C1C" });
  });

  it("meets WCAG AA contrast for white text on UI colours", () => {
    for (const c of Object.values(UI_COLORS)) {
      expect(contrastRatio(c, "#FFFFFF")).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("classifies dNBR with Key & Benson thresholds", () => {
    expect(classify(0.05, DNBR_SEVERITY).labelKey).toBe("dnbr.unburned");
    expect(classify(0.1, DNBR_SEVERITY).labelKey).toBe("dnbr.low");
    expect(classify(0.5, DNBR_SEVERITY).labelKey).toBe("dnbr.moderateHigh");
    expect(classify(0.9, DNBR_SEVERITY).labelKey).toBe("dnbr.high");
  });

  it("has five risk classes and a 7-step diverging health ramp", () => {
    expect(FIRE_RISK).toHaveLength(5);
    expect(HEALTH_Z).toHaveLength(7);
    expect(classify(0.85, FIRE_RISK).labelKey).toBe("risk.veryHigh");
  });

  it("keeps species colours unique and colour-blind safe", () => {
    const colors = TREE_SPECIES.map((s) => s.color);
    expect(new Set(colors).size).toBe(colors.length);
    for (const c of colors) expect(OKABE_ITO).toContain(c);
  });

  it("never pairs pure red with pure green", () => {
    const all = [...DNBR_SEVERITY.map((c) => c.color), ...FIRE_RISK.map((c) => c.color)];
    expect(all).not.toContain("#00FF00");
  });
});
