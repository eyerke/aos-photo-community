import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react"

import { api } from "../lib/api.ts"
import "../styles/color-grading.css"

const CHANNELS = ["Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"] as const
const PIPS: Record<(typeof CHANNELS)[number], string> = {
  Red: "#d64545",
  Orange: "#d9843b",
  Yellow: "#d6c23b",
  Green: "#3faf55",
  Aqua: "#3bafaf",
  Blue: "#3b6fd6",
  Purple: "#8a4fd6",
  Magenta: "#d6459a",
}

type Channel = (typeof CHANNELS)[number]
type HslMode = "hue" | "sat" | "lum" | "all"
type Section = "hsl" | "wheels" | "effects"
type Zone = "shadows" | "midtones" | "highlights"

type Wheel = { hue: number; sat: number; lum: number }
type ColorSettings = {
  hsl: Record<Channel, { hue: number; sat: number; lum: number }>
  grading: {
    shadows: Wheel
    midtones: Wheel
    highlights: Wheel
    balance: number
    blending: number
  }
  vignette: { amount: number; midpoint: number; feather: number; roundness: number }
  grain: { amount: number; size: number; roughness: number; seed: number }
}

type Props = {
  shootId: string
  photoId: string
  onSaving: (busy: boolean) => void
  onSaved: () => void
  onError: (message: string) => void
  onPreview: (url: string | null) => void
}

function emptySettings(): ColorSettings {
  const hsl = {} as ColorSettings["hsl"]
  for (const name of CHANNELS) hsl[name] = { hue: 0, sat: 0, lum: 0 }
  return {
    hsl,
    grading: {
      shadows: { hue: 0, sat: 0, lum: 0 },
      midtones: { hue: 0, sat: 0, lum: 0 },
      highlights: { hue: 0, sat: 0, lum: 0 },
      balance: 0,
      blending: 50,
    },
    vignette: { amount: 0, midpoint: 50, feather: 50, roundness: 0 },
    grain: { amount: 0, size: 25, roughness: 50, seed: 1 },
  }
}

function cloneSettings(settings: ColorSettings): ColorSettings {
  return JSON.parse(JSON.stringify(settings)) as ColorSettings
}

function wheelPoint(wheel: Wheel): { left: string; top: string } {
  const radius = Math.max(0, Math.min(1, wheel.sat / 100)) * 38
  const angle = ((wheel.hue - 90) * Math.PI) / 180
  return {
    left: `${50 + Math.cos(angle) * radius}%`,
    top: `${50 + Math.sin(angle) * radius}%`,
  }
}

function ColorWheel({
  zone,
  wheel,
  onChange,
  onReset,
}: {
  zone: Zone
  wheel: Wheel
  onChange: (next: Wheel) => void
  onReset: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)

  function applyPointer(event: ReactPointerEvent<HTMLDivElement>) {
    const node = ref.current
    if (!node) return
    const box = node.getBoundingClientRect()
    const x = (event.clientX - box.left) / box.width - 0.5
    const y = (event.clientY - box.top) / box.height - 0.5
    const sat = Math.max(0, Math.min(100, Math.hypot(x, y) * 2 * 100 * (50 / 38)))
    let hue = (Math.atan2(y, x) * 180) / Math.PI + 90
    if (hue < 0) hue += 360
    onChange({ ...wheel, hue, sat })
  }

  return (
    <div className="cg-wheel-card">
      <span>{zone === "shadows" ? "Shadows" : zone === "midtones" ? "Midtones" : "Highlights"}</span>
      <div
        ref={ref}
        className="cg-wheel"
        data-testid={`color-wheel-${zone}`}
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId)
          applyPointer(event)
        }}
        onPointerMove={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId)) applyPointer(event)
        }}
        onDoubleClick={onReset}
      >
        <i className="cg-wheel-dot" style={wheelPoint(wheel)} />
      </div>
    </div>
  )
}

