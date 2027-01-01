import { useState, useMemo, useEffect } from "react"
import { ArrowLeft, ArrowRight, ArrowLeftRight } from "lucide-react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { api, previewUrl } from "../lib/api.ts"
import { post, type Frame } from "../lib/studioTools.ts"
import "../styles/studio-layout.css"

import type { Plan } from "../lib/studioTools.ts"
type Props = {
  initialPhotos?: string[]
  canvas?: Plan["canvas"]
  sid: string
  frames: Frame[]
  start?: string
  query: string
  close: () => void
}
type Review = { token: string; image: string; proxies: number; key: string }
const ratios = ["1:1", "4:5", "5:4", "3:2", "2:3", "4:3", "3:4", "5:7", "7:5", "9:16", "16:9"]
function aspect(ratio: string) {
  const [x, y] = ratio.split(":").map(Number)
  return x > 0 && y > 0 ? x / y : 0
}
function initial(query: string) {
  const px = query.match(/\b(\d{2,5})\s*(?:px\s*)?[x×]\s*(\d{2,5})/i)
  const ratio =
    query.match(/\b([1-9]\d?:[1-9]\d?)\b/)?.[1] || (/square/i.test(query) ? "1:1" : px ? "" : "4:5")
  const width = Number(px?.[1] || 1080)
  const height = Number(px?.[2] || Math.round(width / aspect(ratio)))
  return {
    width,
    height,
    ratio: Math.abs(width - height * aspect(ratio)) <= 1 ? ratio : "",
    style: /masonry|mosaic/i.test(query) ? "masonry" : "grid",
    fit: /\b(fill|crop to fit)\b/i.test(query) ? "fill" : "fit",
    border: +(
      query.match(/(\d+)\s*(?:px|pixel[s]?)?\s*(?:white |black )?borders?/i)?.[1] ??
      (/\bborders?\b/i.test(query) ? 32 : 0)
    ),
    gap: +(query.match(/(\d+)\s*(?:px|pixel[s]?)?\s*(?:gap|spacing)/i)?.[1] ?? 12),
    columns: +(query.match(/([1-8])\s*(?:cols?|columns?)\b/i)?.[1] ?? 2),
    background: /black/i.test(query) ? "#111111" : "#ffffff",
    format: /psd|photoshop/i.test(query) ? "psd" : /png/i.test(query) ? "png" : "jpg",
  }
}

