import { Slot } from "@radix-ui/react-slot"
import { cva, type VariantProps } from "class-variance-authority"
import type { ButtonHTMLAttributes } from "react"

import { cn } from "../../lib/cn.ts"

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-md px-4 py-2 text-[12px] font-semibold leading-4 transition disabled:opacity-40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent-tint)]",
  {
    variants: {
      variant: {
        primary: "bg-[var(--accent-tint)] text-[#092b26] hover:brightness-110",
        outline: "border border-[var(--line)] bg-transparent text-[var(--ink)] hover:bg-white/5",
        ghost: "bg-transparent text-[var(--muted)] hover:bg-white/5 hover:text-[var(--ink)]",
        danger: "bg-[#C4473C] text-white hover:bg-[#A8372F] active:bg-[#8E2C25]",
      },
      size: {
        sm: "h-8 px-2.5",
        md: "h-9 px-3.5",
      },
    },
    defaultVariants: { variant: "outline", size: "md" },
  },
)

type Props = ButtonHTMLAttributes<HTMLButtonElement> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean }

export function Button({ className, variant, size, asChild, ...props }: Props) {
  const Comp = asChild ? Slot : "button"
  return <Comp data-control={variant ?? "outline"} className={cn(buttonVariants({ variant, size }), className)} {...props} />
}