export function ColorGradingPanel({ shootId, photoId, onPreview, onSaved, onError, onSaving }: Props) {
  const [settings, setSettings] = useState<ColorSettings>(emptySettings)
  const [section, setSection] = useState<Section>("hsl")
  const [hslMode, setHslMode] = useState<HslMode>("all")
  const [zone, setZone] = useState<Zone>("shadows")
  const [status, setStatus] = useState<string | null>(null)
  const previewGen = useRef(0)
  const pending = useRef<(() => void) | null>(null)
  const saveVersion = useRef(0)
  const queue = useRef(Promise.resolve())
  const saveTimer = useRef<number | null>(null)
  const previewUrl = useRef<string | null>(null)

  useEffect(() => {
    let cancelled = false
    void api<{ settings: ColorSettings }>(`/shoots/${shootId}/photos/${photoId}/color-settings`)
      .then((payload) => {
        if (!cancelled) {setStatus(null); setSettings(payload.settings)}
      })
      .catch(() => {
        if (!cancelled) setSettings(emptySettings())
      })
    return () => {
      cancelled = true
    }
  }, [shootId, photoId])

  useEffect(() => {
    const gen = ++previewGen.current
    const handle = window.setTimeout(() => {
      void (async () => {
        try {
          const response = await fetch(`/engine/shoots/${shootId}/photos/${photoId}/color-preview`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ settings }),
          })
          if (!response.ok) throw new Error("Color preview failed.")
          const blob = await response.blob()
          if (gen !== previewGen.current) return
          const url = URL.createObjectURL(blob)
          if (previewUrl.current) URL.revokeObjectURL(previewUrl.current)
          previewUrl.current = url
          onPreview(url)
        } catch {
          if (gen !== previewGen.current) return
          setStatus("Color preview is unavailable.")
        }
      })()
    }, 80)
    return () => window.clearTimeout(handle)
  }, [shootId, photoId, settings, onPreview])

  useEffect(
    () => () => {
      if (saveTimer.current) window.clearTimeout(saveTimer.current)
      previewGen.current++
      pending.current?.()
      if (previewUrl.current) URL.revokeObjectURL(previewUrl.current)
      onPreview(null)
    },
    [onPreview],
  )

  function persist(next: ColorSettings) {
    const version = ++saveVersion.current
    onSaving(true)
    if (saveTimer.current) window.clearTimeout(saveTimer.current)
    pending.current = () => {
      pending.current = null
      saveTimer.current = null
      queue.current = queue.current.then(async () => {
        await api(`/shoots/${shootId}/photos/${photoId}/color-settings`, {
          method: "PUT",
          body: JSON.stringify({ settings: next }),
        })
        onSaved()
      }).catch(() => onError("Color settings did not save."))
        .finally(() => { if (version === saveVersion.current) onSaving(false) })
    }
    saveTimer.current = window.setTimeout(pending.current, 180)
  }

  function commit(next: ColorSettings) {
    setSettings(next)
    persist(next)
  }

  function resetChannel(name: Channel) {
    const next = cloneSettings(settings)
    next.hsl[name] = { hue: 0, sat: 0, lum: 0 }
    commit(next)
  }

  function resetHsl() {
    const next = cloneSettings(settings)
    for (const name of CHANNELS) next.hsl[name] = { hue: 0, sat: 0, lum: 0 }
    commit(next)
  }

  function resetWheel(target: Zone) {
    const next = cloneSettings(settings)
    next.grading[target] = { hue: 0, sat: 0, lum: 0 }
    commit(next)
  }

  function resetGrading() {
    const next = cloneSettings(settings)
    next.grading = emptySettings().grading
    commit(next)
  }

  function resetAll() {
    commit(emptySettings())
  }

  const activeWheel = settings.grading[zone]
  const showHue = hslMode === "hue" || hslMode === "all"
  const showSat = hslMode === "sat" || hslMode === "all"
  const showLum = hslMode === "lum" || hslMode === "all"

  return (
    <div className="cg-panel" data-testid="color-grading-panel">
      <div className="cg-section-tabs" role="tablist" aria-label="Color grading sections">
        {(
          [
            ["hsl", "HSL"],
            ["wheels", "Wheels"],
            ["effects", "Effects"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={`cg-tab${section === id ? " is-active" : ""}`}
            data-testid={`color-section-${id}`}
            aria-selected={section === id}
            onClick={() => setSection(id)}
          >
            {label}
          </button>
        ))}
        <button type="button" className="cg-reset" data-testid="color-reset-all" onClick={() => void resetAll()}>
          Reset photo
        </button>
      </div>

      {section === "hsl" && (
        <section className="cg-block" data-testid="color-hsl">
          <div className="cg-block-head">
            <h3>HSL Mixer</h3>
            <button type="button" className="cg-reset" data-testid="hsl-reset-all" onClick={resetHsl}>
              Reset photo
            </button>
          </div>
          <div className="cg-hsl-tabs" role="tablist" aria-label="HSL mixer mode">
            {(
              [
                ["hue", "H"],
                ["sat", "S"],
                ["lum", "L"],
                ["all", "All"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`cg-tab${hslMode === id ? " is-active" : ""}`}
                data-testid={`hsl-tab-${id}`}
                aria-selected={hslMode === id}
                onClick={() => setHslMode(id)}
              >
                {label}
              </button>
            ))}
          </div>
          <div style={{ marginTop: 8 }}>
            {CHANNELS.map((name) => (
              <div key={name} className="cg-channel">
                {showHue && (
                  <label className="cg-row">
                    <i className="cg-pip" style={{ background: PIPS[name] }} />
                    <span className="cg-label">{hslMode === "all" ? `${name} H` : name}</span>
                    <span className="cg-value">{Math.round(settings.hsl[name].hue)}</span>
                    <button type="button" className="cg-mini-reset" data-testid={`hsl-reset-${name}`} onClick={() => resetChannel(name)} aria-label={`Reset ${name}`}>
                      ↺
                    </button>
                    <input
                      className="cg-slider"
                      style={{ gridColumn: "1 / -1" }}
                      data-testid={`hsl-${name}-hue`}
                      type="range"
                      min={-100}
                      max={100}
                      value={settings.hsl[name].hue}
                      onChange={(event) => {
                        const next = cloneSettings(settings)
                        next.hsl[name].hue = Number(event.target.value)
                        commit(next)
                      }}
                    />
                  </label>
                )}
                {showSat && (
                  <label className="cg-row">
                    <i className="cg-pip" style={{ background: PIPS[name] }} />
                    <span className="cg-label">{hslMode === "all" ? `${name} S` : name}</span>
                    <span className="cg-value">{Math.round(settings.hsl[name].sat)}</span>
                    <span />
                    <input
                      className="cg-slider"
                      style={{ gridColumn: "1 / -1" }}
                      data-testid={`hsl-${name}-sat`}
                      type="range"
                      min={-100}
                      max={100}
                      value={settings.hsl[name].sat}
                      onChange={(event) => {
                        const next = cloneSettings(settings)
                        next.hsl[name].sat = Number(event.target.value)
                        commit(next)
                      }}
                    />
                  </label>
                )}
                {showLum && (
                  <label className="cg-row">
                    <i className="cg-pip" style={{ background: PIPS[name] }} />
                    <span className="cg-label">{hslMode === "all" ? `${name} L` : name}</span>
                    <span className="cg-value">{Math.round(settings.hsl[name].lum)}</span>
                    <span />
                    <input
                      className="cg-slider"
                      style={{ gridColumn: "1 / -1" }}
                      data-testid={`hsl-${name}-lum`}
                      type="range"
                      min={-100}
                      max={100}
                      value={settings.hsl[name].lum}
                      onChange={(event) => {
                        const next = cloneSettings(settings)
                        next.hsl[name].lum = Number(event.target.value)
                        commit(next)
                      }}
                    />
                  </label>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {section === "wheels" && (
        <section className="cg-block" data-testid="color-wheels">
          <div className="cg-block-head">
            <h3>Color Grading</h3>
            <button type="button" className="cg-reset" data-testid="grading-reset" onClick={resetGrading}>
              Reset Grading
            </button>
          </div>
          <div className="cg-wheels">
            {(["shadows", "midtones", "highlights"] as const).map((item) => (
              <ColorWheel
                key={item}
                zone={item}
                wheel={settings.grading[item]}
                onChange={(wheel) => {
                  setZone(item)
                  const next = cloneSettings(settings)
                  next.grading[item] = wheel
                  commit(next)
                }}
                onReset={() => resetWheel(item)}
              />
            ))}
          </div>
          <div className="cg-wheel-tabs" style={{ marginTop: 8 }}>
            {(["shadows", "midtones", "highlights"] as const).map((item) => (
              <button
                key={item}
                type="button"
                className={`cg-tab${zone === item ? " is-active" : ""}`}
                data-testid={`wheel-zone-${item}`}
                onClick={() => setZone(item)}
              >
                {item === "shadows" ? "Shadows" : item === "midtones" ? "Midtones" : "Highlights"}
              </button>
            ))}
          </div>
          <div className="cg-readout" data-testid="wheel-readout">
            <label>
              Hue°
              <input
                data-testid="wheel-hue"
                type="number"
                min={0}
                max={360}
                value={Math.round(activeWheel.hue)}
                onChange={(event) => {
                  const next = cloneSettings(settings)
                  next.grading[zone].hue = Number(event.target.value)
                  commit(next)
                }}
              />
            </label>
            <label>
              Sat
              <input
                data-testid="wheel-sat"
                type="number"
                min={0}
                max={100}
                value={Math.round(activeWheel.sat)}
                onChange={(event) => {
                  const next = cloneSettings(settings)
                  next.grading[zone].sat = Number(event.target.value)
                  commit(next)
                }}
              />
            </label>
            <label>
              Luminance
              <input
                data-testid="wheel-lum"
                type="number"
                min={-100}
                max={100}
                value={Math.round(activeWheel.lum)}
                onChange={(event) => {
                  const next = cloneSettings(settings)
                  next.grading[zone].lum = Number(event.target.value)
                  commit(next)
                }}
              />
            </label>
          </div>
          <label className="cg-row" style={{ marginTop: 8, gridTemplateColumns: "minmax(0, 1fr) 36px" }}>
            <span className="cg-label">Balance</span>
            <span className="cg-value">{Math.round(settings.grading.balance)}</span>
            <input
              className="cg-slider"
              style={{ gridColumn: "1 / -1" }}
              data-testid="grading-balance"
              type="range"
              min={-100}
              max={100}
              value={settings.grading.balance}
              onChange={(event) => {
                const next = cloneSettings(settings)
                next.grading.balance = Number(event.target.value)
                commit(next)
              }}
            />
          </label>
          <label className="cg-row" style={{ gridTemplateColumns: "minmax(0, 1fr) 36px" }}>
            <span className="cg-label">Blending</span>
            <span className="cg-value">{Math.round(settings.grading.blending)}</span>
            <input
              className="cg-slider"
              style={{ gridColumn: "1 / -1" }}
              data-testid="grading-blending"
              type="range"
              min={0}
              max={100}
              value={settings.grading.blending}
              onChange={(event) => {
                const next = cloneSettings(settings)
                next.grading.blending = Number(event.target.value)
                commit(next)
              }}
            />
          </label>
        </section>
      )}

      {section === "effects" && (
        <section className="cg-block cg-effects" data-testid="color-effects">
          <div className="cg-block-head">
            <h3>Vignette</h3>
          </div>
          {(
            [
              ["amount", "Amount", -100, 100],
              ["midpoint", "Midpoint", 0, 100],
              ["feather", "Feather", 0, 100],
              ["roundness", "Roundness", -100, 100],
            ] as const
          ).map(([key, label, min, max]) => (
            <label key={key}>
              <span>{label}</span>
              <span className="cg-value">{Math.round(settings.vignette[key])}</span>
              <input
                className="cg-slider"
                data-testid={`vignette-${key}`}
                type="range"
                min={min}
                max={max}
                value={settings.vignette[key]}
                onChange={(event) => {
                  const next = cloneSettings(settings)
                  next.vignette[key] = Number(event.target.value)
                  commit(next)
                }}
              />
            </label>
          ))}
          <div className="cg-block-head" style={{ marginTop: 10 }}>
            <h3>Grain</h3>
          </div>
          {(
            [
              ["amount", "Amount", 0, 100],
              ["size", "Size", 0, 100],
              ["roughness", "Roughness", 0, 100],
            ] as const
          ).map(([key, label, min, max]) => (
            <label key={key}>
              <span>{label}</span>
              <span className="cg-value">{Math.round(settings.grain[key])}</span>
              <input
                className="cg-slider"
                data-testid={`grain-${key}`}
                type="range"
                min={min}
                max={max}
                value={settings.grain[key]}
                onChange={(event) => {
                  const next = cloneSettings(settings)
                  next.grain[key] = Number(event.target.value)
                  commit(next)
                }}
              />
            </label>
          ))}
        </section>
      )}
      {status && <p className="cg-status">{status}</p>}
    </div>
  )
}
