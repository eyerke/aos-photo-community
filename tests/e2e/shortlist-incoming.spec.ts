import { expect, test } from "@playwright/test"

test("The cull receipt follows additions into a preview and refuses a stale change", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const base = "/engine/shoots/" + sid
  const select = async (n: number) => {
    const data = { n, exact: true }
    const preview = await page.request.post(base + "/select-top", { data: { ...data, preview: true } })
    expect(preview.ok(), await preview.text()).toBeTruthy()
    const { revision } = await preview.json()
    const result = await page.request.post(base + "/select-top", { data: { ...data, revision } })
    expect(result.ok(), await result.text()).toBeTruthy()
    return result.json()
  }
  const first = await select(1)
  const active = first.selected_ids[0]
  const second = await select(2)
  expect(second.added_ids).toHaveLength(1)
  const added = second.added_ids[0]
  expect(active).not.toBe(added)
  const recipes = async () =>
    Promise.all(
      [active, added].map(
        async (id) => (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders,
      ),
    )
  const before = await recipes()
  await page.goto("/shoots/" + sid + "/edit/" + active)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const ask = async (text: string) => {
    const box = chat.getByLabel("Message Studio")
    await box.fill(text)
    await box.press("Enter")
  }
  await ask("Show my latest additions")
  await expect(chat.getByText("1 photo added to the shortlist.", { exact: true })).toBeVisible()
  const preview = page.waitForRequest(
    (r) => r.url().endsWith("/adjust") && r.postDataJSON().action === "preview",
  )
  await ask("Brighten just those")
  expect((await preview).postDataJSON()).toMatchObject({
    scope: "group",
    frame: added,
    group: [added],
    sourceScope: expect.stringMatching(/^added:/),
  })
  const apply = chat.getByRole("button", { name: "Apply to 1 photo" })
  await expect(apply).toBeVisible({ timeout: 15000 })
  expect(await recipes()).toEqual(before)
  await apply.click()
  const undo = chat.getByRole("button", { name: "Undo", exact: true })
  await expect(undo).toBeVisible()
  const after = await recipes()
  expect(after[0]).toEqual(before[0])
  expect(after[1]).not.toEqual(before[1])
  await undo.click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await recipes()).toEqual(before)
  await ask("Make the photos we just brought back warmer")
  await expect(apply).toBeVisible()
  await select(1)
  const attempt = page.waitForResponse(
    (r) => r.url().endsWith("/adjust") && r.request().postDataJSON().action === "apply",
  )
  await apply.click()
  expect((await attempt).status()).toBe(409)
  expect(await recipes()).toEqual(before)
  await select(2)
})
