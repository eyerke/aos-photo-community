import {expect,test} from "@playwright/test"
import {cp,mkdir,mkdtemp,rename,rm,writeFile,readFile,realpath} from "node:fs/promises"
import {tmpdir} from "node:os"
import {join} from "node:path"

test("reconnect a moved RAW shoot by keyboard without touching edits or sidecars", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires an isolated local library")
  const root=await realpath(await mkdtemp(join(tmpdir(),"aos-reconnect-")))
  const source=join(root,"Originals")
  const moved=join(root,"New folder")
  const name="Moved "+root.split("/").pop()
  try {
    await mkdir(source)
    for (const file of ["a7iii-dsc0009.ARW","a7iii-dsc0010.ARW"]) {
      await cp(join("tests/fixtures/raws/sample-shoot",file),join(source,file))
    }
    const result=await page.request.post("/engine/shoots",{data:{path:source,name,workflow:"edit"}})
    const {job_id}=await result.json()
    const status=async()=>await (await page.request.get("/engine/job/"+job_id)).json()
    await expect.poll(async()=>(await status()).status,{timeout:90000}).toBe("done")
    const sid=(await status()).shoot_id
    const proof=async()=> (await (await page.request.get("/engine/shoots/"+sid+"/proof")).json()).frames
    const before=await proof()
    await rename(source,moved)
    const sidecar=join(moved,"a7iii-dsc0009.xmp")
    await writeFile(sidecar,"untouched",{flag:"wx"})
    await page.goto("/shoots")
    const button=(name:string)=>page.getByRole("button",{name,exact:true})
    const open=button("Reconnect originals for "+name)
    await open.focus()
    await page.keyboard.press("Enter")
    const dialog=page.getByTestId("reconnect-dialog")
    await expect(dialog).toBeVisible()
    const folder=dialog.getByLabel("Originals folder",{exact:true})
    await folder.fill(root)
    await folder.press("Enter")
    await expect(dialog).toContainText("0 of 2 originals verified")
    await expect(button("Reconnect folder")).toHaveCount(0)
    await folder.fill(moved)
    await folder.press("Enter")
    await expect(dialog).toContainText("2 of 2 originals verified")
    await expect(dialog).toContainText("Existing XMP files")
    for(const [width,height] of [[320,568],[900,600],[1440,900]]){
      await page.setViewportSize({width,height})
      await expect(button("Reconnect folder")).toBeInViewport({ratio:1})
      expect(await dialog.evaluate(d=>Array.from(d.children).every(el=>el.scrollWidth<=el.clientWidth+1))).toBe(true)
    }
    await page.keyboard.press("Escape")
    await expect(dialog).toHaveCount(0)
    await expect(open).toBeFocused()
    await page.keyboard.press("Enter")
    await expect(folder).toHaveValue(source)
    await folder.fill(moved)
    await folder.press("Enter")
    await button("Reconnect folder").press("Enter")
    await expect(dialog).toContainText("Folder reconnected")
    await button("Done").press("Enter")
    await expect(dialog).toHaveCount(0)
    await page.reload()
    await expect(open).toHaveCount(1)
    const shoots=(await (await page.request.get("/engine/shoots")).json()).shoots
    expect(shoots.filter((s:{name:string})=>s.name===name)).toMatchObject([{id:sid,path:moved,frame_count:2}])
    const after=await proof()
    expect(after.map((f:{id:string})=>f.id)).toEqual(before.map((f:{id:string})=>f.id))
    expect(after.every((f:{rendered:boolean})=>f.rendered)).toBeTruthy()
    expect(await readFile(sidecar,"utf8")).toBe("untouched")
  } finally { await rm(root,{recursive:true}) }
})
