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

/** Timeline years: Hansen loss starts in 2001; FIRMS NRT keeps the current year live. */
export const YEAR_RANGE = { min: 2001, max: 2026 } as const;

/** Year shown on load: the latest year with complete annual products (loss, NDVI, health). */
export const DEFAULT_YEAR = 2025;

/** Refresh of the near-real-time fire feed in the browser (the server refreshes every 15 min). */
export const LIVE_REFRESH_MS = 60_000;

/** Reference labelling is an internal team tool without login: off on the public deployment. */
export const REFERENCE_ENABLED = process.env.NEXT_PUBLIC_REFERENCE_ENABLED !== "0";

/** Largest drawn AOI (km²); mirrors `aoi.max_area_km2` in pipelines/config/mfis.yaml (API-enforced). */
export const AOI_MAX_KM2 = 15_000;
