import { useEffect, useSyncExternalStore } from "react"
import { invoke, isTauri } from "@tauri-apps/api/core"
import { api } from "./api.ts"

// A session secret is never persisted. A saved secret never comes back through IPC.
let credential = ""
let source: "session" | "saved" | "empty" | "unknown" = isTauri() ? "unknown" : "empty"
const listeners = new Set<() => void>()
function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}
export function change(next: typeof source, value = "") {
  credential = value
  source = next
  listeners.forEach((fn) => fn())
}
window.addEventListener("pagehide", () => change(isTauri() ? "unknown" : "empty"))
export async function askStudio(prompt: string, cloud: boolean) {
  if (cloud && source !== "saved" && source !== "session")
    throw Error("Connect your OpenAI key in Settings first.")
  const response =
    cloud && source === "saved"
      ? await invoke<{ plan: string }>("photo_key", { action: "plan", frame: prompt, consent: true })
      : await api<{ plan: string }>("/studio/plan", {
          method: "POST",
          cache: "no-store",
          redirect: "error",
          body: JSON.stringify(cloud ? { prompt, key: credential, consent: true } : { prompt }),
        })
  return JSON.parse(response.plan)
}
export function useKey() {
  const state = useSyncExternalStore(subscribe, () => source)
  useEffect(() => {
    if (state !== "unknown") return
    void invoke<boolean>("photo_key", { action: "status" })
      .then((saved) => {
        if (source === "unknown") change(saved ? "saved" : "empty")
      })
      .catch(() => {
        if (source === "unknown") change("empty")
      })
  }, [state])
  return state
}

export function checkSession() {
  return api<{ model: string }>("/providers/openai/check", {
    method: "POST",
    cache: "no-store",
    redirect: "error",
    body: JSON.stringify({ confirm: true, key: credential }),
  })
}

export function sendSessionPhoto(id: string, digest: string) {
  return api<{ feedback: string }>("/frames/" + encodeURIComponent(id) + "/critique", {
    method: "POST",
    cache: "no-store",
    redirect: "error",
    body: JSON.stringify({ consent: true, key: credential, digest }),
  })
}

export type DirectorRequest = {
  prompt: string
  history?: string[]
  edited?: boolean
  images?: string[]
  review?: boolean
  tools?: boolean
}

// Decode and re-encode displayed pixels. Never send paths, EXIF or RAW bytes.
export async function assistantImage(url: string) {
  const img = new Image()
  img.src = url
  await img.decode()
  const scale = Math.min(1, 640 / Math.max(img.naturalWidth, img.naturalHeight))
  const canvas = document.createElement("canvas")
  canvas.width = Math.max(1, Math.round(img.naturalWidth * scale))
  canvas.height = Math.max(1, Math.round(img.naturalHeight * scale))
  const ctx = canvas.getContext("2d")
  if (!ctx) throw Error("Couldn’t prepare the photo for review.")
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL("image/jpeg", .84).split(",")[1]
}

export async function directStudio(input: DirectorRequest) {
  const request = { ...input, vision: !!input.images?.length }
  if (source !== "saved" && source !== "session") throw Error("Connect OpenAI in Settings first.")
  const response = source === "saved"
    ? await invoke<{ plan: string }>("photo_key", { action: "director", frame: JSON.stringify(request), consent: true })
    : await api<{plan:string}>("/studio/director", {
        method:"POST", cache:"no-store", redirect:"error",
        body:JSON.stringify({request, consent:true,key:credential}),
      })
  return JSON.parse(response.plan)
}
