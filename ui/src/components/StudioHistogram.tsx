import { useState } from "react"
import { interpret, percent, views, type Channel, type Analysis } from "../lib/studioMeter.ts"
const colors = ["#f47c89", "#50d4a3", "#79a4ff", "#ebebee"]

export function Histogram({
  data,
  onView,
  close,
}: {
  data: Analysis
  onView?: (view: Channel) => void
  close?: () => void
}) {
  const [local, setLocal] = useState<Channel>(data.view ?? "RGB")
  const channel = data.light && data.edges ? (onView ? (data.view ?? "RGB") : local) : "RGB"
  const light = channel === "Light"
  const together = channel === "RGB"
  const [low, high] = together ? [data.dark, data.bright] : data.edges![channel]
  const shutter = Number(data.shutter)
  const speed = shutter > 0 && shutter < 1 ? "1/" + Math.round(1 / shutter) : data.shutter
  const camera = [data.aperture && "ƒ/" + data.aperture, speed && speed + " s", data.iso && "ISO " + data.iso]
    .filter(Boolean)
    .join(" · ")
  const activeIndex = light ? 3 : views.indexOf(channel) - 2
  const series = together ? data.channels : [light ? data.light! : data.channels[activeIndex]]
  const peak = Math.max(0.001, ...series.flat())
  const summary = together
    ? percent(low) + " near black · " + percent(high) + " near white"
    : percent(low) + " near 0 · " + percent(high) + " near 255"
  return (
    <figure className="sy-hist" aria-label={"Histogram for " + data.filename}>
      <div>
        <strong>{data.camera}</strong>
        <small>{data.lens}</small>
      </div>
      <svg
        viewBox="0 0 320 86"
        role="img"
        aria-label={channel + " histogram of the current preview. " + summary}
        preserveAspectRatio="none"
      >
        {[80, 160, 240].map((x) => (
          <path key={x} d={"M" + x + ",0 v86"} stroke="#ffffff28" />
        ))}
        {series.map((values, i) => (
          <polygon
            key={i}
            points={
              "0,86 " +
              values
                .map((v, x) => [(x * 320) / (values.length - 1), 86 - (v * 83) / peak].join(","))
                .join(" ") +
              " 320,86"
            }
            fill={colors[together ? i : activeIndex]}
            opacity=".85"
            style={{ mixBlendMode: "screen" }}
          />
        ))}
      </svg>
      {data.light && data.edges && (
        <div className="sy-strength" role="group" aria-label="Histogram channels">
          {views.map((v, i) => (
            <button
              key={v}
              type="button"
              aria-label={v}
              title={v === "Light" ? "Brightness (luma)" : v}
              aria-pressed={v === channel}
              onClick={() => (onView ? onView(v) : setLocal(v))}
            >
              {i < 2 ? v : v[0]}
            </button>
          ))}
        </div>
      )}
      {camera && <figcaption>{camera}</figcaption>}
      <small role="status">{summary}</small>
      <details open={data.explain || undefined}>
        <summary>How to read this</summary>
        <p role="note">{interpret(data, channel)}</p>
        <p>
          Dark tones are on the left, bright tones on the right. The preview alone can’t tell you how much
          detail the RAW can recover.
        </p>
        <small>
          {data.pixels ? data.pixels.toLocaleString() + " preview pixels · " : ""}0–3 and 252–255 ·
          Square-root scale
        </small>
      </details>
      {close && (
        <button className="sy-link" type="button" onClick={close}>
          Hide histogram
        </button>
      )}
    </figure>
  )
}
