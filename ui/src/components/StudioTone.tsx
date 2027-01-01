import { ChevronDown, ChevronRight } from "lucide-react"
import { asCount, preference, type Proof } from "../lib/studioTools.ts"
import { toneScope, toneReason, toneStatus, type ToneResult } from "../lib/studioTone.ts"

export function StudioTone({ result }: { result: ToneResult }) {
  const { tone, count } = result
  const max = Math.max(...tone.distribution, 1)
  const hits = tone.distribution.map(() => 0)
  for (const level of Object.values(tone.levels)) hits[Math.min(24, Math.floor(level / 4))]++
  const skipped = toneStatus(result)
  return (
    <details className="sp-tone">
      <summary>
        <svg width="98" height="25" viewBox="0 0 99 25" aria-hidden>
          {tone.distribution.map((n, i) => {
            const height = n ? Math.max(3, (24 * n) / max) : 1
            return (
              <rect
                key={i}
                x={i * 4}
                y={25 - height}
                width="3"
                height={height}
                rx="1.4"
                fill={hits[i] ? "var(--accent)" : "currentColor"}
                opacity={hits[i] ? 1 : n ? 0.52 : 0.23}
              />
            )
          })}
        </svg>
        <strong>
          {toneScope[tone.scope]} · {count} of {tone.total}
        </strong>
        <span>{tone.side === "dark" ? "Darkest" : "Brightest"} first</span>
        <span className="sp-why">
          Why these photos? <ChevronDown size={13} />
        </span>
      </summary>
      <p>{toneReason(tone)} Switch to Before for each photo’s original reading.</p>
      {skipped && <p>{skipped}</p>}
    </details>
  )
}

// Show the actual first proposal. History only gets the plain-language
// summary, never the image, preview token or eligibility to confirm.
export function StudioTonePreview({
  proof,
  compare,
  ask,
}: {
  proof: Proof
  compare: () => void
  ask: (q: string) => void
}) {
  const { tone } = proof
  if (!tone) return null
  const title = "Compare " + asCount(proof.count)
  const direction = preference(tone.control, proof.after - proof.before)
  const few = "Just the " + (tone.side === "dark" ? "darkest" : "brightest") + " three"
  return (
    <>
      <button className="sy-tone-preview" aria-label={title} onClick={compare}>
        <img alt="" src={"data:image/jpeg;base64," + proof.proof} />
        <span>
          <strong>{title}</strong>
          <small>{direction} · Preview</small>
        </span>
        <ChevronRight aria-hidden />
      </button>
      <div className="sy-choices">
        <button onClick={() => ask("Half as much")}>Half as much</button>
        {proof.count > 3 && <button onClick={() => ask(few)}>{few}</button>}
      </div>
    </>
  )
}
