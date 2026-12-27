"""Bundled in the engine so the standalone gallery needs no extra assets."""

PAGE = r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>@title@ · Studio—Y Photo</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--ink:#222;--muted:#656565;--line:#e5e5e5;--tray:#f5f5f5;--gap:14px;--love:#db3155}
@media(prefers-color-scheme:dark){:root{--bg:#19191a;--ink:#f7f7f7;--muted:#bcbcbf;--line:#383839;--tray:#29292c;--love:#ff6484}}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--ink);margin:0;font:14px -apple-system,BlinkMacSystemFont,system-ui,sans-serif}
header,main,#empty{max-width:1620px;padding:0 5vw;margin:auto}
header>div,nav,nav>div,button,a,label,footer,#viewer>div,#share>div{display:flex;align-items:center;gap:10px}
header>div,nav,footer,#viewer>div,#share>div{justify-content:space-between}
button,a,input,textarea{border:0;color:inherit;background:transparent;font:inherit}
button,a{cursor:pointer;justify-content:center;min-height:40px;font-weight:550;text-decoration:none;border-radius:99px;padding:0 16px;white-space:nowrap}
button:hover,a:hover{background:var(--tray)}
button:disabled{opacity:.45;cursor:default}
.primary{background:var(--ink);color:var(--bg)}
.primary:hover{background:var(--ink);opacity:.86}
:focus-visible,label:focus-within{outline:3px solid #528ae0;outline-offset:3px}
svg{width:19px;height:19px;stroke:currentColor;stroke-width:1.8;fill:none;flex:none;stroke-linecap:round;stroke-linejoin:round}
header>div{margin-top:26px}
header b{letter-spacing:-.05em;font-size:18px;font-weight:640}
header b span{color:var(--muted);font-weight:420}
h1{font-size:clamp(30px,3.7vw,56px);letter-spacing:-.036em;margin:34px 0 22px;line-height:1.1;overflow-wrap:anywhere;font-weight:640}
nav{border-bottom:1px solid var(--line);margin-bottom:24px;flex-wrap:wrap}
nav>div{gap:22px}
nav button{padding:0 1px 14px;border-radius:0;color:var(--muted);border-bottom:2px solid transparent;gap:7px}
nav button:hover{background:none;color:var(--ink)}
nav button[aria-pressed=true]{color:var(--ink);border-color:currentColor}
nav button span{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}
label{border-radius:99px;background:var(--tray);padding:0 13px;color:var(--muted);margin-bottom:12px;max-width:100%}
input{width:180px;height:35px;padding:0;min-width:0;color:var(--ink)}
input:focus-visible{outline:none}
main{display:flex;flex-wrap:wrap;gap:20px var(--gap);padding-bottom:6vh}
article{position:relative;min-width:0;width:var(--width,100%)}
.view{display:block;padding:0;width:100%;text-align:left;border-radius:13px}
.view:hover{background:transparent}
.view img{width:100%;height:auto;display:block;border-radius:13px;background:var(--tray);object-fit:contain}
.view span{display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;color:var(--muted);padding:10px 2px 0;font-size:13px;font-weight:450}
.heart{width:44px;height:44px;padding:0}
article .heart{position:absolute;right:6px;top:6px;color:white}
article .heart svg{width:25px;height:25px;fill:rgba(0,0,0,.38);filter:drop-shadow(0 1px 3px #0004)}
article .heart:hover{background:#0002}
.heart[aria-pressed=true] svg,#favorites[aria-pressed=true] svg{fill:var(--love)}
#favorites[aria-pressed=true] svg{stroke:var(--love)}
#empty{text-align:center;padding-block:10vh}
#empty button{margin:auto;text-decoration:underline}
p{color:var(--muted);line-height:1.55}
dialog{background:var(--bg);color:var(--ink);border:none;max-width:none;max-height:none;padding:0}
dialog::backdrop{background:#0008}
body:has(dialog[open]){overflow:hidden}
#viewer{--tray:#282828;background:#101011;color:#fafafa;width:100vw;height:100dvh}
#viewer[open]{display:grid;grid-template-rows:auto minmax(0,1fr) auto}
#viewer>div,footer{padding:12px 3vw}
#viewer b{overflow-wrap:anywhere;text-align:center;font-weight:540}
#viewer img{width:100%;height:100%;min-height:0;object-fit:contain;touch-action:pan-y pinch-zoom}
#viewer .heart{border:1px solid #444}
#viewer button,#viewer a{min-width:44px;min-height:44px}
#viewer a{font-size:13px}
#position{font-variant-numeric:tabular-nums;color:#ccc}
#share{width:min(440px,92vw);max-height:92dvh;border-radius:22px;padding:24px}
h2{font-size:22px;letter-spacing:-.035em;margin:0}
#share button[aria-label]{padding:0;width:40px}
textarea{display:block;width:100%;resize:vertical;border-radius:12px;padding:12px;background:var(--tray);font:13px/1.6 ui-monospace,monospace}
#message{min-height:22px;font-size:13px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
[hidden]{display:none!important}
@media(max-width:620px){
 :root{--gap:8px}
 header>div{margin-top:14px}header b{font-size:16px}header b span{display:none}
 h1{margin:25px 0 20px}
 nav{gap:0;margin-bottom:14px}nav>div{order:2}label,input{width:100%}input{font-size:16px;height:40px}
 .view img{border-radius:9px}.view span{font-size:12px}main{row-gap:14px}
 article .heart{right:0;top:0}
 #viewer>div,footer{padding:8px 3vw;gap:5px}
 #viewer button,#viewer a,#share button{padding-inline:10px}
 #share{padding:18px}#share>div{gap:4px}
}
</style>
<body data-code="@code@">
<svg class="sr" aria-hidden="true"><defs>
<symbol id="heart" viewBox="0 0 24 24"><path d="M12 21C8 18 2 13 2 8a5.5 5.5 0 0 1 10-3 5.5 5.5 0 0 1 10 3c0 5-6 10-10 13Z"/></symbol>
<symbol id="x" viewBox="0 0 24 24"><path d="M6 6l12 12M6 18 18 6"/></symbol>
</defs></svg>
<header><div><b>Studio—Y <span>Photo</span></b><button class="primary" id="send" disabled>Share favorites</button></div>
<h1>@title@</h1>
<nav aria-label="Filter photos"><div>
<button id="all" aria-pressed="true">All photos <span></span></button>
<button id="favorites" aria-pressed="false"><svg aria-hidden="true"><use href="#heart"/></svg>Favorites <span></span></button></div>
<label><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg><input type="search" aria-label="Find a photo" placeholder="Find a photo"></label></nav>
<output class="sr" aria-live="polite"></output></header>
<main>@cards@</main>
<section id="empty" hidden><h2></h2><p></p><button>Show all photos</button></section>
<dialog id="viewer" aria-labelledby="caption">
<div><button id="close" aria-label="Close photo"><svg aria-hidden="true"><use href="#x"/></svg></button>
<b id="caption" aria-live="polite"></b><button class="heart" aria-label="Favorite this photo" aria-pressed="false"><svg aria-hidden="true"><use href="#heart"/></svg></button></div>
<img alt="Selected photo">
<footer><button id="prev" aria-label="Previous photo">←</button><span id="position"></span><a target="_blank" rel="noopener">Full JPEG ↗</a><button id="next" aria-label="Next photo">→</button></footer></dialog>
<dialog id="share" aria-labelledby="heading"><div><h2 id="heading">Share favorites</h2><button aria-label="Close favorites"><svg aria-hidden="true"><use href="#x"/></svg></button></div>
<p>Send this list to your photographer. Include the first line so they can match the originals.</p>
<textarea rows="6" readonly aria-label="Favorites list"></textarea><p id="message" role="status"></p>
<div><button id="save">Save text file</button><button id="copy" class="primary">Copy list</button></div></dialog>
<script>
const q=s=>document.querySelector(s),cards=[...document.querySelectorAll('article')],viewer=q('#viewer')
const code=document.body.dataset.code, key='sy-favorites-'+code, picked=new Set()
let list=cards,only=false,active,opening,stored=false
try{
  const prior=code && JSON.parse(localStorage.getItem(key))
  if(Array.isArray(prior)){
    stored=true
    const names=new Set(prior)
    for(const card of cards)if(names.has(card.dataset.name))picked.add(card)
  }
}catch{}
function mark(card){
  card.querySelector('.heart').setAttribute('aria-pressed',picked.has(card))
}
picked.forEach(mark)
// Fit rows to the intrinsic image ratios. Avoid a large solitary last frame.
function layout(){
  const main=q('main'),style=getComputedStyle(main)
  const w=main.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight)
  if(w<=0)return
  const gap=parseFloat(style.columnGap),target=w<550?w*.48:Math.min(390,w*.4)
  const ratios=list.map(card=>Number(card.dataset.ratio)),n=ratios.length
  const cost=new Array(n+1).fill(Infinity),ends=[]
  cost[n]=0
  for(let i=n-1;i>=0;i--){
    let sum=0
    for(let j=i;j<Math.min(i+(w<550?2:8),n);j++){
      sum+=ratios[j]
      const height=(w-(j-i)*gap)/sum
      const score=cost[j+1]+Math.pow(Math.log(height/target),2)+(j===i && n>1 ? .23 : 0)
      if(score<cost[i]){cost[i]=score;ends[i]=j+1}
    }
  }
  for(let i=0;i<n;){
    const end=ends[i],sum=ratios.slice(i,end).reduce((a,b)=>a+b,0)
    const h=Math.min((w-(end-i-1)*gap)/sum,Math.max(target*1.65,Math.min(560,w)))
    for(;i<end;i++)list[i].style.setProperty('--width',Math.floor(h*ratios[i]*10)/10+'px')
  }
}
function counts(){
  q('#send').disabled=!picked.size
  q('#all span').textContent=cards.length
  q('#favorites span').textContent=picked.size
  q('output').textContent=list.length+' shown, '+picked.size+' favorites'
}
function filter(){
  const term=q('input').value.trim().toLowerCase()
  list=cards.filter(card=>{
    card.hidden=(only&&!picked.has(card))||!card.dataset.name.toLowerCase().includes(term)
    return !card.hidden
  })
  q('#all').setAttribute('aria-pressed',!only)
  q('#favorites').setAttribute('aria-pressed',only)
  q('#empty').hidden=!!list.length
  q('#empty h2').textContent=term?'No matching photos':'No favorites yet'
  q('#empty p').textContent=term?'Try a different filename.':'Tap the heart on a photo to add it here.'
  counts();layout()
}
function toggle(card){
  if(picked.has(card))picked.delete(card)
  else picked.add(card)
  try{
    if(code){
      localStorage.setItem(key,JSON.stringify([...picked].map(item=>item.dataset.name)))
      stored=true
    }
  }catch{stored=false}
  mark(card)
  if(viewer.open){
    q('#viewer .heart').setAttribute('aria-pressed',picked.has(card))
    counts()
  }else if(only){
    const i=list.indexOf(card)
    filter()
    const next=list[Math.min(i,list.length-1)]
    ;(next?next.querySelector('.heart'):q('#empty button')).focus()
  }else counts()
}
function show(index){
  if(!list.length)return
  index=(index+list.length)%list.length
  active=list[index]
  q('#viewer img').src=q('a').href=active.querySelector('img').src
  q('#caption').textContent=active.dataset.name
  q('#position').textContent=(index+1)+' / '+list.length
  q('#prev').disabled=q('#next').disabled=list.length<2
  q('#viewer .heart').setAttribute('aria-pressed',picked.has(active))
  if(!viewer.open){opening=active;viewer.showModal()}
}
for(const card of cards){
  card.querySelector('.view').onclick=()=>show(list.indexOf(card))
  card.querySelector('.heart').onclick=()=>toggle(card)
}
q('input').oninput=filter
q('#all').onclick=()=>{only=false;filter()}
q('#favorites').onclick=()=>{only=true;filter()}
q('#empty button').onclick=()=>{q('input').value='';only=false;filter();q('#all').focus()}
window.addEventListener('resize',layout)
filter()
q('#close').onclick=()=>viewer.close()
viewer.onclose=()=>{
  filter()
  const target=[active,opening,list[0]].find(card=>card&&!card.hidden)
  ;(target?target.querySelector('.view'):q('#empty button')).focus()
}
const step=delta=>show(list.indexOf(active)+delta)
q('#prev').onclick=()=>step(-1)
q('#next').onclick=()=>step(1)
q('#viewer .heart').onclick=()=>toggle(active)
viewer.onkeydown=e=>{
  if(e.altKey||e.ctrlKey||e.metaKey)return
  if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();step(e.key==='ArrowLeft'?-1:1)}
  if(e.key.toLowerCase()==='f'&&!e.repeat)toggle(active)
}
let touch
q('#viewer img').ontouchstart=e=>{touch=e.touches.length===1?e.touches[0]:null}
q('#viewer img').ontouchend=e=>{
  if(!touch||e.touches.length||window.visualViewport?.scale>1)return
  const dx=e.changedTouches[0].clientX-touch.clientX,dy=e.changedTouches[0].clientY-touch.clientY
  if(Math.abs(dx)>Math.max(55,Math.abs(dy)*1.5))step(dx<0?1:-1)
  touch=null
}
const text=q('textarea'),message=q('#message')
q('#send').onclick=()=>{
  const header=code?'Studio Y favorites / '+code+' / '+picked.size:'Favorites'
  text.value=[header,...cards.filter(card=>picked.has(card)).map(card=>card.dataset.name)].join('\n')
  message.textContent=stored?'No photos are sent.':'Save a copy before closing this page.'
  q('#share').showModal()
}
q('#share button').onclick=()=>q('#share').close()
q('#save').onclick=()=>{
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob([text.value],{type:'text/plain;charset=utf-8'}))
  link.download='Favorites.txt'
  document.body.append(link);link.click();link.remove()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}
q('#copy').onclick=async()=>{
  try{await navigator.clipboard.writeText(text.value);message.textContent='Copied. Paste the list into your message.'}
  catch{text.focus();text.select();message.textContent='Use Copy on the selected text, or save the file.'}
}
</script></body></html>"""
