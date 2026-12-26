import { Star, X } from "lucide-react"
import { LABEL_COLOR, filterSummary, type Refinement } from "./review.ts"

const colors = [...Object.keys(LABEL_COLOR), "None"]
const issues = ["Soft focus", "Check eyes", "Uncertain eyes", "Bright", "Dark"]

export function ReviewFilters({value,change,clear,close,count,total,missingBursts}:{
  value:Refinement; change:(value:Refinement)=>void; clear:()=>void; close:()=>void; count:number; total:number; missingBursts:number
}) {
  function toggle(key:"colors"|"issues", item:string) {
    const current = value[key] ?? []
    change({...value,[key]:current.includes(item) ? current.filter(v=>v!==item) : [...current,item]})
  }
  return <section className="review-refine" id="review-refine" aria-label="Photo filters"
    onKeyDown={event=>{if(event.key==="Escape"){event.stopPropagation();event.preventDefault();close()}}}>
    <div role="group" aria-label="Filter by rating" className="filter-rating">
      <button aria-pressed={value.rating===0} onClick={()=>change({...value,rating:value.rating===0 ? undefined : 0})}>Unrated</button>
      {[1,2,3,4,5].map(n=><button key={n} aria-label={`Filter by ${n} stars`} title={`${n} stars`}
        aria-pressed={value.rating===n} data-lit={n<=(value.rating??0)}
        onClick={()=>change({...value,rating:value.rating===n ? undefined : n})}><Star size={15}/></button>)}
      <select aria-label="Rating match" value={value.exact ? "exact":"minimum"}
        onChange={event=>change({...value,exact:event.target.value==="exact"})}>
        <option value="minimum">At least</option><option value="exact">Exactly</option>
      </select>
    </div>
    <div role="group" aria-label="Filter by color" className="filter-colors">
      {colors.map(color=><button key={color} title={color==="None" ? "No label":color}
        aria-label={color==="None" ? "No label":"Filter by "+color} aria-pressed={!!value.colors?.includes(color)}
        onClick={()=>toggle("colors",color)}><i style={{background:LABEL_COLOR[color]}}/></button>)}
    </div>
    <div role="group" aria-label="Filter by warning" className="filter-issues">
      {issues.map(issue=><button key={issue} aria-pressed={!!value.issues?.includes(issue)}
        onClick={()=>toggle("issues",issue)}>{issue}</button>)}
    </div>
    {(missingBursts>0 || value.noBurstPick) && (
      <button aria-pressed={!!value.noBurstPick}
        title="Counts bursts across the entire shoot, including photos hidden by other filters."
        onClick={()=>change({...value,noBurstPick:!value.noBurstPick})}>
        Bursts without a pick · {missingBursts.toLocaleString()}
      </button>
    )}
    <div className="filter-total">
      <output title={filterSummary(value)}>{count.toLocaleString()} of {total.toLocaleString()}</output>
      <button onClick={clear} aria-label="Clear all filters">Reset</button>
      <button onClick={close} title="Close filters (Esc)" aria-label="Close filters"><X size={15}/></button>
    </div>
  </section>
}
