import type { InputHTMLAttributes } from "react"

import { cn } from "../../lib/cn.ts"

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-9 w-full rounded-md border border-[var(--line)] bg-black/30 px-3 text-[13px] text-[var(--ink)] placeholder:text-[var(--faint)]",
        className,
      )}
      {...props}
    />
  )
}
