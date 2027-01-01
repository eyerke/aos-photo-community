import { useEffect, useState } from "react"
import { Check, Plus } from "lucide-react"
import { post, preference, type Plan, type Frame } from "../lib/studioTools.ts"
import "../styles/studio-profiles.css"

type Look = { id: string; name: string; version: number; source: string; created: number }
type Draft = { token: string; changes?: Record<string, number>; source: string; color: boolean }
export type ProfileCard = { plan: Plan; frame?: Frame; proof?: string; reference?: Plan }
function tag(item: Look) {
  return item.name + " · v" + item.version
}
function key(name: string) {
  return name.normalize("NFKC").trim().replace(/\s+/g, " ").toLowerCase()
}
function errorText(error: unknown) {
  return error instanceof Error ? error.message : "Reopen your profiles to try again."
}

export function StudioProfiles({
  sid,
  card,
  active,
  send,
  locked,
}: {
  sid: string
  card: ProfileCard
  active?: Frame
  send: (text: string, plan: Plan) => void
  locked: boolean
}) {
  const { plan, frame, reference, proof } = card
  const route = sid + "/profiles"
  const requested = plan.name || ""
  const [items, setItems] = useState<Look[]>()
  const [name, rename] = useState(requested)
  const [selected, select] = useState("")
  const [create, creating] = useState(plan.mode === "create")
  const [saved, mark] = useState(false)
  const [draft, setDraft] = useState<Draft>()
  const [pending, setPending] = useState(false)
  const [error, fail] = useState("")
  const [strength, amount] = useState(plan.strength ?? 100)
  const [scope, setScope] = useState(plan.scope || "frame")
  const single = scope === "frame"
  const anchor = plan.id ? frame : active
  const batchName = plan.section
    ? plan.section + " photos"
    : plan.group
      ? plan.group.length + " proposed photos"
      : "Chosen photos"
  const canUsePhoto = !!frame?.edited && !frame.misfire && frame.pick !== -1
  const [source, choose] = useState(proof ? "change" : reference ? "reference" : "photo")
  const available = source !== "photo" || canUsePhoto
  const item = items?.find((p) => p.id === selected)
  const prior = items?.find((p) => key(p.name) === key(name))
  const busy = pending || locked
  useEffect(() => {
    let current = true
    post<{ items: Look[] }>(route, { action: "list" })
      .then(({ items }) => {
        if (!current) return
        setItems(items)
        const match = items.find((p) => key(p.name) === key(requested))
        select((match || (!requested ? items[0] : undefined))?.id || "")
        if (!items.length) creating(true)
      })
      .catch((e) => {
        if (current) fail(errorText(e))
      })
    return () => {
      current = false
    }
  }, [route, requested])
  useEffect(() => {
    if (!create || !available) return
    let current = true
    const ref = source === "reference" ? { image: reference?.image, referenceId: reference?.referenceId } : {}
    post<Draft>(route, { action: "draft", source, frame: frame?.id, proof, ...ref })
      .then((d) => {
        if (current) setDraft(d)
      })
      .catch((e) => {
        if (current) fail(errorText(e))
      })
    return () => {
      current = false
    }
  }, [route, create, source, proof, reference, frame?.id, available])
  function reset(next: boolean) {
    creating(next)
    mark(false)
    fail("")
    setDraft(undefined)
    if (next) rename("")
    else if (!item && items?.length) select(items[0].id)
  }
  async function save() {
    if (!draft || !items || busy || !name.trim()) return
    setPending(true)
    fail("")
    try {
      const made = await post<Look>(route, {
        action: "save",
        name,
        version: prior?.version || 0,
        token: draft.token,
        confirm: true,
      })
      setItems([made, ...items])
      select(made.id)
      creating(false)
      mark(true)
      amount(100)
    } catch (e) {
      fail(errorText(e))
    } finally {
      setPending(false)
    }
  }
  return (
    <section className="sy-profiles" aria-label="Studio profiles">
      {create ? (
        <>
          <label>
            Profile name
            <input
              value={name}
              disabled={busy}
              onChange={(e) => rename(e.target.value)}
              maxLength={48}
              placeholder="Name this look"
              autoComplete="off"
            />
          </label>
          <div className="sy-sources" role="group" aria-label="Build from">
            {(
              [
                ["change", "This adjustment", proof],
                ["reference", "Reference", reference],
                ["photo", "Edited photo", canUsePhoto],
              ] as const
            ).map(([id, label, ok]) =>
              ok ? (
                <button
                  key={id}
                  aria-pressed={source === id}
                  disabled={busy}
                  onClick={() => {
                    if (id !== source) {
                      choose(id)
                      fail("")
                      setDraft(undefined)
                    }
                  }}
                >
                  {label}
                </button>
              ) : null,
            )}
          </div>
          {!available ? (
            <small>Choose an edited photo or attach a reference, then ask me to make a profile.</small>
          ) : (
            <small aria-live="polite">
              {source !== "reference" && frame && <strong>{frame.filename} · </strong>}
              {draft?.changes
                ? Object.entries(draft.changes)
                    .map(([k, v]) => preference(k, v))
                    .join(" · ") + (draft.color ? " · Color mix and finish" : "")
                : "Adapts light and color to each photo."}
            </small>
          )}
          {prior && <small>Version {prior.version} stays available.</small>}
          <div className="sy-choices">
            <button
              className="sy-primary"
              disabled={busy || !items || !draft || !name.trim()}
              onClick={() => void save()}
            >
              {prior ? "Save as v" + (prior.version + 1) : "Save profile"}
            </button>
            {!!items?.length && (
              <button disabled={busy} onClick={() => reset(false)}>
                Saved profiles
              </button>
            )}
          </div>
          <small>Only settings are saved on this Mac. No training.</small>
        </>
      ) : items ? (
        <>
          {saved && (
            <strong role="status">
              <Check /> Saved {item?.name} on this Mac
            </strong>
          )}
          {!item && requested && <small>I couldn’t find “{requested}”. Choose a saved version.</small>}
          <label>
            Profile
            <select
              value={selected}
              disabled={busy}
              onChange={(e) => {
                select(e.target.value)
                mark(false)
              }}
            >
              {!item && <option value="">Choose a profile</option>}
              {items.map((p) => (
                <option key={p.id} value={p.id}>
                  {tag(p)}
                </option>
              ))}
            </select>
          </label>
          {item && (
            <small>
              {item.source} ·{" "}
              {new Date(item.created * 1000).toLocaleDateString(undefined, {
                month: "short",
                day: "numeric",
                year: "numeric",
              })}
            </small>
          )}
          <label>
            Photos
            <select
              value={scope}
              disabled={busy || !!plan.id || !!plan.section}
              onChange={(e) => setScope(e.target.value)}
            >
              {scope === "group" ? (
                <option value="group">{batchName}</option>
              ) : (
                <>
                  <option value="frame">{anchor?.filename || "This photo"}</option>
                  <option value="story">Current story</option>
                  <option value="shortlist">Flagged photos</option>
                  <option value="stars">Five stars</option>
                  <option value="shoot">Whole shoot</option>
                </>
              )}
            </select>
          </label>
          <label className="sy-amount">
            Strength
            <input
              type="range"
              min={(plan.strength ?? 100) % 5 ? 1 : 5}
              max={100}
              step={(plan.strength ?? 100) % 5 ? 1 : 5}
              disabled={busy}
              value={strength}
              onChange={(e) => amount(Number(e.target.value))}
            />
            <output>{strength}%</output>
          </label>
          <small>
            {single
              ? anchor
                ? "Compare before you apply."
                : "Choose a photo from this shoot to preview."
              : "You can leave photos out and compare the look first."}
            {plan.afterExport && " Review the export separately."}
          </small>
          <div className="sy-choices">
            <button
              className="sy-primary"
              disabled={busy || !item || (single && !anchor)}
              onClick={() =>
                item &&
                send("Preview " + tag(item), {
                  intent: "adjust",
                  control: "profile",
                  profileId: item.id,
                  name: tag(item),
                  strength,
                  scope,
                  section: plan.section,
                  group: plan.group,
                  profileSet: !single,
                  target: single ? anchor?.id : undefined,
                  afterExport: plan.afterExport,
                  id: plan.id,
                })
              }
            >
              {single ? "Preview profile" : "Review photos"}
            </button>
            <button disabled={busy} onClick={() => reset(true)}>
              <Plus />
              New profile
            </button>
          </div>
        </>
      ) : (
        !error && <small>Loading profiles…</small>
      )}
      {error && <small role="alert">{error}</small>}
    </section>
  )
}
