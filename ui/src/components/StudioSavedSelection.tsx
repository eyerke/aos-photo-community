import { ChevronRight, LockKeyhole, SlidersHorizontal, X } from "lucide-react"
import { renderUrl } from "../lib/api.ts"
import { profile, src } from "../lib/chatExamples.ts"
import { heldNames } from "../lib/studioBrief.ts"
import {
  availablePhotos,
  chooseStyle,
  restrictions,
  type SavedPhotos,
  type Returning,
  type SavedChoice,
} from "../lib/studioSaved.ts"
import type { Turn } from "../lib/studioConversations.ts"
import { asCount, refUrl, preference, type Frame } from "../lib/studioTools.ts"
import type { Notebook } from "../lib/useStudioConversations.ts"
import { StudioSceneSelection } from "./StudioSceneSelection.tsx"
import "../styles/studio-saved.css"

export function SelectionConversation({ turns }: { turns: Turn[] }) {
  const current = turns.at(-2)
  if (!current) return null
  const earlier = turns.slice(0, -2)
  return (
    <>
      {earlier.length > 0 && (
        <details className="sy-saved-earlier">
          <summary>
            {earlier.length === 2 ? "1 earlier request" : earlier.length / 2 + " earlier requests"}
          </summary>
          {earlier.map((turn, i) =>
            turn.role === "user" ? (
              <div key={i} className="sy-user">
                {turn.text}
              </div>
            ) : (
              <p key={i}>{turn.text}</p>
            ),
          )}
        </details>
      )}
      <div className="sy-user">{current.text}</div>
    </>
  )
}

export function SelectionLink({
  saved,
  frames,
  disabled,
  open,
  revision,
}: {
  saved: SavedPhotos
  frames: Frame[]
  disabled: boolean
  open: (saved: SavedPhotos) => void
  revision: number
}) {
  const photos = availablePhotos(saved, frames)
  const missing = saved.count - photos.length
  return (
    <button
      type="button"
      className="sy-saved-link"
      disabled={disabled}
      aria-label={"Review saved selection of " + asCount(saved.count)}
      onClick={() => open(saved)}
    >
      {!!photos.length && (
        <span aria-hidden="true">
          {photos.slice(0, 3).map((f) => (
            <img key={f.id} loading="lazy" alt="" src={renderUrl(f.id, "after", revision)} />
          ))}
        </span>
      )}
      <span>
        <strong>{asCount(saved.count)} saved</strong>
        <small>
          {missing
            ? missing + " unavailable"
            : saved.part === "light"
              ? "Light only"
              : saved.part === "color"
                ? "Color only"
                : "Review selection"}
        </small>
      </span>
      <ChevronRight />
    </button>
  )
}

export function StudioSavedSelection({
  state,
  book,
  rows,
  shoot,
  revision,
  busy,
  update,
  preview,
  close,
}: {
  state: Returning
  book: Notebook
  rows: Frame[]
  shoot: string
  revision: number
  busy: boolean
  update: (draft: Returning) => void
  preview: () => void
  close: () => void
}) {
  const { choice, original, scene, issue } = state
  const { examples, profile: id, blocked, missing, changes, preserve } = book.context
  const index = choice?.kind === "brief" ? choice.index : undefined
  const look = book.profiles.find((p) => p.id === id)
  const custom = !!Object.keys(changes).length
  const exclude = state.exclude
  const excluding = exclude && scene.eligible.includes(exclude)
  const attached =
    choice?.kind === "photo"
      ? "image" in choice
        ? "data:image/jpeg;base64," + choice.image
        : "referenceFrame" in choice
          ? renderUrl(choice.referenceFrame, "after", revision)
          : refUrl(choice.referenceId)
      : undefined

  const held = restrictions(original, preserve, choice)
  const lockedNames = heldNames(held).replace(/, ([^,]+)$/, " and $1")
  const locked = new Set(held)
  const adjustable = (values: Record<string, number>) => Object.keys(values).some((k) => !locked.has(k))
  const hold =
    choice?.kind === "adjust" ? !adjustable(choice.changes) : index === -1 && !id && !adjustable(changes)
  const invalid =
    blocked.length || missing
      ? "Review the instructions in Chat settings first."
      : index === -1 && id && !look
        ? "Select an available profile in Chat settings."
        : hold
          ? "Those settings are protected. Choose another change."
          : undefined
  const hint = [
    state.unavailable ? state.unavailable + " of " + original.count + " unavailable." : "",
    excluding ? "The reference stays unchanged." : "",
    !choice
      ? id || custom || examples.length
        ? "Choose a look or describe a change."
        : "Describe a change or add a reference photo."
      : "",
  ]
    .filter(Boolean)
    .join(" ")
  const set = (choice?: SavedChoice) => update(chooseStyle(state, choice, examples))
  const controls = (
    <div className="sy-saved-controls">
      {(!!id || custom || !!examples.length) && (
        <div role="group" aria-label="Choose an editing style">
          {(!!id || custom) && (
            <button
              aria-label="Use current chat look"
              onClick={() => set({ kind: "brief", index: -1 })}
              aria-pressed={index === -1}
              disabled={busy}
              title={look ? profile(look) : "Chat instructions"}
            >
              <SlidersHorizontal />
              {look ? profile(look) : id ? "Profile unavailable" : "Chat look"}
            </button>
          )}
          {examples.map((example, i) => (
            <button
              key={i}
              aria-pressed={index === i}
              aria-label={"Use example " + (i + 1)}
              title={"Example " + (i + 1)}
              disabled={busy}
              onClick={() => set({ kind: "brief", index: i })}
            >
              <img src={src(shoot, example)} alt="" loading="lazy" />
              <span>{i + 1}</span>
            </button>
          ))}
        </div>
      )}
      {attached && (
        <button
          className="sy-saved-direct"
          onClick={() => set()}
          disabled={busy}
          aria-label="Remove this reference"
        >
          <img src={attached} alt="" /> Use this reference <X />
        </button>
      )}
      {choice?.kind === "adjust" && (
        <button className="sy-saved-direct" onClick={() => set()} disabled={busy}>
          {Object.entries(choice.changes)
            .filter(([key]) => !locked.has(key))
            .map(([key, n]) => preference(key, n, book.context.level === "quiet"))
            .join(" · ") || "Protected adjustment"}
          <X aria-label="Clear adjustment" />
        </button>
      )}
      {held.length > 0 && (
        <small>
          <LockKeyhole />
          {lockedNames.charAt(0).toUpperCase() + lockedNames.slice(1)} protected
        </small>
      )}
      {(issue || invalid) && <small role="alert">{issue || invalid}</small>}
    </div>
  )
  return (
    <div className="sy-saved-review">
      <StudioSceneSelection
        scene={scene}
        plan={{ intent: "adjust", reviewSet: true, referenceFrame: exclude }}
        rows={rows}
        source=""
        revision={revision}
        busy={busy}
        change={(next) => update({ ...state, scene: next })}
        returning={{
          controls,
          ready: !!choice && !invalid && !issue,
          hint,
          total: original.count,
          part: original.part,
          close,
        }}
        review={preview}
      />
    </div>
  )
}
