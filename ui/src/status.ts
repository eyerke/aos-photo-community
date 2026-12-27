import { createContext, useContext } from "react"
type StatusApi = {
  text: string
  setText: (value: string) => void
}

export const StatusContext = createContext<StatusApi>({ text: "", setText: () => undefined })

export function useStatusBar() {
  return useContext(StatusContext)
}

export type ReviewFocus = {id:string|null; review?:import("./cull/review.ts").ReviewState}
export const FrameFocus = createContext<(frame: ReviewFocus | null) => void>(() => {})

export const HeaderSearch = createContext<HTMLDivElement | null>(null)

export const CullViewSlot = createContext<HTMLDivElement | null>(null)
