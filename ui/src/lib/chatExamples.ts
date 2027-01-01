import { renderUrl } from "./api.ts"
import { refUrl, type Plan } from "./studioTools.ts"
import type { Notebook } from "./useStudioConversations.ts"
import type { Example, Look } from "./studioConversations.ts"
type Photo = Example & { owner: string }
export const profile = (look: Look) => look.name + " · v" + look.version
export function src(shoot: string, item: Photo) {
  if (item.kind === "frame") return renderUrl(item.id, "after", 0)
  if (item.kind === "look") return refUrl(item.id)
  return (
    "/engine/studio/conversations/" +
    item.owner +
    "/example/" +
    item.id +
    "?shoot=" +
    encodeURIComponent(shoot)
  )
}
export async function read(file: File) {
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 32 * 1024 * 1024)
    throw Error("Choose a JPEG, PNG or WebP under 32 MB.")
  const bitmap = await createImageBitmap(file)
  try {
    const c = document.createElement("canvas")
    const k = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height))
    c.width = Math.round(bitmap.width * k)
    c.height = Math.round(bitmap.height * k)
    if (Math.min(c.width, c.height) < 220) throw Error("Choose a larger photo, at least 220 pixels per side.")
    const ctx = c.getContext("2d")
    if (!ctx) throw Error("Couldn’t read this example.")
    ctx.drawImage(bitmap, 0, 0, c.width, c.height)
    return c.toDataURL("image/jpeg", 0.9).split(",")[1]
  } finally {
    bitmap.close()
  }
}
export async function lookPlan(
  book: Pick<Notebook, "context" | "profiles">,
  shoot: string,
  target: string,
  index: number,
  forSet = false,
): Promise<Plan> {
  const { profile: id, changes, examples, missing } = book.context
  if (book.context.blocked.length)
    throw Error("Clarify the settings to protect in the instructions before using this look.")
  if (missing) throw Error("Restore the archived project or assistant, or change this chat’s settings.")
  const plan: Plan = { intent: "adjust", scope: "frame", target, preserve: book.context.preserve }
  if (index < 0) {
    if (id) {
      const look = book.profiles.find((p) => p.id === id)
      if (!look) throw Error("Choose an available profile version in chat settings.")
      return {
        ...plan,
        control: "profile",
        profileId: id,
        name: profile(look),
        strength: 100,
        extras: changes,
      }
    }
    if (Object.keys(changes).length) return { ...plan, changes }
    if (!examples.length) throw Error("Add an example, a profile or a change outside the protected settings.")
    index = 0
  }
  const item = examples[index]
  if (!item) throw Error("Choose an available example or add one in chat settings.")
  if (!forSet && item.id === target) throw Error("Choose another photo to match to this example.")
  const base = { ...plan, control: "reference", strength: 70, extras: changes }
  if (item.kind === "frame") return { ...base, referenceFrame: item.id }
  if (item.kind === "look") return { ...base, referenceId: item.id }
  const response = await fetch(src(shoot, item), { cache: "no-store" })
  if (!response.ok) throw Error("This example is unavailable. Choose another one.")
  const image = await read(new File([await response.blob()], "example.jpg", { type: "image/jpeg" }))
  return { ...base, image }
}
