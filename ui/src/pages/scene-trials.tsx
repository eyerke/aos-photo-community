import type {Trials} from "../lib/sceneTrials.ts"
import {describe, type Lesson, type Moves} from "../lib/scenes.ts"

type Props={trials:Lesson[]; moves:Moves; disabled:boolean; history:Trials; toggle:(item:Lesson)=>void}

export function SceneTrials({trials,moves,disabled,history,toggle}:Props){
  return <details className="sc-suggestions">
    <summary>From your Lightroom edits <span>{trials.length}</span></summary>
    {trials.map(t=>{
      const key=t.field
      const undo=history[key]?.id===t.id
      const label=describe({[key]:t.change})
      return <div key={t.id} className="sc-suggestion">
        <div><strong>{label}</strong>
          <p>{t.input?t.input+" · ":""}{t.improved===undefined?`Checked on ${t.held} scenes`:`Closer in ${t.improved} of ${t.held} scenes`}</p>
        </div>
        <button type="button" disabled={disabled||!t.id||(!undo&&moves[key]===t.change)}
          aria-label={(undo?"Undo ":"Try ")+label} onClick={()=>toggle(t)}>{undo?"Undo":"Try"}</button>
      </div>
    })}
    <p>Preview on this photo. Your profile stays unchanged.</p>
  </details>
}
