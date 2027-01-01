import {detailQuestion, rectangle, moveArea, readDetail, suggestedSpot, watchFaces, type Spot, wholeEffect, type Reading} from "../lib/studioDetail.ts"
import {brushSummary, colorSummary, explainBrush, handoffQuestion, interpret, meterQuestion, percent, readinessQuestion, type Analysis} from "../lib/studioMeter.ts"

test("Lightroom readiness preserves scope and separates an actual send command",()=>{
  assert.equal(readinessQuestion("What should I double-check before sending these to Lightroom?"),"shoot")
  assert.equal(readinessQuestion("Is my story ready for Lightroom Classic?"),"story")
  assert.equal(readinessQuestion("Can I send my shortlist to Lightroom?"),"shortlist")
  assert.equal(readinessQuestion("Which faces should I check in LR for my 5-star photos?"),"stars")
  for (const q of ["Finish in Lightroom","Send my story to Lightroom","Story to Lightroom",
    "Is my shot ready for Lightroom?","Check Lightroom readiness for my reception photos","Show me the XMP brush"])
    assert.equal(readinessQuestion(q),undefined,q)
  assert.match(brushSummary({original:2,matched:1,disabled:0,invalid:1}),/2 face brushes.*1 uses.*1 invalid/)
  assert.equal(brushSummary(),"")
  assert.equal(colorSummary({asShot:0,inactive:0}),"")
  assert.match(colorSummary({asShot:0,balanced:1,inactive:0}),/1 photo uses balanced light/)
  assert.match(colorSummary({asShot:1,matched:2,inactive:0}),/1 photo uses As Shot.*2 photos use refined color/)
  assert.match(colorSummary({asShot:1,inactive:2}),/1 photo uses As Shot.*2 earlier choices/)
})

test("Lightroom face questions read the approved brush only",()=>{
  for(const q of ["Will this look the same in Lightroom?", "What brush will Lightroom get?",
    "Why is my Lightroom face brush weaker?", "Show me the XMP mask", "Would it look brighter in ACR?"])
    assert.equal(handoffQuestion(q),true,q)
  for(const q of ["Finish in Lightroom","Use the XMP mask","Show the XMP brush and apply it",
    "Match Studio lift","Show me the histogram","Why is her face dark?"])
    assert.equal(handoffQuestion(q),false,q)
  assert.match(explainBrush(undefined), /couldn’t verify/)
  assert.match(explainBrush(null), /no Studio face brush/)
  assert.match(explainBrush({enabled:false}), /turned off/)
  const brush={enabled:true as const,studioEV:1.12,xmpEV:0.38,matched:true}
  assert.match(explainBrush({...brush,matched:false,xmpEV:1.12}), /same face brush/)
  const answer=explainBrush({...brush,atApproval:{studioGain:19,firstGain:52,matchedGain:18}})
  assert.match(answer, /0\.38 EV.*1\.12 EV/)
  assert.match(answer, /19 levels.*52.*18/)
  assert.match(answer, /can still differ/)
})
import assert from "node:assert/strict"
import test from "node:test"
import {appliedLook} from "./appliedLook.ts"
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

test("the saved photo determines the look label independently of the next profile",()=>{
  const looks=[{id:"ey",version:"1.0.0",display_name:"Starter Profile",name:"SP"}]
  const saved={frame_id:"a",preset:"ey@1.0.0",model_version:"lgbm-personal-catalog-1.227.0",sliders:[{source:"preset"}]}
  assert.equal(appliedLook("b",saved,looks),undefined)
  assert.equal(appliedLook("a",saved,looks)?.label,"Starter")
  assert.equal(appliedLook("a",{...saved,preset:"ey@0.7.0"},looks)?.label,"ey@0.7.0")
  assert.equal(appliedLook("a",{...saved,model_version:"personal-a"},looks)?.label,"Personal")
  assert.equal(appliedLook("a",{...saved,sliders:[{source:"xmp"},...saved.sliders]},looks)?.label,"XMP")
  assert.equal(appliedLook("a",{...saved,sliders:[{source:"sync"}]},looks)?.label,"Synced")
})


test("Studio separates brightness, color and questions from directions to edit",()=>{
  assert.equal(meterQuestion("Am I losing detail in the shadows?")?.end,"low")
  assert.equal(meterQuestion("Are my highlights blown out?")?.view,"RGB")
  assert.equal(meterQuestion("Is the red channel clipping?")?.view,"Red")
  assert.equal(meterQuestion("Show me the luminance histogram")?.view,"Light")
  assert.equal(meterQuestion("Explain the histogram")?.explain,true)
  for(const request of ["Reduce the highlights", "Export this", "Show me the histogram and brighten it", "Make this less red"]) assert.equal(meterQuestion(request),undefined)
})

test("Studio reports color limits separately from white and compares actual renders",()=>{
  const measurement:Analysis={filename:"test",camera:"",lens:"",aperture:0,shutter:0,iso:0,channels:[],dark:10,bright:0.005,end:"high",edges:{Red:[0,2],Green:[0,0],Blue:[0,0],Light:[0,0]},baseline:{RGB:[6,0.05],Red:[0,1],Green:[0,0],Blue:[0,0],Light:[0,0]}}
  assert.match(interpret(measurement,"RGB"),/white in <0.01%.*0.05%.*Red.*2%/)
  assert.match(interpret(measurement,"Red"),/255 in 2%.*1%/)
  assert.doesNotMatch(interpret(measurement,"Light"),/Red|white/)
  assert.equal(percent(99.999),">99.99%")
})