export function StudioLayout({ initialPhotos, canvas, sid, frames, start, query, close }: Props) {
  const [{ ratio, ...spec }, setSpec] = useState(() => ({
    ...initial(query),
    ...(canvas ? { ...canvas, ratio: "" } : {}),
  }))
  const [ids, pick] = useState<string[]>(initialPhotos || (start ? [start] : []))
  const [filter, search] = useState("")
  const [proof, review] = useState<Review>()
  const [save, saving] = useState(false)
  const [saved, done] = useState("")
  const [error, fail] = useState("")
  const [attempt, retry] = useState(0)
  const url = sid + "/layout"
  const key = JSON.stringify({ ...spec, photos: ids })
  const valid = !!ids.length && proof?.key === key
  const byId = useMemo(() => new Map(frames.map((f) => [f.id, f])), [frames])
  const visible = frames.filter((f) => f.filename.toLowerCase().includes(filter.toLowerCase()))
  function set(delta: Partial<ReturnType<typeof initial>>) {
    setSpec((old) => ({ ...old, ...delta }))
  }
  function size(axis: string, n: number) {
    const rate = aspect(ratio)
    if (axis === "width") set({ width: n, ...(rate ? { height: Math.round(n / rate) } : {}) })
    else set({ height: n, ...(rate ? { width: Math.round(n * rate) } : {}) })
  }
  function move(at: number, by: number) {
    const copy = [...ids]
    copy.splice(at + by, 0, ...copy.splice(at, 1))
    pick(copy)
  }
  useEffect(() => {
    if (!ids.length) return
    let current = true
    const timer = setTimeout(() => {
      fail("")
      void post<Review>(url, { action: "preview", layout: JSON.parse(key) })
        .then((result) => {
          if (current) review({ ...result, key })
        })
        .catch((e) => {
          if (current) {
            review(undefined)
            fail(e.message)
          }
        })
    }, 250)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [url, key, ids.length, attempt])
  async function publish() {
    if (!valid || !proof || save || saved) return
    saving(true)
    try {
      const file = await post<{ filename: string }>(url, {
        action: "save",
        confirm: true,
        token: proof.token,
      })
      done(file.filename)
    } catch (e) {
      review(undefined)
      fail(e instanceof Error ? e.message : "Review the canvas again.")
    } finally {
      saving(false)
    }
  }
  const lock = save || !!saved
  const [page, go] = useState(0)
  return (
    <Modal
      open
      xl
      focusTitle
      title="Photo layout"
      onOpenChange={(v) => {
        if (!v && !save) close()
      }}
      footer={
        <div className="sy-sheet-footer">
          <small role="status">
            {save
              ? "Rendering your layout…"
              : saved ||
                (ids.length && !valid && !error
                  ? "Updating preview…"
                  : spec.width + " × " + spec.height + " px · " + ids.length + " of 16 photos")}
          </small>
          <Button disabled={save} onClick={close}>
            {saved ? "Done" : "Cancel"}
          </Button>
          {saved ? (
            <Button
              variant="primary"
              onClick={() => void api("/finish/reveal", { method: "POST" }).catch((e) => fail(e.message))}
            >
              Show in Finder
            </Button>
          ) : (
            <Button variant="primary" disabled={save || !valid || !!error} onClick={() => void publish()}>
              Save {spec.format.toUpperCase()}
            </Button>
          )}
        </div>
      }
    >
      <div className="sy-sheet">
        <div className="sy-board">
          <div className="sy-paper" aria-busy={!valid && !!ids.length && !error}>
            {proof && ids.length ? (
              <img alt="Layout preview" src={"data:image/jpeg;base64," + proof.image} />
            ) : (
              <p>{error && ids.length ? "Check the layout settings" : "Choose photos below to start."}</p>
            )}
          </div>
          {valid && !!proof?.proxies && (
            <small>
              {proof.proxies} unedited {proof.proxies === 1 ? "photo uses its" : "photos use their"} camera
              preview. Edit first for full detail.
            </small>
          )}
          <fieldset disabled={lock} className="sy-board-controls">
            <div className="sy-board-search">
              <input
                type="search"
                placeholder="Find by filename"
                aria-label="Find layout photos"
                value={filter}
                onChange={(e) => {
                  search(e.target.value)
                  go(0)
                }}
              />
              <Button size="sm" disabled={!page} aria-label="Previous photos" onClick={() => go(page - 1)}>
                <ArrowLeft size={14} />
              </Button>
              <small>
                {page + 1} / {Math.max(1, Math.ceil(visible.length / 24))}
              </small>
              <Button
                size="sm"
                aria-label="More photos"
                disabled={(page + 1) * 24 >= visible.length}
                onClick={() => go(page + 1)}
              >
                <ArrowRight size={14} />
              </Button>
            </div>
            <div className="sy-film">
              {visible.slice(page * 24, page * 24 + 24).map((f) => {
                const i = ids.indexOf(f.id)
                return (
                  <button
                    key={f.id}
                    aria-label={f.filename}
                    title={f.filename}
                    aria-pressed={i >= 0}
                    disabled={ids.length >= 16 && i < 0}
                    onClick={() => pick(i < 0 ? [...ids, f.id] : ids.filter((id) => id !== f.id))}
                  >
                    <img alt="" src={previewUrl(f.id)} />
                    {i >= 0 && <b>{i + 1}</b>}
                  </button>
                )
              })}
            </div>
          </fieldset>
        </div>
        <fieldset disabled={lock} className="sy-board-options">
          <div className="sy-board-choice">
            {["grid", "masonry"].map((style) => (
              <button key={style} aria-pressed={style === spec.style} onClick={() => set({ style })}>
                {style === "grid" ? "Grid" : "Masonry"}
              </button>
            ))}
          </div>
          <label>
            Aspect ratio
            <select
              value={ratio}
              onChange={(e) => {
                const r = e.target.value
                set({ ratio: r, ...(r ? { height: Math.round(spec.width / aspect(r)) } : {}) })
              }}
            >
              <option value="">Custom</option>
              {Array.from(new Set([...ratios, ...(ratio ? [ratio] : [])])).map((r) => (
                <option value={r} key={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>
          <div className="sy-dims">
            <label>
              Width{" "}
              <input
                type="number"
                min={64}
                max={12000}
                value={spec.width || ""}
                onChange={(e) => size("width", +e.target.value)}
              />
            </label>
            <button
              aria-label="Swap width and height"
              onClick={() =>
                set({ width: spec.height, height: spec.width, ratio: ratio.split(":").reverse().join(":") })
              }
            >
              <ArrowLeftRight size={15} />
            </button>
            <label>
              Height{" "}
              <input
                type="number"
                min={64}
                max={12000}
                value={spec.height || ""}
                onChange={(e) => size("height", +e.target.value)}
              />
            </label>
          </div>
          <label>
            Framing
            <select value={spec.fit} onChange={(e) => set({ fit: e.target.value })}>
              <option value="fit">Fit entire photo</option>
              <option value="fill">Fill and crop</option>
            </select>
          </label>
          {ids.length > 1 && (
            <label>
              Columns
              <input
                type="number"
                min={1}
                max={8}
                value={spec.columns || ""}
                onChange={(e) => set({ columns: +e.target.value })}
              />
            </label>
          )}
          <label>
            Border (px)
            <input
              type="number"
              min={0}
              max={2000}
              value={spec.border}
              onChange={(e) => set({ border: +e.target.value })}
            />
          </label>
          {ids.length > 1 && (
            <label>
              Gap (px)
              <input
                type="number"
                min={0}
                max={1000}
                value={spec.gap}
                onChange={(e) => set({ gap: +e.target.value })}
              />
            </label>
          )}
          <label>
            Paper
            <input
              type="color"
              value={spec.background}
              onChange={(e) => set({ background: e.target.value })}
            />
          </label>
          <label>
            Save as
            <select value={spec.format} onChange={(e) => set({ format: e.target.value })}>
              <option value="jpg">JPEG</option>
              <option value="png">PNG</option>
              <option value="psd">Layered PSD</option>
            </select>
          </label>
          {ids.length > 1 && (
            <ol aria-label="Photo order">
              {ids.map((id, i) => (
                <li key={id}>
                  <span>
                    {i + 1} · {byId.get(id)?.filename}
                  </span>
                  <button
                    disabled={!i}
                    onClick={() => move(i, -1)}
                    aria-label={"Move photo " + (i + 1) + " earlier"}
                  >
                    ↑
                  </button>
                  <button
                    disabled={i === ids.length - 1}
                    onClick={() => move(i, 1)}
                    aria-label={"Move photo " + (i + 1) + " later"}
                  >
                    ↓
                  </button>
                </li>
              ))}
            </ol>
          )}
        </fieldset>
      </div>
      {error && ids.length > 0 && (
        <div role="alert">
          {error}{" "}
          <Button size="sm" onClick={() => retry(attempt + 1)}>
            Try again
          </Button>
        </div>
      )}
    </Modal>
  )
}
