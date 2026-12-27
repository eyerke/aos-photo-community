import { useEffect, useRef, useState } from "react"
import { useNavigate, useSearchParams } from "react-router-dom"
import { ArrowLeft, ArrowRight, Aperture, Check, CirclePlay, Cloud, Heart, Image, Images, LockKeyhole, ScanFace, UserRound } from "lucide-react"
import { SessionKey } from "../components/PhotoCritique.tsx"
import { Feedback } from "../components/Feedback.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { ResourceLink } from "../components/ResourceLink.tsx"
import { api, waitJob, type Shoot } from "../lib/api.ts"
import { presetFor, remember, welcome, workflows, type Genre } from "../lib/welcome.ts"

const symbols = { weddings:Heart, portraits:UserRound, commercial:Aperture, personal:Image }
const titles = ["Your first edit", "What do you shoot?", "AI on your Mac", "Make it yours", "Ready to edit"]
export function WelcomePage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [step, setStep] = useState(params.get("resume")==="style" ? 4 : 0)
  const [genre,setGenre] = useState<Genre|null>()
  const [film,setFilm] = useState(false)
  const [offline,setOffline] = useState(false)
  const [connect,setConnect] = useState(false)
  const [busy,setBusy] = useState("")
  const [error,setError] = useState("")
  const heading = useRef<HTMLHeadingElement>(null)
  const task = useRef<AbortController|null>(null)
  useEffect(()=>{
    const controller = new AbortController()
    welcome(controller.signal).then(data=>{
      if (!controller.signal.aborted) setGenre(value=>value===undefined ? data.genre : value)
    }).catch(()=>{})
    return ()=>{controller.abort();task.current?.abort()}
  },[])
  useEffect(()=>{ heading.current?.focus({preventScroll:true}) },[step])
  function go(next:number) {
    setError("")
    setStep(next)
  }
  async function enter(destination:string) {
    if (task.current) return
    const controller = new AbortController()
    const signal = controller.signal
    task.current = controller
    setError("")
    setBusy("Opening…")
    try {
      await remember(genre)
      if (signal.aborted) return
      if (destination !== "sample") return navigate(destination,{replace:true})
      setBusy("Opening the sample shoot…")
      const sample = await api<{path:string;exists:boolean}>("/fixtures/sample-shoot",{signal})
      if (!sample.exists) throw new Error("Sample unavailable")
      const library = await api<{shoots:Shoot[]}>("/shoots",{signal})
      const existing = library.shoots.find(s=>s.path===sample.path && s.frame_count>0)
      let id = existing?.id
      if (!id) {
        const created = await api<{job_id:string}>("/shoots",{method:"POST",signal,
          body:JSON.stringify({path:sample.path,name:"Sample shoot",preset:presetFor(genre),workflow:"edit"})})
        const job = await waitJob(created.job_id, j=>{
          setBusy(["signals","grouping","rank","pick"].includes(j.step || "") ? "Finding the best frames…" :
            ["predict","edit","render"].includes(j.step || "") ? "Developing the photos…" : "Importing three RAWs…")
        },signal)
        id = (job.result as {shoot_id?:string})?.shoot_id
      }
      if (!id) throw new Error("Sample unavailable")
      if (!signal.aborted) navigate("/shoots/"+id+"/edit?guide=1",{replace:true})
    } catch {
      if (!signal.aborted) setError(destination==="sample" ? "Couldn’t open the sample. Check Shoots for an import in progress or use your own folder." : "Couldn’t save setup. You can still open Shoots.")
    } finally {
      task.current=null
      setBusy("")
    }
  }
  const start = <button className="tour-primary" disabled={!!busy} onClick={()=>void enter("sample")}><Images size={18}/>Try a sample shoot</button>
  return <main className="photo-welcome" data-testid="welcome">
    <div className="welcome-art">
      <button title="Stream from studioy.co" onClick={()=>{setOffline(false);setFilm(true)}}><CirclePlay size={21}/> Watch the film <span>0:30</span></button>
    </div>
    <div className="welcome-drag" data-tauri-drag-region=""/>
    <section className="welcome-sheet" aria-labelledby="welcome-title">
      <div className="welcome-tools">
        {step>0 && <button disabled={!!busy} onClick={()=>go(step-1)}><ArrowLeft size={16}/>Back</button>}
        <button disabled={!!busy} onClick={()=>void enter("/shoots")}>Skip to Shoots</button>
      </div>
      <div className="welcome-content" key={step}>
        {step===0 ? <img className="welcome-wordmark" src="/welcome/wordmark.png" alt="Studio—Y"/> :
          <div className="welcome-progress" aria-label={"Step "+step+" of 4"} role="img">
            {[1,2,3,4].map(n=><span key={n} data-active={n<=step}/>)}
          </div>}
        <h1 id="welcome-title" tabIndex={-1} ref={heading}>{titles[step]}</h1>
        {step===0 && <>
          <p>Try local AI on three included RAW photos, or set up your presets, style and optional OpenAI key.</p>
          <div className="welcome-choices">{start}
            <button className="tour-secondary" onClick={()=>go(1)} disabled={!!busy}>Personalize setup <ArrowRight size={16}/></button>
          </div>
          <small><LockKeyhole size={14}/>No account or API key needed</small>
        </>}
        {step===1 && <>
          <p>Choose a starting preset for new shoots. You can change it on every import.</p>
          <div className="genre-list" role="group" aria-label="Photography workflow">
            {(Object.keys(workflows) as Genre[]).map(key=>{
              const Icon=symbols[key]
              return <button key={key} aria-pressed={genre===key} onClick={()=>setGenre(genre===key ? null : key)}>
                <Icon size={20}/><span>{workflows[key][0]}<small>{workflows[key][1]}</small></span>
                {genre===key && <Check size={17}/>}
              </button>
            })}
          </div>
          <button className="tour-primary" onClick={()=>go(2)}>{genre ? "Continue" : "Use default preset"}</button>
        </>}
        {step===2 && <>
          <p>Find keepers, adjust light and color, and export without uploading your photos.</p>
          <div className="welcome-fact"><ScanFace/><div><strong>Local by default</strong><p>Focus, faces and blinks are checked here. Your originals stay untouched.</p></div></div>
          <div className="welcome-fact"><Cloud/><div><strong>Optional photo critique</strong><p>For a second opinion, you can send one preview to OpenAI after you review it. API charges may apply.</p></div></div>
          <div className="welcome-choices"><button className="tour-primary" onClick={()=>go(3)}>Continue</button>
            <button className="tour-secondary" onClick={()=>setConnect(true)}>Set up OpenAI</button></div>
        </>}
        {step===3 && <>
          <p>Teach Studio—Y Photo how you edit with a Lightroom Classic catalog, RAWs with XMP sidecars or finished edits.</p>
          <div className="welcome-fact"><Aperture/><div><strong>Your style stays on this Mac</strong><p>Review eligible edits before training. You can also start later from Presets.</p></div></div>
          <div className="welcome-choices"><button className="tour-primary" disabled={!!busy} onClick={()=>go(4)}>Start with a preset</button>
            <button className="tour-secondary" disabled={!!busy} onClick={()=>void enter("/onboarding?from=welcome")}>Set up your style</button></div>
        </>}
        {step===4 && <>
          <p>Try the included photos or choose a folder of your own. You’ll review every pick before export.</p>
          <div className="welcome-choices">{start}<button className="tour-secondary" disabled={!!busy} onClick={()=>void enter("/import")}>Import a folder</button></div>
          <small>Replay this tour anytime in Settings.</small>
        </>}
        {busy && <div role="status" className="welcome-job">{busy}
          {step===0 || step===4 ? <button onClick={()=>{task.current?.abort();navigate("/shoots",{replace:true})}}>Open Shoots</button> : null}</div>}
        {error && <div className="welcome-job" role="alert">{error}<button onClick={()=>navigate("/shoots",{replace:true})}>Open Shoots</button></div>}
      </div>
      <footer><Feedback/></footer>
    </section>
    <Modal open={film} onOpenChange={setFilm} title="Studio—Y Photo in 30 seconds" xl
      footer={<div className="flex justify-end"><button className="photo-resource" onClick={()=>setFilm(false)}>Close film</button></div>}>
      {film && !offline ? <video src="https://studioy.co/images/photo/welcome.mp4" controls autoPlay muted playsInline
        className="w-full rounded-lg" aria-label="A silent tour with on-screen titles" onError={()=>setOffline(true)}/> :
        <p>Film unavailable. <ResourceLink resource="film">Open in browser</ResourceLink> or try the sample shoot offline.</p>}
      <p className="mt-3">From import to delivery · Review picks, compare edits and export finished photos.</p>
    </Modal>
    <Modal open={connect} onOpenChange={setConnect} title="Set up OpenAI" footer={<div className="flex justify-end"><button className="photo-resource" onClick={()=>setConnect(false)}>Done</button></div>}>
      <p className="mb-4">For optional critiques only. API billing is separate from ChatGPT. You can manage or remove your key in Settings → Providers.</p>
      <SessionKey/>
    </Modal>
  </main>
}
