import { useEffect, useState } from "react"
import { api, type Job } from "../lib/api.ts"
import { topics, type CorrectionRequest } from "../lib/studioGallery.ts"
import { lightingScopes, type FaceCue } from "../lib/studioLighting.ts"
import { asCount, post } from "../lib/studioTools.ts"
import { StudioLightSet, type LightingReceipt } from "./StudioLightSet.tsx"
import { Button } from "./ui/button.tsx"
import { Modal } from "./ui/dialog.tsx"

type Report = {
  checks: FaceCue[]
  scope: keyof typeof lightingScopes
  care: string
  topic: string
  held: number
  protected: number
  missing: number
}

export function StudioGalleryFixes({
  sid,
  source,
  back,
  close,
  applied,
  verifyFace,
}: {
  sid: string
  source: CorrectionRequest
  back?: () => void
  close: () => void
  applied: (receipt: LightingReceipt) => void
  verifyFace: () => Promise<void>
}) {
  const [result, ready] = useState<{ job: string; report: Report }>()
  const [error, fail] = useState("")
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function load() {
      try {
        const job =
          "proposal" in source
            ? source.proposal
            : (
                await post<{ job: string }>(sid + "/gallery/" + source.parent + "/fixes", {
                  topic: source.topic,
                  care: source.care,
                })
              ).job
        if (signal.aborted) return
        const info = await api<Job & { kind: string; shoot_id: string }>("/jobs/" + job, { signal })
        if (signal.aborted) return
        const report = info.result as unknown as Report
        if (
          info.status !== "done" ||
          info.kind !== "studio-gallery-fixes" ||
          info.shoot_id !== sid ||
          !report?.checks?.length ||
          report.care !== source.care ||
          report.topic !== source.topic ||
          source.expected.length !== report.checks.length ||
          report.checks.some(
            (c, i) =>
              c.reason !== source.topic ||
              !c.editable ||
              c.source !== "edit" ||
              !!c.kept ||
              source.expected[i] !== c.id,
          )
        )
          throw new Error("This group changed. Check the gallery again.")
        ready({ job, report })
      } catch (e) {
        if (!signal.aborted) fail(e instanceof Error ? e.message : "Open the gallery and try again.")
      }
    }
    const id = requestAnimationFrame(() => void load())
    return () => {
      controller.abort()
      cancelAnimationFrame(id)
    }
  }, [sid, source])
  const goBack = back ?? close
  const backLabel = back ? "Gallery review" : "Back to chat"
  if (!result)
    return (
      <Modal
        open
        title={topics[source.topic]}
        focusTitle
        onOpenChange={(v) => !v && goBack()}
        footer={<Button onClick={goBack}>{error ? backLabel : "Cancel"}</Button>}
      >
        <p role={error ? "alert" : "status"}>{error || "Checking the lighting choices on these photos…"}</p>
      </Modal>
    )
  const { job, report } = result
  const available = report.checks.map((cue, index) => ({ cue, index }))
  const label = "proposal" in source ? "Agent selection" : lightingScopes[report.scope]
  const coverage = [
    asCount(available.length),
    source.care === "faceDim" ? "Face brush · Soften highlights" :
    source.care === "face" ? "Face brush · Protect highlights" :
      source.care === "highlights" ? "Protect highlights" : "Lightroom sliders",
    report.held ? report.held + " kept" : "",
    report.protected ? report.protected + " without editable previews" : "",
    report.missing ? report.missing + " incomplete" : "",
  ]
    .filter(Boolean)
    .join(" · ")
  return (
    <StudioLightSet
      job={job}
      endpoint={sid + "/lighting"}
      available={available}
      mode={source.care === "faceDim" ? "bright" : "all"}
      scope={label}
      coverage={coverage}
      applied={applied}
      verify={source.care === "face" || source.care === "faceDim" ? verifyFace : undefined}
      back={goBack}
      backLabel={backLabel}
      topic={topics[source.topic]}
      faceOnly={source.care === "face" || source.care === "faceDim"}
      close={close}
      refresh={goBack}
    />
  )
}