test("everyday questions and a photographer’s spot meter stay local and never become edit commands",()=>{
  assert.deepEqual(detailQuestion("Am I losing detail in her wedding dress?"),{subject:"dress",end:"high"})
  assert.deepEqual(detailQuestion("Did we blow out her dress?"),{subject:"dress",end:"high"})
  assert.deepEqual(detailQuestion("Check the shadows on his suit"),{subject:"suit",end:"low"})
  assert.deepEqual(detailQuestion("Please check the highlights on their faces."),{subject:"faces",end:"high"})
  assert.equal(detailQuestion("Is his face too dark?")?.end,"low")
  assert.equal(detailQuestion("Could you open the spot meter?")?.end,"high")
  assert.equal(detailQuestion("Check this area")?.end,"high")
  for(const other of ["Swap this face", "Check the dress then export", "Show me the histogram",
    "Are their eyes closed?", "Did we select the dress?", "Check focus on her face", "Check for dust on the sky",
    "Show me how to brighten the suit", "Is the background mask too dark?", "Check their smiles and crop this"]){
    assert.equal(detailQuestion(other),undefined,other)
  }
})

test("area geometry stays on the oriented image after click, reverse drag, movement and zoom",()=>{
  assert.deepEqual(rectangle({x:1,y:0},{x:1,y:0}),{left:.85,right:1,top:0,bottom:.15})
  const box=rectangle({x:.75,y:.75},{x:.25,y:.25})
  assert.deepEqual(box,{left:.25,right:.75,top:.25,bottom:.75})
  assert.deepEqual(moveArea(box,"ArrowLeft",.5),{left:0,right:.5,top:.25,bottom:.75})
  const smaller=moveArea(box,"-",0)
  assert.ok(smaller.top>.25 && smaller.bottom<.75)
  const larger=moveArea(smaller,"+",0)
  assert.ok(Math.abs(larger.left-.25)<1e-6)
  let active=box
  for(let i=0;i<40;i++)active=moveArea(active,"=",0)
  assert.deepEqual(active,{left:0,top:0,right:1,bottom:1})
})

test("small differences stay inconclusive and regional gains do not hide whole-photo losses",()=>{
  function read(black:number,white:number,blue=white):Reading{
    const pair:[number,number]=[black,white]
    return {pixels:100000,meter:{RGB:pair,Red:pair,Green:pair,Blue:[black,blue],Light:pair}}
  }
  assert.match(readDetail(read(0,.16,1.28),"high"),/Blue/)
  assert.match(readDetail(read(0,.16),"high",read(0,.16)),/No visible change/)
  assert.match(readDetail(read(0,.16),"high",read(0,.16),{meanAbsoluteRGB:.008,percentChangedBy4:0}),/keep Current/)
  assert.doesNotMatch(readDetail(read(0,.16),"high",read(0,.16),{meanAbsoluteRGB:6,percentChangedBy4:82}),/keep Current/)
  assert.doesNotMatch(readDetail(read(0,.16),"high",read(0,.16),null),/keep Current/)
  assert.match(readDetail(read(0,.04),"high",read(0,.03)),/barely moved/)
  assert.match(readDetail(read(0,5),"high",read(0,1)),/More of this area/)
  assert.match(readDetail(read(0,.3),"high",read(0,1)),/from 1% to 0.3%/)
  assert.match(wholeEffect(read(1,1),read(2,.2),"high")!,/black rises from 1% to 2%/)
  assert.match(wholeEffect(read(1,1),read(.2,2),"low")!,/white rises from 1% to 2%/)
  assert.equal(wholeEffect(read(1,1),read(1.004,.1),"high"),undefined)
})

const cue = (label:string,kind:Spot["kind"],left:number):Spot=>({
  label,kind,area:{left,top:.2,right:left+.1,bottom:.3},
  current:{medianLight:90,pixels:1500,meter:{RGB:[0,0],Red:[0,0],Green:[0,0],Blue:[0,0],Light:[0,0]}}
})

test("a spatial reference does not guess identity or substitute a different person",()=>{
  const left=cue("Face 1","face",.1), right=cue("Face 2","face",.65), cheek=cue("Cheek 1","cheek",.14)
  const find=(words:string)=>suggestedSpot(detailQuestion(words)!,[left,cheek,right])
  assert.equal(find("Check the face on the left")?.spot,left)
  assert.equal(find("Show me the right face")?.spot,right)
  assert.equal(find("Check face 2")?.spot,right)
  assert.equal(find("Is face 2 too bright?")?.end,"high")
  assert.equal(find("Are our faces too dark?")?.spot,left)
  assert.equal(find("Check face 3"),undefined)
  assert.equal(find("Is her face too dark?"),undefined)
  assert.equal(find("Check her skin"),undefined)
  assert.equal(find("Is the sky blown out?"),undefined)
  assert.equal(detailQuestion("Show me the faces then export"),undefined)
  assert.equal(detailQuestion("Apply this to face 1"),undefined)
})

