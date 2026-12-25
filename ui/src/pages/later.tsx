import { useEffect, useState } from "react"
import { Navigate, useParams } from "react-router-dom"

import { api, type Prediction } from "../lib/api.ts"
import { formatSlider } from "../lib/format.ts"

export function RetouchPage() {
  const { shootId = "" } = useParams()
  return <Navigate replace to={`/shoots/${shootId}/edit?panel=portrait`}/>
}

export function SourcesPage() {
  const [model, setModel] = useState<string>("")
  useEffect(() => {
    void api<{ model: string }>("/status").then((row) => setModel(row.model))
  }, [])
  return (
    <div className="mx-auto max-w-xl px-4 py-6" data-testid="sources">

      <h1 className="mt-1 text-[28px] font-semibold leading-9">Sources</h1>
      <h2 className="mt-4 text-[13px] font-medium">Catalog sources</h2>
      <ul className="mt-2 divide-y divide-[var(--line)] text-[13px]">
        <li className="flex justify-between py-2">
          <span>Lightroom Classic</span>
          <span className="text-[var(--good)]">XMP write target</span>
        </li>
        <li className="flex justify-between py-2">
          <span>Capture One</span>
          <span className="text-[var(--muted)]">Not connected</span>
        </li>
      </ul>
      <h2 className="mt-4 text-[13px] font-medium">Studio workspace</h2>
      <p className="mt-2 text-[13px] text-[var(--muted)]">Presets and personal styles are stored locally.</p>
      <p className="mt-3 text-[12px] text-[var(--faint)]">Engine {model}</p>
    </div>
  )
}

export function V2Page() {
  const { shootId = "" } = useParams()
  const [prediction, setPrediction] = useState<Prediction | null>(null)
  const [model, setModel] = useState("")

  useEffect(() => {
    void api<{ model: string }>("/status").then((row) => setModel(row.model))
    void api<{ frames: { id: string }[] }>(`/shoots/${shootId}/frames`).then(async (payload) => {
      const id = payload.frames[0]?.id
      if (!id) return
      const detail = await api<{ prediction: Prediction | null }>(`/frames/${id}`)
      setPrediction(detail.prediction)
    })
  }, [shootId])

  const exposure = prediction?.sliders.find((row) => row.name === "Exposure2012")
  const temp = prediction?.sliders.find((row) => row.name === "Temperature")
  return (
    <div className="mx-auto max-w-xl px-4 py-6" data-testid="v2">
      <p className="text-[11px] uppercase tracking-[0.14em] text-[var(--faint)]">v2</p>
      <h1 className="mt-1 text-[28px] font-semibold leading-9">Edit</h1>
      <h2 className="mt-4 text-[13px] font-medium">Tone curve</h2>
      <p className="mt-1 text-[13px] text-[var(--muted)]">Highlights, Lights, Darks, and Shadows curves are not in {model || "the slider head"}.</p>
      <h2 className="mt-4 text-[13px] font-medium">HSL</h2>
      <p className="mt-1 text-[13px] text-[var(--muted)]">Hue, Saturation, and Luminance by color are not in the fitted head. XMP can still round-trip an existing curve.</p>
      <h2 className="mt-4 text-[13px] font-medium">Color grading</h2>
      <p className="mt-1 text-[13px] text-[var(--muted)]">Midtones grading is not predicted.</p>
      <h2 className="mt-4 text-[13px] font-medium">Assistant</h2>
      <p className="mt-1 text-[12px] text-[var(--faint)]">Local</p>
      {exposure && <p className="mt-2 text-[13px]">Exposure {formatSlider("Exposure2012", exposure.value)}. Predicted by {model}.</p>}
      {temp && <p className="mt-1 text-[13px]">Temp {formatSlider("Temperature", temp.value)}. Predicted by {model}.</p>}
      {!prediction && <p className="mt-2 text-[13px] text-[var(--muted)]">Run edit on this shoot to see slider explanations.</p>}
    </div>
  )
}
