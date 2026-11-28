import { describe, expect, it } from "vitest";

import { coverBox, fireRadius, fitProjection, niceTicks, outlinePath } from "@/lib/landing";
import en from "@/messages/en.json";
import mn from "@/messages/mn.json";

describe("coverBox (glass-letter background geometry)", () => {
  it("fills the width of a wide box and centres vertically", () => {
    const box = coverBox(2000, 800, 2, 0.5, 0.5);
    expect(box.width).toBe(2000);
    expect(box.height).toBe(1000);
    expect(box.y).toBe(-100);
    expect(box.x).toBe(0);
  });

  it("fills the height of a tall box and honours the horizontal focus", () => {
    const box = coverBox(400, 800, 2, 0.62, 0.5);
    expect(box.height).toBe(800);
    expect(box.width).toBe(1600);
    expect(box.x).toBeCloseTo(-744);
  });

  it("returns an empty box for a zero-size element", () => {
    expect(coverBox(0, 100, 2)).toEqual({ width: 0, height: 0, x: 0, y: 0 });
  });
});

describe("outline map projection", () => {
  const square: [number, number][][][] = [
    [
      [
        [100, 40],
        [110, 40],
        [110, 50],
        [100, 50],
        [100, 40],
      ],
    ],
  ];

  it("fits the polygon into the requested width with cos(latitude) scaling", () => {
    const p = fitProjection(square, 200, 0);
    expect(p.project(100, 45)[0]).toBeCloseTo(0);
    expect(p.project(110, 45)[0]).toBeCloseTo(200);
    // 10 degrees of latitude are taller than 10 degrees of longitude at 45 deg N.
    expect(p.height).toBeCloseTo(200 / Math.cos((45 * Math.PI) / 180), 0);
    expect(p.project(100, 50)[1]).toBeCloseTo(0);
  });

  it("draws one closed subpath per ring", () => {
    const d = outlinePath(square, fitProjection(square, 200, 0));
    expect(d.startsWith("M")).toBe(true);
    expect(d.match(/Z/g)).toHaveLength(1);
  });

  it("handles a missing outline", () => {
    expect(fitProjection([], 300).height).toBe(0);
  });
});

describe("chart helpers", () => {
  it("rounds the axis up to a nice bound", () => {
    expect(niceTicks(90_352)).toEqual([0, 50_000, 100_000]);
    expect(niceTicks(1_000)).toEqual([0, 500, 1_000]);
    expect(niceTicks(0)).toEqual([0]);
  });

  it("sizes fire dots by radiative power within 2–9 px", () => {
    expect(fireRadius(null)).toBe(2.5);
    expect(fireRadius(0)).toBe(2.5);
    expect(fireRadius(25)).toBeCloseTo(5);
    expect(fireRadius(10_000)).toBe(9);
  });
});

describe("landing texts", () => {
  it("keeps the hero title upper-case in both languages", () => {
    expect(mn.landing.hero.title).toBe(mn.landing.hero.title.toUpperCase());
    expect(en.landing.hero.title).toBe(en.landing.hero.title.toUpperCase());
  });
});
