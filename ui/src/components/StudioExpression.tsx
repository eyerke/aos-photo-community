import { useEffect, useState } from "react"
import { Modal } from "./ui/dialog.tsx"
import { Button } from "./ui/button.tsx"
import { Detail, type FaceBox } from "../edit/FaceCompare.tsx"
import { previewUrl, type Frame } from "../lib/api.ts"
import { post } from "../lib/studioTools.ts"

type Person = { key: string; box: FaceBox; choices: { id: string; filename: string; box: FaceBox }[] }
type Proof = { token: string; before: string; after: string }
type Saved = { ok: boolean; patch_id: string; proof: string; message: string }

export function StudioExpression({
  sid,
  frame,
  close,
  saved,
}: {
  sid: string
  frame: Frame
  close: () => void
  saved: (result: Saved) => void
}) {
  const route = sid + "/expression"
  const [people, list] = useState<Person[]>()
  const [person, choose] = useState(0)
  const [index, change] = useState(0)
  const [error, fail] = useState("")
  const [proof, preview] = useState<Proof>()
  const [busy, work] = useState("")
  const [seen, setSeen] = useState(0)
  const [attempt, retry] = useState(0)
  const current = people?.[person]
  const source = current?.choices[index]
  useEffect(() => {
    let alive = true
    post<{ people: Person[] }>(route, { action: "choices", frame: frame.id })
      .then((data) => {
        if (alive) list(data.people)
      })
      .catch((e) => {
        if (alive) fail(e.message)
      })
    return () => {
      alive = false
    }
  }, [route, frame.id, attempt])
  function reset() {
    preview(undefined)
    setSeen(0)
    fail("")
  }
  async function review() {
    if (!current || !source || busy || seen !== 3) return
    fail("")
    work(proof ? "Saving a separate copy…" : "Checking the blend…")
    try {
      if (!proof) {
        const next = await post<Proof>(route, {
          action: "preview",
          frame: frame.id,
          source: source.id,
          person: current.key,
        })
        setSeen(0)
        preview(next)
      } else {
        const result = await post<Saved>(route, {
          action: "apply",
          frame: frame.id,
          token: proof.token,
          confirm: true,
        })
        if (!result.ok) throw Error(result.message)
        saved(result)
      }
    } catch (e) {
      if (proof) reset()
      fail(e instanceof Error ? e.message : "Try another photo.")
    } finally {
      work("")
    }
  }
  return (
    <Modal
      open
      wide
      focusTitle
      title={proof ? "Check the expression" : "Choose an expression"}
      onOpenChange={(open) => {
        if (!open && !busy) close()
      }}
      footer={
        <div className="repair-actions">
          {proof && (
            <Button disabled={!!busy} variant="ghost" onClick={reset}>
              Change source
            </Button>
          )}
          <Button onClick={close} disabled={!!busy}>
            {current ? "Cancel" : "Close"}
          </Button>
          {source && (
            <Button variant="primary" disabled={!!busy || seen !== 3} onClick={() => void review()}>
              {proof ? "Save repaired copy" : "Preview swap"}
            </Button>
          )}
        </div>
      }
    >
      {!people && !error && <p role="status">Checking nearby frames…</p>}
      {people?.length === 0 && (
        <p role="status">
          No close match in this burst. Try a frame with the same person looking in the same direction and
          both eyes visible.
        </p>
      )}
      {current && source && (
        <section className="group-repair">
          <div className="repair-intro">
            {people && people.length > 1 && (
              <label>
                Person{" "}
                <select
                  disabled={!!busy || !!proof}
                  aria-label="Person from left"
                  value={person}
                  onChange={(e) => {
                    reset()
                    choose(+e.target.value)
                    change(0)
                  }}
                >
                  {people.map((p, i) => (
                    <option value={i} key={p.key}>
                      {i + 1} from left
                    </option>
                  ))}
                </select>
              </label>
            )}
            <span>
              {proof
                ? "Look closely at the eyes, smile and edges before saving."
                : "Check that both photos show the same person."}
            </span>
          </div>
          <div className="face-pair" key={person + "-" + index + "-" + (proof?.token || attempt)}>
            {(["before", "after"] as const).map((part, i) => {
              const label = i ? (proof ? "Result" : "Source") : "Original"
              const loaded = () => setSeen((bits) => bits | (1 << i))
              const missing = () => fail("Both previews are needed. Check the originals and try again.")
              return proof ? (
                <figure key={part}>
                  <img
                    alt={label + " expression"}
                    style={{
                      position: "static",
                      visibility: "visible",
                      width: "100%",
                      height: "100%",
                      objectFit: "contain",
                      minHeight: 0,
                    }}
                    src={"data:image/jpeg;base64," + proof[part]}
                    onLoad={loaded}
                    onError={missing}
                  />
                  <figcaption>{label}</figcaption>
                </figure>
              ) : (
                <Detail
                  key={part}
                  label={label}
                  box={i ? source.box : current.box}
                  src={previewUrl(i ? source.id : frame.id, "screen", attempt)}
                  loaded={loaded}
                  unavailable={missing}
                />
              )
            })}
          </div>
          <div className="repair-captions">
            <span>{frame.filename}</span>
            <span>{source.filename}</span>
          </div>
          {!proof && current.choices.length > 1 && (
            <div className="repair-pager">
              <Button
                disabled={!index || !!busy}
                onClick={() => {
                  reset()
                  change(index - 1)
                }}
              >
                Previous
              </Button>
              <span aria-live="polite">
                {index + 1} of {current.choices.length}
              </span>
              <Button
                disabled={index + 1 === current.choices.length || !!busy}
                onClick={() => {
                  reset()
                  change(index + 1)
                }}
              >
                Next
              </Button>
            </div>
          )}
          <p className="repair-footnote">
            Uses the other frame’s face before color edits. Saved locally as a separate TIFF. You can undo
            this in Studio. Lightroom XMPs won’t include it.
          </p>
        </section>
      )}
      {busy && <p role="status">{busy}</p>}
      {error && (
        <div className="repair-retry" role="alert">
          {error}
          <Button
            size="sm"
            onClick={() => {
              reset()
              list(undefined)
              choose(0)
              change(0)
              retry(attempt + 1)
            }}
          >
            Reload
          </Button>
        </div>
      )}
    </Modal>
  )
}
