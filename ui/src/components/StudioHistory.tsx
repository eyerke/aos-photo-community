import { useState } from "react"
import { inWords, type Plan } from "../lib/studioTools.ts"
import "../styles/studio-history.css"

export type Timeline = {
  exports: { job: string; index: number; name: string; at: string }[]
  model?: string
  preset?: string
  imported: boolean
  edited: boolean
  outside: boolean
  events: {
    id: number
    at: string
    label: string
    changes: string[]
    count: number
    available: boolean
    identical: boolean
  }[]
}

function ExportProof({ copy }: { copy: Timeline["exports"][number] }) {
  const [failed, fail] = useState(false)
  const [open, show] = useState(false)
  return (
    <div>
      {/\.(?:tiff?|jpe?g)$/i.test(copy.name) ? (
        <button
          type="button"
          aria-expanded={open}
          onClick={() => {
            fail(false)
            show(!open)
          }}
        >
          {open ? "Hide" : "View"} {copy.name}
        </button>
      ) : (
        <span>{copy.name}</span>
      )}
      <small>{new Date(copy.at).toLocaleString()}</small>
      {open &&
        (failed ? (
          <p role="alert">This saved file is missing or has changed.</p>
        ) : (
          <img
            alt={"Saved copy " + copy.name}
            onError={() => fail(true)}
            src={"/engine/export/delivery/jobs/" + encodeURIComponent(copy.job) + "/preview/" + copy.index}
          />
        ))}
    </div>
  )
}

export function StudioHistory({ data, preview }: { data: Timeline; preview?: (plan: Plan) => void }) {
  const { events, model, preset, imported, edited, outside } = data
  const source = imported ? "Imported edit" : edited ? "Catalog edit" : "Original only"
  return (
    <section className="sy-history" aria-label="Photo history">
      <div>
        <strong>{source}</strong>
        {(preset || model) && (
          <details>
            <summary>Starting settings</summary>
            {preset && <small>Preset · {preset}</small>}
            {model && <small>Model · {model}</small>}
          </details>
        )}
        {!events.length && (
          <p>No recorded Studio changes yet. History starts when you apply an edit in chat.</p>
        )}
        {outside && <p>This photo changed outside Studio chat. Earlier versions are read-only.</p>}
      </div>
      {!!data.exports.length && (
        <details open>
          <summary>Exported copies · {data.exports.length}</summary>
          {data.exports.map((copy) => (
            <ExportProof key={copy.job + ":" + copy.index} copy={copy} />
          ))}
        </details>
      )}
      {!!events.length && (
        <ol>
          {events.map((event, i) => {
            const when = new Date(event.at)
            return (
              <li key={event.id}>
                <small>
                  {!outside && !i ? "Current · " : ""}
                  <time dateTime={event.at}>
                    {when.toLocaleString(undefined, {
                      month: "short",
                      day: "numeric",
                      hour: "numeric",
                      minute: "2-digit",
                    })}
                  </time>
                  {event.count > 1 ? " · " + event.count + " photos" : ""}
                </small>
                <strong>{event.label}</strong>
                <p>{inWords(event.changes)}</p>
                <details>
                  <summary>Settings · {event.changes.length}</summary>
                  <small>{event.changes.join(" · ")}</small>
                </details>
                {event.available && preview ? (
                  <button
                    type="button"
                    onClick={() =>
                      preview({
                        intent: "adjust",
                        control: "history",
                        scope: "frame",
                        version: event.id,
                        name: event.label,
                      })
                    }
                  >
                    Compare before this edit
                  </button>
                ) : (
                  <small>
                    {event.identical ? "Already at this version" : !event.available ? "View only" : ""}
                  </small>
                )}
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
