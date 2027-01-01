import { Navigate, Route, Routes } from "react-router-dom"

import { RetouchPage, SourcesPage, V2Page } from "./pages/later.tsx"
import { lazy } from "react"
import { ImportPage } from "./pages/import.tsx"
import {
  BeforePage,
  ConsistencyPage,
  KickstartPage,
  OnboardingPage,
  SettingsPage,
  StyleDetailPage,
  StylesPage,
} from "./pages/more.tsx"
import { ShootsPage } from "./pages/shoots.tsx"
import { WelcomePage } from "./pages/welcome.tsx"
import { SplashPage } from "./pages/splash.tsx"
import { StatesPage } from "./pages/states.tsx"
import { Shell } from "./shell.tsx"

const Assistant = lazy(() => import("./pages/assistant.tsx"))
const PortraitPage = lazy(() => import("./pages/portraits.tsx"))
const WritePage = lazy(() => import("./pages/write.tsx"))
const EditPage = lazy(() => import("./pages/edit.tsx").then(({ EditPage }) => ({ default: EditPage })))
const CullPage = lazy(() => import("./pages/cull.tsx").then(({ CullPage }) => ({ default: CullPage })))
const LoupePage = lazy(() => import("./pages/cull.tsx").then(({ LoupePage }) => ({ default: LoupePage })))

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<SplashPage />} />
      <Route path="/welcome" element={<WelcomePage />} />
      <Route element={<Shell />}>
        <Route path="/shoots" element={<ShootsPage />} />
        <Route path="/import" element={<ImportPage />} />
        <Route path="/assistant" element={<Assistant />} />
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="/review/:batch?" element={<PortraitPage />} />
        <Route path="/styles" element={<StylesPage />} />
        <Route path="/styles/:presetId" element={<StyleDetailPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/sources" element={<SourcesPage />} />
        <Route path="/states" element={<StatesPage />} />
        <Route path="/shoots/:shootId" element={<Navigate to="cull" replace />} />
        <Route path="/shoots/:shootId/cull" element={<CullPage />} />
        <Route path="/shoots/:shootId/loupe" element={<LoupePage />} />
        <Route path="/shoots/:shootId/loupe/:frameId" element={<LoupePage />} />
        <Route path="/shoots/:shootId/edit" element={<EditPage />} />
        <Route path="/shoots/:shootId/edit/:frameId" element={<EditPage />} />
        <Route path="/shoots/:shootId/consistency" element={<ConsistencyPage />} />
        <Route path="/shoots/:shootId/kickstart" element={<KickstartPage />} />
        <Route path="/shoots/:shootId/before" element={<BeforePage />} />
        <Route path="/shoots/:shootId/write" element={<WritePage />} />
        <Route path="/shoots/:shootId/retouch" element={<RetouchPage />} />
        <Route path="/shoots/:shootId/v2" element={<V2Page />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
