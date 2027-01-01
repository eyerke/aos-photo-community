export type BrushAmount = "less" | "half"
export type BrushRequest = { amount: BrushAmount; current: boolean }
export type BrushPlan = {
  token: string
  ids: string[]
  amount: BrushAmount
  chat: string
  sid: string
  question: string
}
export type BrushProof = {
  frame: string
  amount: BrushAmount
  old: number
  new: number
  ticket: string
  current: string
  preview: string
  detail: string
  afterDetail: string
  mask: string
}

const clarify =
  "Try “A little less light on the faces” or “Half as much on this photo.” You can choose which changes to keep."
// An unqualified follow-up only refers to the immediately preceding brush receipt.
// Never interpret “less” as negative exposure on a different photo.
export function brushFollowup(text: string, afterBrush: boolean): BrushRequest | string | undefined {
  let q = text
    .trim()
    .toLowerCase()
    .replace(/[.!?]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you|hey) )+/, "")
  const explicit =
    /\b(?:face brushes|face brush|face light|light on (?:the |his |her |their )?faces?|faces? (?:light|brightness))\b/.test(
      q,
    )
  if (!afterBrush && !explicit) return
  if (
    !/\b(?:softer|gentler|weaker|soften|less|half|50%|reduce|lower|too much|dial (?:it )?back|tone (?:it )?down|ease off|back (?:it )?off|not that much|too strong|too bright|not as much)\b/.test(
      q,
    ) &&
    !q.includes("50%")
  )
    return
  if (
    /\b(?:skin|texture|focus|edges|red|sharp|color|colour|contrast|clarity|background|sky|grain|warmth|noise|exposure)\b/.test(
      q,
    )
  )
    return explicit ? clarify : undefined
  if (
    !explicit &&
    /\b(?:shadows?|highlights?|darkest|brightest|vibrance|whites?|blacks?|tint|saturation)\b/.test(q)
  )
    return
  const single = / (?:on|for) (?:just |only )?(?:this|the current) (?:one|photo|image|frame)$/
  const current = single.test(q)
  q = q
    .replace(single, "")
    .replace(/ (?:on|for) (?:all of them|these|those|them|the set|these photos|those photos)$/, "")
    .replace(/^(?:just )?/, "")
    .replace(/\b(?:the |that |this |my )?(?:last |previous )?(?:face brushes|face brush|face light)\b/g, "it")
    .replace(/\blight on (?:the |his |her |their )?faces?\b/g, "light")
    .replace(/\b(?:the )?(?:lift|light) on (?:his |her |their |the )?faces?\b/g, "it")
    .replace(/^(?:make |try |use |give me )/, "")
    .replace(/^(?:it |them |that |those |these |the faces )/, "")
    .replace(/^(?:a little |a touch |slightly |a bit |a little bit )/, "")
  if (
    /^(?:(?:about )?(?:half(?: as much| as strong)?|50% less)(?: light| strength| it)?|(?:cut|reduce|lower|dial back) (?:it|the light|light|them) (?:by |in )(?:half|50%))$/.test(
      q,
    )
  )
    return { amount: "half", current }
  if (
    /^(?:softer|gentler|weaker|less(?: light| intense| bright| of it| it)?|not (?:as|that) much|too (?:bright|strong)|too much(?: light)?|(?:soften|reduce|lower|dial back|tone down|ease off|back off)(?: it| them| the light| light)?(?: a little| a bit| slightly)?|(?:dial it back|tone it down|back it off)(?: a little| a bit| slightly| a notch)?)$/.test(
      q,
    )
  )
    return { amount: "less", current }
  if (explicit || /^(?:less|half|softer|dial|too (?:bright|strong)|reduce|gentler|weaker)\b/.test(q))
    return clarify
}

// A gentler negative brush would brighten the face. Never use it for a
// request for less light, including after reopening a conversation.
export function brushDirectionIssue(question: string) {
  if (/\b(?:less (?:light|bright)|too (?:bright|much light)|(?:reduce|lower|half|cut|dial back|tone down) (?:the )?(?:light|face light))\b/i.test(question))
    return "This brush already darkens the face. Say “Soften the last face brush” to move back toward the original, or undo it first."
}

export function validateBrush(p: BrushProof, id: string, amount: BrushAmount, question = "") {
  const issue = p.old < 0 && brushDirectionIssue(question)
  if (issue) throw Error(issue)
  if (
    p.frame !== id ||
    p.amount !== amount ||
    !Number.isFinite(p.old) ||
    !Number.isFinite(p.new) ||
    p.old * p.new <= 0 ||
    Math.abs(p.new) >= Math.abs(p.old) ||
    ![p.ticket, p.current, p.preview, p.detail, p.afterDetail, p.mask].every(
      (v) => typeof v === "string" && !!v,
    )
  )
    throw Error("The face preview changed. Check this photo again.")
  return p
}

// Tickets authorize only the edits shown. Refuse a missing image, corrupt
// selector, or mismatched pair before making a face eligible for approval.
export async function checkBrushImages(
  current: string, preview: string, detail: string, after: string,
  mask?: string, faces: string[] = [],
) {
  const bytes = [current, preview, detail, after, mask, ...faces]
  const dimensions = await Promise.all(bytes.map(async (data, i) => {
    if (i === 4 && mask === undefined) return
    if (!data) throw Error("This comparison didn’t load. Check the photo again.")
    const im = new Image()
    im.src = (i === 4 ? "data:image/png;base64," : "data:image/jpeg;base64,") + data
    try {
      await im.decode()
    } catch {
      throw Error("This comparison didn’t load. Check the photo again.")
    }
    return { width: im.naturalWidth, height: im.naturalHeight }
  }))
  const [a, b, c, d, brush] = dimensions
  if (!a || !b || !c || !d || a.width !== b.width || a.height !== b.height ||
    c.width !== d.width || c.height !== d.height)
    throw Error("These previews don’t line up. Check the photo again.")
  // The mask and the photo may have different long-edge limits. Allow
  // a pixel of thumbnail rounding on each while checking the proportions.
  if (brush && Math.abs(a.width * brush.height - brush.width * a.height) >
    Math.max(a.height, a.width) + Math.max(brush.height, brush.width))
    throw Error("The brush doesn’t line up with the photo. Check the photo again.")
}
