import { expect, test } from "@playwright/test";

/** Landing page (`/`): hero, chapters with API numbers, and the way into the dashboard. */
test.describe("landing", () => {
  test("hero, chapters with sourced numbers and the footer disclaimer", async ({ page, request }) => {
    const api = process.env.PLAYWRIGHT_API_URL ?? "http://localhost:8100/api/v1";
    const stats = (await (await request.get(`${api}/stats/national`)).json()) as {
      tree_cover: object | null;
      accuracy: object | null;
    };
    await page.goto("/");
    await expect(page).toHaveURL(/\/mn$/);
    await expect(page.getByRole("heading", { level: 1, name: "МОНГОЛЫН ОЙ" })).toBeAttached();
    await expect(page.locator(".preloader")).toBeHidden({ timeout: 10_000 });
    const cover = page.locator("#cover");
    await cover.scrollIntoViewIfNeeded();
    if (stats.tree_cover) {
      // Every number carries its source, date and confidence (CLAUDE.md §9.1).
      await expect(cover.getByText(/ESA WorldCover/).first()).toBeVisible();
      await expect(cover.getByText(/Итгэл: Бага/)).toBeVisible();
      await expect(page.locator("#loss").getByText(/Hansen GFC/).first()).toBeAttached();
    } else {
      await expect(cover.getByText("Энэ мэдээлэл одоогоор алга.")).toBeVisible();
    }
    if (stats.accuracy) {
      await expect(page.locator("#trust").getByText(/95% CI/).first()).toBeAttached();
    }
    await expect(
      page.getByText("Энэ нь шийдэл гаргахад туслах төсөл бөгөөд албан ёсны ой зохион байгуулалтын төлөвлөгөө биш."),
    ).toBeAttached();
  });

  test.describe("reduced motion", () => {
    test.use({ reducedMotion: "reduce" });

    test("the dashboard button opens the dashboard", async ({ page }) => {
      await page.goto("/mn");
      await page.getByRole("banner").getByRole("link", { name: "Самбар" }).click();
      await expect(page).toHaveURL(/\/mn\/dashboard$/);
      await expect(page.getByRole("heading", { name: "Хэнтий — туршилтын бүс" })).toBeVisible();
    });

    test("shows the photo gallery as a static grid @mobile", async ({ page }) => {
      await page.goto("/mn");
      await page.locator("#gallery").scrollIntoViewIfNeeded();
      await expect(page.locator("#gallery img").first()).toBeVisible();
      await expect(page.getByRole("heading", { name: "Газрын зургаас шийдвэр хүртэл" })).toBeVisible();
    });
  });
});
