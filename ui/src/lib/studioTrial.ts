import { api, ApiError } from "./api.ts"
import type { Seed } from "./studioConversations.ts"

export type Trial = { frame: string; proof: string; effective: Record<string, number> }

function waitForRenderer(signal: AbortSignal, ms: number) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted()
    const cancel = () => {
      clearTimeout(timer)
      reject(signal.reason)
    }
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", cancel)
      resolve()
    }, ms)
    signal.addEventListener("abort", cancel, { once: true })
  })
}

// A proof can contend with the gallery renderer. Only retry the specific
// transient response from this read-only operation. Never replay an approval.
export async function renderTrial(
  shoot: string,
  frame: string,
  seed: Seed,
  signal: AbortSignal,
): Promise<Trial> {
  const delays = [160, 350, 650]
  for (let i = 0; ; i++) {
    signal.throwIfAborted()
    try {
      const trial = await api<Trial>("/studio/" + shoot + "/adjust", {
        method: "POST",
        body: JSON.stringify({ action: "tryAssistant", frame, seed }),
        signal,
        cache: "no-store",
      })
      signal.throwIfAborted()
      if (
        trial.frame !== frame ||
        !trial.proof ||
        !Object.keys(trial.effective).length ||
        Object.keys(trial.effective).some((k) => !Object.hasOwn(seed.changes, k) || seed.held.includes(k))
      )
        throw Error("Check the example again.")
      return trial
    } catch (e) {
      if (
        i >= delays.length ||
        !(e instanceof ApiError) ||
        e.status !== 409 ||
        !/^Preview busy\b/i.test(e.message)
      )
        throw e
      await waitForRenderer(signal, delays[i])
    }
  }
}
