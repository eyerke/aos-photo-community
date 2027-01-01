// Size a row from the catalog, never from the order in which previews decode.
// Fixed membership preserves capture order, Shift selection and vertical arrows.
export function contactSheet(
  ratios: number[], preferred: number, width: number, viewport: number, reserve: number, automatic: boolean,
) {
  const gap = width >= 900 ? 16 : 12
  const maximum = Math.max(1,Math.min(preferred,Math.floor((width-12)/152),ratios.length))
  const count = Math.ceil(ratios.length/maximum)
  // A short set of picks can fill two even rows. Respect explicit density.
  const columns = automatic && count>1 && count<=3 ? Math.ceil(ratios.length/count) : maximum
  const room = Math.max(1,width-24-gap*(columns-1))
  const cell = room/columns
  const limit = Math.min(Math.max(140,viewport-reserve-20),cell*1.5)
  const offsets = new Float64Array(count+1)
  const weights = ratios.map(r=>Number.isFinite(r) && r>0 ? Math.min(1.9,Math.max(.62,r)) : 1)
  for (let row=0;row<count;row++) {
    const start = row*columns
    const end = Math.min(weights.length,start+columns)
    let sum=0
    for(let i=start;i<end;i++) sum+=weights[i]
    // A last partial row keeps the same average cell width as a complete row.
    const height = cell*(end-start)/sum
    offsets[row+1] = offsets[row]+Math.round(Math.min(limit,height))+reserve
  }
  // Avoid making a photographer scroll just to see the last few ratings.
  // Only fit a short set when the difference is small, never override zoom.
  const available = viewport-30-count*reserve
  const images = offsets[count]-count*reserve
  const fit = automatic && count===2 && available>0 && available<images && available/images>=.82
    ? available/images : 1
  if (fit<1) {
    for(let i=1;i<=count;i++) offsets[i]=Math.floor((offsets[i]-i*reserve)*fit)+i*reserve
  }
  const minimum = Math.min(cell*fit,154)
  function template(row:number) {
    const start=row*columns
    const tracks=weights.slice(start,start+columns).map(r=>`minmax(${minimum}px, ${r*2}fr)`)
    while(tracks.length<columns) tracks.push(cell*fit+"px")
    return tracks.join(" ")
  }
  // Binary search keeps trackpad scrolling independent of the shoot size.
  function rowAt(y:number) {
    let start=0,end=count
    while(start<end) {
      const mid=(start+end)>>>1
      if (offsets[mid+1]<=y) start=mid+1
      else end=mid
    }
    return Math.max(0,Math.min(count-1,start))
  }
  function range(top:number) {
    return {start:Math.max(0,rowAt(top)-3),end:Math.min(count,rowAt(top+viewport)+4),total:offsets[count]}
  }
  return {count,columns,offsets,gap,template,range,rowAt,inset:room*(1-fit)/2}
}

// Only suppress redundant automatic flags if every frame has a decision.
// Otherwise an unflagged photo must remain distinguishable at a glance.
export function quietFlags(frames:readonly {pick?:number|null}[]) {
  if(frames.length<24) return false
  let flagged=0
  for(const {pick} of frames) {
    if(pick===1) flagged++
    else if(pick!==-1) return false
  }
  return flagged>=frames.length*.9
}
