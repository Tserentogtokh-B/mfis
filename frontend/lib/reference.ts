import { API_URL } from "@/lib/config";
/** Helpers of the reference labelling page (pure, unit-tested). */
import type { ReferenceSample } from "./api";

/** Google Earth / Google Maps links: the interpreter's own viewer, nothing embedded. */
export function imageryLinks(sample: Pick<ReferenceSample, "lat" | "lon">) {
  const lat = sample.lat.toFixed(6);
  const lon = sample.lon.toFixed(6);
  return {
    earth: `https://earth.google.com/web/@${lat},${lon},1200a,350d,35y,0h,0t,0r`,
    maps: `https://www.google.com/maps/@${lat},${lon},180m/data=!3m1!1e3`,
  };
}

/** Index of the next unanswered sample after ``from`` (wrapping), or -1 when all are done. */
export function nextUnlabelled(samples: readonly ReferenceSample[], from: number): number {
  for (let k = 1; k <= samples.length; k++) {
    const i = (from + k) % samples.length;
    if (samples[i].label === null) return i;
  }
  return -1;
}

/** Labelling sets served by the backend (apps.analysis.sample_sets), in display order. */
export const SET_IDS = [
  "m01",
  "m01-resolve",
  "m01-national",
  "m01-national-resolve",
  "m01-national-train",
  "m03-fires",
] as const;
export type SetId = (typeof SET_IDS)[number];

/** Chip kinds written by pipelines/validation/chips.py. */
export const CHIP_KINDS = ["summer", "autumn", "pre", "post", "recent"] as const;
export type ChipKind = (typeof CHIP_KINDS)[number];

/** Absolute URL of an API-relative chip path (`/api/v1/reference/...`). */
export function chipUrl(path: string): string {
  return API_URL.replace(/\/api\/v1\/?$/, "") + path;
}
