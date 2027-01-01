import { StudioChat } from "./components/StudioChat.tsx"
import { acknowledgeShoot } from "./lib/importFlow.ts"
import { createWorkspace, Workspace } from "./lib/photoWorkspace.ts"
import { QuickOpen } from "./components/QuickOpen.tsx"
import { ShortcutBrowser } from "./components/ShortcutBrowser.tsx"
import { FrameFocus, CullViewSlot, HeaderSearch, StatusContext, type ReviewFocus } from "./status.ts"
import { isTauri } from "@tauri-apps/api/core"
import { listen } from "@tauri-apps/api/event"
import { Suspense, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState } from "react"
import { Link, NavLink, Outlet, useLocation, useMatch, useNavigate } from "react-router-dom"

import { Modal } from "./components/ui/dialog.tsx"
import { Image as CoverIcon, Search, Keyboard, Settings, ChevronLeft, Ellipsis, Menu, Maximize, Images, FolderPlus, Layers, WandSparkles, ChartSpline, HardDrive, CircleCheck } from "lucide-react"
import { api, type Shoot } from "./lib/api.ts"
import { cn } from "./lib/cn.ts"
import { emitShortcut, nativeAccelerator, typingTarget } from "./shortcuts.tsx"

function titleForReturn(path:string) {
  if (path.includes("/edit")) return "Editor"
  if (path.includes("/loupe") || path.includes("/cull")) return "Cull"
  if (path.includes("/consistency")) return "Consistency"
  if (path === "/sources") return "Sources"
  if (path.startsWith("/review")) return "Review"
  if (path.startsWith("/styles")) return "Presets"
  if (path === "/import") return "Import"
  if (path === "/onboarding") return "Personal style"
  return "Library"
}

const macWindow = isTauri() && /Mac/.test(navigator.platform)

const TABS = [
  { id: "shoots", label: "Library" },
  { id: "cull", label: "Cull" },
  { id: "edit", label: "Edit" },
  { id: "consistency", label: "Consistency" },
  { id: "review", label: "Review" },
  { id: "presets", label: "Presets" },
] as const

