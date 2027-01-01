import { useEffect, useRef, useState } from "react"
import { invoke, isTauri } from "@tauri-apps/api/core"
import { ArrowUpRight, Cloud, KeyRound, LoaderCircle } from "lucide-react"
import { api } from "../lib/api.ts"
import { ResourceLink } from "./ResourceLink.tsx"
import { Button } from "./ui/button.tsx"
import { Modal } from "./ui/dialog.tsx"

import { checkSession, sendSessionPhoto, useKey, change } from "../lib/providerSession.ts"

export function SessionKey() {
  const state = useKey()
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [checked, setChecked] = useState("")
  const connected = state === "saved" || state === "session"
  async function manage(action: "session" | "save" | "forget" | "check") {
    if (busy) return
    setBusy(true)
    setChecked("")
    setError("")
    try {
      if (action === "forget") {
        if (state === "saved") await invoke("photo_key", { action })
        change("empty")
      } else if (action === "check") {
        const result = state === "saved"
          ? await invoke<{model:string}>("photo_key", { action, consent:true })
          : await checkSession()
        setChecked(result.model)
      } else {
        const value = input.current?.value.trim() || ""
        if (!/^[!-~]{12,512}$/.test(value)) return setError("Check the key for missing characters or spaces.")
        if (action === "save") await invoke("photo_key", { action, key:value })
        if (input.current) input.current.value = ""
        if (action === "save") change("saved")
        else change("session", value)
      }
    } catch (err) {
      setError(typeof err === "string" ? err : err instanceof Error ? err.message : "Try again or continue offline.")
    } finally { setBusy(false) }
  }
  return <div className="provider-key" aria-busy={busy}>
    <div className="flex items-center gap-2"><KeyRound size={16} /><strong>OpenAI API key</strong>
      <span className="ml-auto text-xs text-[var(--muted)]">{state === "saved" ? "Mac Keychain" : state === "session" ? "This session" : "Optional"}</span>
    </div>
    {state === "unknown" ? <p role="status">Checking Keychain…</p> : connected ? <>
      <p>{state === "saved" ? "Saved in Keychain on this Mac." : "Clears when you reload or quit."} Test connection asks OpenAI for model access only. No photo is sent.</p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={busy} onClick={()=>void manage("check")}>Test connection</Button>
        <Button size="sm" disabled={busy} onClick={()=>void manage("forget")}>Forget key</Button>
      </div>
      {checked && <p role="status">Connected to {checked}. Billing and critique permissions are checked when you send.</p>}
    </> : <>
      <p><ResourceLink resource="keys">Open OpenAI keys <ArrowUpRight size={13}/></ResourceLink> in your browser. Choose Create new secret key, copy it once and paste it here.</p>
      <input ref={input} type="password" className="studio-input w-full" autoComplete="off"
        autoCapitalize="none" spellCheck={false} aria-label="OpenAI API key" placeholder="Paste API key"
        onKeyDown={e=>{ if(e.key==="Enter") {e.preventDefault();void manage("session")} }} />
      <div className="flex gap-2 flex-wrap">
        <Button size="sm" disabled={busy} onClick={()=>void manage("session")}>Use for session</Button>
        {isTauri() && <Button size="sm" disabled={busy} onClick={()=>void manage("save")}>Save in Keychain</Button>}
      </div>
      <p>Session keys clear on reload or quit. Adding a key stays local.</p>
    </>}
    {busy && <span role="status">Working…</span>}
    {error && <p role="alert" className="text-[var(--warn)]">{error}</p>}
  </div>
}

export function ProvidersTab() {
  return (
    <section className="mt-6 max-w-xl space-y-4 text-[13px] leading-relaxed text-[var(--muted)]">
      <h2 className="text-base font-medium text-[var(--ink)]">Local by default</h2>
      <p>Import, culling, AI editing, portrait touch-up and export are free. No account or API key required.</p>
      <h3 className="flex items-center gap-2 font-medium text-[var(--ink)]"><Cloud size={16}/> OpenAI for Studio chat and critique</h3>
      <p>In Studio chat, choose Assistant options → Plan questions with OpenAI. Studio remembers text mode. You choose when to include a small preview or compare a proposed edit. Your OpenAI account pays for each request.</p>
      <SessionKey />
      <p className="text-xs">Switching from an older build? Previous provider keys were removed from active settings. Rotate any key you entered there, as older database copies may still contain it.</p>
    </section>
  )
}

type Preview = { image: string; digest: string; model: string }

export function PhotoCritique({ id, close }: { id: string; close: () => void }) {
  const state = useKey()
  const ready = state === "session" || state === "saved"
  const [preview, setPreview] = useState<Preview>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [feedback, setFeedback] = useState("")
  const route = "/frames/" + id + "/critique"
  useEffect(() => {
    const request = new AbortController()
    api<Preview>(route, { signal: request.signal, cache: "no-store" })
      .then(setPreview)
      .catch(() => { if (!request.signal.aborted) setError("Preview unavailable. Finish editing this photo first.") })
    return () => request.abort()
  }, [route])
  async function send() {
    if (!preview || !ready || busy || feedback) return
    setBusy(true)
    setError("")
    try {
      const result = state === "saved"
        ? await invoke<{feedback:string}>("photo_key", { action:"send", consent:true, frame:id, digest:preview.digest })
        : await sendSessionPhoto(id,preview.digest)
      setFeedback(result.feedback)
    } catch (err) {
      setError(typeof err === "string" ? err : err instanceof Error ? err.message : "Review unavailable. Check API usage before retrying.")
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Photo critique" testId="photo-critique" open onOpenChange={v => { if (!v && !busy) close() }}
      footer={<div className="flex flex-wrap justify-end gap-2">
        <Button disabled={busy} onClick={close}>{feedback ? "Done" : "Cancel"}</Button>
        {!feedback && <Button variant="primary" disabled={!ready || busy || !preview} onClick={() => void send()}>
          {busy ? <><LoaderCircle size={15} className="motion-safe:animate-spin"/> Reviewing…</> : "Send one preview to OpenAI"}
        </Button>}
      </div>}>
      <div className="space-y-4">
        {preview && <img className="h-[min(26vh,220px)] w-full rounded-lg bg-black object-contain" src={preview.image} alt="Preview for OpenAI" />}
        {feedback ? <p role="status" className="whitespace-pre-wrap break-words text-[var(--ink)]">{feedback}</p> : <>
          <p>Send this JPEG preview (up to 1,024 px) to OpenAI {preview?.model} for suggestions only. The original, file name and EXIF stay local.</p>
          <p className="text-[var(--warn)]">Your API account may be charged. OpenAI’s data retention terms apply. Only send photos you have permission to share.</p>
          {!busy && <SessionKey />}
        </>}
        {error && <p role="alert" className="text-[var(--bad)]">{error}</p>}
      </div>
    </Modal>
  )
}
