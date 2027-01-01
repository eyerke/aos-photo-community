// Approximate a change in scene exposure from an already rendered preview.
// A neutral ramp through the engine's camera curve and endpoint controls lets
// us invert that response for each adjustment and roll off bright areas smoothly.
type Curve={baseline_ev:number;lut:number[];lut_x_log2_linear:number[]}
const clamp=(x:number)=>Math.max(0,Math.min(1,x))
const shoulder=(x:number,knee:number)=>x<=knee ? x : 1-(1-knee)*Math.exp(-(x-knee)/(1-knee))

export function exposureTable(ev:number,base:Map<string,number>,curve:Curve|null,sonyPreview=false) {
  const amount=(name:string)=>(base.get(name+"2012")??0)/100
  const shadows=amount("Shadows"),highlights=amount("Highlights")
  const whites=amount("Whites"),blacks=amount("Blacks"),contrast=amount("Contrast")
  const pivot=.18**(1/2.2)
  const jpegShoulder=(base.get("Exposure2012")??0)>0 || highlights>0
  const encode=(linear:number)=>{
    if(!curve) return linear<=.0031308 ? 12.92*linear : 1.055*linear**(1/2.4)-.055
    const {lut,lut_x_log2_linear:space,baseline_ev}=curve
    const last=lut.length-1
    const pos=last*clamp((Math.log2(linear)+baseline_ev-space[0])/(space[last]-space[0]))
    const i=Math.floor(pos)
    return lut[i]+(pos-i)*(lut[Math.ceil(pos)]-lut[i])
  }
  function render(linear:number,roll:boolean) {
    const shadow=clamp(1-linear/.32)
    const highlight=clamp((linear-.5)/.7)
    const x=linear*(1+shadows*1.15*shadow)*(1+highlights*.8*highlight)
    let y=encode(x)
    if(!curve) {
      y=clamp(roll ? shoulder(y,.86) : y)
      y+=y*(1-y)*((1-y)*blacks+y*whites)
      return clamp(y+y*(1-y)*(2*y-1)*contrast)
    }
    if(y>.72) y=.72+(y-.72)*.28/(Math.max(1-.55*whites,.76)-.72)
    y+=blacks*.36*clamp(1-y/.50)**1.45
    const d=y-pivot
    y+=contrast*.95*d*(1-clamp((d/.58)**2))
    return clamp(shoulder(y,.92))
  }
  const gain=2**ev
  const roll=jpegShoulder || (base.get("Exposure2012")??0)+ev>0
  // A rendered Sony preview has a softer highlight shoulder than the native
  // inverse ramp. Blend in display odds for small lifts, tapering out for
  // large corrections where compressed highlights carry little information.
  const weight=sonyPreview && curve && ev>0
    ? .8*clamp((1-ev)/.5)*clamp((2.25-(base.get("Exposure2012")??0))/.5)
    : 0
  const odds=2**(1.75*ev)
  const response:number[]=[]
  let index=0
  // Walk sorted samples once. Flat regions of a finished photograph cannot
  // recover the scene values they used to represent.
  let low=0,high=render(0,jpegShoulder)
  for(let i=0;i<=256;i++) {
    const y=i/256
    // A white pixel represents an interval, not an infinite scene value.
    // At the upper boundary use the last half step that still encodes white.
    const probe=i===256 && ev<0 ? 1-.5/255 : y
    while(high<probe && index<512) {
      low=high
      high=Math.max(low,render(2**(++index/32-14),jpegShoulder))
    }
    const fraction=high>low ? clamp((probe-low)/(high-low)) : 1
    const linear=2**((index-1+fraction)/32-14)
    const value=!index ? y : high>=probe ? render(linear*gain,roll)+(y-probe)
      : (response[i-1]??0)+1/256
    const directed=ev>0 ? Math.max(y,value) : Math.min(y,value)
    const shoulderValue=y*odds/(1+y*(odds-1))
    response.push(Math.max(response[i-1]??0,clamp(directed+weight*(shoulderValue-directed))))
  }
  return response
}
