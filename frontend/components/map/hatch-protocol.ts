/**
 * Low-confidence pixels as diagonal grey hatching (CLAUDE.md §6.3, §9.4).
 *
 * TiTiler renders the low-confidence band as an opaque mask; a MapLibre custom protocol
 * (``hatch://<encoded TiTiler URL>``) redraws every opaque pixel as part of a 45° stripe
 * pattern, so the data colours stay visible between the stripes.
 */
import * as maplibregl from "maplibre-gl";

const PREFIX = "hatch://";
const STRIPE = [82, 82, 91] as const; // zinc-600
const PERIOD = 7;
const WIDTH = 2;

let registered = false;

/** ``hatch://`` URL of a TiTiler tile template; ``{z}/{x}/{y}`` stay literal for MapLibre. */
export function hatchUrl(url: string): string {
  return `${PREFIX}${encodeURIComponent(url).replace(/%7B([zxy])%7D/g, "{$1}")}`;
}

/** Keep pixels that lie on the stripe lattice; clear the rest (pure, unit-tested). */
export function hatchPixels(data: Uint8ClampedArray, width: number): void {
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] === 0) continue;
    const p = i / 4;
    const x = p % width;
    const y = Math.floor(p / width);
    const on = (x + y) % PERIOD < WIDTH;
    data[i] = STRIPE[0];
    data[i + 1] = STRIPE[1];
    data[i + 2] = STRIPE[2];
    data[i + 3] = on ? 220 : 0;
  }
}

async function transparentTile(): Promise<ArrayBuffer> {
  const canvas = new OffscreenCanvas(256, 256);
  const blob = await canvas.convertToBlob({ type: "image/png" });
  return blob.arrayBuffer();
}

export function registerHatchProtocol(): void {
  if (registered || typeof OffscreenCanvas === "undefined") return;
  registered = true;
  maplibregl.addProtocol("hatch", async (params, abort) => {
    const source = decodeURIComponent(params.url.slice(PREFIX.length));
    const resp = await fetch(source, { signal: abort.signal });
    if (resp.status === 404 || resp.status === 204) return { data: await transparentTile() };
    if (!resp.ok) throw new Error(`hatch tile ${resp.status}`);
    const bitmap = await createImageBitmap(await resp.blob());
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("no 2d context");
    ctx.drawImage(bitmap, 0, 0);
    const image = ctx.getImageData(0, 0, bitmap.width, bitmap.height);
    hatchPixels(image.data, bitmap.width);
    ctx.putImageData(image, 0, 0);
    const blob = await canvas.convertToBlob({ type: "image/png" });
    return { data: await blob.arrayBuffer() };
  });
}
