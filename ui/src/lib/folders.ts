import { invoke, isTauri } from "@tauri-apps/api/core"
import { api } from "./api.ts"

type Purpose = "source" | "primary" | "secondary" | "training"

export async function choosePhotoFolder(purpose: Purpose) {
  if (isTauri()) {
    try {
      // Cancel is a successful null result. Never open a second chooser on cancel.
      return { path: await invoke<string | null>("choose_photo_folder", { purpose }) }
    } catch (error) {
      if (error !== "native-picker-unavailable" && !/command .*choose_photo_folder.*not found/i.test(String(error))) {
        throw new Error("Couldn’t open the folder picker. Paste the folder path to continue.")
      }
    }
  }
  return api<{ path: string | null }>("/import/choose-folder", { method: "POST" })
}
