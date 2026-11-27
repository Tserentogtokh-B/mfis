import { expect, test } from "@playwright/test";

test.describe("reference labelling", () => {
  test("asks for the interpreter, then shows the sample or a clear empty state", async ({ page }) => {
    await page.goto("/mn/reference");
    await expect(page.getByRole("heading", { name: "Та аль тэмдэглэгч вэ?" })).toBeVisible();
    await page.getByRole("button", { name: "Тэмдэглэгч A" }).first().click();
    // CI has no reference design loaded; a local stack shows the first square.
    await expect(
      page
        // Next.js also renders an empty role="alert" route announcer; match ours by text.
        .getByRole("alert")
        .filter({ hasText: "Түүврийг ачаалж чадсангүй" })
        .or(page.getByRole("heading", { name: /шар хүрээтэй 30 × 30 м/ })),
    ).toBeVisible();
    await expect(page.getByRole("radio", { name: "Тэмдэглэгч A" })).toHaveAttribute("aria-checked", "true");
  });
});
