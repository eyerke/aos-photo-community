import { useState } from "react"
import { Check, X, ChevronLeft, ChevronRight, RotateCcw, Search, Undo2 } from "lucide-react"
import { previewUrl, renderUrl } from "../lib/api.ts"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { asCount, type Frame, type Plan } from "../lib/studioTools.ts"
import { chooseScene, confident, sceneCommand, type Scene } from "../lib/studioScenes.ts"
import "../styles/studio-scenes.css"

export function StudioSceneSelection({
  scene,
  rows,
  source,
  plan,
  busy,
  revision,
  change,
  review,
  returning,
}: {
  scene: Scene
  rows: Frame[]
  source: string
  plan: Plan
  busy: boolean
  revision: number
  change: (scene: Scene) => void
  review: (ids: string[]) => void
  returning?: {
    controls: React.ReactNode
    ready: boolean
    hint: string
    total: number
    part: "color" | "light" | "all"
    close: () => void
  }
}) {
  const [search, setSearch] = useState("")
  // Freeze the inspection order so removing a photo in Chosen doesn't skip the next one.
  const [inspection, inspect] = useState<{ ids: string[]; index: number }>()
  const allowed = new Set(scene.eligible)
  const skip = new Set([plan.exclude, plan.referenceFrame, ...(plan.alreadyEdited ?? [])])
  const options = rows.filter(
    (f) =>
      allowed.has(f.id) &&
      !skip.has(f.id) &&
      !f.misfire &&
      f.pick !== -1 &&
      (plan.intent !== "delivery" || !!f.edited) &&
      (!plan.reviewSet || (plan.intent === "starter" ? !f.edited : !!f.edited)),
  )
  const byId = new Map(scene.matches.map((m) => [m.id, m]))
  const picked = new Set(scene.picked)
  if (returning && plan.referenceFrame) picked.delete(plan.referenceFrame)
  const selected = options.filter((f) => picked.has(f.id))
  const unedited = selected.filter((f) => !f.edited).length
  const changed = selected.length !== picked.size
  const matches = options.filter((f) => byId.has(f.id))
  const current = inspection && options.find((f) => f.id === inspection.ids[inspection.index])
  const uncertain = returning ? [] : matches.filter((f) => !confident(byId.get(f.id)!))
  const checking = scene.tab === "uncertain"
  const browse = scene.tab === "browse"
  const filter = search.trim().toLowerCase()
  const visible = browse
    ? options.filter(
        (f) => f.filename.toLowerCase().includes(filter) || f.captured_at?.slice(11, 16).includes(filter),
      )
    : checking
      ? uncertain
      : scene.tab === "chosen"
        ? selected
        : matches
  const tabs = [
    ["matches", returning ? "Available" : "Matches", matches.length],
    ["uncertain", "Unsure", uncertain.length],
    ["chosen", "Chosen", selected.length],
  ] as const
  function view(tab: Scene["tab"]) {
    setSearch("")
    change({ ...scene, tab, note: undefined })
  }
  function run(text: string) {
    if (returning && text === "restore suggestions") {
      change({
        ...chooseScene(
          scene,
          options.map((f) => f.id),
        ),
        tab: "matches",
      })
      return
    }
    const result = sceneCommand(scene, text, options)
    if (result && text === "restore suggestions") {
      const eligible = new Set(options.map((f) => f.id))
      result.picked = result.picked.filter((id) => eligible.has(id))
    }
    if (result) change(result)
  }
  function toggle(id: string) {
    change(chooseScene(scene, picked.has(id) ? scene.picked.filter((k) => k !== id) : [...scene.picked, id]))
  }
  function openAt(id: string) {
    inspect({ ids: visible.map((f) => f.id), index: visible.findIndex((f) => f.id === id) })
  }
  function move(by: number) {
    if (!inspection || !inspection.ids[inspection.index + by]) return
    inspect({ ...inspection, index: inspection.index + by })
  }
  const photo = (f: Frame) => (f.edited ? renderUrl(f.id, "after", revision) : previewUrl(f.id))
  const hint = browse
    ? "Choose individual photos to add or remove."
    : checking
      ? "These need your eye. Click a photo to include it."
      : scene.tab === "chosen"
        ? "Click any photo to leave it out."
        : uncertain.length
          ? "Uncertain matches start unchecked. Try “just the cake”."
          : "Try “just the cake” or choose photos below."
  return (
    <section
      aria-label={returning ? "Review saved selection" : "Review matching photos"}
      className="sy-scenes"
      data-returning={!!returning}
    >
      <div className="sy-scene-head">
        {source && <img src={source} alt="Reference look" />}
        <div>
          <strong>{returning ? "Saved selection" : "Reception"}</strong>
          <small aria-live="polite">
            {returning && returning.total !== selected.length
              ? selected.length + " of " + returning.total
              : asCount(selected.length)}{" "}
            chosen
            {returning?.part === "light"
              ? " · Light only"
              : returning?.part === "color"
                ? " · Color only"
                : ""}
            <span>
              {unedited > 0 ? " · " + unedited + " unedited" : source ? " · Reference excluded" : ""}
            </span>
          </small>
        </div>
        <button
          disabled={busy || !scene.previous}
          title="Undo selection change"
          aria-label="Undo selection change"
          onClick={() => run("undo selection")}
        >
          <Undo2 />
        </button>
        <button
          disabled={busy}
          title={returning ? "Restore saved photos" : "Restore suggested matches"}
          aria-label={returning ? "Restore saved photos" : "Restore suggested matches"}
          onClick={() => run("restore suggestions")}
        >
          <RotateCcw />
        </button>
        {returning && (
          <button disabled={busy} onClick={returning.close} title="Back to chat" aria-label="Back to chat">
            <X />
          </button>
        )}
      </div>
      {(!returning || options.length > 3 || scene.tab !== "matches") && (
        <div className="sy-scene-tools">
          <div role="group" aria-label={returning ? "Filter saved photos" : "Filter reception photos"}>
            {tabs.map(
              ([tab, label, count]) =>
                (tab !== "uncertain" || count > 0 || checking) && (
                  <button
                    key={tab}
                    disabled={busy}
                    aria-pressed={scene.tab === tab}
                    onClick={() => view(tab)}
                  >
                    {label} <span>{count}</span>
                  </button>
                ),
            )}
          </div>
          <button
            aria-label="Browse available photos"
            title={returning ? "Find within saved photos" : "Find other photos in this shoot"}
            disabled={busy}
            aria-pressed={browse}
            onClick={() => view(browse ? "matches" : "browse")}
          >
            <Search />
          </button>
        </div>
      )}
      {browse && (
        <input
          aria-label="Search available photos"
          type="search"
          placeholder="Find by filename or time, like 18:16"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          disabled={busy}
        />
      )}
      {(changed || !returning || scene.note || returning.hint) && (
        <small className="sy-scene-hint" role="status">
          {changed
            ? returning
              ? "The selection changed. Reopen the saved photos."
              : "Some chosen photos are no longer available. Restore suggestions to review again."
            : returning
              ? [scene.note, returning.hint].filter(Boolean).join(" ")
              : (scene.note ?? hint)}
        </small>
      )}
      <div key={scene.tab} className="sy-scene-grid" data-small={visible.length <= 3}>
        {!visible.length && (
          <small>
            {browse
              ? "No photos match that search."
              : returning
                ? !options.length
                  ? "This is your only photo. Choose another reference or describe a change."
                  : "Choose photos in Available."
                : "No photos here. Go to Matches to choose some."}
          </small>
        )}
        {visible.map((f) => {
          const row = byId.get(f.id)
          const time = f.captured_at?.slice(11, 16)
          const label = returning ? f.filename : (row?.role ?? "From this shoot")
          const selected = picked.has(f.id)
          const description = [time, label, !returning && row && !confident(row) ? "Uncertain" : ""]
            .filter(Boolean)
            .join(" · ")
          return (
            <button
              key={f.id}
              type="button"
              disabled={busy}
              aria-label={f.filename}
              aria-description={description}
              aria-pressed={selected}
              title={f.filename + " · " + description}
              aria-keyshortcuts="Space"
              onKeyDown={(e) => {
                if (e.code === "Space") {
                  e.preventDefault()
                  if (!e.repeat) openAt(f.id)
                }
              }}
              onClick={() => toggle(f.id)}
            >
              <span>
                <img loading="lazy" alt="" src={photo(f)} />
                {selected && <Check />}
              </span>
              <small>
                {time && <time>{time}</time>}
                {browse
                  ? f.filename
                  : row?.cue === "music"
                    ? "Music / dance"
                    : row?.cue === "nearby"
                      ? "Nearby"
                      : label}
              </small>
            </button>
          )
        })}
      </div>
      {returning?.controls}
      <div className="sy-scene-footer">
        <button disabled={busy || !visible.length} onClick={() => openAt(visible[0].id)}>
          Inspect
        </button>
        <button disabled={busy || !picked.size} onClick={() => run("clear selection")}>
          Clear
        </button>
        <button
          className="sy-primary"
          disabled={
            busy || changed || !selected.length || selected.length > 1000 || returning?.ready === false
          }
          onClick={() => review(selected.map((f) => f.id))}
        >
          {selected.length > 1000
            ? "Choose up to 1,000"
            : returning
              ? selected.length
                ? "Preview " + asCount(selected.length)
                : plan.referenceFrame && scene.picked.includes(plan.referenceFrame)
                  ? "Choose another example"
                  : "Choose photos"
              : plan.intent === "delivery"
                ? "Use these photos"
                : unedited
                  ? "Review first edits"
                  : "Preview the look"}
        </button>
      </div>
      {inspection && current && (
        <Modal
          open
          xl
          focusTitle
          title={returning ? "Saved selection" : "Reception"}
          testId="studio-inspect-scene"
          onOpenChange={(open) => {
            if (!open) inspect(undefined)
          }}
          onKeyDown={(e) => {
            e.stopPropagation()
            if (e.altKey || e.metaKey || e.ctrlKey) return
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
              e.preventDefault()
              move(e.key === "ArrowLeft" ? -1 : 1)
            } else if (e.code === "Space" && !(e.target instanceof HTMLButtonElement)) {
              e.preventDefault()
              if (!busy && !e.repeat) toggle(current.id)
            }
          }}
          footer={
            <div className="sy-scene-inspect-footer">
              <Button variant="ghost" onClick={() => inspect(undefined)}>
                Done
              </Button>
              <div>
                <Button
                  variant="ghost"
                  aria-label="Previous match"
                  onClick={() => move(-1)}
                  disabled={!inspection.index}
                >
                  <ChevronLeft size={18} />
                </Button>
                <span aria-live="polite">
                  {inspection.index + 1} of {inspection.ids.length}
                </span>
                <Button
                  variant="ghost"
                  aria-label="Next match"
                  onClick={() => move(1)}
                  disabled={inspection.index === inspection.ids.length - 1}
                >
                  <ChevronRight size={18} />
                </Button>
              </div>
              <Button
                variant={picked.has(current.id) ? "primary" : "outline"}
                disabled={busy}
                aria-pressed={picked.has(current.id)}
                onClick={() => toggle(current.id)}
              >
                {picked.has(current.id) && <Check size={15} />} {picked.has(current.id) ? "Chosen" : "Choose"}
              </Button>
            </div>
          }
        >
          <div className="sy-scene-inspect">
            <img key={current.id} src={photo(current)} alt={current.filename} />
            <span>
              {[current.filename, current.captured_at?.slice(11, 16), byId.get(current.id)?.role]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </div>
        </Modal>
      )}
    </section>
  )
}