test("a local scan suggests visible evidence and abstains on tiny signals",()=>{
  const light=cue("Light fabric","light",.4), sky=cue("Sky","sky",.2)
  const scan=detailQuestion("What should I check first?")!
  assert(scan.scan)
  assert.equal(suggestedSpot(scan,[light,sky]),undefined)
  light.current.meter.RGB=[0,15]
  sky.current.meter.Red=[0,33]
  assert.equal(suggestedSpot(scan,[sky,light])?.spot,light)
  light.current.meter.RGB=[0,0]
  assert.equal(suggestedSpot(scan,[sky,light])?.spot,sky)
  sky.current.pixels=84
  assert.equal(suggestedSpot(scan,[sky,light]),undefined)
  assert.equal(suggestedSpot(detailQuestion("Did we blow out the dress?")!,[sky,light])?.spot,light)
})

test("a full-frame change explains the effect on other face boxes, skipping uncertain matches",()=>{
  const a=cue("Face 1","face",.05), b=cue("Face 2","face",.45), sky=cue("Sky","sky",.7)
  const dark={...a.current,medianLight:64}
  const both=[{...a,trial:dark},{...b,trial:dark}]
  assert.match(watchFaces(both,sky.area)!,/Both face areas get darker/)
  assert.match(watchFaces(both,b.area)!,/Face 1 also gets darker/)
  assert.equal(watchFaces([{...a,trial:null},{...b,trial:{...dark,medianLight:84}}],sky.area),undefined)
  assert.equal(watchFaces([{...sky,trial:dark}],b.area),undefined)
})

import {direction, evaluateTrial, lightingQuestion, type LightingTrial} from "../lib/studioLighting.ts"

test("lighting questions keep the requested group and leave corrections to the planner",()=>{
  assert.equal(lightingQuestion("Do these photos look consistent?"),"shoot")
  assert.equal(lightingQuestion("Check the lighting across this shoot"),"shoot")
  assert.equal(lightingQuestion("Compare color in the saved story"),"story")
  assert.equal(lightingQuestion("Are my edited photos evenly lit?"),"edited")
  assert.equal(lightingQuestion("Find exposure outliers in my shortlist"),"shortlist")
  assert.equal(lightingQuestion("Review my five-star photos for white balance shifts"),"stars")
  for(const command of ["Darken this photo", "Check the lighting on her face", "Fix the lighting on all photos", "Compare this photo to the story", "Find exposure outliers in reception photos", "Lighting check and edit them"])assert.equal(lightingQuestion(command),undefined)
  assert.equal(direction("light",-1),"darker")
  assert.equal(direction("tint",1),"more magenta")
})

test("lighting trials must have measured improvement and keep warnings about the rest of the frame",()=>{
  const current={pixels:1000,meter:{RGB:[0,0]}} as Reading
  const sample={current,whole:{pixels:1000,meter:{RGB:[12,0]}},details:[],preferred:true,before:-9,after:-5} as unknown as LightingTrial
  const result=evaluateTrial(sample)
  assert.equal(result.closer,true)
  assert.match(result.effects,/Near black/)
  assert.equal(evaluateTrial({...sample,preferred:false}).closer,false)
  for(const after of [null,9,10,-12,-8.9])assert.equal(evaluateTrial({...sample,after}).closer,false)
})

import {
  faceLightQuestion, unresolvedLightSet,
  faceNote,
  faceSetting,
  type FaceTrial,
  type FaceCue,
} from "../lib/studioLighting.ts"

test("a face lighting search preserves explicit scope and leaves single-photo questions and commands alone", () => {
  for (const [text, scope, faces] of [
    ["Find backlit portraits in my shortlist", "shortlist", "shade"],
    ["Where are faces in shadow?", "shoot", "shade"],
    ["Are there any faces too bright?", "shoot", "bright"],
    ["Could you review my saved story for clipped faces?", "story", "bright"],
    ["Check face lighting across the edited photos", "edited", "all"],
    ["Check my 5-star photos for overexposed faces", "stars", "bright"],
    ["show me dark faces in this shoot", "shoot", "shade"],
    ["Which photos have faces in the shade?", "shoot", "shade"],
  ])
    assert.deepEqual(faceLightQuestion(text), { scope, faces }, text)
  for (const text of [
    "Check face 2",
    "check the lighting on her face",
    "Check faces in this photo",
    "find backlit photos in reception photos",
    "Lift shadows on dark faces",
    "Check face lighting and fix them",
    "Find dark faces in my rejected photos",
    "Show me the histogram",
  ])
    assert.equal(faceLightQuestion(text), undefined, text)
})
test("face light warns about portability, local controls and group impact", () => {
  const cue = { reading: { median: 42 } } as FaceCue
  const trial = {
    after: { median: 50 },
    effective: 0.85,
    control: "subject",
    otherShift: 8,
    caution: null,
  } as FaceTrial
  assert.equal(faceSetting(trial), "Subject light 85%")
  assert.match(faceNote(cue, trial), /won’t transfer to Lightroom/)
  assert.match(faceNote(cue, trial), /Another face area shifts by 8/)
  const global = { ...trial, control: "Exposure2012", effective: -0.16, caution: "shadows" } as FaceTrial
  assert.equal(faceSetting(global), "Exposure -0.16 EV")
  assert.match(faceNote(cue, global), /whole photo/)
  assert.match(faceNote(cue, global), /near black/)
})

