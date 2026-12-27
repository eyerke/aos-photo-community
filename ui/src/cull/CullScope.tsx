import { ChevronDown, Star } from "lucide-react"
import { FILTERS, type ReviewState } from "./review.ts"
import { V2_STATE_META, type V2CullState } from "./selection.ts"

type Flag = ReviewState["filter"]
type State = ReviewState["v2Filter"]
type Props = {
  filter: Flag
  state: State
  culled: boolean
  counts: {v2: Record<V2CullState,number>; five: number; eyes: number}
  total: number
  visible: number
  onState: (state: State) => void
  onFlag: (flag: Flag) => void
}

const states: V2CullState[] = ["picked","mine","extra","look","not","rej"]

// A flag (e.g. any keeper) and a ranking (e.g. top pick in a burst) are
// distinct scopes. Both the shortcuts and the compact menu use this one value.
export function CullScope({filter,state,culled,counts,total,visible,onState,onFlag}: Props) {
  const current = state === "all" ? filter : "rank-"+state
  const name = state !== "all" ? V2_STATE_META[state].label :
    FILTERS.find(item=>item.id===filter)?.label ?? "All"
  function choose(value:string) {
    const rank = states.find(id=>"rank-"+id===value)
    if (rank) onState(rank)
    else onFlag(FILTERS.find(item=>item.id===value)?.id ?? "all")
  }
  const shortcuts = culled && ["all","rank-picked","rank-rej","heroes"].includes(current)
  return <div className="cull-scope" data-testid="v2-state-filters" data-quick={shortcuts}
    role="group" aria-label="Photo groups">
    {culled && <div className="scope-quick">
      {(["all","picked","rej"] as const).map(id=>{
        const label = id==="all" ? "All" : V2_STATE_META[id].label
        const count = id==="all" ? total : counts.v2[id]
        const active = filter==="all" && state===id
        if (!count && !active && id!=="all") return null
        return <button key={id} data-testid={"v2-filter-"+id} aria-pressed={active}
          onClick={()=>onState(active ? "all" : id)}>
          {label} <span className="num">{count.toLocaleString()}</span>
        </button>
      })}
      {(counts.five>0 || filter==="heroes") && <button aria-label="Show five-star photos"
        title="Five stars in this catalog, including AI ratings" aria-pressed={filter==="heroes"}
        onClick={()=>onFlag(filter==="heroes" ? "all" : "heroes")}>
        <span className="scope-stars" aria-hidden="true">5<Star size={13} fill="currentColor"/></span>
        <span className="num">{counts.five.toLocaleString()}</span>
      </button>}
    </div>}
    <label className="scope-menu" title={name+" · "+visible.toLocaleString()+" photos · Change photo group"}>
      <span aria-hidden="true">{name} <b className="num">{visible.toLocaleString()}</b></span>
      <ChevronDown size={14} aria-hidden="true"/>
      <select aria-label="Filter by flag" value={current} onChange={e=>choose(e.target.value)}>
        <option value="all">All photos · {total.toLocaleString()}</option>
        {culled && <optgroup label="Cull results">
          {states.map(id=><option key={id} value={"rank-"+id}>
            {V2_STATE_META[id].label} · {counts.v2[id].toLocaleString()}
          </option>)}
        </optgroup>}
        <optgroup label="Flags and ratings">
          {FILTERS.filter(item=>item.id!=="all").map(item=><option key={item.id} value={item.id}>
            {item.label}{item.id==="eyes" ? " · "+counts.eyes.toLocaleString() : ""}
          </option>)}
        </optgroup>
      </select>
    </label>
  </div>
}
