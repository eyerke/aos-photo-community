"""Portable proof sheet with no dependency on the catalog, app or network."""
from html import escape
from pathlib import Path
from urllib.parse import quote

from aos_engine.exporting import publish_unique
from aos_engine.pipeline import _atomic_image_path


def write_gallery(folder: Path, files: list[str], title: str) -> Path:
    cards = []
    for name in files:
        path = Path(name)
        if path.parent != folder or path.suffix.lower() != ".jpg" or not path.is_file() or path.is_symlink():
            raise ValueError("A gallery image is missing or outside this delivery.")
        src = quote(path.name)
        cards.append(f'<button><img loading="lazy" decoding="async" src="{src}" alt="">'
                     f'<span>{escape(path.stem)}</span></button>')
    if not cards:
        raise ValueError("No JPEGs to review.")
    doc = _PAGE.replace("@count@", str(len(cards))).replace("@title@", escape(title)).replace("@cards@", "".join(cards))
    dest = folder / "Gallery.html"
    tmp = _atomic_image_path(dest)
    try:
        tmp.write_text(doc, encoding="utf-8")
        return publish_unique(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


_PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>@title@ · Studio—Y Photo</title>
<style>
*{box-sizing:border-box}body{background:#111313;color:#f6f3ef;margin:0;font:14px system-ui}
header,main{max-width:1680px;padding:0 4vw;margin:auto}header{padding-top:5vh}
small{letter-spacing:.16em;color:#b7c7c4;font-size:11px}
h1{font:clamp(38px,5vw,78px) Georgia;margin:14px 0 26px;letter-spacing:-.04em;overflow-wrap:anywhere}
nav,footer,dialog div{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
nav{padding-bottom:16px;color:#bdc5c3}input,button,a{border:1px solid #484c4b;background:transparent;color:inherit;border-radius:9px;padding:10px 14px;font:inherit;text-decoration:none}
input{max-width:100%;background:#1d2020;color:white}a,button{cursor:pointer}
button:hover,a:hover{background:#262a29} :focus-visible{outline:2px solid #8de3ce;outline-offset:3px}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(42vw,245px),1fr));gap:20px 12px;padding-bottom:6vh}
main button{padding:0;border:none;min-width:0;text-align:left}main img{width:100%;aspect-ratio:4/5;object-fit:contain;background:#090a0a;border-radius:6px}
span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:9px 5px;color:#bec6c4;font-size:12px}
dialog{width:100vw;height:100dvh;max-height:none;max-width:none;background:#0b0c0c;color:white;padding:0;border:0}
dialog[open]{display:grid;grid-template-rows:auto minmax(0,1fr) auto}dialog div,footer{padding:12px 3vw}
dialog img{width:100%;height:100%;min-height:0;object-fit:contain}b{overflow-wrap:anywhere}body:has(dialog[open]){overflow:hidden}
@media(max-width:520px){nav input{width:100%}button,a{font-size:12px;padding:10px}}
</style>
<header><small>Studio—Y Photo &nbsp; / &nbsp; PROOFS</small><h1>@title@</h1>
<nav><output aria-live="polite">@count@ photos</output><input type="search" aria-label="Find a photo" placeholder="Find a photo"></nav></header>
<main>@cards@</main>
<dialog aria-labelledby="caption"><div><b id="caption" aria-live="polite"></b><button id="close">Close</button></div>
<img alt="Selected photo"><footer><button id="prev">← Previous</button><a target="_blank" rel="noopener">Full JPEG ↗</a><button id="next">Next →</button></footer></dialog>
<script>
const q=s=>document.querySelector(s), cards=Array.from(document.querySelectorAll('main button')), dialog=q('dialog')
let list=cards,index=0
function show(i){
  index=(i+list.length)%list.length
  const card=list[index]
  q('dialog img').src=q('a').href=card.querySelector('img').src
  q('b').textContent=card.textContent+'  ·  '+(index+1)+' / '+list.length
  if(!dialog.open)dialog.showModal()
}
cards.forEach(card=>card.onclick=()=>show(list.indexOf(card)))
q('input').oninput=e=>{
  const term=e.target.value.trim().toLowerCase()
  for(const card of cards)card.hidden=!card.textContent.toLowerCase().includes(term)
  list=cards.filter(c=>!c.hidden)
  q('output').textContent=list.length?list.length+(list.length===1?' photo':' photos'):'No matching photos'
}
q('input').dispatchEvent(new Event('input'))
q('#close').onclick=()=>dialog.close()
q('#prev').onclick=()=>show(index-1)
q('#next').onclick=()=>show(index+1)
dialog.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();show(index+(e.key==='ArrowLeft'?-1:1))}}
</script></html>"""
