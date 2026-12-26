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

test("Finder drops preview one folder, ignore modals and never start an import", async ({ page }) => {
  await page.addInitScript(() => {
    let id = 0
    const handlers = new Map<number, { event: string, handler: (event: unknown) => void }>()
    Object.assign(window, {
      isTauri: true,
      __TAURI_EVENT_PLUGIN_INTERNALS__: { unregisterListener: (_: string, key: number) => handlers.delete(key) },
      __TAURI_INTERNALS__: {
        transformCallback: (callback: unknown) => callback,
        async invoke(command: string, args: {event: string, handler: (event: unknown) => void}) {
          if (command === "plugin:event|listen") handlers.set(++id, args)
          return id
        },
      },
    })
    window.addEventListener("finder-test", e => {
      const { event, paths } = (e as CustomEvent).detail
      for (const sub of handlers.values()) if (sub.event === event) sub.handler({ payload: { paths } })
    })
  })
  const emit = (type: string, ...paths: string[]) => page.evaluate(detail => {
    window.dispatchEvent(new CustomEvent("finder-test", { detail }))
  }, { event: "tauri://drag-" + type, paths })
  let imports = 0
  let scans = 0
  await page.route("**/shoots", route => {
    if (route.request().method() !== "POST") return route.continue()
    imports++
    return route.fulfill({ json: [] })
  })
  await page.route("**/import/inspect?**", async route => {
    const path = new URL(route.request().url()).searchParams.get("path")
    scans++
    if (path === "/file.jpg") return route.fulfill({ status: 400, json: {} })
    if (path === "/slow") await new Promise(resolve => setTimeout(resolve, 950))
    return route.fulfill({ json: { count: path === "/empty" ? 0 : 3, suffix: "ARW", cameras: [] } })
  })
  await page.goto("/import")
  const input = page.getByTestId("import-path")
  await expect(input).toHaveAttribute("placeholder", /Finder/)
  await emit("enter", "/one")
  await expect(input).toHaveAttribute("data-drop", "true")
  await emit("leave")
  await expect(input).not.toHaveAttribute("data-drop", "true")
  await emit("drop", "/first", "/second")
  await expect(page.getByText(/one photo folder/)).toBeVisible()
  await page.getByTestId("open-backup").click()
  await emit("drop", "/ignored")
  await page.keyboard.press("Escape")
  await expect(page.getByTestId("backup-dialog")).toBeHidden()
  await expect(input).toHaveValue("")
  expect(scans).toBe(0)
  await emit("drop", "/Session & Café")
  await expect(input).toHaveValue("/Session & Café")
  await expect(page.getByTestId("start-import")).toBeEnabled()
  await emit("drop", "/empty")
  await expect(page.getByText(/No usable RAW/)).toBeVisible()
  await emit("drop", "/file.jpg")
  await expect(page.getByText(/Drop a readable/)).toBeVisible()
  await expect(input).toHaveValue("/Session & Café")
  const slow = page.waitForRequest(req => req.url().includes("path=%2Fslow"))
  await emit("drop", "/slow")
  await slow
  await expect(page.getByTestId("start-import")).toBeDisabled()
  await emit("drop", "/latest")
  await expect(input).toHaveValue("/latest")
  await expect.poll(() => scans).toBe(5)
  expect(imports).toBe(0)
})
