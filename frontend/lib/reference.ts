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
