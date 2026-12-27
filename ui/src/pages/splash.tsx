import { useEffect, useState } from "react"
import { useNavigate, useSearchParams } from "react-router-dom"

import { PhotoWordmark } from "../components/PhotoWordmark.tsx"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"
import { welcome } from "../lib/welcome.ts"
import { copy } from "../copy.ts"

export function SplashPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const stay = params.get("stay") === "1"
  const [failed, setFailed] = useState(false)
  const [ready, setReady] = useState(false)
  const [logs, setLogs] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let stopped = false
    const started = Date.now()
    const tick = async () => {
      try {
        const response = await fetch("/engine/health", {signal:AbortSignal.timeout(3500)})
        if (response.ok) {
          if (stopped) return
          setReady(true)
          if (!stay) {
            const state = await welcome(AbortSignal.timeout(4000)).catch(()=>null)
            if (!stopped) navigate(state?.show ? "/welcome" : "/shoots", { replace: true })
          }
          return
        }
      } catch {
        /* engine still down */
      }
      if (stopped) return
      if (Date.now() - started > 15000) {
        setFailed(true)
        return
      }
      setTimeout(tick, 400)
    }
    void tick()
    return () => {
      stopped = true
    }
  }, [navigate, attempt, stay])

  return (
    <div className="flex h-full min-h-screen flex-col bg-[var(--base)]" data-testid="splash">
      <div className="flex flex-1 flex-col items-center justify-center gap-4 px-6 pb-16">
        <h1 data-testid="splash-tagline" aria-label="Studio—Y Photo"><PhotoWordmark/></h1>
        {!failed && !ready && <div className="launch-progress" aria-hidden="true"/>}
        {!failed ? (
          <p className="text-[13px] text-[var(--muted)]" role="status">
            {ready ? "Engine is running." : copy["L-ENG-01"]}
          </p>
        ) : (
          <div className="max-w-md text-center">
            <p className="text-[14px] leading-relaxed">{copy["E-ENG-01"]}</p>
            <div className="mt-4 flex justify-center gap-2">
              <Button
                variant="primary"
                onClick={() => {
                  setFailed(false)
                  setAttempt((n) => n + 1)
                }}
              >
                Try again
              </Button>
              <Button
                onClick={() => {
                  fetch("/engine/logs")
                    .then((res) => res.text())
                    .then(setLogs)
                    .catch(() => setLogs("Logs aren't available."))
                }}
              >
                Show logs
              </Button>
            </div>
          </div>
        )}
        {ready && stay && (
          <Button variant="primary" onClick={() => navigate("/shoots")}>
            Continue
          </Button>
        )}
      </div>
      <Modal open={logs !== null} onOpenChange={() => setLogs(null)} title="Engine logs">
        <pre className="num max-h-64 overflow-auto whitespace-pre-wrap text-[11px] text-[var(--ink)]">{logs}</pre>
      </Modal>
    </div>
  )
}
