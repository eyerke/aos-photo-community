import { useEffect, useEffectEvent, useState } from "react"
import { isTauri } from "@tauri-apps/api/core"
import { emit, listen, TauriEvent } from "@tauri-apps/api/event"

const modal = '[role="dialog"],[role="alertdialog"],dialog[open]'
const pasteEvent = "studio-finder-paste"

function acceptsFolder() {
  const field = document.activeElement?.closest('input,textarea,select,[contenteditable],[role="textbox"]')
  return !document.querySelector(modal) && (!field || field.hasAttribute("data-folder-target"))
}

export function useFolderDrop(enabled: boolean, receive: (paths: string[]) => void) {
  const [ready, setReady] = useState(false)
  const [hover, setHover] = useState(false)
  const handle = useEffectEvent((event: string, paths?: string[]) => {
    const accept = enabled && !document.querySelector(modal)
    setHover(accept && event === TauriEvent.DRAG_ENTER)
    if (accept && event === TauriEvent.DRAG_DROP) receive(paths ?? [])
    if (enabled && event === pasteEvent && acceptsFolder()) {
      const url = paths?.length === 1 ? paths[0] : null
      const path = typeof url === "string" && /^file:/i.test(url) ? pastedFolder(url) : null
      receive(path ? [path] : [])
    }
  })

  // Tell the native Edit menu when a Finder item can be used. The menu
  // reads the file URL only on Paste. The browser never requests clipboard data.
  useEffect(() => {
    if (!ready || !enabled) return
    const target = (active: boolean) => void emit("studio-folder-target", active).catch(() => {})
    const update = () => target(acceptsFolder())
    update()
    document.addEventListener("focusin", update)
    document.addEventListener("focusout", update)
    return () => {
      document.removeEventListener("focusin", update)
      document.removeEventListener("focusout", update)
      target(false)
    }
  }, [ready, enabled])

  useEffect(() => {
    if (!isTauri()) return
    let disposed = false
    const events = [TauriEvent.DRAG_ENTER, TauriEvent.DRAG_LEAVE, TauriEvent.DRAG_DROP, pasteEvent]
    const subscriptions = events.map(event =>
      listen<{ paths?: string[] }>(event, ({ payload }) => {
        if (!disposed) handle(event, Array.isArray(payload) ? payload : payload?.paths)
      }),
    )
    function release() {
      if (disposed) return
      disposed = true
      for (const registration of subscriptions) void registration.then(off => off()).catch(() => {})
    }
    void Promise.all(subscriptions).then(() => {
      if (!disposed) setReady(true)
    }).catch(release)
    return release
  }, [])

  return { ready, hover: enabled && hover }
}

export function singleFolder(paths: string[]) {
  const path = paths[0]
  return paths.length === 1 && path?.startsWith("/") && path !== "/" && !path.startsWith("//")
    && !path.split("/").some(segment => segment === "." || segment === "..")
    && path.trim() === path && !/[\r\n\0]/.test(path) ? path : null
}

// Read only explicit paste events. Ignore ordinary text and never fetch a remote URL.
export function pastedFolder(text: string): string | null {
  if (/^file:/i.test(text)) {
    if (!/^file:\/\/(localhost)?\//i.test(text) || /[\r\n\0?#\\]|%2f/i.test(text)) return null
    try {
      return singleFolder([decodeURIComponent(text.replace(/^file:\/\/(localhost)?/i, ""))])
    } catch {
      return null
    }
  }
  return singleFolder([text])
}
