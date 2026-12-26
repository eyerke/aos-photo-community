import { expect, test } from "@playwright/test"

test("native folder picks respect cancel and distinguish both backup destinations", async ({ page }) => {
  let fallbacks = 0
  await page.route("**/import/choose-folder", route => {
    fallbacks++
    return route.fulfill({ json: { path: "/unexpected" } })
  })
  await page.addInitScript(() => {
    let cancelled = false
    Object.assign(window, {
      isTauri: true,
      __TAURI_INTERNALS__: {
        async invoke(command: string, { purpose }: { purpose: string }) {
          if (command !== "choose_photo_folder") throw new Error(command)
          if (!cancelled) {
            cancelled = true
            return null
          }
          return "/Volumes/Café & Co/" + purpose
        },
      },
    })
  })
  await page.goto("/import")
  const input = page.getByTestId("import-path")
  const browse = page.getByRole("button", { name: "Browse", exact: true })
  await input.fill("/original")
  await browse.click()
  await expect(browse).toBeEnabled()
  await expect(input).toHaveValue("/original")
  await browse.click()
  await expect(input).toHaveValue("/Volumes/Café & Co/source")
  await page.getByTestId("open-backup").click()
  const dialog = page.getByTestId("backup-dialog")
  for (const [label, purpose] of [["Source folder", "source"], ["Primary destination", "primary"], ["Second destination", "secondary"]]) {
    await dialog.getByRole("button", { name: "Browse " + label }).click()
    await expect(dialog.getByLabel(label, { exact: true })).toHaveValue("/Volumes/Café & Co/" + purpose)
  }
  expect(fallbacks).toBe(0)
})

test("browser folder chooser retains the engine fallback", async ({ page }) => {
  await page.route("**/import/choose-folder", route => route.fulfill({ json: { path: "/browser" } }))
  await page.goto("/import")
  await page.getByRole("button", { name: "Browse", exact: true }).click()
  await expect(page.getByTestId("import-path")).toHaveValue("/browser")
})
