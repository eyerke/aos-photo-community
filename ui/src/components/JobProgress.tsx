import { Button } from "./ui/button.tsx"
import type { Job } from "../lib/api.ts"

export function JobProgress({
  job,
  onCancel,
  testId = "job-progress",
}: {
  job: Job
  onCancel?: () => void
  testId?: string
}) {
  const progress = Math.max(0, Math.min(100, Math.round((job.progress || 0) * 100)))
  return (
    <div className="job-progress" data-testid={testId} role="status">
      <div className="min-w-0 flex-1">
        <div className="mb-1 flex items-center justify-between gap-3 text-[12px] text-[var(--muted)]">
          <span className="truncate">{job.message || job.step || "Working…"}</span>
          <span className="num shrink-0">{progress}%</span>
        </div>
        <div
          className="h-1 overflow-hidden rounded-full bg-[var(--hover)]"
          role="progressbar"
          aria-valuenow={progress}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div className="h-full rounded-full bg-[var(--accent-tint)] transition-[width] duration-150" style={{ width: `${progress}%` }} />
        </div>
      </div>
      {onCancel && (
        <Button size="sm" data-testid={`${testId}-cancel`} onClick={onCancel}>
          Cancel
        </Button>
      )}
    </div>
  )
}
