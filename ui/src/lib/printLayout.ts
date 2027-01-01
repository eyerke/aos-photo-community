import type { CSSProperties } from "react"

// One to three ordered images. Match the long edge of the first print
// to its neighbors without changing their proportions or their order.
export function printLayout(ratios: number[], target = 1.32) {
  const [a=1,b=1,c=1] = ratios
  const triptych = ratios.length===3
  const pair = ratios.length>=2
  const side = triptych ? b*c/(b+c) : b
  const across = triptych ? b+c : b
  const beside = a+side
  const above = a*across/(a+across)
  // Of the two possible compositions choose the less extreme shape.
  const stacked = pair && Math.abs(Math.log(above/target)) < Math.abs(Math.log(beside/target))
  const ready = ratios.length>0 && ratios.every(r=>r>0)
  const ratio = !ready ? 1.4 : !pair ? a : stacked ? above : beside
  const composition = ready ? {
    "--print-aspect": ratio,
    gridTemplateColumns: !pair ? "1fr" : stacked ? (triptych ? b+"fr "+c+"fr" : "1fr") : a+"fr "+side+"fr",
    gridTemplateRows: !pair ? "1fr" : stacked ? across+"fr "+a+"fr" : triptych ? c+"fr "+b+"fr" : "1fr",
  } as CSSProperties : undefined
  return {ratio, stacked, composition}
}
