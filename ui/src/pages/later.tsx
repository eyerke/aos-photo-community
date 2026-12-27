import { useEffect, useState } from "react"
import { Link, Navigate, useParams } from "react-router-dom"
import { ChevronRight, FolderOpen, Layers, HardDrive } from "lucide-react"
import { api, previewUrl, type Prediction } from "../lib/api.ts"
import { PhotoThumb } from "../components/PhotoThumb.tsx"
import { formatSlider } from "../lib/format.ts"

export function RetouchPage() {
  const { shootId = "" } = useParams()
  return <Navigate replace to={`/shoots/${shootId}/edit?panel=portrait`}/>
}

export function SourcesPage() {
  return <div className="utility-page" data-testid="sources">
    <h1>Sources</h1>
    <p>Bring photos and editing styles into your library.</p>
    <div className="source-rows">
      <Link to="/import"><FolderOpen/><span><strong>Photo folders</strong>Import RAWs and JPEGs from a card or drive.</span><ChevronRight/></Link>
      <Link to="/onboarding"><Layers/><span><strong>Lightroom Classic</strong>Learn a style from a catalog or edited photos. Save edits back to Lightroom with XMP sidecars.</span><ChevronRight/></Link>
      <Link to="/settings"><HardDrive/><span><strong>On this Mac</strong>Manage local storage, previews and privacy.</span><ChevronRight/></Link>
    </div>
    <div className="seed-status"><strong>Capture One</strong><span>Not connected</span></div>
  </div>
}

type Example = {id:string;filename:string;prediction:Prediction|null}

export function V2Page() {
  const { shootId = "" } = useParams()
  return <EditOverview shootId={shootId} key={shootId}/>
}
function EditOverview({shootId}:{shootId:string}) {
  const [example,setExample] = useState<Example|null>()
  const [error,setError] = useState(false)
  useEffect(() => {
    const request = new AbortController()
    const options={signal:request.signal}
    void api<{ frames: { id: string }[] }>(`/shoots/${shootId}/frames?review=true`,options)
      .then(({frames})=>frames.length ? api<Example>(`/frames/${frames[0].id}`,options) : null)
      .then(row=>{if(!request.signal.aborted)setExample(row)})
      .catch(()=>{if(!request.signal.aborted)setError(true)})
    return ()=>request.abort()
  }, [shootId])
  return <div className="utility-page" data-testid="v2">
    <h1>Editing overview</h1>
    {example ? <Link className="edit-example" to={`/shoots/${shootId}/edit/${example.id}`}>
      <PhotoThumb src={previewUrl(example.id)}/>
      <span><strong>{example.filename}</strong>
        {example.prediction ? example.prediction.sliders.filter(row=>["Exposure2012","Temperature"].includes(row.name)).map(row=>
          <span key={row.name}>{row.name.replace("2012","")} {formatSlider(row.name,row.value)}</span>) :
          "Open in Edit to get started."}
      </span>
      <ChevronRight/>
    </Link> : <p role="status">{error?"Couldn’t read the first photo.":example===null?"This shoot has no photos.":"Reading the first photo…"}</p>}
    <h2>Fine adjustments</h2>
    <div className="source-rows">
      <Link to={`/shoots/${shootId}/edit?panel=curves`}><span><strong>Tone curve</strong>Adjust shadows, midtones and highlights.</span><ChevronRight/></Link>
      <Link to={`/shoots/${shootId}/edit?panel=color`}><span><strong>Color mixer</strong>Adjust hue, saturation and luminance (HSL) by color.</span><ChevronRight/></Link>
    </div>
  </div>
}