test("revisit intentional light in exactly the requested collection", () => {
  assert.deepEqual(faceLightQuestion("Show me the lighting I kept."), {scope:"shoot",faces:"all",kept:true})
  assert.deepEqual(faceLightQuestion("Review kept lighting in my shortlist"), {scope:"shortlist",faces:"all",kept:true})
  assert.deepEqual(faceLightQuestion("Revisit intentional shadows in my saved story"), {scope:"story",faces:"shade",kept:true})
  assert.deepEqual(faceLightQuestion("Find my intentional highlights on five-star photos"), {scope:"stars",faces:"bright",kept:true})
  for (const command of ["Apply the lighting I kept", "Review kept lighting in the reception", "Show me the lighting I kept and export it", "Keep these photos"])
    assert.equal(faceLightQuestion(command), undefined)
})

import { intentionalLight } from "../lib/studioLighting.ts"
test("single photo intent does not treat an instruction about the gallery as a personal rule", () => {
  assert.equal(intentionalLight("That silhouette was intentional."), "shade")
  assert.equal(intentionalLight("Please keep them in the shadows"), "shade")
  assert.equal(intentionalLight("Those highlights are on purpose"), "bright")
  assert.equal(intentionalLight("Leave this lighting alone."), "all")
  assert.equal(intentionalLight("Keep this light"), "all")
  for (const text of ["Make this a silhouette", "Apply this light to the gallery", "Keep these photos", "Keep this light across the whole shoot", "Raise the shadows"]) assert.equal(intentionalLight(text),undefined)
})

test("requests for individual lighting previews stay in the requested collection",()=>{
  for(const [text,scope,faces] of [
    ["Can you fix dark faces in my edited photos?", "edited","shade"],
    ["Preview fixes for backlit portraits in my shortlist","shortlist","shade"],
    ["brighten faces in the shadows","edited","shade"],
    ["Fix clipped faces across my five-star photos","stars","bright"],
    ["Balance face lighting on this shoot","shoot","all"],
  ]) assert.deepEqual(faceLightQuestion(text),{scope,faces,set:true},text)
  for(const text of ["fix her face","fix dark faces in the reception","fix dark faces in my saved story","fix dark faces and export","brighten overexposed faces","fix dark faces except the bride"])
    assert.equal(faceLightQuestion(text),undefined,text)
})

test("a partial request cannot become a generic adjustment",()=>{
  for (const text of ["Fix dark faces except the bride","fix dark faces in my saved story","Brighten clipped faces","Balance face exposure","Fix face lighting on this photo"])
    assert.ok(unresolvedLightSet(text),text)
  for (const text of ["fix dark faces","Bring up backlit faces across my shortlist","Fix the background","find faces in the shade"])
    assert.equal(unresolvedLightSet(text),false,text)
})

import {agentSearch,apart,relatedQuestion,unresolvedRelated} from "../lib/studioMoments.ts"
test("visual search understands moments, exact scopes and the other camera",()=>{
 for(const [text,mode,scope,other] of [
  ["More like this", "similar","shoot",false],["Show me photos like this one in my shortlist","similar","shortlist",false],
  ["Show me the same moment from the other camera","moment","shoot",true],
  ["What did my second shooter get?", "moment","shoot",true],
  ["Find alternate angles of this moment in the shortlist from my other camera","moment","shortlist",true],
  ["Show me more like this photo","similar","shoot",false],
  ["Find other angles of this moment from my edited photos","moment","edited",false],
  ["Find shots from this scene in my 5-star photos","moment","stars",false],
  ["Edit the rest of this scene like this","moment","shoot",false],
  ["Could you show me similar pictures from the other camera in my shortlist?","similar","shortlist",true],
 ]) assert.deepEqual(relatedQuestion(String(text)),{mode,scope,other},String(text))
 for(const q of ["More like this but skip the bride","Same moment except rejects","Find similar frames from reception"])assert.ok(unresolvedRelated(q),q)
 for(const q of ["Edit all reception photos like this image","Compare nearby frames","Find dark faces","Same look for the rest","Show my story"]) {
   assert.equal(relatedQuestion(q),undefined)
   assert.equal(unresolvedRelated(q),false)
 }
 assert.equal(agentSearch({intent:"related",target:"f",scope:"group",mode:"moment",group:[]}),undefined)
 assert.deepEqual([null,-12,78,95,0,4000].map(apart),["Time unknown","12s earlier","78s later","1m later","Same second","1h later"])
})

import {proofQuestion,cueText,individualQuestion,photoRequest,versionCount,resumeQuestion,type Trial} from "../lib/studioProofs.ts"
test("review recovery is local and scoped to an unambiguous request", () => {
  for (const q of ["Please resume my review", "Pick up where I left off", "Continue our saved batch review", "Reopen the last photo review"]) assert.ok(resumeQuestion(q), q)
  for (const q of ["resume the import", "what is my last review", "resume my review then apply", "continue my review of the bride", "resume my last export"]) assert.equal(resumeQuestion(q), false, q)
})
test("batch proof questions do not absorb editing, exceptions or export commands",()=>{
  for(const q of ["Check every photo before applying","Show me the contact sheet","Which ones might lose detail?","Check these for clipping","Compare the whole set","Review all of them","Preview every edit"]) assert.ok(proofQuestion(q),q)
  for(const q of ["check these for clipping except the ceremony","review all of them and export","make a contact sheet","check the lighting","show me the histogram","check only reception", "edit every shot"])assert.equal(proofQuestion(q),false,q)
  assert.equal(cueText({before:{Red:[0,1],Blue:[0,1],Green:[0,2]},after:{Red:[0,2],Blue:[0,1],Green:[0,4]}} as unknown as Trial,"colorHighlights"),"Bright colors · Green · 2% → 4%")
})

