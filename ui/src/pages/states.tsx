import type { ReactNode } from "react"

import { Button } from "../components/ui/button.tsx"
import { copy } from "../copy.ts"

const CARDS: { id: string; title: string; body?: string; actions?: string[] }[] = [
  { id: "EM-SHT-01", title: copy["EM-SHT-01"], actions: ["Import a shoot"] },
  { id: "W-LR-01", title: copy["W-LR-01"], body: copy["W-LR-01b"], actions: ["I’ve quit it"] },
  { id: "E-INT-01", title: copy["E-INT-01"], body: copy["E-INT-01b"].replace("{file}", "DSC01234.ARW") },
  { id: "EM-CLU-01", title: copy["EM-CLU-01"], body: copy["EM-CLU-01b"] },
  { id: "E-WRT-03", title: copy["E-WRT-03"], body: copy["E-WRT-03b"] },
  { id: "T-PRV-01", title: "Preview only", body: copy["T-PRV-01"] },
  { id: "E-CAT-01", title: copy["E-CAT-01"], body: copy["E-CAT-01b"], actions: ["Locate…", "Remove"] },
  { id: "E-TRN-01", title: copy["E-TRN-01"], body: copy["E-TRN-01b"], actions: ["Try again", "Show logs"] },
  { id: "E-WRT-01", title: copy["E-WRT-01"], body: copy["E-WRT-01b"].replace("{N}", "N"), actions: ["Show files"] },
  { id: "W-OFF-02", title: copy["W-OFF-02"], body: copy["W-OFF-02b"] },
  { id: "E-SYS-01", title: copy["E-SYS-01"], body: copy["E-SYS-01b"], actions: ["Restart engine"] },
  { id: "E-SYS-02", title: copy["E-SYS-02"], body: copy["E-SYS-02b"].replace("{drive}", "External Drive") },
  { id: "E-SYS-03", title: copy["E-SYS-03"], body: copy["E-SYS-03b"].replace("{disk}", "Macintosh HD") },
  { id: "E-SYS-04", title: copy["E-SYS-04"].replace("{N}", "N"), body: copy["E-SYS-04b"], actions: ["Retry failed"] },
  { id: "E-SYS-05", title: copy["E-SYS-05"], body: copy["E-SYS-05b"] },
  { id: "W-CUL-FACE", title: copy["W-CUL-FACE"], body: copy["W-CUL-FACEb"] },
  { id: "W-CUL-NA", title: copy["W-CUL-NA"], body: copy["W-CUL-NAb"] },
  { id: "I-CUL-GATE", title: copy["I-CUL-GATE"], body: copy["I-CUL-GATEb"] },
]

export function StatesPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-6 md:px-8">
      <h1 className="text-[28px] font-semibold tracking-tight">Errors & empty states</h1>
      <p className="mt-1 text-[13px] text-[var(--muted)]">Each state explains what happened and what you can do next.</p>
      <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4" data-testid="state-grid">
        {CARDS.map((card) => (
          <article key={card.id} data-testid={`state-${card.id}`} className="flex min-h-[180px] flex-col gap-3 rounded-xl border border-[var(--line)] bg-[#121214] p-5">
            <p className="text-[11px] uppercase tracking-[0.14em] text-[var(--faint)]">{card.id}</p>
            <p className="text-[13px] font-semibold">{card.title}</p>
            {card.body && <p className="text-[12px] leading-snug text-[var(--muted)]">{card.body}</p>}
            {card.actions && (
              <div className="mt-auto flex flex-wrap gap-2">
                {card.actions.map((action, index) => (
                  <span key={action} className={`rounded-lg px-4 py-2 text-[12px] font-semibold ${index === 0 && card.actions && card.actions.length > 1 && card.id !== "W-LR-01" && card.id !== "EM-SHT-01" ? "bg-[#1F7A7A] text-white" : "border border-[#34343a]"}`}>
                    {action}
                  </span>
                ))}
              </div>
            )}
          </article>
        ))}
      </div>
      <h2 className="mt-10 text-[22px] font-semibold tracking-tight">Cull review</h2>
      <p className="mt-1 text-[13px] text-[var(--muted)]">Empty, error, undo, and the disabled-undo tooltip.</p>
      <div className="mt-4 flex flex-wrap items-start gap-4" data-testid="cull-states">
        <StateCard testId="state-EM-CUL-01" title={copy["EM-CUL-01"]}>
          <Button variant="primary" className="bg-[#1F7A7A] text-white hover:bg-[#1A6666]">
            Run cull
          </Button>
        </StateCard>
        <StateCard testId="state-EM-CUL-02" title={copy["EM-CUL-02"]} />
        <StateCard testId="state-E-CUL-01" title={copy["E-CUL-01"]} body={copy["E-CUL-01b"]}>
          <Button>Try again</Button>
        </StateCard>
        <StateCard
          testId="state-C-CUL-01"
          title={copy["C-CUL-01"]}
          body="This resets picks on Sample Shoot A to your last import and removes what those changes taught AOS."
        >
          <Button>Cancel</Button>
          <Button variant="danger">Undo cull</Button>
        </StateCard>
        <StateCard testId="state-T-CUL-01" title={copy["A-CUL-01"]}>
          <p className="rounded-md border border-[#34343a] bg-[#222226] px-2.5 py-1.5 text-[12px]">{copy["T-CUL-01"]}</p>
          <Button disabled className="opacity-40">
            {copy["A-CUL-01"]}
          </Button>
        </StateCard>
        <article className="flex w-[220px] flex-col gap-2" data-testid="state-TS-CUL-01">
          <p className="text-[11px] text-[var(--faint)]">Auxiliary · toast</p>
          <p className="inline-flex items-center gap-2 rounded-lg border border-[#34343a] bg-[#19191c] px-4 py-2 text-[13px] shadow-[0_8px_24px_rgba(0,0,0,0.4)]">
            <img src="/cull-states/dot.svg" alt="" />
            {copy["TS-CUL-01"]}
          </p>
        </article>
        <article className="flex w-[280px] flex-col gap-2" data-testid="state-T-LOCK-01">
          <p className="text-[11px] text-[var(--faint)]">Auxiliary · tooltip</p>
          <p className="w-fit rounded-md border border-[#34343a] bg-[#222226] px-2.5 py-1.5 text-[12px]">{copy["T-LOCK-01"]}</p>
          <img src="/cull-states/pointer.svg" alt="" className="rotate-180" />
          <div className="flex items-center gap-2 text-[12px] text-[var(--muted)]">
            <img src="/cull-states/lock.svg" alt="" />
            <span>Exposure</span>
            <span className="h-1 w-[120px] rounded-sm bg-[#34343a]" />
            <span className="text-[var(--ink)]">+0.35</span>
          </div>
        </article>
      </div>
    </div>
  )
}

function StateCard({
  testId,
  title,
  body,
  children,
}: {
  testId: string
  title: string
  body?: string
  children?: ReactNode
}) {
  return (
    <article data-testid={testId} className="flex w-[328px] flex-col items-start gap-3 rounded-xl border border-[#26262b] bg-[#121214] p-5">
      <div className="rounded-lg bg-[#222226] p-2">
        <img src="/cull-states/icon.svg" alt="" />
      </div>
      <p className="text-[13px] font-semibold leading-5">{title}</p>
      {body && <p className="text-[12px] leading-4 text-[var(--muted)]">{body}</p>}
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </article>
  )
}
