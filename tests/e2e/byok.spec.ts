import { expect, test } from "@playwright/test"

test("critique needs a session key and confirmation for one edited preview", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated library")
  const t = (id: string) => page.getByTestId(id)
  const fake = "not-a-real-test-credential"
  let sends = 0
  // Intercept only the paid step. The packaged engine generates the real preview.
  await page.route("**/engine/frames/*/critique", async route => {
    if (route.request().method() !== "POST") return route.continue()
    const request = route.request().postDataJSON()
    expect(request.consent).toBe(true)
    expect(request.digest).toHaveLength(64)
    expect(request.key).toBe(fake)
    sends++
    await route.fulfill({ json: { feedback: "Keep the framing." } })
  })
  await page.goto("/import")
  await t("use-sample").click()
  await t("workflow-edit").locator("..").click()
  await t("start-import").click()
  await t("proof-sheet").getByRole("button", { name: /^Develop / }).first().click({ timeout: 90000 })
  async function review() {
    await page.getByLabel("More edit actions").click()
    await t("open-critique").click()
    await expect(page.getByAltText("Preview for OpenAI")).toBeVisible()
  }
  await review()
  const send = page.getByRole("button", { name: "Send one preview to OpenAI" })
  await expect(send).toBeDisabled()
  await page.getByLabel("OpenAI API key").fill(fake)
  await page.getByRole("button", { name: "Use for session" }).click()
  await page.getByRole("button", { name: "Cancel", exact: true }).click()
  expect(sends).toBe(0)
  await review()
  await send.click()
  await expect(page.getByText("Keep the framing.")).toBeVisible()
  expect(sends).toBe(1)
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain(fake)
  await page.reload()
  await review()
  await expect(send).toBeDisabled()
})
