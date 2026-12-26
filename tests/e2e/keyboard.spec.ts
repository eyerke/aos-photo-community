import {expect, test, type Locator} from "@playwright/test"

// Only Tab and keyboard activation. Never move focus from the test harness.
test("keyboard-only delivery at the minimum Mac window size", async ({page,browserName})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Creates a disposable sample shoot")
  await page.setViewportSize({width:1100,height:720})
  const t=(id:string)=>page.getByTestId(id)
  const key=(key:string)=>page.keyboard.press(key)
  async function reach(target:Locator) {
    await expect(target).toBeVisible({timeout:90000})
    await expect(target).toBeEnabled()
    for (let count=0;count<130;count++) {
      if(await target.evaluate(el=>el===document.activeElement)){
        await expect(target).toBeInViewport()
        return
      }
      // WebKit on macOS uses Option-Tab to include links and buttons.
      await key(browserName==="webkit" ? "Alt+Tab" : "Tab")
    }
    throw new Error("Tab could not reach "+target)
  }
  async function activate(target:Locator) {
    await reach(target)
    await key("Enter")
  }
  await page.goto("/import")
  await activate(t("use-sample"))
  await activate(t("start-import"))
  await expect(t("cull-tile")).toHaveCount(3,{timeout:90000})
  await reach(t("cull-tile").first())
  await key("5")
  await expect(t("cull-tile").first().getByLabel("5 stars",{exact:true})).toBeVisible()
  await activate(page.getByRole("link",{name:"Edit",exact:true}))
  await activate(t("run-edit"))
  await expect(t("open-export")).toBeEnabled({timeout:90000})
  const slider=t("exposure-slider").getByRole("slider")
  await reach(slider)
  const before=await slider.getAttribute("aria-valuenow")
  await key("ArrowRight")
  await expect(slider).not.toHaveAttribute("aria-valuenow",before!)
  await activate(t("open-export"))
  await activate(t("export-confirm"))
  await expect(t("export-summary")).toBeVisible({timeout:90000})
  await key("Escape")
  await expect(t("export-dialog")).toHaveCount(0)
  await expect(t("open-export")).toBeFocused()
})
