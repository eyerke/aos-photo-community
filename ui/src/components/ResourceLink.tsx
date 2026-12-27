import { invoke, isTauri } from "@tauri-apps/api/core"
import { useState, type ReactNode } from "react"

const links = {
  keys: "https://platform.openai.com/api-keys",
  feedback: "https://github.com/eyerke/aos-photo-community/issues/new",
  film: "https://studioy.co/images/photo/welcome.mp4",
}

export function ResourceLink({ resource, children }: { resource: keyof typeof links; children: ReactNode }) {
  const [failed, setFailed] = useState(false)
  return <><a href={links[resource]} target="_blank" rel="noopener noreferrer" className="photo-resource"
    onClick={e => {
      if (!isTauri()) return
      e.preventDefault()
      void invoke("open_resource", { resource }).catch(() => setFailed(true))
    }}>{children}</a>
    {failed && <span role="alert" className="block break-all select-text">Open in your browser · {links[resource]}</span>}
  </>
}
