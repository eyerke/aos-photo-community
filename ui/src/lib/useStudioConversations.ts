import { useLayoutEffect, useRef, useState } from "react"
import { verifySource, type SourceVersion } from "./studioBorrow.ts"
import { post } from "./studioTools.ts"
import {
  fresh,
  heading,
  resolve,
  type Entry,
  type Opened,
  type Turn,
  type Look,
} from "./studioConversations.ts"

export async function request<T>(shoot: string, action: string, data: object = {}) {
  const body = { shoot, action, ...data }
  if (!["save", "record", "branch"].includes(action)) return post<T>("conversations", body)

  // Give each outstanding save its own listener. A response in another chat
  // must not clear this warning while a potentially large upload is pending.
  function warnBeforeLeaving(event: BeforeUnloadEvent) {
    event.preventDefault()
    event.returnValue = true
  }
  window.addEventListener("beforeunload", warnBeforeLeaving)
  try {
    return await post<T>("conversations", body)
  } finally {
    window.removeEventListener("beforeunload", warnBeforeLeaving)
  }
}

function writer(item: Entry, events: Turn[], temporary = false) {
  return {
    item,
    temporary,
    committed: JSON.stringify(events),
    queued: JSON.stringify(events),
    tail: Promise.resolve(),
    error: "",
  }
}

export function useStudioConversations(shoot: string, events: Turn[]) {
  const [current, setCurrent] = useState(() => fresh())
  const [items, replace] = useState<Entry[]>([])
  const [profileError, setProfileError] = useState(false)
  const [profiles, setProfiles] = useState<Look[]>([])
  const [temporary, setTemporary] = useState(false)
  const [error, fail] = useState("")
  const [attempt, retry] = useState(0)
  const [initial] = useState(() => writer(current, []))
  const session = useRef(initial)
  function begin(item: Entry, turns: Turn[], privateChat = false) {
    session.current = writer(item, turns, privateChat)
    setTemporary(privateChat)
    setCurrent(item)
    fail("")
  }
  function update(row: Entry) {
    if (row.id === session.current.item.id) {
      session.current.item = row
      setCurrent(row)
    }
    replace((prev) => [
      { ...row, draft: prev.find((e) => e.id === row.id)?.draft },
      ...prev.filter((e) => e.id !== row.id),
    ])
  }
  function fork() {
    const copy = fresh("chat", {
      ...current.setup,
      examples: current.setup.examples.filter((x) => x.kind !== "image"),
    })
    copy.title = (current.title || heading(events)).slice(0, 80) + " (copy)"
    begin(copy, [])
    retry((n) => n + 1)
  }
  useLayoutEffect(() => {
    const w = session.current
    if (!events.length || w.temporary) return
    const snapshot = JSON.stringify(events)
    if (w.queued === snapshot) return
    w.queued = snapshot
    // Snapshot writes run in order even if the user switches chats mid-request.
    w.tail = w.tail.then(async () => {
      if (w.committed === snapshot) return
      try {
        const { id, version, kind, setup, title } = w.item
        const row = await request<Entry>(shoot, version ? "record" : "save", {
          id,
          version,
          events,
          ...(!version ? { kind, setup, title: title || heading(events) } : {}),
        })
        w.item = row
        w.committed = snapshot
        w.error = ""
        if (session.current === w) {
          setCurrent(row)
          fail("")
        }
      } catch (e) {
        w.error = e instanceof Error ? e.message : "Chat could not be saved."
        if (session.current === w) {
          fail(w.error)
        }
      }
    })
  }, [shoot, events, attempt])
  async function sync() {
    const w = session.current
    await w.tail
    if (w.error) throw Error(w.error)
    return w.item
  }
  async function branch(through: number) {
    const { id, version } = await sync()
    return request<Opened>(shoot, "branch", { id, version, through })
  }
  async function load() {
    const item = await sync()
    const data = await request<{ items: Entry[]; profiles: Look[]; profilesUnavailable: boolean }>(
      shoot,
      "list",
    )
    replace(data.items)
    setProfiles(data.profiles || [])
    setProfileError(!!data.profilesUnavailable)
    return item
  }
  async function checkBrief(source?: SourceVersion[]) {
    const currentSession = session.current
    const item = await sync()
    const latest = await request<{ items: Entry[]; profiles: Look[] }>(shoot, "list")
    const context = resolve(current, items)
    const layers = new Map(latest.items.map((x) => [x.id, x]))
    if (
      currentSession !== session.current ||
      context.missing ||
      context.blocked.length ||
      context.layers.some((x) => {
        if (x.kind === "chat" && (currentSession.temporary || !item.version)) return false
        const found = layers.get(x.id)
        return !found || found.archived || found.version !== (x.kind === "chat" ? item.version : x.version)
      })
    )
      throw Error("This chat or its instructions changed. Reopen the chat before previewing.")
    if (source) verifySource(source, latest.items)
    return latest
  }
  return {
    error,
    temporary,
    current,
    items,
    profiles,
    profileError,
    context: resolve(current, items),
    review: temporary ? undefined : items.find((item) => item.id === current.id)?.draft,
    markReview: (draft?: Entry["draft"]) => {
      const row = session.current.item
      if (row.id !== current.id || session.current.temporary) return
      replace((prev) => [{ ...row, draft }, ...prev.filter((e) => e.id !== row.id)])
    },
    update,
    begin,
    load,
    sync,
    checkBrief,
    branch,
    open: (id: string) => request<Opened>(shoot, "open", { id }),
    retry: () => {
      session.current.queued = ""
      retry((n) => n + 1)
    },
    fork,
  }
}
export type Notebook = ReturnType<typeof useStudioConversations>
