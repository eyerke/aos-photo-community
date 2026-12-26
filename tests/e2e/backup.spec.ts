import { test, expect } from "@playwright/test"
import { mkdtemp, mkdir, readFile, realpath, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { createHash } from "node:crypto"

test("verify both copies, search the receipt and reuse the primary folder", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires a disposable library")
  const root = await realpath(await mkdtemp(join(tmpdir(), "aos-backup-")))
  const [source, primary, second] = ["Shoot","Primary","Archive"].map(name => join(root,name))
  const data = Buffer.from("Sample sidecar")
  try {
    for (const path of [source, primary, second]) await mkdir(path)
    await writeFile(join(source,"portrait.ARW"), Buffer.alloc(1024))
    await writeFile(join(source,"portrait.xmp"), data)
    await page.goto("/import")
    await page.getByTestId("import-path").fill(source)
    await page.getByTestId("open-backup").click()
    const dialog = page.getByTestId("backup-dialog")
    const click = (name:string) => dialog.getByRole("button",{name,exact:true}).click()
    await dialog.getByLabel("Primary destination",{exact:true}).fill(primary)
    await dialog.getByLabel("Second destination",{exact:true}).fill(second)
    for (const status of ["Copied and verified","Existing copy matched"]) {
      await click("Review backup")
      await expect(dialog.getByText(/share a volume/)).toBeVisible()
      await click("Copy and verify")
      await expect(dialog.getByRole("heading",{name:"Backup verified"})).toBeVisible()
      await click("View receipt")
      await dialog.getByRole("searchbox").fill("XMP")
      await expect(dialog.locator("summary")).toHaveCount(2)
      await dialog.locator("summary").first().click()
      await expect(dialog.getByText(status,{exact:false}).first()).toBeVisible()
      await expect(dialog.locator("code").first()).toContainText(createHash("sha256").update(data).digest("hex"))
      await click("Back to backup")
      if (status.startsWith("Copied")) await click("Recheck")
    }
    for (const path of [primary, second]) expect(await readFile(join(path,"Shoot","portrait.xmp"))).toEqual(data)
    await click("Use primary copy")
    await expect(page.getByTestId("import-path")).toHaveValue(join(primary,"Shoot"))
  } finally {
    await rm(root,{recursive:true,force:true})
  }
})
