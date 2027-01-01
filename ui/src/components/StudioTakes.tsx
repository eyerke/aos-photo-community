import { ChevronDown, Columns2, Minus, Plus, RotateCcw, SlidersHorizontal } from "lucide-react"
import { preference, labels, type Proof } from "../lib/studioTools.ts"
import { revisionRequest, scaleTake, type Revision, type Takes } from "../lib/studioTakes.ts"
import { displayedTake, alternate, type TakeView } from "../lib/studioTakeView.ts"
import "../styles/studio-takes.css"

export function StudioTakes({
  proof,
  view,
  revise,
  disabled,
  expert,
}: {
  proof: Proof & Takes
  view?: TakeView
  revise: (command: Revision) => void
  disabled: boolean
  expert: boolean
}) {
  const { take, takes } = proof
  const many = takes.length > 1
  const baseline = alternate(view)
  const current = displayedTake(proof)
  const first = Object.keys(current)[0]
  const help = many
    ? "Try “go back to version 1” or “split the difference”."
    : "Try “half the " + (first === "Exposure2012" ? "brightness" : labels[first].toLowerCase()) + "”."
  const previous = takes.findLastIndex((_, i) => i + 1 !== take && view?.images[i + 1] !== undefined)
  return (
    <section className="sy-takes" aria-label="Edit variations">
      {many && (
        <>
          <div className="sy-take-title">
            <strong aria-live="polite">
              Version {take} <span>of {takes.length}</span>
            </strong>
            {previous >= 0 && (
              <label title="Choose the left side of the comparison">
                <Columns2 />
                <span>Compare</span>
                <select
                  aria-label="Compare with"
                  disabled={disabled}
                  value={baseline?.id ?? 0}
                  onChange={(e) => revise({ compare: +e.target.value })}
                >
                  <option value={0}>Saved edit</option>
                  {takes.map(
                    (_, i) =>
                      i + 1 !== take &&
                      view?.images[i + 1] && (
                        <option key={i} value={i + 1}>
                          Version {i + 1}
                        </option>
                      ),
                  )}
                </select>
              </label>
            )}
          </div>
          <div className="sy-take-strip" role="group" aria-label="Preview versions">
            {takes.map((recipe, i) => {
              const no = i + 1
              const thumbnail = no === take ? proof.proof : view?.images[no]
              const summary = Object.entries(recipe)
                .map(([k, v]) => preference(k, v, expert))
                .join(" · ")
              return (
                <button
                  key={no}
                  aria-label={"Show version " + no}
                  aria-description={summary}
                  aria-pressed={no === take}
                  title={"Version " + no + " · " + summary}
                  disabled={disabled}
                  onClick={() => {
                    if (no !== take) revise({ take: no })
                  }}
                >
                  {thumbnail && <img src={"data:image/jpeg;base64," + thumbnail} alt="" />}
                  <span>{no}</span>
                </button>
              )
            })}
          </div>
          {baseline && (
            <button
              className="sy-link"
              disabled={disabled}
              onClick={() =>
                revise(revisionRequest("blend versions " + take + " and " + baseline.id, proof)!)
              }
            >
              Try halfway between {baseline.id} and {take}
            </button>
          )}
        </>
      )}
      {view?.note && <small role="status">{view.note}</small>}
      <details className="sy-take-controls">
        <summary>
          <SlidersHorizontal />
          Fine-tune{proof.total > 1 ? " all " + proof.count : ""}
          <ChevronDown />
        </summary>
        {Object.entries(current).map(([key, n]) => {
          const label = key === "Exposure2012" && !expert ? "Brightness" : (labels[key] ?? key)
          return (
            <div key={key}>
              <span>
                {label}
                <small>{preference(key, n, true).split(" ").slice(1).join(" ")}</small>
              </span>
              {(
                [
                  ["Reduce", 0.5, Minus],
                  ["Increase", 1.5, Plus],
                  ["Reset", 0, RotateCcw],
                ] as const
              ).map(([verb, k, Icon]) => (
                <button
                  key={verb}
                  disabled={disabled}
                  title={verb + " " + label.toLowerCase() + " adjustment"}
                  aria-label={verb + " " + label.toLowerCase() + " adjustment"}
                  onClick={() => revise(scaleTake(current, [key], k))}
                >
                  <Icon />
                </button>
              ))}
            </div>
          )
        })}
        <small>
          {proof.total > 1 ? "Adjustments are relative to each saved edit. " : ""}
          {help}
        </small>
      </details>
    </section>
  )
}
