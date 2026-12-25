import { useEffect, useState } from "react"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { Button } from "../components/ui/button.tsx"
import { api } from "../lib/api.ts"

export type Framing = "smart" | "center" | "fit"
const modes = { smart: "Smart", center: "Center", fit: "Fit on white" } as const
type Preview = { filename: string; reason: string; jpeg: string }

function FramedPhoto({ path }: { path: string }) {
  const [preview, setPreview] = useState<Preview>()
  const [error, setError] = useState("")
  useEffect(() => {
    const request = new AbortController()
    api<Preview>(path, { signal: request.signal })
      .then(result => { if (!request.signal.aborted) setPreview(result) })
      .catch(err => { if (!request.signal.aborted) setError(err.message) })
    return () => request.abort()
  }, [path])
  return <>
    <div className="framing-photo">
      {preview ? <img alt={preview.filename} src={"data:image/jpeg;base64," + preview.jpeg} /> :
        <span role="status">{error || "Preparing preview…"}</span>}
    </div>
    <div className="framing-caption" aria-live="polite">
      {preview && <><strong title={preview.filename}>{preview.filename}</strong><span>{preview.reason}</span></>}
    </div>
  </>
}

export function SocialFraming({ ids, mode, overrides, onMode, onOverrides }: {
  ids: string[]
  mode: Framing
  overrides: Record<string, Framing>
  onMode: (mode: Framing) => void
  onOverrides: (value: Record<string, Framing>) => void
}) {
  const [position, setPosition] = useState(0)
  const index = Math.min(position, ids.length - 1)
  const id = ids[index]
  const active = overrides[id] ?? mode
  const path = "/frames/" + encodeURIComponent(id) + "/social-preview?mode=" + active
  const steps = ids.length
  const custom = Object.keys(overrides).length
  function move(delta: number) {
    setPosition((index + delta + steps) % steps)
  }
  return <section data-testid="social-framing" className="social-framing">
    <div className="flex items-center justify-between gap-1">
      <h3>4:5 framing</h3>
      {steps > 1 && <div className="flex items-center gap-1">
        <Button size="sm" variant="ghost" aria-label="Previous framing preview" onClick={() => move(-1)}><ChevronLeft size={15} /></Button>
        <span className="num">{index + 1} / {steps}</span>
        <Button size="sm" variant="ghost" aria-label="Next framing preview" onClick={() => move(1)}><ChevronRight size={15} /></Button>
      </div>}
    </div>
    <FramedPhoto key={path} path={path} />
    <div role="group" aria-label="Framing for this photo" className="framing-options">
      {(Object.keys(modes) as Framing[]).map(option =>
        <Button key={option} size="sm" variant={active === option ? "primary" : "ghost"} aria-pressed={active === option}
          onClick={() => {
            const next = { ...overrides }
            if (option === mode) delete next[id]
            else next[id] = option
            onOverrides(next)
          }}>{modes[option]}</Button>)}
    </div>
    {steps > 1 && <div className="flex flex-wrap items-center justify-between gap-1">
      <span>{custom ? custom + " customized" : mode === "smart" ? "Smart protects detected faces and existing crops" : modes[mode] + " on all photos"}</span>
      {custom > 0 && <button className="text-[var(--accent-tint)]" onClick={() => { onMode(active); onOverrides({}) }}>
        Apply {modes[active]} to all
      </button>}
    </div>}
  </section>
}
