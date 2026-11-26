/** Runtime endpoints and map defaults. NEXT_PUBLIC_* values are inlined at build time. */

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8100/api/v1";
export const TITILER_URL = process.env.NEXT_PUBLIC_TITILER_URL ?? "http://localhost:8101";
export const MARTIN_URL = process.env.NEXT_PUBLIC_MARTIN_URL ?? "http://localhost:8102";

/** OpenFreeMap vector basemaps (OSM data, no API key). */
export const BASEMAPS = {
  light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark",
} as const;

/** Mongolia overview. */
export const INITIAL_VIEW = { longitude: 104.5, latitude: 46.9, zoom: 4.3 } as const;

export const MONGOLIA_BOUNDS: [[number, number], [number, number]] = [
  [84.5, 40.5],
  [124.5, 53.0],
];

export const YEAR_RANGE = { min: 2001, max: 2025 } as const;