export function Shell() {
  const match = useMatch("/shoots/:shootId/*")
  const shootId = match?.params.shootId
  useEffect(()=>{ if (shootId) acknowledgeShoot(shootId) },[shootId])
  const location = useLocation()
  const fromFinder = location.state?.fromFinder === true
  const navigate = useNavigate()
  const [shoots, setShoots] = useState<Shoot[]>([])
  useEffect(()=>{
    let busy=false
    async function check(){
      if (busy) return
      busy=true
      try{await api("/studio/workflows",{method:"POST",body:JSON.stringify({action:"poll"})})}
      catch { /* A disconnected engine retries when the app reconnects. */ }
      finally {busy=false}
    }
    const timer=window.setInterval(check,8000)
    return ()=>window.clearInterval(timer)
  },[])
  const [portraits, setPortraits] = useState(false)
  useEffect(() => {
    void api<{available:boolean}>("/portraits/available").then(r => setPortraits(r.available)).catch(() => {})
  }, [])
  const [more, setMore] = useState(false)
  const [statusText, setStatusText] = useState("")
  const [viewSlot,setViewSlot] = useState<HTMLDivElement | null>(null)
  const [searchSlot, setSearchSlot] = useState<HTMLDivElement | null>(null)
  const [searchOpen,setSearchOpen] = useState(false)
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [focus, setFocus] = useState<ReviewFocus | null>(null)
  const inEditor = useMatch("/shoots/:shootId/edit/:frameId")
  const inLoupe = useMatch("/shoots/:shootId/loupe/:frameId")
  const currentFrame = inEditor?.params.frameId || inLoupe?.params.frameId
  const [photoWorkspace]=useState(createWorkspace)
  const bridge=useRef<HTMLCanvasElement>(null)
  const surface=inLoupe ? "loupe" : inEditor ? "edit" : undefined
  useLayoutEffect(()=>{
    if(!surface)return photoWorkspace.clear()
    if(bridge.current)return photoWorkspace.bridge(bridge.current,currentFrame,surface)
  },[photoWorkspace,currentFrame,surface])
  const [coverStatus,setCoverStatus]=useState("")
  const [savingCover,setSavingCover]=useState(false)
  const coverTarget=currentFrame || (location.pathname.endsWith("/cull") ? focus?.id : undefined)
  const chosen=shoots.find(row=>row.id===shootId)?.chosen_cover
  useEffect(()=>{
    if(!coverStatus) return
    const hide=window.setTimeout(()=>setCoverStatus(""),3200)
    return ()=>window.clearTimeout(hide)
  },[coverStatus])
  async function chooseCover(id:string|null){
    if(!shootId || savingCover)return
    setSavingCover(true)
    try{
      await api("/shoots/"+shootId+"/cover",{method:"POST",body:JSON.stringify({frame_id:id})})
      setShoots(list=>list.map(row=>row.id===shootId?{...row,chosen_cover:id}:row))
      setCoverStatus(id ? "Shoot cover updated" : "Automatic cover restored")
    } catch {
      setCoverStatus("Couldn’t update this cover. Check that the photo is available.")
    } finally {setSavingCover(false)}
  }
  const coverKey=useEffectEvent(()=>{
    if(!coverTarget)return false
    void chooseCover(coverTarget)
    return true
  })
  const [cinema, setCinema] = useState(false)

  const workspace = location.pathname.split("/").slice(0,4).join("/")
  const [previousWorkspace, setPreviousWorkspace] = useState(workspace)
  if (workspace !== previousWorkspace) {
    setPreviousWorkspace(workspace)
    setCinema(false)
  }

  const settingsReturn = location.pathname === "/settings" && location.state?.settingsReturn
  const settingsState = {settingsReturn: titleForReturn(location.pathname)}
  const runCommand = useEffectEvent((command: string) => {
    // Moving between workspaces must never dismiss an active sheet or lose an entry.
    if (document.querySelector('[role="dialog"],[role="alertdialog"],dialog[open]')) return
    if (command === "keys") return setShortcutsOpen(true)
    if (command === "cinema") return setCinema(value => !value)
    if (command !== "settings" && typingTarget(document.activeElement)) return
    switch (command) {
      case "settings": if (location.pathname !== "/settings") navigate("/settings",{state:settingsState}); break
      case "import": navigate("/import"); break
      case "library": navigate("/shoots"); break
      case "review": navigate("/review"); break
      case "presets": navigate("/styles"); break
    }
  })
  useEffect(() => {
    if (!isTauri()) return
    let disposed = false
    const subscription = listen<string>("studio-command", ({payload}) => {
      if (!disposed) runCommand(payload)
    }).catch(() => undefined)
    return () => {
      disposed = true
      void subscription.then(remove => remove?.())
    }
  }, [])

  useLayoutEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (document.querySelector('[role="dialog"],[role="alertdialog"],dialog[open]') || event.isComposing) return
      if ((event.metaKey || event.ctrlKey) && !event.shiftKey && !event.altKey && event.code==="KeyK") {
        event.preventDefault()
        setSearchOpen(true)
        return
      }
      const adjustment=event.target instanceof HTMLElement && event.target.matches('#develop-inspector .studio-slider [role="slider"]')
      const sliderShortcut=adjustment && (event.key==="?" || event.key==="\\" ||
        ["r","q","z"].includes(event.key.toLowerCase()))
      if (typingTarget(event.target) && !sliderShortcut) return
      if (nativeAccelerator(event)) return
      if(!event.defaultPrevented && !event.repeat && !event.metaKey && !event.ctrlKey && !event.altKey &&
        !event.shiftKey && event.key.toLowerCase()==="b" && coverKey()){
        event.preventDefault()
        return
      }
      if (event.key === "?" || (event.shiftKey && event.key === "/")) {
        event.preventDefault()
        setShortcutsOpen((open) => !open)
        return
      }
      if (event.key === "Escape" && cinema) {
        setCinema(false)
        return
      }
      if (event.shiftKey && event.key === "Tab" && (cinema || event.target === document.body)) {
        event.preventDefault()
        setCinema((current) => !current)
        return
      }
      if (shortcutsOpen) return
      const path = location.pathname
      const onCull = path.includes("/cull")
      const onLoupe = path.includes("/loupe")
      const onEdit = path.includes("/edit")
      const meta = event.metaKey || event.ctrlKey
      if (meta && !event.shiftKey && event.altKey && event.code === "KeyL") {
        event.preventDefault()
        runCommand("library")
        return
      }
      if (meta && !event.shiftKey && !event.altKey && event.code === "KeyI") {
        event.preventDefault()
        runCommand("import")
        return
      }
      if (meta && event.key === ",") {
        event.preventDefault()
        runCommand("settings")
        return
      }
      if (meta && event.shiftKey && !event.altKey) {
        const named: Record<string, string> = {
          KeyC: onEdit ? "copy-edits" : "run-cull",
          KeyE: "run-edit",
          KeyW: "write",
          KeyS: onEdit ? "sync-edits" : "apply-scene",
          KeyV: onEdit ? "paste-edits" : "apply-selection",
        }
        const name = named[event.code]
        const here =
          (name === "run-cull" && onCull) ||
          (name === "copy-edits" && onEdit) ||
          (name === "run-edit" && onEdit) ||
          (name === "write" && onEdit) ||
          (name === "sync-edits" && onEdit) ||
          (name === "paste-edits" && onEdit)
        if (name && here) {
          event.preventDefault()
          emitShortcut(name)
          return
        }
      }
      if (meta && event.altKey && (event.key === "z" || event.key === "Z") && onCull) {
        event.preventDefault()
        emitShortcut("undo-ingest")
        return
      }
      if (meta && !event.altKey && onEdit && (event.key === "z" || event.key === "Z")) {
        event.preventDefault()
        emitShortcut(event.shiftKey ? "redo-edit" : "undo-edit")
        return
      }
      if (meta && !event.shiftKey && !event.altKey && onEdit && (event.key === "a" || event.key === "A")) {
        event.preventDefault()
        emitShortcut("select-all")
        return
      }
      if (meta && !event.shiftKey && !event.altKey && onEdit && (event.key === "d" || event.key === "D")) {
        event.preventDefault()
        emitShortcut("select-none")
        return
      }
      if (meta && onCull && ["1", "2", "3"].includes(event.key)) {
        event.preventDefault()
        emitShortcut(event.key === "1" ? "filter-all" : event.key === "2" ? "filter-keepers" : "filter-rejects")
        return
      }
      if (!meta && onEdit && event.key === "\\") {
        event.preventDefault()
        if (!event.repeat) emitShortcut("hold-before")
        return
      }
      if (!meta && !event.altKey && onEdit && (event.key === "z" || event.key === "Z")) {
        event.preventDefault()
        emitShortcut("edit-zoom")
        return
      }
      if (!meta && !event.altKey && onEdit && (event.key === "g" || event.key === "G")) {
        event.preventDefault()
        if (shootId) navigate(`/shoots/${shootId}/cull${currentFrame ? "?focus="+currentFrame : ""}`,{state:location.state})
        return
      }
      if (!meta && !event.altKey && onEdit && (event.key === "e" || event.key === "E")) {
        event.preventDefault()
        const bits = path.split("/").filter(Boolean)
        const frame = bits[3]
        if (shootId) navigate(frame ? `/shoots/${shootId}/loupe/${frame}` : `/shoots/${shootId}/loupe`,{state:location.state})
        return
      }
      if (!meta && !event.altKey && onEdit && (event.key === "c" || event.key === "C")) {
        emitShortcut("compare")
        return
      }
      if (!meta && !event.shiftKey && !event.altKey && onEdit && (event.key === "r" || event.key === "R")) {
        event.preventDefault()
        emitShortcut("crop-tool")
        return
      }
      if (!meta && !event.shiftKey && !event.altKey && onEdit && (event.key === "q" || event.key === "Q")) {
        event.preventDefault()
        emitShortcut("heal-tool")
        return
      }
      if (event.defaultPrevented) return
      if (!meta && !event.altKey && (onCull || onLoupe) && (event.key === "e" || event.key === "E" || event.key === " ")) {
        if (
          event.key === " " &&
          event.target instanceof HTMLElement &&
          (event.target.tagName === "BUTTON" || event.target.tagName === "A")
        )
          return
        if (event.key === " ") event.preventDefault()
        emitShortcut("loupe-toggle")
      }
    }
    function onUp(event: KeyboardEvent) {
      if (event.key === "\\" && location.pathname.includes("/edit")) emitShortcut("release-before")
    }
    window.addEventListener("keydown", onKey)
    const releasePeek = () => emitShortcut("release-before")
    window.addEventListener("blur",releasePeek)
    window.addEventListener("keyup", onUp)
    return () => {
      window.removeEventListener("keydown", onKey)
      window.removeEventListener("blur",releasePeek)
      window.removeEventListener("keyup", onUp)
    }
  }, [navigate, shortcutsOpen, location.pathname,location.state,currentFrame,shootId,cinema])

  useEffect(() => {
    let live = true
    api<{ shoots: Shoot[] }>("/shoots")
      .then((payload) => {
        if (live) setShoots(payload.shoots)
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [shootId])

  const currentId = shootId || shoots[0]?.id
  const active = useMemo(() => {
    const path = location.pathname
    if (path.startsWith("/review")) return "review"
    if (path.startsWith("/styles") || path === "/onboarding") return "presets"
    if (path.includes("/edit") || path.endsWith("/write") || path.endsWith("/before") || path.endsWith("/kickstart")) return "edit"
    if (path.includes("/consistency")) return "consistency"
    if (path.includes("/cull") || path.includes("/loupe")) return "cull"
    return path === "/shoots" ? "shoots" : null
  }, [location.pathname])

  function href(id: (typeof TABS)[number]["id"]) {
    if (id === "shoots") return "/shoots"
    if (id === "review") return "/review"
    if (id === "presets") return "/styles"
    if (!currentId) return "/shoots"
    if (id === "edit" && active === "edit" && currentFrame) return location.pathname + location.search
    if (id === "edit" && active === "cull" && (currentFrame || focus?.id))
      return `/shoots/${currentId}/edit/${currentFrame || focus?.id}`
    if (id === "cull" && currentFrame) return `/shoots/${currentId}/cull?focus=${currentFrame}`
    return `/shoots/${currentId}/${id}`
  }

  const targetFrame = currentFrame || focus?.id
  const targetEdit = `/shoots/${currentId}/edit${shootId && targetFrame ? "/"+targetFrame : ""}`
  const emptySelection = active==="cull" && focus?.review?.batch?.length===0
  const path = location.pathname
  const resumeSetup = path === "/onboarding" && new URLSearchParams(location.search).get("from") === "welcome"
  const detail = path.startsWith("/styles/") || path === "/onboarding"
  const writing = !!shootId && path.endsWith("/write")
  const reviewing = path.startsWith("/review/")
  const secondary = reviewing || detail || writing || ["/import", "/settings", "/sources", "/states","/assistant"].includes(path)
  const back = path==="/assistant" && location.state?.from ? {to:location.state.from,label:"Back"}
    : resumeSetup ? {to:"/welcome?resume=style", label:"Continue setup"}
    : reviewing ? {to:"/review", label:"Back to Review"}
    : detail ? {to:"/styles", label:"Back to Presets", state:{cover:location.state?.cover}}
    : writing && location.state?.fromWorkflow === true ? {to:"/shoots", label:"Back to Library"}
    : writing ? {to:`/shoots/${shootId}/edit` + (location.state?.activeId ? "/" + location.state.activeId : ""),
        label:location.state?.editor?.editorSelection?.proof ? "Back to proof sheet" : "Back to Editor", state:location.state?.editor}
    : fromFinder ? {to:"/shoots?view=photos", label:"Back to photo results"}
    : shootId || secondary ? {to:"/shoots", label:"Back to Library"} : null
  const tabs = TABS.filter((tab) =>
    shootId ? ["cull", "edit", "consistency"].includes(tab.id) : ["shoots", "presets"].includes(tab.id) || tab.id === "review" && (portraits || active === "review"),
  )
  return (
    <StatusContext.Provider value={{ text: statusText, setText: setStatusText }}>
      <div
        className={`flex h-full min-h-0 flex-col bg-[var(--base)] ${cinema ? "cinema-root" : ""}`}
        data-cinema={cinema ? "true" : "false"}
      >
        {cinema && <button className="exit-cinema" onClick={() => setCinema(false)}>Exit cinema · Esc</button>}
        {cinema && macWindow && <div data-tauri-drag-region="" className="cinema-titlebar" aria-hidden="true"/>}
        <header className="studio-head cinema-hide" data-workspace={secondary?"detail":shootId?"shoot":"library"} data-mac-window={macWindow} data-tauri-drag-region="deep">
          {reviewing && <div className="portrait-head" ref={setSearchSlot}/>}
          {active==="cull" && !secondary && <div className="cull-view-slot" ref={setViewSlot}/>}
          {!secondary && !shootId && <div className="header-search" ref={setSearchSlot}>
            <button className="open-search" title="Search library (⌘K)" aria-haspopup="dialog" aria-keyshortcuts="Meta+k Control+k" onClick={()=>setSearchOpen(true)}>
              <Search size={17} aria-hidden="true"/>Search library<kbd aria-hidden="true">⌘K</kbd>
            </button>
          </div>}
          {!secondary && <nav aria-label="Workspace" onKeyDown={event => {
            if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key) || event.metaKey || event.altKey || event.ctrlKey) return
            const links = Array.from(event.currentTarget.querySelectorAll<HTMLAnchorElement>('a:not([aria-disabled=true])'))
            const i = links.indexOf(document.activeElement as HTMLAnchorElement)
            if (i < 0) return
            event.preventDefault()
            event.stopPropagation()
            const next = event.key === "Home" ? 0 : event.key === "End" ? links.length - 1 :
              (i + (event.key === "ArrowLeft" ? -1 : 1) + links.length) % links.length
            links[next].focus()
          }}>
            {tabs.map((tab) => (
              <NavLink key={tab.id} to={href(tab.id)}
                aria-current={active === tab.id ? "page" : undefined}
                aria-disabled={tab.id==="edit" && emptySelection || undefined}
                onClick={event=>{if(tab.id==="edit" && emptySelection) event.preventDefault()}}
                state={active==="cull" && tab.id==="edit" && focus?.id ? {review:focus.review,fromFinder}
                : (tab.id==="cull" || tab.id==="edit") ? location.state : undefined} className={cn(active === tab.id && "current")}>
                {tab.label}
              </NavLink>
            ))}
          </nav>}
          <div className="studio-actions">
            {!secondary && <button title="More tools" aria-label="More tools" aria-haspopup="dialog" aria-expanded={more}
              onClick={event => { event.currentTarget.focus(); setMore(true) }}>
              {active==="edit" ? <Menu size={17}/> : <Ellipsis size={18} />}
            </button>}
            {settingsReturn ? <button className="workspace-back" aria-label={`Back to ${settingsReturn}`}
              title={`Back to ${settingsReturn}`} onClick={()=>navigate(-1)}>
              <ChevronLeft aria-hidden="true" size={19}/>
            </button> : back && <Link className="workspace-back" to={back.to} state={back.state}
              title={back.label} aria-label={back.label}>
              <ChevronLeft aria-hidden="true" size={19}/>
            </Link>}
          </div>
        </header>
        <main className="flex min-h-0 flex-1 flex-col overflow-auto">
          <Suspense
            fallback={
              <div role="status" className="m-auto text-sm text-[var(--muted)]">
                Opening workspace…
              </div>
            }
          >
            <HeaderSearch.Provider value={searchSlot}>
              <CullViewSlot.Provider value={viewSlot}>
                <FrameFocus.Provider value={setFocus}><Workspace.Provider value={photoWorkspace}><Outlet /></Workspace.Provider></FrameFocus.Provider>
              </CullViewSlot.Provider>
            </HeaderSearch.Provider>
          </Suspense>
        </main>
        {!cinema && path!=="/assistant" && <StudioChat key={currentId||"library"} shootId={currentId} frameId={shootId?targetFrame||undefined:undefined}
          shootName={shoots.find(s=>s.id===currentId)?.name} workspace={active}/>}
        <canvas ref={bridge} className="photo-bridge" hidden aria-hidden="true"/>
        {coverStatus && <div className="cover-feedback" role="status">{coverStatus}</div>}
        <span className="sr-only" role="status" data-testid="status-bar">
          {statusText}
        </span>
        <Modal open={more} onOpenChange={setMore} title="Workspace" anchored>
          <nav className="tool-list" onClick={() => setMore(false)} onKeyDown={event => {
            if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return
            event.preventDefault()
            const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>("a,button"))
            const index = items.indexOf(document.activeElement as HTMLElement)
            const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 :
              (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length
            items[next].focus()
          }}>
            <div className="menu-quick">
              <NavLink to="/shoots"><Images/>Shoots</NavLink>
              <button onClick={()=>setSearchOpen(true)}><Search/>Search</button>
              <NavLink to="/import" aria-label="Import photos"><FolderPlus/>Import</NavLink>
            </div>

            <NavLink to="/styles"><Layers/>Presets &amp; personal style</NavLink>
            {portraits && <NavLink to="/review"><CircleCheck/>Review &amp; profiles</NavLink>}
            <NavLink to="/sources"><HardDrive/>Sources</NavLink>
            {currentId && <>
              <hr/>
              {coverTarget && <button disabled={savingCover} aria-keyshortcuts="B" onClick={()=>void chooseCover(coverTarget)}>
                <CoverIcon/>Use as shoot cover<kbd aria-hidden="true">B</kbd>
              </button>}
              {chosen && <button disabled={savingCover} onClick={()=>void chooseCover(null)}><Images/>Restore automatic cover</button>}
              <NavLink to={targetEdit+"?panel=portrait"}><WandSparkles/>Retouch</NavLink>
              <NavLink data-testid="footer-curves" to={targetEdit+"?panel=curves"}>
                <ChartSpline/>Tone curves
              </NavLink>
            </>}
            <hr/>
            <button onClick={() => setCinema(true)}><Maximize/>Cinema mode<kbd aria-hidden="true">⇧⇥</kbd></button>
            <button data-testid="open-shortcuts" onClick={() => setShortcutsOpen(true)}><Keyboard/>Keyboard shortcuts<kbd aria-hidden="true">?</kbd></button>
            <NavLink aria-label="Settings" to="/settings" replace={location.pathname==="/settings"} state={location.pathname==="/settings"?location.state:settingsState}><Settings/>Settings &amp; privacy<kbd aria-hidden="true">⌘,</kbd></NavLink>
          </nav>
        </Modal>
        <Modal open={searchOpen} onOpenChange={setSearchOpen} title="Search library" testId="quick-open">
          <QuickOpen shortcuts={()=>setShortcutsOpen(true)}
            cinema={surface ? {enabled:cinema, toggle:()=>setCinema(value=>!value)} : undefined}
            settingsState={location.pathname==="/settings"?location.state:settingsState} close={()=>setSearchOpen(false)}/>
        </Modal>
        <Modal open={shortcutsOpen} onOpenChange={setShortcutsOpen} title="Shortcuts" xl testId="shortcut-sheet">
          <ShortcutBrowser/>
        </Modal>
      </div>
    </StatusContext.Provider>
  )
}
