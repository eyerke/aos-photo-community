import { useEffect, useRef, useState } from "react"
import { ArrowRight, LoaderCircle } from "lucide-react"
import { post } from "../lib/studioTools.ts"
import { lightSummary, type LightReading } from "../lib/studioColor.ts"
import type { BalanceReceipt } from "./StudioColorProof.tsx"
import type { BalanceProps } from "./StudioBalance.tsx"
import { ProofImage, type DetailPoint } from "./ProofImage.tsx"
import { useHoldForCurrent } from "./useHoldForCurrent.ts"
import { Button } from "./ui/button.tsx"
import { Modal } from "./ui/dialog.tsx"
import "../styles/studio-xmp-proof.css"

type Source = { image: string; plan: string; version: string }
type Area = { studio: string; adobe: string; before: number; after: number }
type Proof = {
  adobe: string
  areas: Area[]
  lightKey?: string
  light?: LightReading & { detected: number | null; trimmed: boolean; measurementOnly?: boolean }
}

type Match = Proof & {
  frame: string
  ticket: string
  colorBefore: number
  colorAfter: number
  curve: number[]
  mix?: [string, number, number] | null
}

const image = (data: string) => "data:image/jpeg;base64," + data
const failure = (e: unknown) => e instanceof Error ? e.message : "Reopen the photo to compare it."

async function decode(data: string) {
  const im = new Image()
  im.src = image(data)
  try {
    await im.decode()
  } catch {
    throw Error("The preview didn’t load. Reopen this photo to compare it.")
  }
}

function brightness(value: number) {
  if (value === 0) return "No median brightness shift"
  return Math.abs(value) + (Math.abs(value) === 1 ? " level" : " levels") + (value > 0 ? " brighter" : " darker")
}

function visualShift(value: number) {
  if (Math.abs(value) < 7) return "Check the light in Camera Raw"
  return value < 0 ? "Camera Raw looks darker" : "Camera Raw looks brighter"
}

async function checkImages(data: Proof) {
  await Promise.all([data.adobe, ...data.areas.flatMap(item => [item.studio, item.adobe])].map(decode))
}

