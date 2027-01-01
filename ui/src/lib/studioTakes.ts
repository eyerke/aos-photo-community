// A take is a temporary slider recipe relative to the same saved photo.
// Saved edit history, profile versions and external agent requests have separate lives.
export type Recipe = Record<string, number>
export type Takes = { takes: Recipe[]; take: number }
export type Revision =
  | { take: number; back?: boolean }
  | { changes: Recipe }
  | { compare: number }
  | { clarify: string }
  | { add: string }
  | { explain: true }

const light = ["Exposure2012", "Shadows2012", "Highlights2012", "Contrast2012"]
const color = ["Temperature", "Tint", "Saturation", "Vibrance"]
const groups: Record<string, string[]> = {
  light,
  lighting: light,
  color,
  colors: color,
  detail: ["Clarity2012", "Texture"],
  brightness: ["Exposure2012"],
  exposure: ["Exposure2012"],
  contrast: ["Contrast2012"],
  shadows: ["Shadows2012"],
  "dark areas": ["Shadows2012"],
  highlights: ["Highlights2012"],
  "bright areas": ["Highlights2012"],
  warmth: ["Temperature"],
  temperature: ["Temperature"],
  tint: ["Tint"],
  "white balance": ["Temperature", "Tint"],
  saturation: ["Saturation"],
  vibrance: ["Vibrance"],
  texture: ["Texture"],
  clarity: ["Clarity2012"],
}
const ordinals = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"]
const cardinals = ["one", "two", "three", "four", "five", "six", "seven", "eight"]

