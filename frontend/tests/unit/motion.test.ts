import { describe, expect, it } from "vitest";

import { peakIndex } from "@/components/charts/metric-chart";
import { hatchPixels, hatchUrl } from "@/components/map/hatch-protocol";
import { formatAgo, formatDateTime } from "@/lib/format";
import { rangeColormap } from "@/lib/palettes";
import { easeOut } from "@/lib/use-reduced-motion";

describe("hatching", () => {
  it("keeps only opaque pixels on the 45 degree stripe lattice", () => {
    const width = 8;
    const data = new Uint8ClampedArray(width * 2 * 4).fill(255);
    data[3] = 0; // pixel (0, 0) transparent in the mask stays transparent
    hatchPixels(data, width);
    const alpha = (x: number, y: number) => data[(y * width + x) * 4 + 3];
    expect(alpha(0, 0)).toBe(0);
    expect(alpha(1, 0)).toBe(220); // (x + y) % 7 = 1 < 2
    expect(alpha(3, 0)).toBe(0);
    expect(alpha(6, 1)).toBe(220); // 7 % 7 = 0
  });

  it("keeps the tile template placeholders literal so MapLibre can fill them", () => {
    const template =
      "http://t/cog/tiles/WebMercatorQuad/{z}/{x}/{y}.png?url=file%3A%2F%2F%2Fa.tif&bidx=3";
    const url = hatchUrl(template);
    expect(url).toContain("{z}");
    expect(url).toContain("{y}");
    const filled = url.replace("{z}", "7").replace("{x}", "101").replace("{y}", "44");
    expect(decodeURIComponent(filled.slice("hatch://".length))).toBe(
      template.replace("{z}/{x}/{y}", "7/101/44"),
    );
  });
});

describe("colours and charts", () => {
  it("expands share ranges to one entry per integer value", () => {
    const cmap = rangeColormap([{ min: 10, max: 12, color: "#2E7D32", opacity: 1 }]);
    expect(Object.keys(cmap)).toEqual(["10", "11", "12"]);
    expect(cmap["11"]).toEqual([46, 125, 50, 255]);
  });

  it("finds the peak bar and skips gaps", () => {
    expect(peakIndex([3, null, 9, 9, 1])).toBe(2);
    expect(peakIndex([null, null])).toBe(-1);
  });

  it("eases out monotonically from 0 to 1", () => {
    expect(easeOut(0)).toBe(0);
    expect(easeOut(1)).toBe(1);
    expect(easeOut(0.5)).toBeGreaterThan(0.5);
  });
});

describe("live time labels", () => {
  const labels = {
    justNow: "now",
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
  };
  it("formats elapsed time", () => {
    const now = Date.parse("2026-11-28T06:00:00Z");
    expect(formatAgo("2026-11-28T05:59:40Z", now, labels)).toBe("now");
    expect(formatAgo("2026-11-28T05:45:00Z", now, labels)).toBe("15 min");
    expect(formatAgo("2026-11-28T03:00:00Z", now, labels)).toBe("3 h");
  });
  it("shows detections in Ulaanbaatar time", () => {
    expect(formatDateTime("2026-11-27T18:21:00Z", "mn")).toBe("2026 оны 11-р сарын 28, 02:21");
  });
});