import {adjustedLabel,balanceQuestion,castLabel,colorSampleQuestion,lightroomColorQuestion,xmpProofQuestion,moveNeutral} from "../lib/studioBalance.ts"
test("Lightroom color comparison requires a single request and leaves handoff alone",()=>{
 for (const q of ["Why does this look orange in Lightroom?", "Why are my colours different in Lightroom Classic?", "Will my colors match in LR?", "Please compare Lightroom color", "Can you check WB in Camera Raw?", "preview as-shot WB vs. XMP", "Reset XMP color", "try the camera’s white balance for this photo", "compare ACR vs Studio"])assert.ok(lightroomColorQuestion(q),q)
 for(const q of ["Match Lightroom exposure","Compare the light in Lightroom","Why does this look darker in LR?","check XMP brightness","Make this photo look the same in Lightroom","Make my Lightroom edit match my Studio preview","Refine the XMP color","Fine-tune Lightroom WB on this photo"])assert.equal(lightroomColorQuestion(q),true,q)
 for(const q of ["Finish in Lightroom", "Use camera WB on everything", "Do not fix Lightroom color", "Set WB to 4600", "Why is this yellow?", "Compare Lightroom color and export", "use As Shot WB on both frames", "check WB on my selects", "compare color profiles", "open Lightroom"])assert.equal(lightroomColorQuestion(q),false,q)
})
test("white balance routes a single request without absorbing a scope, negation or numeric edit",()=>{
 for (const q of ["Check white balance","Why does this look so yellow?","Fix the color cast","White balance","Please use the eyedropper","Can you check WB?","this is too orange","remove the green cast","Why is everything pink?","set white balance on this photo","make the whites white again"])assert.ok(balanceQuestion(q),q)
 for(const q of ["make every photo cooler","do not fix the color cast","fix white balance and export","WB +400","temperature 5300K","white balance on all of them","apply the white balance from this to the reception","brighten the whites","check the lights","make skin white","adjust tint +5"])assert.equal(balanceQuestion(q),false,q)
 assert.deepEqual(moveNeutral({x:.999,y:0},"ArrowRight",true),{x:1,y:0})
 assert.deepEqual(moveNeutral({x:.5,y:0},"ArrowLeft"),{x:.49,y:0})
 assert.equal(castLabel([155,140,119]),"Warm")
 assert.equal(castLabel([151,178,159]),"Green")
 assert.equal(castLabel([165,142,161]),"Magenta")
 assert.equal(castLabel([169,169,167]),"Near neutral")
 assert.equal(adjustedLabel([226,222,175],[220,222,207]),"Less warm")
 assert.equal(adjustedLabel([180,175,159],[180,175,172]),"Less warm")
 assert.equal(adjustedLabel([180,175,159],[180,175,173]),"Near neutral")
 assert.ok(balanceQuestion("It's too blue"))
 assert.ok(!balanceQuestion("It's too blue",true))
 assert.ok(!balanceQuestion("This photo looks too orange",true))
 assert.ok(balanceQuestion("Check white balance",true))
 assert.ok(balanceQuestion("Why is this too blue?",true))
})

import { critiqueQuestion, finding, ink, type Feature } from "../lib/studioCritique.ts"
test("Requests to critique a pending preview do not swallow an edit, approval, negation or group",()=>{
 for(const text of ["Check this edit", "How does this look?", "Did I go too far?", "Please critique my preview", "Is that too much?", "What should I consider next?"]) assert.equal(critiqueQuestion(text),"auto",text)
 assert.equal(critiqueQuestion("How do the faces look?"),"face")
 assert.equal(critiqueQuestion("Check the background"),"background")
 assert.equal(critiqueQuestion("What did that do to her skin?"),"cheek")
 for(const text of ["Critique the set","Check this edit and apply it","don't check my edit","check all the faces","Show me the histogram","Change the background", "How do I export this?", "review my edit and send it to Lightroom"])assert.equal(critiqueQuestion(text),undefined,text)
})
test("Critique copy describes a measured area and avoids a color target",()=>{
 const proposal={before:70,after:88,redGreen:-3,yellowBlue:-9,colorShift:9.5,spreadBefore:30,spreadAfter:29,compressed:false,edges:[]}
 const region:Feature={label:"Face 2",kind:"face",area:null,proposed:proposal}
 assert.match(finding(region,false),/brighter and bluer/)
 assert.equal(ink(.007),"<0.01%")
 region.proposed={...proposal,edges:[{end:"black",channel:"Blue",was:1,now:21,gentle:4}]}
 assert.match(finding(region,false),/blue channel rose from 1% to 21%/)
 assert.match(finding(region,true),/4%.*down from 21%/)
 assert.match(finding(region,false,[],true),/blue tones.*shadows.*face/)
 assert.doesNotMatch(finding(region,true,[],true),/channel|%|Lab|EV/)
})

test("Critique reports differences between the face and background, and warns before clipping",()=>{
 const base={before:192,after:230,colorShift:4,redGreen:3,yellowBlue:-2,compressed:true,spreadBefore:42,spreadAfter:20,edges:[]}
 const face:Feature={kind:"face",label:"Face",area:null,proposed:base}
 assert.match(finding(face,false),/closer together/)
 face.proposed={...base,compressed:false}
 const background={...face,kind:"background",proposed:{...base,after:190,compressed:false}}
 assert.match(finding(face,false,[face,background]),/background sample stayed close/)
})

