import assert from "node:assert/strict"
import test from "node:test"
import {bracket,correction,transferBytes,createRenderer,sceneWeights,resolveResponse,tonalLimits} from "./gpuPreview.ts"

test("tonal estimates avoid near-black extrapolation and leave bright scenes and other controls alone",()=>{
  const weights=(v:number)=>sceneWeights(new Uint8ClampedArray(400).fill(v))
  for(const camera of ["ILCE-7M3","ILCE-7RM2"]) {
    for(const control of ["Shadows2012","Highlights2012"]) {
      const direction=correction(camera,control,0,25)!.tonal
      assert.equal(tonalLimits(direction,weights(3))[0],0)
      const [signal,spill]=tonalLimits(direction,weights(25))
      assert.ok(signal>0 && signal<1)
      assert.equal(spill,control==="Shadows2012"?-.45:.45)
      assert.deepEqual(tonalLimits(direction),[1,0])
      const backlit=weights(50)
      backlit[3]=.5 // 99th percentile at full scale
      assert.equal(Math.abs(tonalLimits(direction,backlit)[1]),0)
    }
    for(const control of ["Temperature","Tint","Exposure2012"]) {
      const base=control==="Temperature"?5500:0
      const fit=correction(camera,control,base,base+.2)!
      assert.deepEqual(tonalLimits(fit.tonal,weights(0)),[1,0])
    }
  }
})

test("a display proof can bound only the same slider without extrapolation",()=>{
  const ref={control:"Exposure2012",value:.5}
  assert.equal(bracket("Exposure2012",0,.25,ref),.5)
  assert.equal(bracket("Exposure2012",0,-.1,ref),0)
  assert.equal(bracket("Exposure2012",0,.6,ref),0)
  assert.equal(bracket("Tint",0,.25,ref),0)
  assert.equal(bracket("Tint",0,1),0)
  assert.equal(bracket("Tint",10,6,{control:"Tint",value:2}),.5)
  assert.equal(bracket("Temperature",3000,3550,{control:"Temperature",value:4000}),0)
  assert.equal(bracket("Shadows2012",20,10,{control:"Shadows2012",value:20}),0)
  assert.equal(bracket("Contrast2012",0,3,{control:"Contrast2012",value:5}),0)
})

test("corrections are limited to measured camera and movement ranges",()=>{
  for(const [control,base,step] of [["Exposure2012",1,.42],["Tint",0,15],["Temperature",6000,480],
    ["Shadows2012",7,35],["Highlights2012",0,34]] as const) {
    for(const sign of [1,-1]) {
      const result=correction("ILCE-7M3",control,base,base+sign*step)
      assert.ok(result && Math.abs(result.gain-1)<.0001)
      assert.equal(result.coefficients.length,control==="Shadows2012"?504:48)
      assert.ok(result.coefficients.every(Number.isFinite))
    }
    assert.equal(correction("ILCE-7M4",control,base,base+step),undefined)
    assert.equal(correction("ILCE-7M3",control,base,base+step*2),undefined)
  }
  assert.equal(correction("ILCE-7M3","Temperature",2500,2750),undefined)
  assert.equal(correction("ILCE-7M3","Exposure2012",0,NaN),undefined)
})

test("missing WebGL keeps the normal preview and the 8 bit transfer retains all levels",()=>{
  assert.equal(createRenderer({getContext:()=>null} as unknown as HTMLCanvasElement),undefined)
  const bytes=transferBytes([[0,1],[1,0],[0,.5,1]])
  for(let i=0;i<256;i++)assert.deepEqual([...bytes.slice(i*4,i*4+3)],[i,255-i,i])
})

test("scene statistics distinguish broad highlights and small speculars",()=>{
  const pixels=new Uint8ClampedArray(400)
  for(let i=3;i<pixels.length;i+=4)pixels[i]=255
  assert.deepEqual(sceneWeights(pixels).slice(0,2),[1,0])
  pixels.fill(255,0,4)
  const pin=sceneWeights(pixels)
  assert.ok(pin[1]>0 && pin[1]<1)
  assert.equal(pin[6],.02)
  pixels.fill(255)
  const bright=sceneWeights(pixels)
  assert.equal(bright[1],1)
  assert.equal(bright[6],1)
  assert.ok(bright.every(Number.isFinite))
})

test("both bodies resolve finite shadow coefficients with no cross-frame mutation",()=>{
  for(const camera of ["ILCE-7M3","ILCE-7RM2"]) {
    for(const direction of [-1,1]) {
      const fit=correction(camera,"Shadows2012",30,30+direction*32)!
      const bytes=new Uint8ClampedArray(1024)
      const dark=resolveResponse(fit.coefficients,sceneWeights(bytes),fit.prior)!
      const bright=resolveResponse(fit.coefficients,sceneWeights(bytes.fill(255)),fit.prior)!
      assert.equal(dark.length,72)
      assert.ok(bright.every(Number.isFinite))
      assert.notDeepEqual(dark,bright)
      assert.deepEqual(dark,resolveResponse(fit.coefficients,sceneWeights(bytes.fill(0)),fit.prior))
      assert.equal(resolveResponse(fit.coefficients),undefined)
    }
  }
})

test("α7R II uses distinct signed responses only in the supported bands",()=>{
  for(const [control,base,amount] of [["Temperature",3500,440],["Tint",0,14],["Exposure2012",0,.38],["Highlights2012",0,32]] as const) {
    for(const sign of [-1,1]) {
      const fit=correction(" ILCE-7rm2 ",control,base,base+sign*amount)!
      assert.equal(fit.coefficients.length,48)
      assert.ok(resolveResponse(fit.coefficients)!.every(Number.isFinite))
      assert.equal(correction("ILCE-7RM2",control,base,base+sign*amount*2),undefined)
    }
  }
  assert.equal(correction("ILCE-7RM2","Temperature",2700,3000),undefined)
  assert.equal(correction("ILCE-7RM2","__proto__",0,1),undefined)
})
