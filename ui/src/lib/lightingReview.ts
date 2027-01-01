export type LightingPhoto = {
  id:string; filename?:string; width?:number|null; height?:number|null
  exposure?:number|null; temperature?:number|null; tint?:number|null
}

export type LightingGroup = {
  id:string; kind:string; count:number; frames:LightingPhoto[]
}
export type Check = {group:string; frame:string; reference:string; reason:string; priority:number}

const fields = [
  ["exposure",.5,"Exposure"," EV"],
  ["temperature",650,"Temperature"," K"],
  ["tint",12,"Tint",""],
] as const

function median(values:number[]) {
  if(!values.length)return null
  values.sort((a,b)=>a-b)
  return (values[Math.floor(values.length/2)]+values[Math.floor((values.length-1)/2)])/2
}

// These are recipe differences. They cannot establish that a face is dark or
// a deliberate change of light is wrong. Compare only within a real sequence.
export function lightingChecks(groups:LightingGroup[],outliers:Set<string>,avoidReference=outliers):Check[] {
  return lightingReport(groups,outliers,avoidReference).checks
}

export function lightingReport(groups:LightingGroup[],outliers:Set<string>,avoidReference=outliers) {
  const checks:Check[]=[]
  const compared=new Set<string>()
  let total=0
  for(const group of groups){
    total+=group.count
    const frames=group.frames.filter(f=>fields.some(([k])=>Number.isFinite(f[k])))
    if(frames.length<2 || group.id==="ungrouped")continue
    const centers=fields.map(([k])=>median(frames.flatMap(f=>typeof f[k]==="number"?[f[k]]:[])))
    const ranked=frames.map(frame=>{
      const distance=Math.max(...fields.map(([key,step],i)=>{
        const value=frame[key], center=centers[i]
        return value==null || center==null ? 0 : Math.abs(value-center)/step
      }))
      return {frame,distance}
    }).sort((a,b)=>Number(avoidReference.has(a.frame.id))-Number(avoidReference.has(b.frame.id)) || a.distance-b.distance)
    const reference=ranked[0].frame
    for(const {frame} of ranked.slice(1)){
      let priority=0, reason=""
      fields.forEach(([key,step,name,unit],i)=>{
        const value=frame[key], baseline=reference[key], center=centers[i]
        if(value==null || baseline==null || center==null)return
        if(Number.isFinite(value) && Number.isFinite(baseline)){
          compared.add(reference.id)
          compared.add(frame.id)
        }
        const diff=value-baseline
        const distance=Math.abs(value-(frames.length===2 ? baseline : center))/step
        if(distance<1 || distance<=priority || Math.abs(diff)<step)return
        priority=distance
        reason=name+" is "+Math.abs(+diff.toFixed(2))+unit+(diff>0?" higher":" lower")+" than the reference."
      })
      if(!reason && outliers.has(frame.id) && !outliers.has(reference.id)){
        reason="One or more settings are outside your style range."
        priority=.5
      }
      if(reason)checks.push({group:group.id,frame:frame.id,reference:reference.id,reason,priority})
    }
  }
  return {checks:checks.sort((a,b)=>b.priority-a.priority), compared:compared.size, total}
}
