import { expect, test } from "@playwright/test"

test("library sorting, search, view preference and editing continuity", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use an isolated sample library")
  const t = (id: string) => page.getByTestId(id)
  // Seed a fresh library as well as supporting a run after the full studio suite.
  const library = await (await page.request.get("/engine/shoots")).json()
  if (library.shoots.length < 2 || !library.shoots.some((s: {status: string}) => s.status === "edited")) {
    for (let i = 0; i < 2; i++) {
      await page.goto("/import")
      await t("use-sample").click()
      await t("workflow-edit").locator("..").click()
      await t("start-import").click()
      await expect(t("proof-sheet")).toBeVisible({ timeout: 90000 })
    }
  }
  await page.goto("/shoots")
  await expect(t("shoot-row").first()).toBeVisible()
  await page.getByRole("button", { name: "List view" }).click()
  await page.reload()
  await expect(page.getByRole("button", { name: "List view" })).toHaveAttribute("aria-pressed", "true")
  if (await t("shoot-row").count() > 1) {
    await page.getByLabel("Sort shoots").selectOption("name")
    await page.keyboard.press("/")
    const search = page.getByRole("searchbox")
    await expect(search).toBeFocused()
    await search.fill("no-such-session-58a88")
    await expect(t("shoot-row")).toHaveCount(0)
    await search.press("Escape")
    await expect(t("shoot-row").first()).toBeVisible()
  }
  await page.getByRole("button", { name: "Grid view" }).click()
  await page.locator("article").filter({ has: page.getByRole("link", { name: "Cull", exact: true }) }).first().getByTestId("shoot-row").click()
  await expect(t("proof-sheet")).toBeVisible()
  await page.keyboard.press("Escape")
  await page.getByRole("link", { name: "Cull", exact: true }).click()
  await t("cull-tile").nth(1).click()
  await expect(t("loupe-image")).toBeVisible()
  const id = new URL(page.url()).pathname.split("/").pop()!
  await page.getByRole("link", { name: "Cull", exact: true }).click()
  await expect(t("cull-tile").nth(1)).toHaveAttribute("data-focused", "true")
  await page.getByRole("link", { name: "Edit", exact: true }).click()
  await expect(page).toHaveURL(new RegExp("/edit/" + id + "$"))
  const panel = page.getByRole("button", { name: "Editing panel" })
  await panel.click()
  await expect(t("edit-panel")).toBeHidden()
  await panel.click()
  await expect(t("edit-panel")).toBeVisible()
  await page.getByRole("button", { name: "More tools" }).click()
  await page.getByRole("button", { name: "Cinema mode" }).click()
  await expect(t("edit-panel")).toBeHidden()
  await page.keyboard.press("Escape")
  await expect(t("edit-panel")).toBeVisible()
})

test("invalid folders cannot begin import and sample recovers", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use an isolated sample library")
  await page.goto("/import")
  await page.getByTestId("import-path").fill("/missing-8272336")
  await expect(page.getByText(/Can’t read this folder/)).toBeVisible()
  await expect(page.getByTestId("start-import")).toBeDisabled()
  await page.getByTestId("use-sample").click()
  await expect(page.getByTestId("start-import")).toBeEnabled()
  await expect(page.getByText(/Can’t read this folder/)).toHaveCount(0)
})
