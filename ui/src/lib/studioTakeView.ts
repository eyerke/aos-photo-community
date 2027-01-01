import { changesFor, type Plan, type Proof } from "./studioTools.ts"
import { visibleTake, type Takes } from "./studioTakes.ts"

export type TakeView = {
  trail: number[]
  images: Record<number, string>
  against?: number
  note?: string
}

export function canRevise(proof?: Proof, plan?: Plan): proof is Proof & Takes {
  return !!(
    proof?.take &&
    proof?.takes?.[proof.take - 1] &&
    plan?.intent === "adjust" &&
    (!plan.id || (!!plan.editRevision && plan.scope === "group" && !!plan.changes)) &&
    !plan.afterExport &&
    !plan.profileId &&
    !plan.referenceFrame &&
    !plan.reviewSet
  )
}
export function alternate(view?: TakeView) {
  const against = view?.against
  return against && view?.images[against]
    ? { id: against, url: "data:image/jpeg;base64," + view.images[against] }
    : undefined
}

export function displayedTake(proof: Proof & Takes) {
  const recipe = proof.takes[proof.take - 1]
  return proof.total === 1 ? visibleTake(recipe, changesFor(proof)) : recipe
}
