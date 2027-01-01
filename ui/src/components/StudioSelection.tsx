import { useState } from "react"
import { Check } from "lucide-react"
import { previewUrl } from "../lib/api.ts"
import { asCount, type Frame, type Plan } from "../lib/studioTools.ts"
import { StudioSceneSelection } from "./StudioSceneSelection.tsx"
import type { Scene } from "../lib/studioScenes.ts"

export function StudioSelection({
  revision,
  scene,
  change,
  remember,
  initial,
  rows,
  plan,
  source,
  review,
  busy,
}: {
  revision: number
  scene?: Scene
  change: (scene: Scene) => void
  initial?: string[]
  remember: (ids: string[]) => void
  rows: Frame[]
  plan: Plan
  source: string
  review: (ids: string[]) => void
  busy: boolean
}) {
  const [picked, setPicked] = useState(() => new Set<string>(initial ?? (plan.manualGroup ? [] : plan.group)))
  const [all, show] = useState(
    () => !plan.group?.length || !!initial?.some((id) => !plan.group?.includes(id)),
  )
  if (scene)
    return <StudioSceneSelection {...{ revision, scene, change, plan, source, review, busy, rows }} />
  const exclude = new Set(plan.alreadyEdited)
  const exact = plan.control === "profile" || (plan.intent === "delivery" && !!plan.id) || !!plan.reviewSet
  const members = new Set(plan.group)
  const options = rows.filter(
    (r) =>
      (!exact || members.has(r.id)) &&
      (plan.intent !== "delivery" || !!r.edited) &&
      (!plan.reviewSet || (plan.intent === "starter" ? !r.edited : !!r.edited)) &&
      r.pick !== -1 &&
      !r.misfire &&
      r.id !== plan.exclude &&
      r.id !== plan.referenceFrame &&
      !exclude.has(r.id),
  )
  // Keep the agent's ordered selection in the same order as its review queue.
  const byId = plan.editRevision ? new Map(options.map(f => [f.id,f])) : undefined
  const visible = byId && plan.group ? plan.group.flatMap(id => byId.get(id) ?? [])
    : all ? options : options.filter((r) => members.has(r.id))
  function choose(next: Set<string>, list = visible) {
    setPicked(next)
    remember(list.filter((f) => next.has(f.id)).map((f) => f.id))
  }
  const group = visible.filter((r) => picked.has(r.id))
  const missing = group.filter((f) => !f.edited).length
  return (
    <section aria-label="Review matching photos" className="sy-group" data-exact={exact}>
      <div className="sy-source">
        {source && <img src={source} alt="Reference look" />}
        <div>
          <strong>{asCount(group.length)} chosen</strong>
          <small>
            {!group.length
              ? "Choose photos to preview"
              : missing
                ? asCount(missing) + (missing === 1 ? " needs" : " need") + " a first edit"
                : plan.intent === "delivery"
                  ? "Edited copies only"
                  : exact ? "Click a photo to include or skip it." : "Ready for a preview"}
          </small>
        </div>
      </div>
      <div>
        {!exact && (
          <button
            onClick={() => {
              const list = all ? options.filter((r) => members.has(r.id)) : options
              choose(new Set(list.filter((f) => picked.has(f.id)).map((f) => f.id)), list)
              show(!all)
            }}
            disabled={busy || !plan.group?.length}
          >
            {all ? "Show matches" : "Show whole shoot"}
          </button>
        )}
        {(!plan.manualGroup || picked.size > 0) && (
          <button
            disabled={busy}
            onClick={() => choose(new Set(picked.size ? [] : visible.map((r) => r.id)))}
          >
            {picked.size ? "Clear" : "Choose visible"}
          </button>
        )}
      </div>
      <div className="sy-grid">
        {visible.map((f) => (
          <button
            key={f.id}
            disabled={busy}
            aria-pressed={picked.has(f.id)}
            aria-label={f.filename}
            title={f.filename}
            onClick={() => {
              const next = new Set(picked)
              if (next.has(f.id)) next.delete(f.id)
              else next.add(f.id)
              choose(next)
            }}
          >
            <img loading="lazy" alt="" src={previewUrl(f.id)} />
            {picked.has(f.id) && <Check />}
            <small>{f.captured_at?.slice(11, 16) || f.filename}</small>
          </button>
        ))}
      </div>
      {(!exact || missing > 0 || source || plan.intent === "delivery") && <small>
        {plan.manualGroup
          ? "Choose the photos you want individually."
          : "Choose a photo to include or skip it."}{" "}
        {source ? "The reference stays as it is." : "Check the selected photos before continuing."}
      </small>}
      <button
        className="sy-primary"
        disabled={!group.length || group.length > 1000 || busy}
        onClick={() => review(group.map((f) => f.id))}
      >
        {group.length > 1000
          ? "Choose up to 1,000"
          : plan.intent === "delivery"
            ? "Use these photos"
            : missing
              ? "Review first edits"
              : "Preview the look"}
      </button>
    </section>
  )
}