// Only resolve numbers attached to preview choices. Quantities, slider values,
// filenames and reference numbers have their own meanings in the same chat.
export function spokenVersions(text: string): string {
  return text
    .replace(
      /\b(?:the )?(first|second|third|fourth|fifth|sixth|seventh|eighth) (?:one|preview|version|take|option)\b/gi,
      (_, word: string) => "version " + (ordinals.indexOf(word.toLowerCase()) + 1),
    )
    .replace(
      /\b((?:versions?|previews?|takes?|options?) )(one|two|three|four|five|six|seven|eight)\b/gi,
      (_, prefix, word: string) => prefix + (cardinals.indexOf(word.toLowerCase()) + 1),
    )
    .replace(
      /\b((?:versions?|previews?|takes?) #?\d{1,2} (?:and|with|against|vs\.?|versus|to) )(one|two|three|four|five|six|seven|eight)\b/gi,
      (_, prefix, word: string) => prefix + (cardinals.indexOf(word.toLowerCase()) + 1),
    )
}

const tidy = (key: string, n: number) =>
  key === "Exposure2012" ? +n.toFixed(2) : Math.sign(n) * Math.round(Math.abs(n))
// A model can start between slider steps. Preserve requested increments through
// normal renderer rounding, but back off from the actual endpoint on a clipped slider.
export function visibleTake(requested: Recipe, applied: Recipe): Recipe {
  return Object.fromEntries(
    Object.entries(applied).map(([key, n]) => {
      const delta = requested[key]
      const halfStep = key === "Exposure2012" ? 0.005 : 0.5
      return [key, Math.abs(n - delta) <= halfStep ? delta : n]
    }),
  )
}
export function reviseValues(recipe: Recipe, extra: Recipe): Revision {
  const next = { ...recipe }
  for (const [key, n] of Object.entries(extra)) {
    const amount = tidy(key, (next[key] ?? 0) + n)
    if (amount) next[key] = amount
    else delete next[key]
  }
  return compared(recipe, next)
}
function compared(recipe: Recipe, next: Recipe): Revision {
  if (!Object.keys(next).length)
    return { clarify: "That brings you back to the saved edit. Dismiss the preview to keep it." }
  if (Object.keys({ ...recipe, ...next }).every((key) => recipe[key] === next[key]))
    return { clarify: "That’s already the preview on screen." }
  return { changes: next }
}
export function scaleTake(recipe: Recipe, fields: string[], amount: number): Revision {
  const next = { ...recipe }
  for (const key of fields) {
    const changed = tidy(key, (recipe[key] ?? 0) * amount)
    if (changed) next[key] = changed
    else delete next[key]
  }
  return compared(recipe, next)
}
const clarify = {
  clarify: "Try “half the warmth”, “less contrast” or “show version 1”. Your preview is still here.",
}
export function revisionRequest(
  input: string,
  state: Takes,
  trail: number[] = [],
  effective?: Recipe,
  comparing?: number,
): Revision | undefined {
  const { take, takes } = state
  const recipe = effective ?? takes[take - 1]
  if (!recipe || !takes.length || input.length > 500) return
  const q = input
    .toLowerCase()
    .trim()
    .replace(/[.?!]+$/, "")
    .replace(/^(?:can you |could you |please )/, "")
    .replace(/[,]? please$/, "")
    .replace(/colour/g, "color")
    .replace(/\s+/g, " ")
  const text = spokenVersions(q)
  const previous = trail.at(-1)
  if (
    /\b(?:export|erase|apply|write|publish|send|delete|overwrite|save|share|rename|select|revert|discard|all photos|whole set|rest of|entire|other photos|this one only)\b/.test(
      q,
    )
  ) {
    if (
      /\b(?:half|halfway|halve|versions? \d|less|more|keep|also|mix|split the difference|blend|too|dial back)\b/.test(
        text,
      )
    ) {
      return {
        clarify: "Let’s finish the preview first. Ask for just the adjustment, then choose Apply or Dismiss.",
      }
    }
    return
  }
  const valid = (i: number) => i >= 1 && i <= takes.length
  const missing = {
    clarify:
      takes.length === 1
        ? "There’s one preview so far. Try a change to the light or color."
        : "Choose a preview from 1 to " + takes.length + ".",
  }
  if (
    /^(?:what(?:'s|’s| is)? (?:changed|different)|what did you change|explain (?:this|the) (?:edit|preview)|what changed between (?:these|them))$/.test(
      q,
    )
  )
    return { explain: true }
  if (
    /^(?:undo (?:just )?(?:the |that |my )?(?:last )?(?:tweak|refinement|variation)|previous (?:one|version|preview)|go back(?: one(?: step)?)?|take me back)$/.test(
      q,
    ) ||
    (previous && /^(?:undo|undo that|undo the last change)$/.test(q))
  )
    return previous
      ? { take: previous, back: true }
      : { clarify: "This is the first preview. Dismiss it to keep the saved edit." }
  const recall = text.match(
    /^(?:(compare (?:it )?(?:to |with |against )?)|(?:(?:no,? )?(?:show(?: me)?|bring back|try|use|go back to|back to|return to|i (?:like|liked|prefer|preferred)|let['’]s (?:try|use|go with)) ))?(?:the )?(?:version|preview|take|option) ?#?(\d{1,2})(?: again| better)?$/,
  )
  if (recall) {
    const n = +recall[2]
    return !valid(n)
      ? missing
      : n === take
        ? { clarify: "Version " + n + " is already on screen." }
        : recall[1]
          ? { compare: n }
          : { take: n }
  }
  if (/^(?:compare (?:with |to )?(?:the )?(?:saved edit|original|before)|show before)$/.test(text))
    return { compare: 0 }
  // "That" refers to the last step, even if an older comparison is open.
  // Keep unrelated adjustments exactly as displayed.
  const ease = q.match(
    /^(?:(?:just )?(a little |slightly |a bit )?less than that|half as much|that['’]s too much|dial that back|([0-9]{1,3})% less than that|(?:dial back|back off|reduce) the last change by ([0-9]{1,3})%)$/,
  )
  if (ease) {
    if ((!previous && takes.length > 1) || (previous && !valid(previous)))
      return { clarify: "Which change should I ease back? Try “less warmth” or “less overall”." }
    const percent = Number(ease[2] ?? ease[3] ?? (ease[1] ? 25 : 50))
    if (percent < 1 || percent > 99)
      return { clarify: "Try 1–99% less, or undo the last tweak." }
    const base = previous ? takes[previous - 1] : {}
    const next = { ...recipe }
    for (const key of Object.keys({ ...base, ...takes[take - 1] })) {
      if (base[key] === takes[take - 1][key]) continue
      const value = tidy(key, ((recipe[key] ?? 0) * (100 - percent) + (base[key] ?? 0) * percent) / 100)
      if (value) next[key] = value
      else delete next[key]
    }
    return compared(recipe, next)
  }
  const pair = text.match(
    /^(?:mix|blend|split the difference between|halfway between|go halfway between|meet halfway between) (?:versions? |previews? |takes? )?(\d+) (?:and|with) (?:version |preview |take )?(\d+)$/,
  )
  if (
    pair ||
    /^(?:(?:meet me |go |try )?halfway|split the difference|somewhere in between|in between|halfway between (?:these|the) two)$/.test(
      text,
    )
  ) {
    const a = pair ? +pair[1] : take,
      b = pair ? +pair[2] : (comparing ?? previous)
    if (!b && !pair) return scaleTake(recipe, Object.keys(recipe), 0.5)
    if (!b || !valid(a) || !valid(b)) return missing
    const left = takes[a - 1],
      right = takes[b - 1]
    const next: Recipe = {}
    for (const k of Object.keys({ ...left, ...right })) {
      const value = tidy(k, ((left[k] ?? 0) + (right[k] ?? 0)) / 2)
      if (value) next[k] = value
    }
    return compared(recipe, next)
  }
  const mix = text.match(
    /^(?:(?:mix|combine|use|take|keep|give me|try) )?(?:the )?([a-z ]+?) (?:from|of|in) (?:version |preview |take )?(\d+)(?:,? (?:and|with|but) (?:the )?([a-z ]+?) (?:from|of|in) (?:version |preview |take )?(\d+))?$/,
  )
  if (mix) {
    const next = { ...recipe },
      used = new Set<string>()
    for (const [group, index] of [
      [mix[1], +mix[2]],
      [mix[3], +mix[4]],
    ] as const) {
      if (!group) continue
      if (!Object.hasOwn(groups, group)) return clarify
      if (!valid(index)) return missing
      for (const key of groups[group]) {
        if (used.has(key)) return clarify
        used.add(key)
        if (takes[index - 1][key]) next[key] = takes[index - 1][key]
        else delete next[key]
      }
    }
    return compared(recipe, next)
  }

  const isolate = q.match(/^(?:keep|use) (?:only |just )(?:the )?([a-z ]+)$/)
  if (isolate && Object.hasOwn(groups, isolate[1])) {
    return scaleTake(
      recipe,
      Object.keys(recipe).filter((k) => !groups[isolate[1]].includes(k)),
      0,
    )
  }
  const whole = q.match(
    /^(?:(?:a little|slightly|a bit) )?(less|more|half)(?: of (?:it|everything)| overall| as strong)?$/,
  )
  if (whole && /^(?:less|more)$/.test(q) && Object.keys(recipe).length > 1)
    return { clarify: "Which part? Try “" + q + " warmth” or “" + q + " overall”." }
  if (whole) return scaleTake(recipe, Object.keys(recipe), whole[1] === "more" ? 1.5 : 0.5)
  // Only interpret a preserved dimension when it is named and disjoint.
  const instruction = q
    .replace(/^(?:now |also |and |but )/, "")
    .replace(
      /^(?:the )?(light|lighting|brightness|exposure|color|warmth|contrast) (?:is|looks) (?:perfect|great|good|right)(?:,? but|,) /,
      "keep the $1 but ",
    )
    .replace(/^(.+?),? (?:and |but )?keep (?:the )?(\w+)(?: the same| unchanged)?$/, "keep the $2 but $1")
    .replace(/^keep everything else(?: the same)?,? (?:but |and )?/, "")
  const protectedText = instruction.match(
    /^(?:keep|i (?:like|love|liked)) (?:the )?([a-z ]+?)(?: as is)?(?:,? (?:but |and )?|, )(?=(?:too |just |a |make |go |the |half |halve |less |more |tone |reduce |cut |back |dial |remove |take |undo |drop |ease ))(.+)$/,
  )
  const keep = protectedText?.[1]
  const request = (protectedText?.[2] ?? instruction)
    .replace(/^halve (?:the )?/, "half the ")
    .replace(/^(?:just |only )/, "")
    .replace(/^(?:make it |give me |go |try )/, "")
  const soft = request.match(
    /^(?:(?:a bit |a little |slightly )?(less|more|half|half as much|reduce|ease off|pull back|back off|tone down|dial back|remove|drop|undo|take out|cut|reset|lose) (?:just |only )?(?:on )?(?:the )?([a-z ]+?)(?: (in half|by \d{1,3}%|by half|a bit|a little|only))?|(\d{1,3})% (less|more|of) (?:the )?([a-z ]+))$/,
  )
  const complaint = request.match(
    /^(?:(?:it['’]s |this is |that['’]s |still )?(?:a little |a bit )?too (warm|cool|bright|dark|saturated|contrasty|sharp)|(?:the )?([a-z ]+?) is (?:a (?:bit|little) )?too (?:much|strong|high))$/,
  )
  const alone = request.match(/^leave (?:the )?([a-z ]+?) alone$/)
  const terms: Record<string, [string, number]> = {
    warm: ["warmth", 1],
    cool: ["warmth", -1],
    bright: ["brightness", 1],
    dark: ["brightness", -1],
    saturated: ["saturation", 1],
    contrasty: ["contrast", 1],
    sharp: ["detail", 1],
  }
  const direct = complaint?.[1] || (soft?.[1] === "less" || soft?.[1] === "more" ? soft[2] : undefined)
  const trait = direct && Object.hasOwn(terms, direct) ? terms[direct] : undefined
  const name = trait?.[0] ?? complaint?.[2] ?? alone?.[1] ?? soft?.[2] ?? soft?.[6]
  if (name && Object.hasOwn(groups, name)) {
    const keys = groups[name].filter((k) => recipe[k])
    if (keep && (!Object.hasOwn(groups, keep) || groups[keep].some((k) => keys.includes(k)))) return clarify
    if (!keys.length || (trait && keys.some((k) => Math.sign(recipe[k]) !== trait[1]))) {
      if (!keep && !alone && !/^(?:undo|remove|reset|drop|take out|lose|half|cut)/.test(request))
        return { add: request }
      return { clarify: "I can’t isolate that change in this preview. The other adjustments are still here." }
    }
    const verb = soft?.[1] ?? soft?.[5] ?? ""
    const amount = soft?.[4] ?? soft?.[3]?.match(/\d+/)?.[0]
    if (amount && +amount > 100) return clarify
    const step = amount ? +amount / 100 : /\b(?:a little|a bit|slightly)\b/.test(request) ? 0.25 : 0.5
    const factor =
      alone || /^(?:undo|remove|reset|drop|take out|lose)$/.test(verb)
        ? 0
        : verb === "more"
          ? 1 + step
          : verb === "of"
            ? step
            : 1 - step
    // "More texture" should lift a negative texture correction towards zero.
    // "Half the texture adjustment" always reduces its magnitude.
    if (!trait && (verb === "less" || verb === "more") && keys.length === 1 && recipe[keys[0]] < 0) {
      return scaleTake(recipe, keys, 2 - factor)
    }
    return scaleTake(recipe, keys, factor)
  }
  if (
    /\b(?:versions?|previews?|takes?) \d+\b/.test(text) ||
    /^(?:keep (?:the )?|i (?:like|love|liked) |half (?:the )?|leave (?:the )?|meet (?:me )?halfway|split the difference|undo just |back off |dial back |use (?:the )?(?:light|color) from )/.test(
      q,
    )
  )
    return clarify
  if (
    /^(?:make (?:it|this) )?(?:(?:slightly|a little|a touch|a bit) )?(?:brighter|darker|warmer|cooler|softer|punchier|more contrasty|more vibrant)$/.test(
      request,
    ) ||
    /^(?:also |and |but |a little |a bit |slightly |add |another |a touch |more |less |too )/.test(q) ||
    / (?:too|as well)$/.test(q)
  )
    return { add: instruction }
}