import { priority, reviewPeople, type Critique } from "../lib/studioCritique.ts"
test("Group reviews ask before selecting a face, even with only one cheek or a flagged person", () => {
  const sample = (kind:string,label:string):Feature => ({
    kind, label, area: kind==="whole" ? null : {left:.1,top:.2,right:.3,bottom:.4},
    proposed:{before:100,after:150,redGreen:1,yellowBlue:1,colorShift:1,compressed:false,spreadBefore:56,spreadAfter:50,edges:[]}
  })
  const whole = sample("whole","Whole photo"), one = sample("face","Face 1"), two = sample("face","Face 2")
  const cheek=sample("cheek","Cheek 2")
  cheek.proposed.compressed=true
  const data:Critique = {current:"",proposed:"",frame:"example",areas:[whole,one,two,cheek],attention:3,unavailable:[],changed:{percentChangedBy4:2}}
  assert.deepEqual(reviewPeople(data.areas).map(p=>[p.face,p.cheek]),[[1,-1],[2,3]])
  assert.equal(priority(data,"auto"),3)
  assert.equal(priority(data,"cheek"),-1)
  assert.equal(priority(data,"face"),-1)
  data.areas=[whole,two,cheek]
  assert.equal(priority(data,"cheek"),2)
  data.areas=[whole,one]
  assert.equal(priority(data,"cheek"),1)
  data.areas=[whole]
  assert.equal(priority(data,"cheek"),0)
})

test("Detail questions target an estimate without taking edit or delivery instructions",()=>{
  for(const text of ["How does her dress look after this edit?", "What did that do to the white gown?", "Check light fabric"])
    assert.equal(critiqueQuestion(text),"light",text)
  for(const text of ["What did that do to his suit?", "How does the dark fabric look?", "Check the tux"])
    assert.equal(critiqueQuestion(text),"dark",text)
  assert.equal(critiqueQuestion("Did that clip the sky?"),"sky")
  for (const text of ["Did we blow out her dress?", "Did I crush the blacks in his suit?", "Check the sky", "Check the white suit","Check the black dress", "Did that blow out her dress and his face?", "Save the sky", "Check the dress then apply to all","Check every dress", "Please don't check the sky"])
    assert.equal(critiqueQuestion(text),undefined,text)
})

import {galleryQuestion,partition,type Gallery} from "../lib/studioGallery.ts"
test("Gallery questions honor explicit scope without intercepting edits or delivery",()=>{
  for(const [query,scope] of [
    ["What needs my attention before delivery?","shoot"],
    ["Gallery review","shoot"],
    ["What should I check before I export?","shoot"],
    ["Can you review my shortlist before Lightroom?","shortlist"],
    ["Check my 5-star photos","stars"],
    ["Preflight the edited gallery","edited"],
    ["What needs attention in my edited photos?","edited"],
    ["Review this gallery for lighting issues","shoot"],
  ])assert.equal(galleryQuestion(query),scope,query)
  for(const text of ["Don't check my gallery","Review this proposal","Check my gallery and export","Apply this to the gallery","Review the reception photos","Check this face","Check my saved story","Review selected photos","Check my shortlist except the portraits","Review my edits and send them"])assert.equal(galleryQuestion(text),undefined,text)
})
test("Keep ambiguous pairs and decisions out of the actionable gallery, preserve overlapping evidence gaps",()=>{
  const sample={rows:[{id:"face",face:0,nearby:0},{id:"kept",face:1},{id:"pair",nearby:1},{id:"outlier",nearby:2}],
   faces:{checks:[{kept:null},{kept:"receipt"}]},nearby:{checks:[{pair:true},{pair:true},{pair:false}]},unedited:["face"],incomplete:["face","missing"]} as unknown as Gallery
  const result=partition(sample)
  assert.deepEqual(result.attention.map(r=>r.id),["face","outlier"])
  assert.deepEqual(result.pairs.map(r=>r.id),["pair"])
  assert.deepEqual(result.kept.map(r=>r.id),["kept"])
  assert.equal(result.incomplete.length,2)
  assert.equal(result.unedited.length,1)
})

import {followGallery,groupTopics} from "../lib/studioGallery.ts"
test("Gallery follow-ups focus explicit overlapping lighting concerns and never request an edit",()=>{
  for(const [query, expected] of [
    ["Show me just the backlit ones","backlight"],["What about exposure jumps?","light"],
    ["Just the temperature shifts","warmth"],["Open the pairs","pairs"],["Show me the bright faces","white"],
    ["Crushed blacks","black"],["Show me the incomplete checks","incomplete"],
  ])assert.equal(followGallery(query),expected,query)
  for(const query of ["Fix the backlit ones","Show me the shadows and apply","Export the pairs","Show only backlit portraits from the reception","Don't show me the pairs"])
    assert.equal(followGallery(query),undefined,query)
  const g={rows:[{id:"kept",face:0},{id:"both",face:1,nearby:0},{id:"pair",nearby:1}],
    faces:{checks:[{kept:"abc",reason:"black"},{reason:"white"}]},nearby:{checks:[{axis:"light",pair:false},{axis:"light",pair:true}]},
    unedited:[],incomplete:[]} as unknown as Gallery
  const grouped=groupTopics(g,partition(g))
  assert.deepEqual(grouped.highlights.map(t=>[t.topic,t.count]),[["light",2],["white",1]])
})

