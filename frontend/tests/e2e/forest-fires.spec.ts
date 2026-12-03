import { expect, test } from "@playwright/test";

test("forest headline counts forest detections and distinguishes an unavailable feed", async ({ page }) => {
  const now = new Date().toISOString();
  let forest = 0;
  let ok = true;
  await page.route("**/fires/status", (route) => route.fulfill({ json: {
    now, latest_detection: now, firms: { ok, fetched_at: now }, fwi: null,
    counts: { day: 10, day_forest: 0, week: 42, week_forest: forest },
  } }));

  const chapter = page.locator("#fires");
  for (const n of [0, 3]) {
    forest = n;
    await page.goto("/mn");
    await expect(chapter.getByRole("heading", {
      name: `Сүүлийн 7 хоногт ойд ${n} галын дохио илэрсэн`,
    })).toBeAttached();
    await expect(chapter.getByText(`7 хоногт ${n}.`, { exact: false })).toBeAttached();
  }
  ok = false;
  await page.goto("/mn");
  await expect(chapter.getByRole("heading", { name: /мэдээ одоогоор алга/ })).toBeAttached();
});
