import { useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { ArrowRight, RefreshCw, ImageOff, Check, ChevronRight, ScanFace, Columns2 } from "lucide-react"
import { StudioGalleryFixes } from "./StudioGalleryFixes.tsx"
import type { LightingReceipt } from "./StudioLightSet.tsx"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { api, waitJob, cancelJob } from "../lib/api.ts"
import { post, type Frame } from "../lib/studioTools.ts"
import { direction, lightingScopes, type FaceCue } from "../lib/studioLighting.ts"
import {
  groupTopics,
  fixTopic,
  shadowTopic,
  type CorrectionRequest,
  topics,
  type Topic,
  type GalleryCard,
  type View,
  partition,
  sections,
  type Section,
  type Gallery,
  type GalleryScope,
  type Row,
} from "../lib/studioGallery.ts"
import "../styles/studio-gallery.css"

export type GalleryFocus = {
  job: string
  report: Gallery["faces"] | Gallery["nearby"]
  index: number
  kept: boolean
  faces: boolean
  scope: GalleryScope
  decide: (indices: number[], receipt: string | null) => void
  rescan: () => void
  back: () => void
}

const reason = {
  white: "Bright highlights",
  red: "Strong reds",
  black: "Deep shadows",
  backlight: "Backlit face",
}
const count = (n: number, noun: string) => n + " " + noun + (n === 1 ? "" : "s")
function caption(c: FaceCue) {
  const reading = c.reading
  switch (c.reason) {
    case "black":
      return (
        Math.round(reading.dark) +
        "% of this face area falls in deep shadow. Check whether you can see the detail you want."
      )
    case "red":
      return (
        "Red is near its limit in " +
        Math.round(reading.red) +
        "% of this face area. Check for lost detail in the highlights."
      )
    case "white":
      return (
        Math.round(reading.bright) +
        "% of this face area is near white. Look for lost detail before pulling back the highlights."
      )
    case "backlight":
      return "This face area is much darker than its surroundings. Check whether you want to keep the silhouette."
  }
}
function notes(g: Gallery, row: Row, section: View, filename: string) {
  const face = row.face !== undefined ? g.faces.checks[row.face] : undefined
  const near = row.nearby !== undefined ? g.nearby.checks[row.nearby] : undefined
  const label = near && { light: "Brightness", tint: "Tint", warmth: "Warmth" }[near.axis]
  const title = face
    ? reason[face.reason]
    : near
      ? label + (near.pair ? " difference" : " shift")
      : section === "unedited"
        ? "Camera preview"
        : "Incomplete check"
  const comparison = near?.pair
    ? "These frames differ in " + label?.toLowerCase() + ". Either could be intentional."
    : near
      ? filename +
        " looks " +
        direction(near.axis, near.difference) +
        " than " +
        (near.support + " nearby " + (near.support === 1 ? "match" : "matches")) +
        "."
      : ""
  const detail = face?.kept
    ? "You chose to keep this light. You can revisit that decision at any time."
    : face
      ? caption(face)
      : comparison ||
        (section === "unedited"
          ? "This photo doesn’t have a Studio edit yet."
          : g.versions[row.id]
            ? "One of the lighting checks couldn’t finish. Inspect the photo by eye."
            : "No readable preview. Check that the file is available, then scan again.")
  if (row.comparison) {
    const { kind, drift } = row.comparison
    const region = kind === "region"
    return {
      face, near, comparison: "",
      title: kind === "style" ? "Black and white" : region ? "Face lighting" : kind === "context" ? "Similar scenes" : "Scene lighting",
      detail: drift
        ? (region ? "The face area in the center photo" : "The center photo") +
          " looks " + direction(drift.axis, drift.difference) + " than " + drift.support +
          " nearby matches." + (region ? " Check that the same person appears in each frame." : kind === "context" ? " Framing can differ. Check the scene before adjusting." : "")
        : "The center photo appears black and white between two color edits. Keep it if that was intentional.",
    }
  }
  return { face, near, title, detail, comparison }
}
function Picture({ src, label, small = false }: { src?: string; label: string; small?: boolean }) {
  const [failed, fail] = useState<string>()
  return src && failed !== src ? (
    <img
      src={src}
      alt={label}
      loading={small ? "lazy" : "eager"}
      decoding="async"
      onError={() => fail(src)}
    />
  ) : (
    <span className="sg-missing">
      <ImageOff size={17} />
      {!small && (src ? "Preview changed or unavailable. Check again." : "No preview available")}
    </span>
  )
}

export function StudioGallery({
  sid,
  start,
  resume,
  frames,
  applied,
  verifyFace,
  close,
  attach,
  children,
  done,
}: {
  sid: string
  start: GalleryScope
  resume?: { job: string; view: View; protect?: boolean; faceOnly?: boolean }
  frames?: Frame[]
  applied: (receipt: LightingReceipt) => void
  verifyFace: () => Promise<void>
  close: (card?: GalleryCard, text?: string) => void
  attach: (id: string) => void
  done: (message: string, card: GalleryCard) => void
  children: (focus: GalleryFocus) => ReactNode
}) {
  const [fix, setFix] = useState<CorrectionRequest>()
  const [protect, setProtect] = useState(resume?.protect ?? true)
  const [faceOnly, setFaceOnly] = useState(resume?.faceOnly ?? false)
  const [scope, setScope] = useState(start)
  const [run, restart] = useState(0)
  const [scan, save] = useState<{ job: string; g: Gallery }>()
  const [error, fail] = useState("")
  const [progress, tick] = useState({ value: 0, label: "Opening previews…" })
  const [section, filter] = useState<View>("attention")
  const [active, select] = useState("")
  const [inspect, open] = useState<{ part: "faces" | "nearby"; index: number }>()
  const selected = useRef<HTMLButtonElement>(null)
  const g = scan?.g
  const groups = useMemo(() => g && partition(g), [g])
  const catalog = useMemo(() => new Map(frames?.map((f) => [f.id, f])), [frames])
  const grouped = useMemo(() => g && groups && groupTopics(g, groups), [g, groups])
  const list = groups && grouped ? { ...groups, ...grouped.byTopic }[section] : []
  const position = Math.max(
    0,
    list.findIndex((r) => r.id === active),
  )
  const row = list[position]
  const name = (id: string) => catalog.get(id)?.filename || "Photo"
  const source = (id: string) =>
    g?.versions[id] ? "/engine/studio/" + sid + "/gallery/" + scan!.job + "/" + id : undefined
  function first(tab: View) {
    filter(tab)
    select("")
  }
  function rescan(value: GalleryScope = scope) {
    open(undefined)
    save(undefined)
    fail("")
    first("attention")
    tick({ value: 0, label: "Opening previews…" })
    setScope(value)
    restart((n) => n + 1)
  }
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let pending: string | undefined
    const stop = (job: string) => void cancelJob(job).catch(() => {})
    async function load() {
      try {
        if (resume && run === 0) {
          const g = await api<Gallery>("/studio/" + sid + "/gallery/" + resume.job, { signal })
          if (signal.aborted) return
          if (g.scope !== scope) throw new Error("The selection changed. Check the gallery again.")
          first(resume.view)
          save({ job: resume.job, g })
          return
        }
        const { job_id } = await post<{ job_id: string }>(sid + "/gallery", { scope })
        if (signal.aborted) {
          stop(job_id)
          return
        }
        pending = job_id
        const output = await waitJob(
          job_id,
          (j) => {
            if (!signal.aborted && j.status === "running")
              tick({ value: j.progress, label: j.message || "Checking lighting…" })
          },
          signal,
        )
        pending = undefined
        if (signal.aborted) return
        const g = output.result as unknown as Gallery
        if (g.scope !== scope) throw new Error("The selection changed. Check the gallery again.")
        const groups = partition(g)
        first((Object.keys(sections) as Section[]).find((tab) => groups[tab].length) ?? "attention")
        save({ job: job_id, g })
      } catch (e) {
        if (!signal.aborted) fail(e instanceof Error ? e.message : "The review stopped. Try again.")
      }
    }
    const id = requestAnimationFrame(() => void load())
    return () => {
      cancelAnimationFrame(id)
      controller.abort()
      if (pending) stop(pending)
    }
  }, [sid, scope, run, resume])
  useEffect(() => {
    selected.current?.scrollIntoView({ block: "nearest" })
  }, [row?.id, section, inspect])

  const current = row && g ? notes(g, row, section, name(row.id)) : undefined
  const nav = (delta: number) => {
    const target = list[position + delta]
    if (target) select(target.id)
  }
  const eligible = grouped?.highlights.find((h) => h.topic === section)?.eligible ?? []
  const editable = eligible.length
  const summary =
    g && groups
      ? [
          lightingScopes[scope] + " · " + g.read + " of " + g.eligible + " previews read.",
          count(groups.attention.length, "photo") +
            " to review and " +
            count(groups.pairs.length, "pair") +
            " to compare.",
          g.faces.measured + " with face measurements, " + g.nearby.compared + " with close matches.",
          groups.kept.length ? groups.kept.length + " kept." : "",
          g.incomplete.length ? g.incomplete.length + " incomplete." : "",
          g.unedited.length ? g.unedited.length + " without Studio edits." : "",
          g.total > g.eligible ? g.total - g.eligible + " skipped." : "",
          groups.consistency.length ? groups.consistency.length + " consistency comparisons." : "",
          "No edits applied.",
        ]
          .filter(Boolean)
          .join(" ")
      : ""
  const card: GalleryCard | undefined =
    scan && grouped
      ? {
          sid,
          scope,
          job: scan.job,
          focus: row ? section : undefined,
          protect,
          faceOnly,
          highlights: grouped.highlights,
        }
      : undefined
  function leave() {
    if (card && resume?.job === card.job) close(card, summary)
    else close()
  }
  if (fix)
    return (
      <StudioGalleryFixes
        source={fix}
        sid={sid}
        back={() => setFix(undefined)}
        applied={applied}
        verifyFace={verifyFace}
        close={leave}
      />
    )
  if (inspect && scan && g) {
    const faces = inspect.part === "faces"
    const index = inspect.index
    return children({
      faces,
      index,
      scope,
      kept: faces && !!g.faces.checks[index].kept,
      job: scan.job + ":" + inspect.part,
      report: g[inspect.part],
      back: () => open(undefined),
      rescan: () => rescan(),
      decide(indices, receipt) {
        const checks = g.faces.checks.map((c, i) => (indices.includes(i) ? { ...c, kept: receipt } : c))
        save({ ...scan, g: { ...g, faces: { ...g.faces, checks } } })
        if (!receipt) {
          filter("attention")
          select(checks[index].id)
        } else if (list.length === 1) {
          filter("kept")
          select(checks[index].id)
        } else select((list[position + 1] ?? list[position - 1])?.id ?? "")
      },
    })
  }
  return (
    <Modal
      open
      xl
      focusTitle
      title="Gallery review"
      testId="studio-gallery"
      onOpenChange={(v) => !v && leave()}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.target instanceof HTMLSelectElement) return
        if (e.key === "ArrowUp" || e.key === "ArrowDown") {
          e.preventDefault()
          nav(e.key === "ArrowDown" ? 1 : -1)
          if (e.target instanceof HTMLButtonElement && e.target.closest(".sg-list"))
            requestAnimationFrame(() => selected.current?.focus())
        }
      }}
      footer={
        <div className="sg-footer">
          <span>
            {g
              ? g.faces.measured +
                " with faces measured · " +
                g.nearby.compared +
                " with close matches · " +
                g.unmatched +
                " without a match"
              : "Checks local previews only. No edits applied."}
          </span>
          <Button variant="ghost" onClick={leave}>
            {g || error ? "Close" : "Cancel"}
          </Button>
          {scan && editable > 0 && fixTopic(section) && (
            <Button
              variant="primary"
              onClick={() =>
                setFix({
                  parent: scan.job,
                  expected: eligible,
                  topic: section,
                  care: faceOnly ? shadowTopic(section) ? "face" : "faceDim" :
                    shadowTopic(section) && protect ? "highlights" : "standard",
                })
              }
            >
              Preview fixes for {count(editable, "photo")}
            </Button>
          )}
          {card && !editable && <Button onClick={() => done(summary, card)}>Send summary to chat</Button>}
        </div>
      }
    >
      <div className="sg-tools">
        <select
          aria-label="Review scope"
          value={scope}
          onChange={(e) => rescan(e.target.value as GalleryScope)}
        >
          {(["shoot", "edited", "shortlist", "stars"] as const).map((k) => (
            <option key={k} value={k}>
              {lightingScopes[k]}
            </option>
          ))}
        </select>
        {g && (
          <span>
            {resume && run === 0 ? "Snapshot · " : ""}
            {g.read} of {g.eligible} previews read
            {g.total > g.eligible ? " · " + (g.total - g.eligible) + " skipped" : ""}
          </span>
        )}
        {editable > 0 && fixTopic(section) && (
          <div className="sg-method">
          <select
            aria-label="Where to adjust light"
            value={faceOnly ? "face" : "whole"}
            onChange={(e) => setFaceOnly(e.target.value === "face")}
          >
            <option value="whole">Whole photo</option>
            <option value="face">Face only</option>
          </select>
          {shadowTopic(section) && <label
            className="sg-protect"
            title="Skip adjustments that risk losing bright detail in these previews"
          >
            <input type="checkbox" disabled={faceOnly} checked={faceOnly || protect} onChange={(e) => setProtect(e.target.checked)} />
            Protect highlights
          </label>}
          </div>
        )}
        {card && !!editable && (
          <Button size="sm" variant="ghost" onClick={() => done(summary, card)}>
            Send summary to chat
          </Button>
        )}
        {(g || error) && (
          <button aria-label="Check gallery again" title="Check gallery again" onClick={() => rescan()}>
            <RefreshCw size={15} />
          </button>
        )}
      </div>
      {error ? (
        <div className="sg-empty" role="alert">
          {error}
          <Button onClick={() => rescan()}>Try again</Button>
        </div>
      ) : !g || !groups ? (
        <div className="sg-empty" role="status">
          <strong>{progress.label}</strong>
          <progress value={progress.value} max="1" />
          <span>Looking for uneven light on faces and changes between similar frames.</span>
        </div>
      ) : (
        <>
          <div className="sg-tabs" role="group" aria-label="Review groups">
            {(Object.keys(sections) as Section[]).map(
              (k) =>
                (groups[k].length > 0 || k === "attention" || section === k) && (
                  <button key={k} aria-pressed={section === k} onClick={() => first(k)}>
                    {sections[k]} <span>{groups[k].length}</span>
                  </button>
                ),
            )}
            {grouped && (grouped.highlights.length > 0 || section in topics) && (
              <select
                aria-label="Filter by lighting issue"
                value={section in topics ? section : ""}
                onChange={(e) => first((e.target.value || "attention") as View)}
              >
                <option value="">All issues</option>
                {grouped.highlights.map((item) => (
                  <option key={item.topic} value={item.topic}>
                    {topics[item.topic]} · {item.count}
                  </option>
                ))}
                {section in topics && !list.length && (
                  <option value={section}>{topics[section as Topic]} · 0</option>
                )}
              </select>
            )}
          </div>
          {!current || !row ? (
            <div className="sg-empty" role="status">
              <strong>
                {!g.eligible
                  ? "No eligible photos in this group"
                  : section === "attention" && groups.consistency.length
                    ? "Open Consistency to compare nearby edits"
                  : section !== "attention"
                    ? "No photos in this group"
                    : "No lighting concerns flagged"}
              </strong>
              <span>
                {g.eligible
                  ? "Only measured faces and closely matched frames could be checked. Give the gallery a final look."
                  : "Choose another group above."}
              </span>
            </div>
          ) : (
            <div className="sg-layout">
              <div className="sg-list" aria-label="Photos to inspect" role="group">
                {list.map((item) => {
                  const { face, near, title } = notes(g, item, section, name(item.id))
                  return (
                    <button
                      key={item.id}
                      ref={item.id === row.id ? selected : undefined}
                      aria-pressed={item.id === row.id}
                      onClick={() => select(item.id)}
                    >
                      <Picture src={source(item.id)} label="" small />
                      <span>
                        <strong>{title}</strong>
                        <small>
                          {name(item.id)}
                          {face && near ? " · 2 checks" : ""}
                        </small>
                      </span>
                      {face?.kept ? <Check size={15} /> : <ChevronRight size={14} />}
                    </button>
                  )
                })}
              </div>
              <section className="sg-feature" aria-label="Selected photo">
                <div className="sg-stage">
                  {row.comparison && <Picture src={source(row.comparison.references[0])} label={name(row.comparison.references[0])} />}
                  <Picture key={row.id} src={source(row.id)} label={name(row.id)} />
                  {row.comparison && <Picture src={source(row.comparison.references[1])} label={name(row.comparison.references[1])} />}
                  {current.near &&
                    !current.face &&
                    current.near.frames
                      .slice(1, 2)
                      .map((f) => <Picture key={f.id} src={source(f.id)} label={name(f.id)} />)}
                </div>
                <div aria-live="polite" aria-atomic="true">
                  <div className="sg-meta">
                    <strong>
                      {name(row.id)}
                      {current.near && !current.face ? "  ·  " + name(current.near.frames[1].id) : ""}
                    </strong>
                    <span>
                      {g.unedited.includes(row.id) ? "Camera preview" : "Studio edit"} · {position + 1} of{" "}
                      {list.length}
                    </span>
                  </div>
                  <p>
                    {current.detail} {current.face && !current.face.kept && current.comparison}
                  </p>
                </div>
                <div className="sg-actions">
                  {row.face !== undefined && (
                    <Button size="sm" onClick={() => open({ part: "faces", index: row.face! })}>
                      <ScanFace size={15} />
                      Inspect face
                    </Button>
                  )}
                  {row.nearby !== undefined && !current.face?.kept && (
                    <Button size="sm" onClick={() => open({ part: "nearby", index: row.nearby! })}>
                      <Columns2 size={15} />
                      Compare frames
                    </Button>
                  )}
                  {catalog.has(row.id) && (
                    <Button size="sm" variant="ghost" onClick={() => attach(row.id)}>
                      Open in chat
                      <ArrowRight size={14} />
                    </Button>
                  )}
                </div>
              </section>
            </div>
          )}
        </>
      )}
    </Modal>
  )
}

export function GalleryFindings({ card, open }: { card: GalleryCard; open: (view: View) => void }) {
  return (
    <div className="sg-findings" role="group" aria-label="Gallery findings">
      {card.highlights.map(({ topic, count, example }) => (
        <button key={topic} onClick={() => open(topic)}>
          <Picture
            src={"/engine/studio/" + card.sid + "/gallery/" + card.job + "/" + example}
            label=""
            small
          />
          <span>{topics[topic]}</span>
          <b>{count}</b>
          <ChevronRight size={14} />
        </button>
      ))}
      <button onClick={() => open("attention")}>
        Reopen gallery review <ArrowRight size={14} />
      </button>
    </div>
  )
}
