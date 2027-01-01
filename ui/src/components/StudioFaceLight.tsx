import { useState } from "react"
import { faceSetting, faceNote, type FaceCue, type FaceView, type FaceTrial } from "../lib/studioLighting.ts"

const image = (jpeg: string) => "data:image/jpeg;base64," + jpeg
const labels = { edit: "Catalog edit", camera: "Camera preview", story: "Saved proof" }
const observations = {
  manual: "A face adjustment was requested",
  backlight: "The face is in shade against brighter surroundings",
  black: "Deep shadows may hide detail here",
  white: "Bright light may hide detail here",
  red: "Check the reds in this face area",
}
const descriptions = {
  manual: "Check the face and nearby details before applying.",
  backlight: "If you’re going for a silhouette, keep it. Otherwise, check the light on the face.",
  black: "Check whether you can see the expression. Deep shadows can be intentional.",
  white: "Look for texture on the brightest parts of the face before changing anything.",
  red: "Strong colored light can be intentional. Check the face before pulling back highlights.",
}

export function StudioFaceLight({
  cue,
  view,
  trial,
  visible,
  show,
  swapTrial,
  redirect,
  related,
  single,
  readOnly,
}: {
  cue: FaceCue
  view: FaceView
  trial?: FaceTrial
  swapTrial?: () => void
  redirect?: () => void
  related?: { count: number; open: () => void; busy: boolean }
  single?: boolean
  visible: boolean
  show: (value: boolean) => void
  readOnly: boolean
}) {
  const [mark, markArea] = useState(false)
  const shown = visible && trial
  const area = view.area
  const name = cue.faces > 1 ? "Face " + (cue.position + 1) + " of " + cue.faces : "Face detail"
  const note =
    cue.kept || single
      ? ""
      : !cue.editable
        ? cue.source === "story"
          ? "Saved proofs are read-only."
          : cue.source === "camera"
            ? "Run a first edit to try changes."
            : "This edit is protected."
        : readOnly
          ? "Finish the pending edit before trying another."
          : ""
  const evidence =
    cue.reason === "backlight"
      ? "The brighter parts of this area measure " +
        cue.reading.upper +
        " against " +
        cue.surround +
        " in the surroundings."
      : cue.reading[cue.reason === "white" ? "bright" : cue.reason === "red" ? "red" : "dark"] +
        "% of this area is " +
        (cue.reason === "white"
          ? "very bright."
          : cue.reason === "red"
            ? "near the red channel limit."
            : "in deep shadow.")
  return (
    <>
      <div className="sl-focus">
        <figure>
          <div className="sl-mat">
            <div className="sl-picture">
              <img alt={view.name} src={image(shown ? shown.image : view.image)} />
              {mark && (
                <i
                  aria-hidden
                  style={{
                    left: area.left * 100 + "%",
                    top: area.top * 100 + "%",
                    width: (area.right - area.left) * 100 + "%",
                    height: (area.bottom - area.top) * 100 + "%",
                  }}
                />
              )}
            </div>
          </div>
          <figcaption>
            <strong>{shown ? "Preview" : labels[cue.source]}</strong>
            <span>{view.name}</span>
          </figcaption>
        </figure>
        <div className="sl-inspector">
          <div className="sl-focus-heading">
            <strong>{name}</strong>
            <button aria-pressed={mark} onClick={() => markArea(!mark)}>
              {mark ? "Hide area" : "Show area"}
            </button>
          </div>
          <div className={trial ? "sl-detail-pair" : "sl-detail-single"}>
            {trial ? (
              [view, trial].map((v, i) => (
                <button key={i} aria-pressed={visible === (i === 1)} onClick={() => show(i === 1)}>
                  <img alt="" src={image(v.crop)} />
                  <span>{i ? "Preview" : "Current"}</span>
                </button>
              ))
            ) : (
              <img alt="Estimated face area" src={image(view.crop)} />
            )}
          </div>
          {redirect && (
            <button className="sl-redirect" onClick={redirect}>
              Check a different area
            </button>
          )}
          {related && (
            <button className="sl-linked" disabled={related.busy} onClick={related.open}>
              See {related.count} similar {related.count === 1 ? "photo" : "photos"}
            </button>
          )}
          {trial && (
            <div className="sl-levels">
              <strong>{faceSetting(trial)}</strong>
              <span>{trial.tested} options tested</span>
              {trial.alternative && (
                <button className="sl-alternative" disabled={!swapTrial} onClick={swapTrial}>
                  Compare {faceSetting(trial.alternative)}
                </button>
              )}
            </div>
          )}
        </div>
      </div>
      <div className="sl-explain">
        <div aria-live="polite">
          <strong>
            {cue.kept
              ? "You chose to keep this light"
              : shown
                ? shown.preferred
                  ? cue.kind === "shade"
                    ? "More light on the face"
                    : "Softer highlights"
                  : "Keep the current edit"
                : observations[cue.reason]}
          </strong>
          <p>
            {cue.kept
              ? "Studio skips this lighting suggestion for this version. Return it to review to see the suggestion again."
              : single
                ? "Keep this light to skip this suggestion on this version. Your edit and profile won’t change."
                : shown
                  ? faceNote(cue, shown)
                  : descriptions[cue.reason]}{" "}
            {note}
          </p>
          <details>
            <summary>How I checked</summary>
            <p>
              {evidence} I measured the center of the estimated face area on a 0–255 scale. The box can
              include hair or shadows. I don’t compare one person’s skin to another’s.
            </p>
            {trial && (
              <p>
                Across the photo, near-black coverage goes from {Number(trial.meter.RGB[0].toFixed(2))}% to{" "}
                {Number(trial.trialMeter.RGB[0].toFixed(2))}% and near-white from{" "}
                {Number(trial.meter.RGB[1].toFixed(2))}% to {Number(trial.trialMeter.RGB[1].toFixed(2))}%.
              </p>
            )}
          </details>
        </div>
      </div>
    </>
  )
}
