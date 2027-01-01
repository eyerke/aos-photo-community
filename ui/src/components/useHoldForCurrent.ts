import { useEffect, useState, type ButtonHTMLAttributes } from "react"

// Momentary comparison only. Never leave the original displayed after
// switching windows, losing capture or stepping to a different preview.
export function useHoldForCurrent() {
  const [peek, setPeek] = useState(false)
  const release = () => setPeek(false)
  useEffect(() => {
    window.addEventListener("blur", release)
    return () => window.removeEventListener("blur", release)
  }, [])
  const hold: ButtonHTMLAttributes<HTMLButtonElement> = {
    type: "button",
    "aria-label": "Hold to see the current edit",
    "aria-pressed": peek,
    onPointerDown(e) {
      if (!e.isPrimary || e.button !== 0) return
      // Safari can blur a keyboard-focused button after pointerdown.
      // Keep focus here until release or a real focus change.
      e.preventDefault()
      e.currentTarget.focus({ preventScroll: true })
      e.currentTarget.setPointerCapture(e.pointerId)
      setPeek(true)
    },
    onLostPointerCapture: release,
    onPointerCancel: release,
    onPointerUp: release,
    onBlur: release,
    onKeyDown(e) {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault()
        setPeek(true)
      }
    },
    onKeyUp(e) {
      if (e.key === " " || e.key === "Enter") release()
    },
  }
  return { peek, hold }
}
