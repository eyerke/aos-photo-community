import { useEffect, useRef, useState } from "react"
import { api } from "./api.ts"
import { post } from "./studioTools.ts"
export const levels = {
  guided: ["I’m new", "Explain changes and suggest the next step."],
  balanced: ["I know the basics", "Show me short suggestions as I edit."],
  quiet: ["I’m experienced", "Show exact changes. Give advice when I ask."],
}
export type Level = keyof typeof levels
export function useGuidance() {
  const [level, set] = useState<Level>("guided"),
    [error, fail] = useState("")
  const active = useRef(false)
  useEffect(() => {
    let live = true
    api<{ level: Level }>("/studio/guidance")
      .then((r) => {
        if (live && !active.current) set(r.level)
      })
      .catch(() => {})
    return () => {
      live = false
    }
  }, [])
  async function choose(value: Level) {
    if (active.current) return
    active.current = true
    const previous = level
    set(value)
    fail("")
    try {
      await post("guidance", { level: value })
    } catch {
      set(previous)
      fail("Your choice didn’t save. Try again.")
    } finally {
      active.current = false
    }
  }
  return { level, choose, error }
}
