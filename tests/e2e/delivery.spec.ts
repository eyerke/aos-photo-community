import { expect, test } from "@playwright/test"

test("preview multiple formats and reconnect to the same export after reload", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number}) => s.frame_count > 2)
  const t = (id: string) => page.getByTestId(id)
  await page.goto("/shoots/" + sample.id + "/edit")
  await expect(t("open-export")).toBeEnabled()
  let starts = 0, lists = 0, attempts = 0
  page.on("request", request => {
    if (request.url().endsWith("/export/delivery") && request.method() === "POST") starts++
    if (request.url().endsWith("/frames")) lists++
  })
  await page.route("**/export/delivery/jobs/*", route =>
    ++attempts <= 4 ? route.fulfill({status: 503, json: {detail: "Offline"}}) : route.continue())
  await t("open-export").click()
  await t("export-preset-archive").click()
  await expect(t("delivery-count")).toHaveText("1 photo · 2 files")
  await t("export-template").fill("{seq:999999999d}")
  await expect(t("export-confirm")).toBeDisabled()
  await page.getByLabel("Naming pattern").selectOption("{shoot}_{seq:04d}")
  await expect(t("export-filename-preview")).toContainText("_0001.tif")
  await expect(t("export-filename-preview")).toContainText("_0001.jpg")
  for (const [width, height] of [[320,568], [740,390], [1440,900]]) {
    await page.setViewportSize({width,height})
    await expect(t("export-confirm")).toBeInViewport({ratio: 1})
    expect(await t("export-dialog").evaluate(el => Array.from(el.children).every(child => child.scrollWidth <= child.clientWidth + 1))).toBe(true)
  }
  expect(lists).toBe(0)
  await t("export-confirm").click()
  await expect(page.getByText("Reconnecting to your export…")).toBeVisible()
  await expect(t("export-confirm")).toHaveCount(0)
  const check = page.getByRole("button", {name: "Check status"})
  await expect(check).toBeVisible()
  await page.reload()
  await t("open-export").click()
  await check.click()
  await expect(t("export-summary")).toContainText("2 files", {timeout: 90000})
  expect(starts).toBe(1)
  await page.getByRole("button", {name:"New export"}).click()
  await expect(t("export-confirm")).toBeEnabled()
})
