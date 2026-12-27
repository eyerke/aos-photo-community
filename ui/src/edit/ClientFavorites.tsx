import { useRef, useState } from "react"
import { FileText, Heart } from "lucide-react"
import { api, previewUrl } from "../lib/api.ts"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { PhotoThumb } from "../components/PhotoThumb.tsx"

type Match = { id: string; name: string }
type Photo = { id: string; filename: string; blocked: string | null }

export function ClientFavorites({ shootId, photos, scoped, close, apply }: {
  shootId: string
  photos: Photo[]
  scoped: boolean
  close: () => void
  apply: (ids: Set<string>) => void
}) {
  const file = useRef<HTMLInputElement>(null)
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [matches, setMatches] = useState<Match[]>()
  const lookup = new Map(matches ? photos.map(photo => [photo.id, photo] as const) : [])
  const missing = matches?.filter(match => !lookup.has(match.id)).length
  const blocked = matches?.filter(match => lookup.get(match.id)?.blocked).length
  const issue = missing ? (scoped ? "Some favorites are outside this view. Open the whole shoot and try again."
    : "Some originals are missing from this shoot. Check the gallery before continuing.")
    : blocked ? "Resolve the blocked photos in the proof sheet before using this list." : ""

  async function preview(source?: File) {
    if (busy) return
    setBusy(true)
    setError("")
    try {
      if (source && source.size > 2_000_000) throw new Error("Choose a Favorites.txt file up to 2 MB.")
      const value = source ? await source.text() : text
      if (source) setText(value)
      const result = await api<{ matches: Match[] }>(`/shoots/${shootId}/export/favorites`, {
        method: "POST", body: JSON.stringify({ text: value }), signal: AbortSignal.timeout(15000),
      })
      if (!result.matches?.length) throw new Error("No matching photos found.")
      setMatches(result.matches)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t read the favorites list.")
    } finally {
      setBusy(false)
    }
  }

  return <Modal open title="Client favorites" testId="client-favorites" onOpenChange={open=>{if(!open) close()}}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <Button onClick={close}>Cancel</Button>
      {matches ?
        <Button variant="primary" disabled={!!issue} onClick={()=>apply(new Set(matches.map(m=>m.id)))}>
          Select {matches.length} {matches.length === 1 ? "photo" : "photos"}
        </Button> :
        <Button variant="primary" disabled={busy || !text.trim()} onClick={()=>void preview()}>
          {busy ? "Matching…" : "Preview matches"}
        </Button>}
    </div>}>
    <div className="client-favorites">
      {!matches ? <>
        <p>In the offline gallery, choose <strong>Share favorites</strong>. Open the returned text file or paste the whole list below.</p>
        <input hidden type="file" accept=".txt,text/plain" ref={file} aria-label="Favorites text file"
          onChange={e=>{
            const source = e.target.files?.[0]
            e.target.value = ""
            if (source) void preview(source)
          }}/>
        <Button disabled={busy} onClick={()=>file.current?.click()}><FileText size={15}/>Open text file…</Button>
        <textarea aria-label="Paste favorites list" disabled={busy} placeholder="Paste the list including the first line" rows={5}
          spellCheck={false} value={text} onChange={e=>{setText(e.target.value);setError("")}} />
        {error && <p role="alert">{error}</p>}
      </> : <>
        <div className="flex flex-wrap items-center gap-2">
          <Heart size={16} aria-hidden/><strong role="status">{matches.length} {matches.length===1?"favorite":"favorites"}</strong>
          <button className="ml-auto underline underline-offset-2" onClick={()=>setMatches(undefined)}>Change list</button>
        </div>
        {issue ? <p role="alert">{issue}</p> :
          <p>This replaces the proof selection. Your ratings, picks and training examples stay unchanged.</p>}
        <ul>{matches.slice(0,60).map(({id,name})=>{
          const photo=lookup.get(id)
          return <li key={id}>
            {photo && <PhotoThumb src={previewUrl(id)}/>}
            <div><strong>{photo?.filename ?? "Outside this view"}</strong><div>{name}</div>
            {photo?.blocked && <span>{photo.blocked}</span>}</div>
          </li>
        })}</ul>
        {matches.length>60 && <p>Showing the first 60. Review all {matches.length} in the proof sheet after selecting.</p>}
      </>}
    </div>
  </Modal>
}
