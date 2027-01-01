import type { Frame } from "../lib/api.ts"

// Pick for coverage, not quality scoring. Camera white balance and sensitivity
// are clues to variety, not evidence of a particular light source.
export function styleExamples(frames:Frame[],focus:string) {
  const first=frames.find(f=>f.id===focus) ?? frames[0]
  if(!first)return []
  const picks=[first]
  const candidates=frames.filter(f=>f.id!==first.id && !f.duplicate_of && f.pick!==-1 && !f.misfire && !f.blur)
  while(picks.length<6 && candidates.length){
    const variety=(f:Frame)=>{
      const newScene=f.scene_id && picks.every(p=>p.scene_id!==f.scene_id)
      const newCamera=f.camera && picks.every(p=>p.camera!==f.camera)
      const newLight=f.exposure_badge && picks.every(p=>p.exposure_badge!==f.exposure_badge)
      const distance=Math.min(...picks.map(p=>
        Math.min(2,Math.abs((f.as_shot_temp || 5200)-(p.as_shot_temp || 5200))/1200)+
        Math.min(2,Math.abs(Math.log2((f.iso||200)/(p.iso||200)))/2)))
      return (newScene?4:0)+(newLight?2:0)+(newCamera?1:0)+distance
    }
    let best=-1,score=-1
    for (const [i,f] of candidates.entries()){
      if(f.group_id && picks.some(p=>p.group_id===f.group_id))continue
      const rank=variety(f)
      if(rank>score){best=i;score=rank}
    }
    if(best<0)break
    picks.push(candidates.splice(best,1)[0])
  }
  return picks.map(f=>f.id)
}
