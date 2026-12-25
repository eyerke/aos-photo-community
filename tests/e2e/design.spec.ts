import { expect, test } from "@playwright/test"

const ART = "/opt/cursor/artifacts/design"

test.describe.configure({ mode: "serial" })

test("screen 15 errors and empty states", async ({ page }) => {
  await page.goto("/states")
  await expect(page.getByTestId("state-grid")).toBeVisible()
  await expect(page.getByTestId("state-E-SYS-01")).toContainText("The editing engine didn’t start.")
  await expect(page.getByTestId("state-W-OFF-02")).toContainText("Your originals are offline.")
  await expect(page.getByTestId("state-W-LR-01")).toContainText("I’ve quit it")
  await expect(page.getByTestId("state-EM-CUL-01")).toContainText("This shoot hasn’t been culled yet.")
  await expect(page.getByTestId("state-EM-CUL-02")).toContainText("No photos match this filter.")
  await expect(page.getByTestId("state-E-CUL-01")).toContainText("Your previous picks are unchanged.")
  await expect(page.getByTestId("state-C-CUL-01")).toContainText("Undo cull")
  await expect(page.getByTestId("state-T-CUL-01")).toContainText("Nothing to undo since your last import.")
  await expect(page.getByTestId("state-TS-CUL-01")).toContainText("Cull changes undone.")
  await expect(page.getByTestId("state-T-LOCK-01")).toContainText("You set this manually, so the AI won’t change it.")
  await page.screenshot({ path: `${ART}/15-states.png`, fullPage: true })
  await page.screenshot({ path: `${ART}/13-states.png`, fullPage: false })
})

test("providers empty state and cloud opt-in toggle", async ({ page }) => {
  await page.goto("/settings")
  await page.getByRole("button", { name: "Providers" }).click()
  await expect(page.getByTestId("providers-empty")).toContainText("No providers connected.")
  await expect(page.getByTestId("providers-empty")).toContainText(
    "Everything runs on this Mac. Add a provider to use your own key for heavy jobs like retouching or upscaling.",
  )
  await expect(page.getByTestId("s-opt-01")).toContainText("Use a cloud provider for this job")
  await expect(page.getByTestId("cloud-toggle")).toHaveAttribute("aria-checked", "false")
  await page.screenshot({ path: `${ART}/11a-providers.png`, fullPage: true })
  await page.getByTestId("cloud-toggle").click()
  await expect(page.getByTestId("cloud-confirm")).toContainText("Send these photos to {Provider}?")
  await expect(page.getByTestId("cloud-confirm")).toContainText(
    "This runs retouch on {Provider} using your API key. {N} photos will be uploaded. Image data is sent only to {Provider} and isn’t stored by this app.",
  )
  await page.screenshot({ path: `${ART}/11b-cloud-opt-in.png`, fullPage: true })
  await page.getByTestId("keep-local").click()
  await expect(page.getByTestId("cloud-confirm")).toHaveCount(0)
  await expect(page.getByTestId("cloud-toggle")).toHaveAttribute("aria-checked", "false")
})

test("01c-3 offline originals warning", async ({ page }) => {
  await page.goto("/onboarding")
  await page.getByTestId("catalog-path").fill("/tmp/aos-inv/sample_wedding.lrcat")
  await page.getByRole("button", { name: "Choose catalog…" }).click()
  await expect(page.getByTestId("w-off-01")).toContainText(
    "Some originals are offline. We’ll use Smart Previews where available.",
  )
  await expect(page.getByTestId("w-off-01")).toContainText("Volume offline")
  await expect(page.getByRole("button", { name: "Locate originals…" })).toBeVisible()
  await page.screenshot({ path: `${ART}/01c-3-offline.png`, fullPage: true })
})
