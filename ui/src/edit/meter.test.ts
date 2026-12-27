import assert from "node:assert/strict"
import test from "node:test"
import {exposureTable} from "./exposure.ts"
import {measure,type DisplayTransfer} from "./meter.ts"

const neutral:DisplayTransfer={sat:1,detail:0,clarity:0,tables:[]}
const gray=(value:number)=>[value,value,value,255]
const row=(...colors:number[][])=>({width:colors.length,height:1,pixels:new Uint8ClampedArray(colors.flat())})

test("only true black and fully saturated channels count, excluding transparency",()=>{
  const sample=row(gray(0),gray(1),gray(254),gray(255),[255,23,200,255],[0,0,0,0],[255,255,255,0])
  const result=measure(sample,null)
  assert.equal(result.count,5)
  assert.equal(result.shadows,1)
  assert.equal(result.highlights,2)
  assert.equal(result.bins.l[0],2)
  assert.equal(result.bins.l[63],2)
})

test("fractional luma and the final gray stay in their expected bins",()=>{
  const {bins}=measure(row([255,0,0,255],gray(255),gray(4)),null)
  assert.deepEqual([bins.l[13],bins.l[63],bins.l[1]],[1,1,1])
})

test("a temporary transfer can clip or desaturate without mutating source pixels",()=>{
  const sample=row(gray(128),gray(63),[255,0,0,255])
  const initial=sample.pixels.slice()
  const estimate=measure(sample,{...neutral,tables:Array(3).fill([0,1,1])})
  assert.equal(estimate.highlights,2)
  assert.equal(estimate.bins.l[31],1)
  const mono=measure(sample,{...neutral,sat:0})
  assert.deepEqual(mono.bins.r,mono.bins.b)
  assert.equal(mono.highlights,0)
  const curve=measure(sample,{...neutral,tables:[[0,.25,1],[0,.25,1],[0,.25,1]]})
  assert.equal(curve.bins.l[16],1)
  assert.deepEqual(initial,sample.pixels)
  assert.equal(measure(sample,null).highlights,1)
})

test("inverted local masks protect both people and ignore a zero-size box",()=>{
  const sample=row(...Array.from({length:5},()=>gray(245)))
  const faces=[[0,.4,.2,.18],[.8,.4,.2,.18],[.5,.5,0,0]]
  const foreground=measure(sample,{...neutral,local:{key:"subject",amount:1,faces}})
  assert.equal(foreground.highlights,2)
  const background=measure(sample,{...neutral,local:{key:"background",amount:1,faces}})
  assert.equal(background.bins.l[61],2)
  assert.equal(background.bins.l[50],3)
})

test("JPEG exposure rolls off near white and preserves tonal order",()=>{
  const base=new Map([["Exposure2012",.3],["Shadows2012",44],["Highlights2012",-28]])
  const lift=exposureTable(1,base,null)
  assert.ok(lift[128]>.6 && lift[128]<.75)
  assert.ok(lift[200]>.85 && lift[200]<.98)
  assert.ok(lift[220]>lift[200])
  for(const ev of [-5,-1,.01,1,5]) {
    const table=exposureTable(ev,base,null)
    assert.ok(table.every((y,i)=>y>=0 && y<=1 && (!i || y>=table[i-1])))
    assert.ok(table.every((y,i)=>ev<0 ? y<=i/256 : y>=i/256))
  }
})

test("a camera response follows exposure through plateaus and stays bounded",()=>{
  const curve={baseline_ev:1.2,lut_x_log2_linear:[-14,-10,-6,-2,2],lut:[0,.02,.02,.72,.94]}
  const base=new Map([["Contrast2012",40],["Blacks2012",-8]])
  for(const ev of [-2,-.25,.25,2]){
    const values=exposureTable(ev,base,curve)
    assert.ok(values.every((x,i)=>x>=0 && x<=1 && (!i || x>=values[i-1])))
    assert.ok(values.every((x,i)=>ev<0 ? x<=i/256 : x>=i/256))
    assert.ok(ev<0 ? values[128]<.5 : values[128]>.5)
  }
})