import {galleryCorrection,type GalleryCard} from "../lib/studioGallery.ts"

test("Gallery corrections keep a single reason and preserve the last explicit group",()=>{
  const card:GalleryCard={sid:"a",job:"j",scope:"shortlist",focus:"backlight",highlights:[
    {topic:"backlight",count:40,example:"a",eligible:["a"]},{topic:"white",count:2,example:"b",eligible:["b"]},{topic:"warmth",count:4,example:"c",eligible:[]},
  ]}
  for(const text of [
    "Fix those but protect the highlights", "Brighten just the backlit ones without blowing out the whites",
    "Preview fixes for those with highlight protection", "Please lift those and keep the bright areas intact.",
    "Fix those but don’t blow out the highlights",
  ]) assert.deepEqual(galleryCorrection(text,card),{parent:"j",expected:["a"],topic:"backlight",care:"highlights"},text)
  assert.deepEqual(galleryCorrection("Pull back the hot highlights",card),{parent:"j",expected:["b"],topic:"white",care:"standard"})
  for(const text of ["Apply to those and export","Fix the backlit ones except the reception",
    "Fix those backlit faces in my shortlist and export","Fix those reds","Fix the pairs","Adjust those backlit ones",
    "Recover the blown highlights and protect the whites", "Brighten the highlights", "Tone down the backlit ones",
    "Fix backlit portraits from the ceremony only","Do not brighten those", "Fix those and keep the dress white",
  ]) assert.equal(typeof galleryCorrection(text,card),"string",text)
  for(const focus of [undefined,"attention","warmth","pairs","kept","unedited"] as const)
    assert.equal(typeof galleryCorrection("Fix those",{...card,focus}),"string")
  for(const text of ["Show the histogram","Brighten this photo","Check the lighting","Review my shortlist",
    "How do I export to Lightroom?"]) assert.equal(galleryCorrection(text,card),undefined)
})

test("Gallery correction follows the highlight switch unless protection is explicitly requested",()=>{
  const card:GalleryCard={sid:"a",job:"j",scope:"stars",focus:"black",protect:false,
    highlights:[{topic:"black",count:2,example:"A",eligible:["A","B"]}]}
  const fix={parent:"j",topic:"black",expected:["A","B"]}
  assert.deepEqual(galleryCorrection("Fix those",card),{...fix,care:"standard"})
  assert.deepEqual(galleryCorrection("Lift those but protect the highlights",card),{...fix,care:"highlights"})
  assert.deepEqual(galleryCorrection("Fix those",{...card,protect:true}),{...fix,care:"highlights"})
})

test("Face-only requests stay bound to the named gallery group and do not become a global lift",()=>{
  const card:GalleryCard={sid:"a",job:"j",scope:"stars",focus:"backlight",protect:false,
    highlights:[{topic:"backlight",count:2,example:"A",eligible:["A","B"]}]}
  const expected={parent:"j",topic:"backlight",expected:["A","B"],care:"face"}
  for(const text of ["Brighten those without touching the background","Lift just the faces","Brighten faces in the backlit ones",
    "Brighten those but leave the sky alone","Brighten only the backlit faces","Lift those with a face brush",
    "Brighten those and keep the background unchanged","Fix just the backlit ones with face fill"])
    assert.deepEqual(galleryCorrection(text,card),expected,text)
  assert.deepEqual(galleryCorrection("Fix those",{...card,faceOnly:true}),expected)
  assert.equal(typeof galleryCorrection("Brighten those without touching the background",{...card,focus:undefined}),"string")
  assert.equal(typeof galleryCorrection("Brighten those without touching the background and export",card),"string")
})

import {faceFillQuestion} from "../lib/studioLighting.ts"
test("Singular face requests refer only to the attached frame",()=>{
  for (const text of ["Brighten her face","Lighten just his face",
    "Lift this face without touching the background","Make their face a bit brighter","Fill the shadows on my face",
    "Dodge the face","Preview a face brush on this photo","Make her face brighter but leave the sky alone"])
    assert.equal(faceFillQuestion(text),true,text)
  for (const text of ["Brighten those faces","Don't brighten her face","Brighten her face and export",
    "Dodge every face","Apply the face brush to all the portraits","Check the face lighting","Show me her face"])
    assert.equal(faceFillQuestion(text),false,text)
})

test("lightroom samples require a clear scope and never reinterpret batch writes or edits",()=>{
  for (const [q,scope] of [
    ["Which photos might look different in Lightroom?", "shoot"],
    ["Check Lightroom color across my wedding","shoot"],
    ["Check my shortlist for Lightroom color shifts","shortlist"],
    ["Can you compare ACR WB on my 5-star photos?", "stars"],
    ["Preview XMP colour on the story", "story"],
    ["Which photos might look darker in Lightroom?", "shoot"],
    ["Which photos from my shortlist might look too bright in LR?", "shortlist"],
    ["Check Lightroom brightness across my wedding", "shoot"],
    ["Check my shortlist for Lightroom exposure differences", "shortlist"],
    ["Compare Camera Raw light and color on the story", "story"],
    ["Please check Lightroom lighting on my five star photos.", "stars"],
  ]) {
    assert.equal(colorSampleQuestion(q),scope,q)
    assert.equal(lightroomColorQuestion(q),false,q)
  }
  for (const q of ["Don't check Lightroom color across the shoot","Check LR color for my shortlist then write files","Finish in Lightroom","Apply camera WB to my story", "Compare Lightroom color", "Will my colors match in LR?", "Check colors on the reception", "Check my shortlist for Lightroom color shifts and export"])
    assert.equal(colorSampleQuestion(q), undefined, q)
  for (const q of ["Match light in Lightroom", "Apply Lightroom brightness to my shoot",
    "Don't check my shortlist for Lightroom brightness", "Check XMP light for my story then export",
    "Which photos in my shortlist could look darker in LR? Publish them", "Compare lighting across the wedding"])
    assert.equal(colorSampleQuestion(q), undefined, q)
})

