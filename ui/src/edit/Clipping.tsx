import type {Warnings} from "./meter.ts"

// Apply the warning after all display adjustments. No changes to preview files,
// the source for the histogram, or the pixels sent to export.
export function ClippingFilter({id,shadows,highlights}:Warnings & {id:string}) {
  return <svg width="0" height="0" style={{position:"absolute"}} aria-hidden="true">
    <defs><filter id={id} x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
      {shadows && <>
        {/* Black only when all three channels are zero. */}
        <feColorMatrix in="SourceGraphic" values="0 0 0 0 .16  0 0 0 0 .46  0 0 0 0 1  -255 -255 -255 0 1" result="black"/>
        <feComposite in="black" in2="SourceGraphic" operator="atop" result="base"/>
      </>}
      {highlights && <>
        {/* Any channel at 255, including saturated colors. */}
        <feComponentTransfer in="SourceGraphic" result="peaks">
          <feFuncR type="linear" slope="255" intercept="-254"/>
          <feFuncG type="linear" slope="255" intercept="-254"/>
          <feFuncB type="linear" slope="255" intercept="-254"/>
        </feComponentTransfer>
        <feColorMatrix in="peaks" values="0 0 0 0 1  0 0 0 0 .16  0 0 0 0 .23  1 1 1 0 0" result="white"/>
        <feComposite in="white" in2={shadows?"base":"SourceGraphic"} operator="atop"/>
      </>}
    </filter></defs>
  </svg>
}
