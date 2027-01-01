import { useState } from "react"
import { post, type Plan } from "../lib/studioTools.ts"
import type { StudioExport } from "../pages/export-dialog.tsx"

export function StudioDelivery({
  sid,
  plan,
  frame,
  open,
  disabled,
}: {
  sid: string
  plan: Plan
  frame?: string
  open: (draft: StudioExport) => void
  disabled: boolean
}) {
  const [scope, setScope] = useState(plan.scope || "choose")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const options = plan.delivery!
  async function review() {
    setBusy(true)
    setError("")
    try {
      const draft = await post<Omit<StudioExport, "options">>(sid + "/delivery", {
        scope,
        frame,
        group: plan.group,
      })
      open({ ...draft, options })
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check the selection and try again.")
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="sy-profiles">
      <label>
        Photos
        <select
          value={scope}
          onChange={(e) => {
            setScope(e.target.value)
            setError("")
          }}
          disabled={busy}
        >
          <option value="choose" disabled>
            Choose photos…
          </option>
          {plan.group && <option value="group">Reviewed group · {plan.group.length}</option>}
          {!plan.group && (
            <>
              {frame && <option value="frame">This photo</option>}
              <option value="shortlist">Flagged</option>
              <option value="stars">Five stars</option>
              {frame && <option value="scene">This scene</option>}
              <option value="story">Story</option>
              <option value="shoot">Whole shoot</option>
            </>
          )}
        </select>
      </label>
      <p>
        {options.preset === "archive" ? "16-bit TIFF" : "JPEG"} ·{" "}
        {options.edge ? options.edge + " px long edge" : options.preset === "web" ? "Web" : "Full size"}
      </p>
      <p>Only edited photos you’ve kept. Your originals keep their names.</p>
      {error && <p role="alert">{error}</p>}
      <div className="sy-choices">
        <button
          className="sy-primary"
          disabled={disabled || busy || scope === "choose" || (!frame && ["frame", "scene"].includes(scope))}
          onClick={() => void review()}
        >
          {busy ? "Checking…" : "Review export"}
        </button>
      </div>
    </div>
  )
}
