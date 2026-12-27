// Sampling changes only which photo is suggested next. It never grades the shoot.
export type CheckFrame = {
  id:string
  captured_at:string|null
  camera:string|null
  camera_group?:number|null
}

export type SpotCheck = {
  order:string[]
  neighbors:Map<string,string[]>
  samples:string[]
  nearby:string[]
  checked:Set<string>
  full:boolean
}

export function beginCheck(frames:readonly CheckFrame[]):SpotCheck {
  const buckets=new Map<string,{id:string;time:number}[]>()
  const order:string[]=[]
  const seen=new Set<string>()
  for(const f of frames){
    if(seen.has(f.id)) continue
    seen.add(f.id)
    order.push(f.id)
    const stamp=f.captured_at?.replace(/^(\d{4}):(\d\d):(\d\d) /,"$1-$2-$3T") ?? ""
    const time=/^\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d/.test(stamp) ? Date.parse(stamp) : NaN
    const key=JSON.stringify([f.camera_group??f.camera,Number.isFinite(time)?stamp.slice(0,10):""])
    const group=buckets.get(key)??[]
    group.push({id:f.id,time})
    buckets.set(key,group)
  }
  const anchors=new Set<string>()
  const neighbors=new Map<string,string[]>()
  for(const group of buckets.values()){
    group.sort((a,b)=>a.time-b.time)
    group.forEach(({id,time},i)=>{
      if(i%10===0) anchors.add(id)
      const close=[group[i+1],group[i-1]].filter(f=>f && Math.abs(time-f.time)<=60_000)
      neighbors.set(id,close.map(f=>f.id))
    })
  }
  return {order,neighbors,samples:order.filter(id=>anchors.has(id)),nearby:[],checked:new Set(),full:false}
}

export function currentCheck(plan:SpotCheck){
  return plan.nearby[0]??plan.samples[0]
}

export function checkPhoto(plan:SpotCheck, corrected:boolean):SpotCheck {
  const id=currentCheck(plan)
  if(!id) return plan
  const checked=new Set(plan.checked).add(id)
  const nearby=[...new Set([...(corrected?plan.neighbors.get(id)??[]:[]),...plan.nearby])]
    .filter(other=>!checked.has(other))
  let next=0
  while(next<plan.samples.length && checked.has(plan.samples[next])) next++
  const samples=next ? plan.samples.slice(next) : plan.samples
  return {...plan,checked,nearby,samples}
}

export function checkRest(plan:SpotCheck):SpotCheck {
  return {...plan,nearby:[],samples:plan.order.filter(id=>!plan.checked.has(id)),full:true}
}
