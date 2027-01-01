import { useState } from "react"
import { ArrowRight, BookMarked, X } from "lucide-react"
import type { ReviewSummary } from "../lib/studioConversations.ts"
import { asCount } from "../lib/studioTools.ts"

export function StudioResume({
  draft,
  disabled,
  resume,
  clear,
}: {
  draft: ReviewSummary
  disabled: boolean
  resume: () => void
  clear: () => void
}) {
  const [confirm, ask] = useState(false)
  const counts = [
    asCount(draft.count),
    draft.chosen && draft.chosen + " chosen",
    draft.skipped && draft.skipped + " skipped",
  ]
    .filter(Boolean)
    .join(" · ")
  return (
    <section className="sp-bookmark" aria-label="Saved photo review">
      <BookMarked size={17} aria-hidden />
      <div>
        <strong>{confirm ? "Clear saved review?" : "Review saved"}</strong>
        <small>{confirm ? "Photos and edits stay as they are." : counts}</small>
      </div>
      {confirm ? (
        <>
          <button disabled={disabled} onClick={() => ask(false)}>
            Cancel
          </button>
          <button disabled={disabled} onClick={clear}>
            Clear review
          </button>
        </>
      ) : (
        <>
          <button disabled={disabled} aria-label="Resume review" onClick={resume}>
            Resume <ArrowRight size={14} />
          </button>
          <button
            disabled={disabled}
            aria-label="Clear saved review"
            title="Clear saved review"
            onClick={() => ask(true)}
          >
            <X size={14} />
          </button>
        </>
      )}
    </section>
  )
}
