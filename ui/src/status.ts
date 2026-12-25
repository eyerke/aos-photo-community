import { createContext, useContext } from "react"
type StatusApi = {
  text: string
  setText: (value: string) => void
}

export const StatusContext = createContext<StatusApi>({ text: "", setText: () => undefined })

export function useStatusBar() {
  return useContext(StatusContext)
}

export const FrameFocus = createContext<(frame: string | null) => void>(() => {})