test("face handoff questions stay separate from batch edits, copying and exports",()=>{
  for (const q of ["Why are their faces so dark in LR?", "Match faces in Lightroom", "Please fix the face brightness in Camera Raw", "Compare the light on the faces in Lightroom Classic", "Why does her face look brighter in Adobe?"])
    assert.equal(lightroomColorQuestion(q),true,q)
  for (const q of ["Match every face", "Copy her face to another photo", "Make faces brighter", "Swap faces in Lightroom", "Don't change faces in Lightroom", "Match faces in Lightroom and export everything"])
    assert.equal(lightroomColorQuestion(q),false,q)
})

test("Studio routes only explicit per-photo comparisons to the proof sheet", () => {
  for (const q of ["Let me choose a version for each photo","Use different versions on each frame","Hey, can I compare versions photo by photo?","Choose a different version per image"]) assert.ok(individualQuestion(q), q)
  for (const q of ["choose version 3", "compare versions on each photo then apply", "use different versions on all portraits", "show my versions", "export every version"]) assert.equal(individualQuestion(q), false, q)
})

test("Individual version requests keep numbers, adjustments and protected gaps separate", () => {
  assert.deepEqual(photoRequest("The third version and exposure +0.08", [1,3]), {take:3, correction:"exposure +0.08"})
  assert.deepEqual(photoRequest("Try version one!", [1,3]), {take:1, correction:""})
  assert.deepEqual(photoRequest("warmth +50", [1,3]), {correction:"warmth +50"})
  assert.deepEqual(photoRequest("Use version 1 and export", [1,3]), {take:1, correction:"export"})
  assert.throws(() => photoRequest("version two", [1,3]), /available/)
  assert.equal(versionCount([{take:3},{take:1},{take:3,adjusted:true}] as Trial[]), "Version 1 × 1 · Version 3 × 2")
})

test("One XMP proof has its own intent, separate from writing, color work and reading the brush receipt",()=>{
  for(const ask of ["How will this look in Lightroom?", "Show me how my photo will look in LR", "What would it look like in Camera Raw?", "Please preview this XMP", "Compare the Lightroom render with Studio", "Will this face look darker in Lightroom?", "Preview my edit in ACR"])
    assert.equal(xmpProofQuestion(ask),true,ask)
  for(const ask of ["How will these look in Lightroom?", "Compare Lightroom color", "Compare two photos in Lightroom", "Preview this in Lightroom and save", "Finish in Lightroom", "Apply this XMP", "Will this look the same in Lightroom?", "Don't preview this XMP", "Show me the Lightroom brush"])
    assert.equal(xmpProofQuestion(ask),false,ask)
})

test("Sony small exposure lifts are monotone and leave other responses unchanged",()=>{
  const camera={baseline_ev:1.2,lut_x_log2_linear:[-14,-10,-6,-2,2],lut:[0,.02,.16,.72,.94]}
  const base=new Map([["Exposure2012",.5]])
  const live=exposureTable(.35,base,camera,true)
  assert.notDeepEqual(live,exposureTable(.35,base,camera))
  assert.ok(live.every((v,i)=>v>=i/256 && v<=1 && (i===0 || v>=live[i-1])))
  for(const ev of [-1,0,1,2]) assert.deepEqual(exposureTable(ev,base,camera,true),exposureTable(ev,base,camera))
  assert.deepEqual(exposureTable(.35,base,null,true),exposureTable(.35,base,null))
})

test("Consistency shows one review per photo with two references and respects kept lighting", () => {
  const cue = { frames: ["a", "b", "c"], axis: "light", support: 2, difference: -9 }
  const g = {
    incomplete: [], unedited: [], rows: [{ id: "k", face: 0 }],
    faces: { checks: [{ kept: true }] },
    regionDrift: { checks: [cue, { ...cue, frames: ["k", "x", "y"] }] },
    nearby: { styleBreaks: [["d", "e", "f"]], checks: [
      { ...cue, frames: cue.frames.map((id) => ({ id })) },
      { ...cue, pair: true, frames: [{id:"p"},{id:"q"}] },
    ] },
  } as unknown as Gallery
  const result = partition(g).consistency
  assert.deepEqual(result.map((r) => r.id), ["d", "a"])
  assert.deepEqual(result[1].comparison?.references, ["b","c"])
  assert.equal(result[1].comparison?.kind, "region")
  assert.equal(followGallery("show me inconsistent photos"), "consistency")
  assert.equal(galleryQuestion("check my edits for consistency"), "edited")
  assert.equal(galleryQuestion("check my shortlist for consistency"), "shortlist")
})
