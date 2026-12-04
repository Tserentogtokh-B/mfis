import { expect, test } from "@playwright/test";

test("forest headline counts forest detections and distinguishes an unavailable feed", async ({ page }) => {
  const now = new Date().toISOString();
  let forest = 0;
  let ok = true;
  let fetched = now;
  await page.route("**/fires/status", (route) => route.fulfill({ json: {
    now, latest_detection: now, firms: { ok, fetched_at: fetched }, fwi: null,
    counts: { day: 10, day_forest: 0, week: 42, week_forest: forest },
  } }));
  await page.route("**/stats/national", (route) => route.fulfill({ json: {
    top_aimags: [], tree_cover: null, loss: null, accuracy: null,
    outline: { type: "MultiPolygon", coordinates: [[[[90, 42], [118, 42], [118, 51], [90, 42]]]] },
  } }));
  await page.route("**/fires/live?hours=168&all=true", (route) => route.fulfill({ json: {
    type: "FeatureCollection",
    features: Array.from({ length: forest + 1 }, (_, id) => ({
      type: "Feature", id, geometry: { type: "Point", coordinates: [101 + id, 47] },
      properties: { source: "VIIRS_NOAA20_NRT", acq_datetime: now, confidence: "n", frp: 2,
        in_forest: id < forest, age_h: 1 },
    })),
  } }));

  const chapter = page.locator("#fires");
  for (const n of [0, 3]) {
    forest = n;
    await page.goto("/mn");
    await expect(chapter.getByRole("heading", {
      name: `Сүүлийн 7 хоногт ойд ${n} галын дохио илэрсэн`,
    })).toBeAttached();
    await expect(chapter.getByText(`7 хоногт ${n}.`, { exact: false })).toBeAttached();
    await expect(chapter.locator('g[data-in-forest="true"]')).toHaveCount(n);
    await expect(chapter.locator('g[data-in-forest="false"]')).toHaveCount(1);
  }
  ok = false;
  await page.goto("/mn");
  await expect(chapter.getByRole("heading", { name: /мэдээ одоогоор алга/ })).toBeAttached();
  await expect(chapter.locator("g[data-in-forest]")).toHaveCount(0);
  ok = true;
  fetched = new Date(Date.parse(now) - 46 * 60_000).toISOString();
  await page.goto("/mn");
  await expect(chapter.getByRole("heading", { name: /мэдээ одоогоор алга/ })).toBeAttached();
  await expect(chapter.locator("g[data-in-forest]")).toHaveCount(0);
});
