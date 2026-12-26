import { FrameFocus, StatusContext, type ReviewFocus } from "./status.ts"
import { Suspense, useEffect, useLayoutEffect, useMemo, useState } from "react"
import { NavLink, Outlet, useLocation, useMatch, useNavigate } from "react-router-dom"

import { Modal } from "./components/ui/dialog.tsx"
import { Keyboard, Settings2, ChevronLeft, Ellipsis } from "lucide-react"
import { api, type Shoot } from "./lib/api.ts"
import { cn } from "./lib/cn.ts"
import { emitShortcut, nativeAccelerator, SHORTCUTS, typingTarget } from "./shortcuts.tsx"

const TABS = [
  { id: "shoots", label: "Shoots" },
  { id: "cull", label: "Cull" },
  { id: "edit", label: "Edit" },
  { id: "consistency", label: "Consistency" },
  { id: "presets", label: "Presets" },
] as const

export function Shell() {
  const match = useMatch("/shoots/:shootId/*")
  const shootId = match?.params.shootId
  const location = useLocation()
  const fromFinder = location.state?.fromFinder === true
  const navigate = useNavigate()
  const [shoots, setShoots] = useState<Shoot[]>([])
  const [more, setMore] = useState(false)
  const [statusText, setStatusText] = useState("")
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [focus, setFocus] = useState<ReviewFocus | null>(null)
  const inEditor = useMatch("/shoots/:shootId/edit/:frameId")
  const inLoupe = useMatch("/shoots/:shootId/loupe/:frameId")
  const currentFrame = inEditor?.params.frameId || inLoupe?.params.frameId
  const [cinema, setCinema] = useState(false)

  const workspace = location.pathname.split("/").slice(0,4).join("/")
  const [previousWorkspace, setPreviousWorkspace] = useState(workspace)
  if (workspace !== previousWorkspace) {
    setPreviousWorkspace(workspace)
    setCinema(false)
  }

  useLayoutEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (typingTarget(event.target) || document.querySelector('[role="dialog"]')) return
      if (nativeAccelerator(event)) return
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
      if (meta && event.key === ",") {
        event.preventDefault()
        navigate("/settings")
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
      if (!meta && !event.shiftKey && !event.altKey && onEdit && (event.key === "x" || event.key === "X")) {
        event.preventDefault()
        emitShortcut("crop-orient")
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
    if (path.startsWith("/styles")) return "presets"
    if (path.includes("/edit")) return "edit"
    if (path.includes("/consistency")) return "consistency"
    if (path.includes("/cull") || path.includes("/loupe")) return "cull"
    return path === "/shoots" ? "shoots" : null
  }, [location.pathname])

  function href(id: (typeof TABS)[number]["id"]) {
    if (id === "shoots") return "/shoots"
    if (id === "presets") return "/styles"
    if (!currentId) return "/shoots"
    if (id === "edit" && active === "edit" && currentFrame) return location.pathname + location.search
    if (id === "edit" && active === "cull" && (currentFrame || focus?.id))
      return `/shoots/${currentId}/edit/${currentFrame || focus?.id}`
    if (id === "cull" && currentFrame) return `/shoots/${currentId}/cull?focus=${currentFrame}`
    return `/shoots/${currentId}/${id}`
  }

  const emptySelection = active==="cull" && focus?.review?.batch?.length===0
  const title = shoots.find((s) => s.id === shootId)?.name
  const tabs = TABS.filter((tab) =>
    shootId ? ["cull", "edit", "consistency"].includes(tab.id) : ["shoots", "presets"].includes(tab.id),
  )
  return (
    <StatusContext.Provider value={{ text: statusText, setText: setStatusText }}>
      <div
        className={`flex h-full min-h-0 flex-col bg-[var(--base)] ${cinema ? "cinema-root" : ""}`}
        data-cinema={cinema ? "true" : "false"}
      >
        {cinema && <button className="exit-cinema" onClick={() => setCinema(false)}>Exit cinema · Esc</button>}
        <header className="studio-head cinema-hide">
          <NavLink to={fromFinder?"/shoots?view=photos":"/shoots"} title={fromFinder?"Back to photo results":"Back to shoots"} aria-label="Studio—Y Photo library" className="studio-brand">
            {shootId ? <ChevronLeft size={16} /> : null}
            <img src="/mark.svg" alt="" width={24} height={24} />
            <span className="truncate">{title || "Studio—Y Photo"}</span>
          </NavLink>
          <nav aria-label="Workspace">
            {tabs.map((tab) => (
              <NavLink key={tab.id} to={href(tab.id)}
                aria-disabled={tab.id==="edit" && emptySelection || undefined}
                onClick={event=>{if(tab.id==="edit" && emptySelection) event.preventDefault()}}
                state={active==="cull" && tab.id==="edit" && focus?.id ? {review:focus.review}
                : (tab.id==="cull" || tab.id==="edit") ? location.state : undefined} className={cn(active === tab.id && "current")}>
                {tab.label}
              </NavLink>
            ))}
          </nav>
          <div className="studio-actions">
            <button
              title="Keyboard shortcuts (?)"
              aria-label="Keyboard shortcuts"
              data-testid="open-shortcuts"
              onClick={() => setShortcutsOpen(true)}
            >
              <Keyboard size={17} />
            </button>
            <NavLink title="Settings" aria-label="Settings" to="/settings">
              <Settings2 size={17} />
            </NavLink>
            <button title="More tools" aria-label="More tools" onClick={() => setMore(true)}>
              <Ellipsis size={18} />
            </button>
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
            <FrameFocus.Provider value={setFocus}><Outlet /></FrameFocus.Provider>
          </Suspense>
        </main>
        <span className="sr-only" role="status" data-testid="status-bar">
          {statusText}
        </span>
        <Modal open={more} onOpenChange={setMore} title="Workspace">
          <nav className="tool-list" onClick={() => setMore(false)}>
            <NavLink to="/shoots">Shoots</NavLink>
            <NavLink to="/import">Import photos</NavLink>
            <NavLink to="/styles">Presets & personal style</NavLink>
            {currentId && <NavLink to={`/shoots/${currentId}/retouch`}>Retouch</NavLink>}
            {currentId && (
              <NavLink data-testid="footer-curves" to={`/shoots/${currentId}/edit?panel=curves`}>
                Tone curves
              </NavLink>
            )}
            <NavLink to="/sources">Sources</NavLink>
            <NavLink to="/settings">Settings & privacy</NavLink>
            <button onClick={() => setCinema(true)}>Cinema mode</button>
            <button onClick={() => setShortcutsOpen(true)}>Keyboard shortcuts</button>
          </nav>
        </Modal>
        <Modal open={shortcutsOpen} onOpenChange={setShortcutsOpen} title="Shortcuts" xl testId="shortcut-sheet">
          <p>Keys are ignored while a field is focused. Hold \ to see the original. Shift+Tab on the canvas toggles Cinema.</p>
          <div className="mt-3 grid gap-4 md:grid-cols-3">
            {(["Cull", "View", "Edit"] as const).map((group) => (
              <div key={group} className="min-w-0">
                <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-[var(--faint)]">{group}</h2>
                <ul className="mt-1.5 space-y-0.5">
                  {SHORTCUTS.filter((row) => row.group === group).map((row) => (
                    <li
                      key={`${group}-${row.keys}-${row.action}`}
                      className="grid grid-cols-[88px_minmax(0,1fr)] items-baseline gap-x-2 text-[11px] leading-4"
                    >
                      <span className="num whitespace-nowrap text-[var(--muted)]">{row.keys}</span>
                      <span className="min-w-0 text-[var(--ink)]">
                        {row.action}
                        <span
                          className={`ml-1 text-[10px] ${row.bound === "Not bound" ? "text-[var(--faint)]" : "text-[var(--accent-tint)]"}`}
                        >
                          {row.bound}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </Modal>
      </div>
    </StatusContext.Provider>
  )
}
