import { Monitor, Moon, Sun } from "lucide-react"
import { setAppearance, useAppearance } from "../lib/appearance.ts"

const options = [["system", "System", Monitor], ["light", "Light", Sun], ["dark", "Dark", Moon]] as const

export function AppearancePicker() {
  const {mode, dark, failed} = useAppearance()
  return (
    <section className="appearance-picker">
      <div>
        <h2>Appearance</h2>
        <p aria-live="polite">{mode === "system"
          ? "Follows macOS · " + (dark ? "Dark" : "Light")
          : "Only affects Studio—Y Photo"}</p>
      </div>
      <div role="group" aria-label="Appearance">
        {options.map(([value, name, Icon]) =>
          <button key={value} aria-pressed={value === mode} onClick={() => void setAppearance(value)}>
            <span aria-hidden="true" className="mode-sample" data-mode={value}>
              <i/><i/>
            </span>
            <span><Icon size={14} aria-hidden="true"/>{name}</span>
          </button>
        )}
      </div>
      {failed && <p role="alert">Appearance settings unavailable. Try choosing a mode again.</p>}
    </section>
  )
}
