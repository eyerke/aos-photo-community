// Capture times are camera wall times. Converting an EXIF string to the Mac's
// time zone would move destination weddings into the wrong hour (or day).
export function captureTime(value?:string|null) {
  if(!value) return
  const parts=/^(\d{4})[-:](\d\d)[-:](\d\d)[T ]([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?$/.exec(value)
  if(!parts) return
  const [,year,month,day,hour,minute]=parts
  const date=new Date(Date.UTC(+year,+month-1,+day))
  if(date.getUTCMonth()!==+month-1 || date.getUTCDate()!==+day || date.getUTCFullYear()!==+year) return
  const meridiem=+hour<12?"AM":"PM"
  const h=+hour%12 || 12
  return {day:year+"-"+month+"-"+day,hour,minute,time:hour+":"+minute,
    label:h+":"+minute+" "+meridiem,period:h+" "+meridiem}
}

export function timeQuery(term:string) {
  const match=/^(\d{1,2}):([0-5]\d)\s*(am|pm)?$/i.exec(term.trim())
  if(!match) return
  const [,h,m,period]=match
  if(+h>23 || (period && (+h===0 || +h>12))) return
  const hour=period ? +h%12+(period.toLowerCase()==="pm"?12:0) : +h
  return String(hour).padStart(2,"0")+":"+m
}

type Photo={captured_at?:string|null}
export function shootTimeline(frames:Photo[]) {
  const times=frames.map(frame=>captureTime(frame.captured_at))
  const hours=new Map<string,number[]>()
  // Retain the caller's navigation order and indices, even when sorted by stars.
  times.forEach((t,i)=>{
    if(!t) return
    const key=t.day+"T"+t.hour
    const group=hours.get(key)
    if(group) group.push(i)
    else hours.set(key,[i])
  })
  const days=new Set(times.map(t=>t?.day).filter(Boolean))
  const years=new Set([...days].map(day=>day?.slice(0,4)))
  const chapters=frames.length<24 || hours.size<2 ? [] :
    [...hours.keys()].sort().map(key=>{
      const indices=hours.get(key)!
      const time=times[indices[0]]!
      const day=days.size>1 ? new Date(time.day+"T00:00:00Z").toLocaleDateString("en-US",
        {timeZone:"UTC",month:"short",day:"numeric",year:years.size>1?"2-digit":undefined}) : ""
      return {key,day,label:time.period,indices}
    })
  return {times,chapters}
}
