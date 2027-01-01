import { LockKeyhole, Palette, SunMedium, Blend } from "lucide-react"
import { heldNames, canMatch, type Part } from "../lib/studioBrief.ts"
import type { Plan, Proof } from "../lib/studioTools.ts"
const parts = [
  ["all", "Look", "Use the full look", Blend],
  ["light", "Light", "Match only the light", SunMedium],
  ["color", "Color", "Match only the color", Palette],
] as const

export function MatchParts({
  plan,
  proof,
  disabled,
  held,
  choose,
}: {
  plan: Plan
  proof: Proof
  disabled: boolean
  held: string[]
  choose: (part: Part, label: string) => void
}) {
  const base = [...held, ...(plan.preserve || [])]
  return (
    <div className="sy-parts">
      <PartPicker part={plan.matchPart ?? "all"} base={base} choose={choose} disabled={disabled} />
      {!!proof.preserve?.length && (
        <small>
          <LockKeyhole />
          Kept unchanged · {heldNames(proof.preserve)}
        </small>
      )}
      {proof.finishOmitted && <small>Selective matching skips profile finishing effects.</small>}
    </div>
  )
}

export function PartPicker({
  part,
  base,
  choose,
  disabled,
}: {
  part: Part
  base: string[]
  choose: (part: Part, label: string) => void
  disabled: boolean
}) {
  return (
    <div role="group" aria-label="Settings to match">
      {parts.map(([key, label, description, Icon]) => {
        const active = part === key
        const available = canMatch(base, key)
        return (
          <button
            key={key}
            aria-pressed={active}
            aria-label={description}
            disabled={disabled || !available}
            title={available ? description : "Protected by your instructions"}
            onClick={() => {
              if (!active) choose(key, description)
            }}
          >
            <Icon />
            {label}
          </button>
        )
      })}
    </div>
  )
}
