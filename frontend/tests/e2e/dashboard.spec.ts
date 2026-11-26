import { expect, test } from "@playwright/test";

test.describe("dashboard", () => {
  test("defaults to Mongolian and shows the pilot AOI with its area", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/mn$/);
    await expect(page.getByRole("heading", { name: "Хэнтий — туршилтын бүс" })).toBeVisible();
    await expect(page.locator('[data-metric="aoi_area"]')).toContainText("га");
    await expect(page.locator("canvas.maplibregl-canvas")).toBeVisible();
    await expect(page.getByRole("button", { name: "Сонгосон бүс рүү томруулах" })).toBeEnabled();
    await expect(
      page.getByText("Энэ нь шийдвэр дэмжих төсөл бөгөөд албан ёсны ой зохион байгуулалтын төлөвлөгөө биш."),
    ).toBeVisible();
  });

  test("module cards follow the §9.1 structure without invented numbers", async ({ page }) => {
    await page.goto("/mn");
    const card = page.getByRole("region", { name: "Энэ бүсэд хэдэн га ой байна вэ?" });
    await expect(card).toBeVisible();
    await expect(card.getByText("Тооцоолоогүй")).toBeVisible();
    await expect(card.getByText("Тоон үр дүн хараахан гараагүй")).toBeVisible();
  });

  test("region search selects a sum", async ({ page }) => {
    await page.goto("/mn");
    await expect(page.getByRole("heading", { name: "Хэнтий — туршилтын бүс" })).toBeVisible();
    await page.keyboard.press("Control+k");
    await page.getByPlaceholder("Аймаг эсвэл сумын нэр…").fill("Дадал");
    await page.getByRole("option", { name: /Дадал сум/ }).click();
    await expect(page.getByRole("heading", { name: "Дадал сум" })).toBeVisible();
  });

  test("switches to English", async ({ page }) => {
    await page.goto("/mn");
    await page.getByRole("button", { name: "Хэл солих" }).click();
    await expect(page).toHaveURL(/\/en$/);
    await expect(page.getByText("Pilot area")).toBeVisible();
  });

  test("sources page lists mandatory attributions", async ({ page }) => {
    await page.goto("/mn/sources");
    await expect(page.getByRole("heading", { name: "Эх сурвалж ба лиценз" })).toBeVisible();
    await expect(page.getByText(/Hansen et al\. \(2013\)/).first()).toBeVisible();
    await expect(page.getByText(/OpenStreetMap contributors/).first()).toBeVisible();
  });

  test("mobile: analysis opens in a bottom sheet @mobile", async ({ page }) => {
    await page.goto("/mn");
    await page.getByRole("button", { name: "Шинжилгээ" }).last().click();
    const sheet = page.getByRole("dialog", { name: "Шинжилгээ" });
    await expect(sheet.getByRole("heading", { name: "Хэнтий — туршилтын бүс" })).toBeVisible();
  });
});

test("loss-year layer follows the timeline (when registered)", async ({ page, request }) => {
  const api = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8100/api/v1";
  const layers = (await (await request.get(`${api}/layers`)).json()) as { slug: string }[];
  test.skip(!layers.some((l) => l.slug === "loss-year"), "Hansen layer not built in this environment");
  await page.goto("/mn");
  await page.getByRole("switch", { name: "Ой хорогдсон он" }).click();
  await expect(page.getByText("2025 он хүртэлх хорогдол")).toBeVisible();
  const slider = page.getByRole("slider");
  await slider.focus();
  await page.keyboard.press("Home");
  await expect(page.getByText("2001 он хүртэлх хорогдол")).toBeVisible();
});

test("NDVI shows only the selected year and says when a year has no data", async ({ page, request }) => {
  const api = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8100/api/v1";
  const layers = (await (await request.get(`${api}/layers`)).json()) as { slug: string; year: number | null }[];
  const years = layers.filter((l) => l.slug === "ndvi-summer").map((l) => l.year);
  test.skip(!years.includes(2025), "NDVI layers not built in this environment");
  await page.goto("/mn");
  await page.getByRole("switch", { name: "NDVI (зуны композит)" }).click();
  await expect(page.getByText("2025 оны зуны композит (6/16–8/31)")).toBeVisible();
  await page.getByRole("slider").focus();
  await page.keyboard.press("Home");
  await expect(page.getByRole("status").filter({ hasText: "2001 онд өгөгдөл байхгүй" })).toBeVisible();
});

test("active fires list the selected year's detections (when loaded)", async ({ page, request }) => {
  const api = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8100/api/v1";
  const summary = (await (await request.get(`${api}/fires/summary`)).json()) as { total: number };
  test.skip(summary.total === 0, "FIRMS detections not loaded in this environment");
  await page.goto("/mn");
  await page.getByRole("switch", { name: "Идэвхтэй гал (FIRMS)" }).click();
  await expect(page.getByText(/2025 он: .* илрэл|2025 онд илрэл бүртгэгдээгүй/)).toBeVisible();
  await expect(page.getByText(/NASA FIRMS \(LANCE \/ EOSDIS\)/).first()).toBeVisible();
});
