import { useLayoutEffect, useRef } from "react"

// The native picker temporarily disables its launcher. WebKit drops focus
// to the document or the enclosing modal. Respect any subsequent Tab move.
export function usePickerFocus(busy: boolean) {
  const launcher = useRef<HTMLButtonElement | null>(null)
  useLayoutEffect(() => {
    if (busy || !launcher.current) return
    const button = launcher.current
    launcher.current = null
    if (!button.isConnected || button.matches(":disabled")) return
    const active = document.activeElement
    if (!active || active === document.body || active === button.closest('[role="dialog"]')) {
      button.focus({preventScroll:true})
    }
  }, [busy])
  return (button: HTMLButtonElement) => {
    launcher.current = button
    button.focus({preventScroll:true})
  }
}
