import "@fontsource/ibm-plex-mono/400.css"
import "@fontsource/ibm-plex-mono/500.css"
import "@fontsource/inter/400.css"
import "@fontsource/inter/500.css"
import "@fontsource/inter/600.css"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"

import App from "./App.tsx"
import "./index.css"
import "./styles/workspace.css"
import "./styles/review.css"
import "./styles/library.css"
import "./styles/import.css"
import "./styles/adjustments.css"
import "./styles/studio.css"
import "./styles/mac.css"
import "./styles/appearance.css"
import "./styles/gallery.css"
import "./styles/atelier.css"
import "./styles/panels.css"
import "./styles/focus.css"
import "./styles/welcome.css"
import "./styles/culling.css"
import "./styles/photo-workspace.css"
import "./styles/shoot-workflow.css"
import "./styles/contact-sheet.css"
import { installAppearance } from "./lib/appearance.ts"
import { installRangeFill } from "./lib/range-fill.ts"

installRangeFill()

void installAppearance().then(() => createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
))
