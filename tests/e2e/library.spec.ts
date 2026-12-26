import { expect, test } from "@playwright/test"

test.beforeEach(() => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated sample library")
})

test("pins, stage filters, search and navigation work across window sizes", async ({page}) => {
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number}) => s.frame_count > 2)
  const names = ["Garden", "Evening", "Field", "West".repeat(40)]
  const stages = ["edited", "ingested", "culled", "written"]
  await page.route("**/engine/shoots", route => route.fulfill({json:{shoots:names.map((name,i) => ({
    ...sample, name, status:stages[i], covers:[], id:i ? "mock-" + i : sample.id,
  }))}}))
  const button = (name:string) => page.getByRole("button",{name,exact:true})
  const rows = page.getByTestId("shoot-row")
  await page.goto("/shoots")
  await expect(rows).toHaveCount(4)
  await button("Pin Field").click()
  await page.reload()
  await expect(rows.first()).toHaveAccessibleName("Open Field")
  await button("Pinned").click()
  await expect(rows).toHaveCount(1)
  await button("Pin Field").click()
  await expect(page.getByText("No pinned shoots yet")).toBeVisible()
  await button("Show all shoots").click()
  await button("Edited").click()
  await expect(rows).toHaveCount(2)
  for (const width of [320,390,650,875,960,1250,1600]) {
    await page.setViewportSize({width,height:750})
    for (const mode of ["List view","Grid view"]) {
      await button(mode).click()
      const overflow = await page.locator(".studio-library, .library-toolbar, .library-controls, article, .library-meta").evaluateAll(
        nodes => nodes.filter(n => n.scrollWidth > n.clientWidth + 2).map(n => n.className))
      expect(overflow, String(width) + mode).toEqual([])
      await expect(page.getByTestId("import-button")).toBeInViewport({ratio:1})
    }
  }
  await page.keyboard.press("/")
  const search = page.getByRole("searchbox")
  await expect(search).toBeFocused()
  await search.fill("nothing")
  await expect(rows).toHaveCount(0)
  await button("Clear search").click()
  await expect(rows).toHaveCount(2)
  await search.fill("garden")
  await search.press("Enter")
  await expect(page).toHaveURL(new RegExp(sample.id + "/cull$"))
})

test("continue restores the selected photo and review filters, then the editor after reload", async ({page}) => {
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number}) => s.frame_count > 2)
  const path = "/shoots/" + sample.id
  const {frames} = await (await page.request.get("/engine" + path + "/frames")).json()
  const home = page.getByLabel("Studio—Y Photo library")
  const resume = page.getByTestId("library-continue")
  await page.goto(path + "/cull")
  await page.getByRole("searchbox",{name:"Find a photo"}).fill(frames[2].filename)
  await page.getByTestId("cull-tile").first().click()
  await expect(page.getByTestId("loupe-filename")).toHaveText(frames[2].filename)
  await home.click()
  await expect(resume).toContainText("Photo 3 of")
  await resume.click()
  await expect(page.getByTestId("loupe-filename")).toHaveText(frames[2].filename)
  await expect(page.getByLabel("Next photo")).toBeDisabled()
  await page.locator(".review-edit").click()
  await expect(page.getByLabel("More edit actions")).toBeVisible()
  await home.click()
  await page.reload()
  await expect(resume).toContainText("Edit · Photo 3 of")
  await resume.click()
  await expect(page).toHaveURL(new RegExp("/edit/" + frames[2].id + "$"))
})