function Comparison({ source, result, original, match }: {
  source: Source; result: Proof; original: Proof; match?: Match
}) {
  const [selected, selectArea] = useState(-1)
  const [point, inspect] = useState<DetailPoint>()
  function select(index: number) {
    inspect(undefined)
    selectArea(index)
  }
  const { hold, peek } = useHoldForCurrent()
  const { light, areas } = result
  const face = areas[selected]
  const before = face?.studio ?? source.image
  const after = face?.adobe ?? result.adobe
  const count = areas.length
  return (
    <>
      <div className="xmp-views">
        <figure>
          <ProofImage alt="Studio edit" src={image(before)} point={point} inspect={inspect} />
          <figcaption>Studio</figcaption>
        </figure>
        <figure>
          <ProofImage alt={peek ? "Studio edit" : "Planned XMP in Camera Raw"} src={image(peek ? before : after)}
            point={point} inspect={inspect} />
          <figcaption>{peek ? "Studio" : match ? "Camera Raw · Closer match" : "Camera Raw"}</figcaption>
        </figure>
      </div>
      <div className="xmp-inspect">
        <div aria-live="polite">
          {light ? (
            <>
              {light.measurementOnly ? (
                <strong>{face && "Face " + (selected + 1) + " · "}
                  {visualShift(face ? face.after - face.before : light.shift)}</strong>
              ) : (
                <>
                  <strong>{face ? "Face " + (selected + 1) + " · " + brightness(face.after - face.before)
                    : lightSummary(light) || "Check the light across the photo."}</strong>
                  <p>{face ? "Studio " + face.before + " · Camera Raw " + face.after : brightness(light.shift) + " overall"}
                    {match && original.light && !face && " · Median difference " + original.light.gap + " → " + light.gap}</p>
                </>
              )}
              {match && match.colorAfter > match.colorBefore && (
                <p>Brightness is closer. Midtone color moved a little further from Studio.</p>
              )}
              {light.measurementOnly && <p>Approximate alignment. Zoom in to check the details.</p>}
              {!count && !light.measurementOnly && <p>No faces measured. Zoom in to check people.</p>}
              {count > 0 && light.detected !== count && <p>Only {count} of {light.detected} detected areas measured.</p>}
            </>
          ) : (
            <>
              <strong>Check the framing</strong>
              <p>The views don’t align closely enough to measure.</p>
            </>
          )}
        </div>
        {!!count && (
          <div role="group" aria-label="Compare details" className="xmp-choices">
            <button aria-pressed={!face} onClick={() => select(-1)}>Whole photo</button>
            {areas.map((item, index) => (
              <button key={index} aria-label={"Face " + (index + 1)} aria-pressed={selected === index}
                onClick={() => select(index)}>
                <img alt="" draggable={false} src={image(item.studio)} />
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="xmp-tips">
        <button {...hold}>Hold to compare</button>
        <span>{point ? "Drag to pan · Click to fit" : "Click either photo to zoom"}</span>
      </div>
      <details className="xmp-about">
        <summary>How to read this comparison</summary>
        <p>Camera Raw rendered this XMP on a temporary copy. Settings in a Lightroom catalog can change the result.</p>
        {light?.measurementOnly && (
          <>
            <p>Studio matched details across both photos, but the overall alignment was uncertain. Use these readings as estimates.</p>
            <p>{face ? "Face " + (selected + 1) + " · " + brightness(face.after - face.before) : brightness(light.shift) + " overall"}</p>
          </>
        )}
        {light && <p>Median absolute brightness difference {light.gap} on a scale of 0–255.</p>}
        {match && (
          <p>Editable point curve offsets {match.curve.join(", ")}.{" "}
            {match.mix && match.mix[0] + " hue " + match.mix[1] + ", saturation " + match.mix[2] + ". "}
            Midtone color difference {match.colorBefore} → {match.colorAfter} in Lab a/b. Lower is closer to Studio.</p>
        )}
        {light && (
          <p>
            Brightness compares Camera Raw to Studio{light.trimmed ? " over the shared frame" : ""}.
            The overall shift shows direction. The median absolute difference also counts changes in opposite directions.
            Face readings compare the middle of each detected area. Check the thumbnails for missed faces or false detections.{" "}
            {light.detected === null ? "Detection was unavailable." : count + " of " + light.detected + " detected areas measured."}
          </p>
        )}
      </details>
    </>
  )
}

export function StudioXmpProof({ request, close, applied }: BalanceProps) {
  const { sid, frame, filename, version, review } = request
  const endpoint = sid + "/balance"
  const [source, load] = useState<Source>()
  const [result, show] = useState<Proof>()
  const [busy, work] = useState(false)
  const [match, propose] = useState<Match>()
  const [useMatch, choose] = useState(false)
  const [held, explain] = useState("")
  const [saving, save] = useState(false)
  const [stale, invalidate] = useState(false)
  const [error, warn] = useState("")
  const [share, allow] = useState(false)
  const rendering = useRef(false)
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    let active = true
    const task = requestAnimationFrame(async () => {
      try {
        const data = await post<Source>(endpoint, { action: "openXmp", frame })
        if (!data.plan || !data.version || (version && data.version !== version))
          throw Error("The planned edit changed. Ask for a new comparison.")
        await decode(data.image)
        if (active) load(data)
      } catch (e) {
        if (active) warn(failure(e))
      }
    })
    return () => {
      mounted.current = false
      active = false
      cancelAnimationFrame(task)
    }
  }, [endpoint, frame, version])

  async function compare() {
    if (!source || rendering.current) return
    rendering.current = true
    work(true)
    warn("")
    try {
      const data = await post<Proof>(endpoint, {
        action: "compareXmp", frame, version: source.version, plan: source.plan,
        confirm: true, review: share ? review : undefined,
      })
      if (!mounted.current) return
      await checkImages(data)
      if (mounted.current) show(data)
    } catch (e) {
      if (mounted.current) warn(failure(e))
    } finally {
      rendering.current = false
      if (mounted.current) work(false)
    }
  }
  async function adjust() {
    if (!source || !result?.lightKey || result.light?.measurementOnly || rendering.current || stale || held) return
    const writing = !!match && useMatch
    rendering.current = true
    work(true)
    save(writing)
    warn("")
    const params = { frame, version: source.version, confirm: true }
    try {
      if (match && writing) {
        const receipt = await post<BalanceReceipt>(endpoint, { ...params, action: "useBalancedLight", ticket: match.ticket })
        if (mounted.current) applied(receipt)
        return
      }
      const data = await post<Match | { frame: string; unavailable: string }>(endpoint, {
        ...params, action: "matchXmpLight", key: result.lightKey,
      })
      if (!mounted.current) return
      if (data.frame !== frame) throw Error("The comparison changed. Reopen the photo.")
      if ("unavailable" in data) {
        explain(data.unavailable || "I couldn’t verify a closer match.")
        return
      }
      if (!data.ticket || !data.light || data.light.measurementOnly || !result.light || !Number.isFinite(data.light.gap) || !Number.isFinite(data.light.shift) ||
        !(data.light.gap < result.light.gap) || !Number.isFinite(data.colorBefore) || !Number.isFinite(data.colorAfter) ||
        !Array.isArray(data.curve) || data.curve.length !== 9 || !data.curve.every(Number.isInteger) ||
        data.light.detected !== result.light.detected || data.areas.length !== result.areas.length || data.areas.some((area, i) => {
          const before = result.areas[i]
          return area.before !== before.before || !Number.isFinite(area.after) ||
            Math.abs(area.after - area.before) > Math.abs(before.after - before.before)
        })) throw Error("I couldn’t verify a closer match for this photo.")
      await checkImages(data)
      if (mounted.current) {
        propose(data)
        choose(true)
      }
    } catch (e) {
      if (mounted.current) {
        warn(failure(e) + (writing ? " Check the catalog before trying again." : ""))
        invalidate(true)
      }
    } finally {
      rendering.current = false
      if (mounted.current) {
        work(false)
        save(false)
      }
    }
  }

  const selected = match && useMatch ? match : undefined
  const offer = result?.lightKey && !result.light?.measurementOnly && !held && !stale && (!match || selected)
  return (
    <Modal open xl={!!result} wide focusTitle title="Lightroom preview" testId="studio-xmp-proof"
      onKeyDown={e => e.stopPropagation()}
      onOpenChange={open => { if (!open && !saving) close() }}
      footer={
        <div className="xmp-actions">
          <span role="status">{saving ? "Saving the Lightroom choice…" : busy ? "Photoshop can finish after you close this."
            : stale ? "Review this photo again before handoff." : selected ? "Only the Lightroom settings will change. No files written." : "Your edit and files stay unchanged."}</span>
          <Button onClick={close} disabled={saving}>{match && !stale ? "Keep current" : result ? "Done" : "Close"}</Button>
          {offer && <Button variant={selected ? "primary" : "outline"} onClick={adjust} disabled={busy}>
            {busy && <LoaderCircle className="animate-spin" size={14} />}
            {selected ? "Use for Lightroom" : busy ? "Checking light…" : "Try matching light in Photoshop"}
          </Button>}
          {source && !result && (
            <Button variant="primary" onClick={compare} disabled={busy}>
              {busy ? <><LoaderCircle className="animate-spin" size={14} /> Rendering…</>
                : <>{error ? "Try again" : "Compare in Photoshop"} <ArrowRight size={14} /></>}
            </Button>
          )}
        </div>
      }>
      <div className="xmp-header">
        <p className="xmp-filename" title={filename}>{filename}</p>
        {match && <div role="group" aria-label="Compare Lightroom settings">
          <button aria-pressed={!useMatch} disabled={saving} onClick={() => choose(false)}>Current XMP</button>
          <button aria-pressed={useMatch} disabled={saving} onClick={() => choose(true)}>Closer match</button>
        </div>}
      </div>
      {held && <p role="status">{held}</p>}
      {error && <p role="alert">{error}</p>}
      {source ? result ? <Comparison source={source} result={selected ?? result} original={result} match={selected} /> : (
        <div className="xmp-start">
          <img draggable={false} alt="Studio edit" src={image(source.image)} />
          <p role="status">{busy ? "Rendering the planned XMP in Camera Raw…" :
            "Open Photoshop with no documents. Studio will render one temporary RAW copy on this Mac so you can check the XMP before handoff."}</p>
          {review && <label><input type="checkbox" checked={share} disabled={busy}
            onChange={e => allow(e.target.checked)} /> Share color and brightness readings, including face brightness, with the requesting agent</label>}
        </div>
      ) : !error && <p role="status">Opening the edit…</p>}
    </Modal>
  )
}
