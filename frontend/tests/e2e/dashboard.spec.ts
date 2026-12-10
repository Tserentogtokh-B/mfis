import { expect, test, type Page } from "@playwright/test";

/** Switch a layer on from the header's layers menu, then close the menu. */
async function toggleLayer(page: Page, name: string) {
  await page.getByRole("button", { name: /Давхаргууд/ }).click();
  await page.getByRole("switch", { name }).click();
  await page.keyboard.press("Escape");
}

test.describe("dashboard", () => {
  test("defaults to Mongolian and shows the pilot AOI with its area", async ({ page }) => {
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/mn\/dashboard$/);
    await expect(page.getByRole("heading", { name: "Хэнтий — туршилтын бүс" })).toBeVisible();
    await expect(page.locator('[data-metric="aoi_area"]')).toContainText("га");
    await expect(page.locator("canvas.maplibregl-canvas")).toBeVisible();
    await expect(page.getByRole("button", { name: "Сонгосон бүс рүү томруулах" })).toBeEnabled();
    await expect(
      page.getByText("Энэ нь шийдэл гаргахад туслах төсөл бөгөөд албан ёсны ой зохион байгуулалтын төлөвлөгөө биш."),
    ).toBeVisible();
  });

  test("module cards follow the §9.1 structure without invented numbers", async ({ page }) => {
    await page.goto("/mn/dashboard");
    const card = page.getByRole("region", { name: "Энэ бүсэд хэдэн га ой байна вэ?" });
    await expect(card).toBeVisible();
    // Empty CI database: "not computed" and no number; a local stack with results: "ready"
    // and every number carries its unit, confidence and date (§9.1, §13.6).
    await expect(card.getByText(/Тооцоолоогүй|Бэлэн/).first()).toBeVisible();
    const metric = card.locator("[data-metric]").first();
    if (await metric.count()) {
      await expect(metric).toContainText("га");
      await expect(metric).toContainText("Итгэлийн түвшин");
      await expect(metric).toContainText("Огноо");
    } else {
      await expect(card.getByText("Тоон үр дүн хараахан гараагүй")).toBeVisible();
    }
  });

  test("live feed status, draw tool and PDF report are available", async ({ page }) => {
    await page.goto("/mn/dashboard");
    // CI runs without the scheduler: the pill then says the feed is offline.
    await expect(page.getByText("Шууд", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Бүс зурах" })).toBeVisible();
    await expect(page.getByRole("button", { name: "PDF татах" }).first()).toBeEnabled();
  });

  test("layer descriptions open from «?» without switching the layer", async ({ page }) => {
    await page.goto("/mn/dashboard");
    await page.getByRole("button", { name: /Давхаргууд/ }).click();
    const boundaries = page.getByRole("switch", { name: "Аймаг, сумын хил" });
    const before = await boundaries.getAttribute("aria-checked");
    const help = page.getByRole("button", { name: "«Аймаг, сумын хил» давхаргын тайлбар" });
    await help.click();
    const info = page.getByRole("dialog", { name: "«Аймаг, сумын хил» давхаргын тайлбар" });
    await expect(info.getByText("Юуг харуулдаг")).toBeVisible();
    await expect(info.getByText("Бэлэн бүтээгдэхүүн")).toBeVisible();
    await expect(boundaries).toHaveAttribute("aria-checked", before ?? "");
    // Another «?» replaces it (one description at a time); Esc closes it, the menu stays.
    await page.getByRole("button", { name: "«Ойн маск (30 м)» давхаргын тайлбар" }).click();
    await expect(page.getByRole("dialog", { name: /давхаргын тайлбар/ })).toHaveCount(1);
    await expect(page.getByRole("dialog", { name: "«Ойн маск (30 м)» давхаргын тайлбар" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: /давхаргын тайлбар/ })).toHaveCount(0);
    await expect(boundaries).toBeVisible();
  });

  test("region search selects a sum", async ({ page }) => {
    await page.goto("/mn/dashboard");
    await expect(page.getByRole("heading", { name: "Хэнтий — туршилтын бүс" })).toBeVisible();
    await page.keyboard.press("Control+k");
    await page.getByPlaceholder("Аймаг эсвэл сумын нэр…").fill("Дадал");
    await page.getByRole("option", { name: /Дадал сум/ }).click();
    await expect(page.getByRole("heading", { name: "Дадал сум" })).toBeVisible();
  });

  test("switches to English", async ({ page }) => {
    await page.goto("/mn/dashboard");
    await page.getByRole("button", { name: "Хэл солих" }).click();
    await expect(page).toHaveURL(/\/en\/dashboard$/);
    await expect(page.getByText("Pilot area", { exact: true })).toBeVisible();
  });

  test("sources page lists mandatory attributions", async ({ page }) => {
    await page.goto("/mn/sources");
    await expect(page.getByRole("heading", { name: "Эх сурвалж ба лиценз" })).toBeVisible();
    await expect(page.getByText(/Hansen et al\. \(2013\)/).first()).toBeVisible();
    await expect(page.getByText(/OpenStreetMap contributors/).first()).toBeVisible();
  });

  test("mobile: analysis opens in a bottom sheet @mobile", async ({ page }) => {
    await page.goto("/mn/dashboard");
    await page.getByRole("button", { name: "Шинжилгээ" }).last().click();
    const sheet = page.getByRole("dialog", { name: "Шинжилгээ" });
    await expect(sheet.getByRole("heading", { name: "Хэнтий — туршилтын бүс" })).toBeVisible();
  });
});

test("3D relief toggles MapLibre terrain from the national DEM (when registered)", async ({ page, request }) => {
  const api = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8100/api/v1";
  const layers = (await (await request.get(`${api}/layers`)).json()) as { slug: string }[];
  test.skip(!layers.some((l) => l.slug === "terrain-dem"), "national DEM not built");
  await page.goto("/mn/dashboard");
  const on = page.getByRole("button", { name: "3D рельеф харуулах" });
  await expect(on).toBeEnabled();
  await on.click();
  const off = page.getByRole("button", { name: "2D газрын зураг руу буцах" });
  await expect(off).toHaveAttribute("aria-pressed", "true");
  await off.click();
  await expect(page.getByRole("button", { name: "3D рельеф харуулах" })).toHaveAttribute("aria-pressed", "false");
});

test("loss-year layer follows the timeline (when registered)", async ({ page, request }) => {
  const api = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8100/api/v1";
  const layers = (await (await request.get(`${api}/layers`)).json()) as { slug: string }[];
  test.skip(!layers.some((l) => l.slug === "loss-year"), "Hansen layer not built in this environment");
  await page.goto("/mn/dashboard");
  await toggleLayer(page, "Ой хорогдсон он");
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
  await page.goto("/mn/dashboard");
  await toggleLayer(page, "NDVI (зуны композит)");
  await expect(page.getByText("2025 оны зуны композит (6/16–8/31)")).toBeVisible();
  await page.getByRole("slider").focus();
  await page.keyboard.press("Home");
  await expect(page.getByRole("status").filter({ hasText: "2001 онд өгөгдөл байхгүй" })).toBeVisible();
});

test("active fires list the selected year's detections (when loaded)", async ({ page, request }) => {
  const api = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8100/api/v1";
  const summary = (await (await request.get(`${api}/fires/summary`)).json()) as { total: number };
  test.skip(summary.total === 0, "FIRMS detections not loaded in this environment");
  await page.goto("/mn/dashboard");
  await toggleLayer(page, "Идэвхтэй гал (FIRMS)");
  await expect(page.getByText(/2025 он: .* илрэл|2025 онд илрэл бүртгэгдээгүй/)).toBeVisible();
  await expect(page.getByText(/^© NASA FIRMS \(LANCE \/ EOSDIS\) · VIIRS/)).toBeVisible();
});
