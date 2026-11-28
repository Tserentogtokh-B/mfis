/**
 * Pure helpers of the landing page: the glass-letter background geometry, the outline map
 * projection and chart scaling. Kept free of React so they are unit-tested.
 */

/**
 * Hero photos (the user's Terelj photograph restored with Gemini): a 21:9 version for wide
 * screens and a 9:16 version for phones in portrait. `aspect` = width / height of the file;
 * `focusX` keeps Turtle Rock in view when the sides are cropped.
 */
export const HERO = {
  wide: { src: "/images/landing/hero.webp", aspect: 1584 / 672, focusX: 0.6 },
  tall: { src: "/images/landing/hero-tall.webp", aspect: 768 / 1376, focusX: 0.55 },
} as const;

/** Media query that selects the tall hero photo (mirrored in globals.css). */
export const HERO_TALL_QUERY = "(max-width: 767px) and (orientation: portrait)";

export type CoverBox = { width: number; height: number; x: number; y: number };

/**
 * Size and offset of an image drawn with `background-size: cover` in a `boxW` × `boxH` box,
 * aligned at (`focusX`, `focusY`) like `background-position: 62% 50%`.
 */
export function coverBox(
  boxW: number,
  boxH: number,
  aspect: number,
  focusX = 0.5,
  focusY = 0.5,
): CoverBox {
  if (boxW <= 0 || boxH <= 0) return { width: 0, height: 0, x: 0, y: 0 };
  const wide = boxW / boxH > aspect;
  const width = wide ? boxW : boxH * aspect;
  const height = wide ? boxW / aspect : boxH;
  return { width, height, x: (boxW - width) * focusX, y: (boxH - height) * focusY };
}

/** Offset of `el` from `ancestor` along the offsetParent chain (ignores CSS transforms). */
export function offsetWithin(el: HTMLElement, ancestor: HTMLElement): { left: number; top: number } {
  let left = 0;
  let top = 0;
  let node: HTMLElement | null = el;
  while (node && node !== ancestor) {
    left += node.offsetLeft;
    top += node.offsetTop;
    node = node.offsetParent as HTMLElement | null;
  }
  return { left, top };
}

export type Projection = {
  width: number;
  height: number;
  project: (lon: number, lat: number) => [number, number];
};

type Ring = readonly (readonly [number, number])[];

/**
 * Equirectangular projection scaled by cos(mid-latitude) that fits `polygons` (lon/lat
 * rings) into `width` px; fine at Mongolia's size for a decorative outline map.
 */
export function fitProjection(polygons: readonly (readonly Ring[])[], width: number, pad = 8): Projection {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const polygon of polygons)
    for (const ring of polygon)
      for (const [x, y] of ring) {
        minX = Math.min(minX, x);
        maxX = Math.max(maxX, x);
        minY = Math.min(minY, y);
        maxY = Math.max(maxY, y);
      }
  if (!Number.isFinite(minX)) return { width, height: 0, project: () => [0, 0] };
  const k = Math.cos((((minY + maxY) / 2) * Math.PI) / 180);
  const scale = (width - 2 * pad) / ((maxX - minX) * k);
  const height = Math.round((maxY - minY) * scale + 2 * pad);
  return {
    width,
    height,
    project: (lon, lat) => [pad + (lon - minX) * k * scale, pad + (maxY - lat) * scale],
  };
}

/** SVG path of the projected polygons. */
export function outlinePath(polygons: readonly (readonly Ring[])[], projection: Projection): string {
  return polygons
    .flatMap((polygon) =>
      polygon.map(
        (ring) =>
          "M" +
          ring
            .map(([x, y]) => projection.project(x, y).map((v) => v.toFixed(1)).join(","))
            .join("L") +
          "Z",
      ),
    )
    .join("");
}

/** "Nice" upper axis bound and three ticks for a bar chart, e.g. 90,352 -> 100,000. */
export function niceTicks(max: number): number[] {
  if (!(max > 0)) return [0];
  const exp = 10 ** Math.floor(Math.log10(max));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * exp).find((s) => s * 2 >= max / 2) ?? exp * 10;
  const top = Math.ceil(max / step) * step;
  return [0, top / 2, top];
}

/** Radius of a fire dot from its radiative power (MW), clamped to 2–9 px. */
export function fireRadius(frp: number | null): number {
  if (frp === null || !(frp > 0)) return 2.5;
  return Math.min(9, 2 + Math.sqrt(frp) * 0.6);
}
