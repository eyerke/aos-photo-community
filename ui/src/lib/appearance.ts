import { invoke, isTauri } from "@tauri-apps/api/core"
import { listen } from "@tauri-apps/api/event"
import { useSyncExternalStore } from "react"

export type Appearance = "system" | "light" | "dark"
const key = "studio-y.appearance"
const dark = window.matchMedia("(prefers-color-scheme: dark)")
const listeners = new Set<() => void>()
let state = { mode: "system" as Appearance, dark: dark.matches, failed: false }

function update(mode: Appearance, failed = false) {
  state = { mode, dark: mode === "system" ? dark.matches : mode === "dark", failed }
  document.documentElement.dataset.theme = state.dark ? "dark" : "light"
  listeners.forEach(notify => notify())
}

function subscribe(notify: () => void) {
  listeners.add(notify)
  return () => { listeners.delete(notify) }
}
export function useAppearance() {
  return useSyncExternalStore(subscribe, () => state)
}

export async function setAppearance(mode: Appearance) {
  try {
    if (isTauri()) {
      update(await invoke<Appearance>("photo_appearance", { mode }))
    } else {
      localStorage.setItem(key, mode)
      update(mode)
    }
  } catch {
    update(isTauri() ? state.mode : mode, true)
  }
}

export async function installAppearance() {
  update("system")
  const sync = () => {
    if (state.mode === "system") update("system", state.failed)
  }
  dark.addEventListener("change", sync)
  const remove = [() => dark.removeEventListener("change", sync)]
  try {
    if (isTauri()) {
      remove.push(await listen<Appearance>("studio-appearance", ({payload}) => update(payload)))
      remove.push(await listen("appearance-error", () => update(state.mode, true)))
      update(await invoke<Appearance>("photo_appearance", {mode: null}))
    } else {
      const saved = localStorage.getItem(key)
      if (saved === "light" || saved === "dark") update(saved)
    }
  } catch {
    update("system", true)
  }
  import.meta.hot?.dispose(() => remove.forEach(dispose => dispose()))
}
