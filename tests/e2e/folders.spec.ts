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
  await expect(browse).toBeFocused()
  await expect(input).toHaveValue("/original")
  await browse.click()
  await expect(input).toHaveValue("/Volumes/Café & Co/source")
  await expect(browse).toBeFocused()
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
      const payload = event === "studio-finder-paste" ? paths : { paths }
      for (const sub of handlers.values()) if (sub.event === event) sub.handler({ payload })
    })
  })
  const emit = (type: string, ...paths: string[]) => page.evaluate(detail => {
    window.dispatchEvent(new CustomEvent("finder-test", { detail }))
  }, { event: "tauri://drag-" + type, paths })
  const nativePaste = (...paths: string[]) => page.evaluate(paths => {
    window.dispatchEvent(new CustomEvent("finder-test", { detail: { event: "studio-finder-paste", paths } }))
  }, paths)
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
    return route.fulfill({ json: {
      count: path === "/empty" ? 0 : 3, suffix: "ARW", cameras: [],
      excluded_jpegs: path?.startsWith("/Volumes/") ? 1 : 0,
    } })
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
  await nativePaste("file:///ignored")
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
  await page.goto("/shoots")
  await expect(page.getByTestId("import-button")).toBeVisible()
  await emit("enter", "/Library")
  await expect(page.getByText("Release to preview this folder")).toBeVisible()
  await emit("drop", "/Library", "/Other")
  await expect(page.getByText("Use one local folder path at a time.")).toBeVisible()
  await emit("drop", "/Library")
  await expect(input).toHaveValue("/Library")
  await expect(page).toHaveURL(/\/import$/)
  expect(scans).toBe(6)
  const start = page.getByTestId("start-import")
  const name = page.getByLabel("Shoot name")
  await expect(input).toHaveAttribute("placeholder", /Finder/)
  await name.fill("Wedding")
  await nativePaste("file:///Another")
  await expect(input).toHaveValue("/Library")
  await input.focus()
  const url = "file:///Volumes/Photo%20Card/Day%201/Caf%C3%A9%20%231/"
  await nativePaste(url)
  await expect(input).toHaveValue("/Volumes/Photo Card/Day 1/Café #1/")
  await expect(name).toHaveValue("")
  await name.fill("Wedding day one")
  const pairs = page.getByLabel("Include 1 paired JPEG")
  await pairs.check()
  const folder = page.locator(".source-folder")
  await expect(folder).toContainText("Café #1")
  await expect(folder).toContainText("Photo Card")
  await expect(folder).not.toContainText("Day 1")
  await expect(input).toHaveCSS("color", "rgba(0, 0, 0, 0)")
  await input.focus()
  await expect(folder).toBeHidden()
  await expect(input).not.toHaveCSS("color", "rgba(0, 0, 0, 0)")
  await nativePaste(url.slice(0, -1))
  await expect(input).toHaveValue("/Volumes/Photo Card/Day 1/Café #1")
  await expect(name).toHaveValue("Wedding day one")
  await expect(pairs).toBeChecked()
  for (const paths of [[], [url, url], ["file://remote.example.org/photos"]]) {
    await input.focus()
    await nativePaste(...paths)
    await expect(start).toBeDisabled()
    await name.press("Enter")
    await page.getByRole("button", { name: "Keep current folder" }).click()
    await expect(start).toBeEnabled()
    await expect(name).toHaveValue("Wedding day one")
    await expect(pairs).toBeChecked()
  }
  expect(scans).toBe(8)
  await input.focus()
  await nativePaste("file:///Volumes/Photo%20Card/Day%202/")
  await expect(input).toHaveValue("/Volumes/Photo Card/Day 2/")
  await expect(pairs).not.toBeChecked()
  await expect(name).toHaveValue("")
  expect(imports).toBe(0)
})

test("folder paste preserves local names and rejects remote, malformed and multiple paths",async ({page})=>{
  const requests:string[]=[]
  await page.route("**/import/inspect?**", route=>{
    requests.push(new URL(route.request().url()).searchParams.get("path")!)
    return route.fulfill({json:{count:3,suffix:"ARW",cameras:[]}})
  })
  await page.goto("/shoots")
  await expect(page.getByTestId("import-button")).toBeVisible()
  const paste=(text:string, field=false)=>page.evaluate(({text,field})=>{
    const el=field?document.querySelector('[data-testid="import-path"]')!:document.body
    const event=new Event("paste",{bubbles:true,cancelable:true})
    Object.defineProperty(event,"clipboardData",{value:{getData:()=>text}})
    return el.dispatchEvent(event)
  },{text,field})
  expect(await paste("normal notes")).toBe(true)
  for(const text of ["/", "file://example.org/path","file:///bad%GG","/one\n/two","file:///folder/%2E%2E/", "file:///one%0Atwo"]){
    expect(await paste(text)).toBe(false)
    await expect(page).toHaveURL(/\/shoots$/)
  }
  expect(requests).toEqual([])
  await paste("file://localhost/Session%20%26%20Caf%C3%A9%20%231")
  const input=page.getByTestId("import-path")
  await expect(input).toHaveValue("/Session & Café #1")
  await paste("/first\n/second",true)
  await expect(input).toHaveValue("/Session & Café #1")
  await expect(page.getByText("Paste one local folder path at a time.")).toBeVisible()
  await expect(page.getByTestId("start-import")).toBeDisabled()
  await paste("file:///Second%20Session",true)
  await expect(input).toHaveValue("/Second Session")
  expect(requests).toEqual(["/Session & Café #1","/Second Session"])
  await expect(page.getByTestId("start-import")).toBeEnabled()
})

test("catalog browsing preserves a draft on cancel and never starts an inventory", async ({page})=>{
  let scans=0
  await page.route("**/inventory",route=>{scans++;return route.abort()})
  await page.addInitScript(()=>{
    const picks=[null,"/tmp/Preview.lrdata","/Volumes/Café & Co/Portraits.lrcat"]
    Object.assign(window,{isTauri:true,__TAURI_INTERNALS__:{
      async invoke(command:string,{purpose}:{purpose:string}){
        if(command!=="choose_photo_folder" || purpose!=="catalog") throw new Error(command)
        return picks.shift()
      },
    }})
  })
  await page.goto("/onboarding")
  const path=page.getByTestId("catalog-path")
  const browse=page.getByRole("button",{name:"Browse for Lightroom catalog"})
  await path.fill("/tmp/draft.lrcat")
  await browse.click()
  await expect(path).toHaveValue("/tmp/draft.lrcat")
  await browse.click()
  await expect(page.getByTestId("onboard-error")).toContainText("ending in .lrcat")
  await browse.click()
  await expect(path).toHaveValue("/Volumes/Café & Co/Portraits.lrcat")
  await expect(page.getByTestId("onboard-error")).toHaveCount(0)
  expect(scans).toBe(0)
})
