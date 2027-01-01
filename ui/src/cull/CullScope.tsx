import { ChevronDown, Star } from "lucide-react"
import { FILTERS, type ReviewState } from "./review.ts"
import { V2_STATE_META, type V2CullState } from "./selection.ts"

type Flag = ReviewState["filter"]
type State = ReviewState["v2Filter"]
type Props = {
  filter: Flag
  state: State
  culled: boolean
  counts: {v2: Record<V2CullState,number>; picks: number; rejects: number; five: number; eyes: number}
  total: number
  visible: number
  onState: (state: State) => void
  onFlag: (flag: Flag) => void
}

const states: V2CullState[] = ["picked","mine","extra","look","not","rej"]

// Fast filters match the saved flags, including decisions made before AI
// culling. The menu also offers narrower groups based on the AI ranking.
export function CullScope({filter,state,culled,counts,total,visible,onState,onFlag}: Props) {
  const current = state === "all" ? filter : "rank-"+state
  const name = state !== "all" ? V2_STATE_META[state].label : FILTERS.find(item=>item.id===filter)?.label ?? "All"
  function choose(value:string) {
    const rank = states.find(id=>"rank-"+id===value)
    if (rank) onState(rank)
    else onFlag(FILTERS.find(item=>item.id===value)?.id ?? "all")
  }
  const showFlagged = counts.picks>0 || filter==="keepers"
  const showRejected = counts.rejects>0 || filter==="rejects"
  const showStars = counts.five>0 || filter==="heroes"
  const showQuick = culled || showFlagged || showRejected || showStars
  const shortcuts = showQuick && state==="all" && ["all","keepers","rejects","heroes"].includes(filter)
  const flagCounts:Partial<Record<Flag,number>> = {
    keepers:counts.picks, rejects:counts.rejects, maybe:total-counts.picks-counts.rejects,
    eyes:counts.eyes, heroes:counts.five,
  }
  return <div className="cull-scope" data-testid="v2-state-filters" data-quick={shortcuts}
    role="group" aria-label="Photo groups">
    {showQuick && <div className="scope-quick">
      <button data-testid="v2-filter-all" aria-pressed={current==="all"} onClick={()=>onFlag("all")}>
        All <span className="num">{total.toLocaleString()}</span>
      </button>
      {showFlagged && <button data-testid="filter-picks" aria-pressed={filter==="keepers"}
        title="All photos flagged by you or AI" onClick={()=>onFlag(filter==="keepers" ? "all" : "keepers")}>
        Flagged <span className="num">{counts.picks.toLocaleString()}</span>
      </button>}
      {showRejected && <button data-testid="filter-rejected" aria-pressed={filter==="rejects"}
        title="All rejected photos" onClick={()=>onFlag(filter==="rejects" ? "all" : "rejects")}>
        Rejected <span className="num">{counts.rejects.toLocaleString()}</span>
      </button>}
      {showStars && <button aria-label="Show five-star photos"
        title="Five stars in this catalog, including AI ratings" aria-pressed={filter==="heroes"}
        onClick={()=>onFlag(filter==="heroes" ? "all" : "heroes")}>
        <span className="scope-stars" aria-hidden="true">5<Star size={13} fill="currentColor"/><span> stars</span></span>
        <span className="num">{counts.five.toLocaleString()}</span>
      </button>}
    </div>}
    <label className="scope-menu" title={name+" · "+visible.toLocaleString()+" photos · Change photo group"}>
      <span aria-hidden="true">{name} <b className="num">{visible.toLocaleString()}</b></span>
      <ChevronDown size={14} aria-hidden="true"/>
      <select aria-label="Filter by flag" value={current} onChange={e=>choose(e.target.value)}>
        <option value="all">All photos · {total.toLocaleString()}</option>
        <optgroup label="Flags and ratings">
          {FILTERS.filter(item=>item.id!=="all").map(({id,label})=><option key={id} value={id}>
            {label}{flagCounts[id] !== undefined ? " · "+flagCounts[id].toLocaleString() : ""}
          </option>)}
        </optgroup>
        {culled && <optgroup label="Cull results">
          {states.filter(id=>id!=="rej" || state==="rej").map(id=><option key={id} value={"rank-"+id}>
            {V2_STATE_META[id].label} · {counts.v2[id].toLocaleString()}
          </option>)}
        </optgroup>}
      </select>
    </label>
  </div>
}
