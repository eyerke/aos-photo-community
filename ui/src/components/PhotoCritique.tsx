import { useEffect, useRef, useState, useSyncExternalStore } from "react"
import { Cloud, KeyRound, LoaderCircle } from "lucide-react"
import { api } from "../lib/api.ts"
import { Button } from "./ui/button.tsx"
import { Modal } from "./ui/dialog.tsx"

// This renderer owns the credential. Never put it into settings, URL or persistent storage.
let credential = ""
const listeners = new Set<() => void>()
function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}
function setCredential(value: string) {
  credential = value
  listeners.forEach(fn => fn())
}
window.addEventListener("pagehide", () => setCredential(""))

export function SessionKey() {
  const connected = useSyncExternalStore(subscribe, () => !!credential)
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState("")
  return (
    <div className="rounded-xl border border-[var(--line-strong)] bg-[var(--panel)] p-4 text-[13px]">
      <div className="flex flex-wrap items-center gap-2 text-[var(--ink)]">
        <KeyRound size={16} />
        <strong>OpenAI API key</strong>
        <span className="ml-auto text-xs text-[var(--muted)]">{connected ? "In memory · unverified" : "Optional"}</span>
      </div>
      <p className="my-3 text-xs leading-relaxed text-[var(--muted)]">
        The key clears when you reload or quit. Adding a key makes no network request to OpenAI.
      </p>
      {connected ? (
        <Button size="sm" onClick={() => setCredential("")}>Forget key</Button>
      ) : (
        <div className="flex flex-wrap gap-2">
          <input ref={input} type="password" className="studio-input min-w-0 flex-1" autoComplete="off"
            autoCapitalize="none" spellCheck={false} aria-label="OpenAI API key" placeholder="Paste API key"
            onKeyDown={e => { if (e.key === "Enter") e.currentTarget.parentElement?.querySelector("button")?.click() }} />
          <Button onClick={() => {
            const value = input.current?.value.trim() || ""
            if (!/^[!-~]{12,512}$/.test(value)) return setError("Check the key for missing characters or spaces.")
            if (input.current) input.current.value = ""
            setError("")
            setCredential(value)
          }}>Use for session</Button>
        </div>
      )}
      {error && <p role="alert" className="mt-2 text-[var(--warn)]">{error}</p>}
    </div>
  )
}

export function ProvidersTab() {
  return (
    <section className="mt-6 max-w-xl space-y-4 text-[13px] leading-relaxed text-[var(--muted)]">
      <h2 className="text-base font-medium text-[var(--ink)]">Local by default</h2>
      <p>Import, culling, AI editing, portrait touch-up and export are free. No account or API key required.</p>
      <h3 className="flex items-center gap-2 font-medium text-[var(--ink)]"><Cloud size={16}/> Optional photo critique</h3>
      <p>In Edit, open More edit actions → Photo critique. Review one preview before sending it to OpenAI for feedback on color, light and composition. Your OpenAI account pays for each request.</p>
      <SessionKey />
      <p className="text-xs">Switching from an older build? Previous provider keys were removed from active settings. Rotate any key you entered there, as older database copies may still contain it.</p>
    </section>
  )
}

type Preview = { image: string; digest: string; model: string }

export function PhotoCritique({ id, close }: { id: string; close: () => void }) {
  const ready = useSyncExternalStore(subscribe, () => !!credential)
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
    if (!preview || !credential || busy || feedback) return
    setBusy(true)
    setError("")
    try {
      const result = await api<{ feedback: string }>(route, {
        method: "POST", redirect: "error", cache: "no-store",
        body: JSON.stringify({ consent: true, key: credential, digest: preview.digest }),
      })
      setFeedback(result.feedback)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Review unavailable. Check API usage before retrying.")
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
