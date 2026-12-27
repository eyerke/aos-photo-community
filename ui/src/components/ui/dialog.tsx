import * as Dialog from "@radix-ui/react-dialog"
import { useRef, type ReactNode, type KeyboardEventHandler } from "react"

export function Modal({
  open,
  onOpenChange,
  title,
  children,
  footer,
  wide,
  xl,
  testId,
  anchored,
  focusTitle,
  onEscapeKeyDown,
  onKeyDown,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  children: ReactNode
  footer?: ReactNode
  wide?: boolean
  xl?: boolean
  testId?: string
  anchored?: boolean
  focusTitle?: boolean
  onKeyDown?: KeyboardEventHandler<HTMLDivElement>
  onEscapeKeyDown?: (event:KeyboardEvent)=>void
}) {
  // These controlled dialogs have no Radix Trigger. Remember the actual
  // launcher, including keyboard focus inside another dialog.
  const heading = useRef<HTMLHeadingElement | null>(null)
  const launcher = useRef<HTMLElement | null>(null)
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className={`fixed inset-0 z-40 ${anchored ? "bg-transparent" : "sheet-shade"}`} />
        <Dialog.Content
          onEscapeKeyDown={onEscapeKeyDown}
          onKeyDown={onKeyDown}
          aria-describedby={undefined}
          onOpenAutoFocus={event => {
            const active = document.activeElement
            launcher.current = active instanceof HTMLElement && active !== document.body ? active : null
            if (focusTitle && heading.current) {
              event.preventDefault()
              heading.current.focus({preventScroll:true})
            }
          }}
          onCloseAutoFocus={event => {
            const target = launcher.current
            if (!target?.isConnected || target.matches(":disabled")) return
            const active = document.activeElement
            if (active && active !== document.body && active !== target) return
            event.preventDefault()
            target.focus({preventScroll:true})
          }}
          data-testid={testId}
          data-presentation={anchored ? "popover" : "sheet"}
          className={`fixed left-1/2 top-1/2 z-50 flex max-h-[min(86vh,820px)] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-lg border border-[var(--line)] bg-[var(--raised)] p-5 shadow-2xl ${xl ? "w-[min(980px,calc(100vw-2rem))]" : wide ? "w-[min(720px,calc(100vw-2rem))]" : "w-[min(520px,calc(100vw-2rem))]"}`}
        >
          <Dialog.Title ref={heading} tabIndex={focusTitle ? -1 : undefined} className={anchored ? "sr-only" : "shrink-0 text-[16px] font-semibold tracking-tight"}>{title}</Dialog.Title>
          <div className="mt-3 min-h-0 flex-1 overflow-auto text-[13px] leading-relaxed text-[var(--muted)]">{children}</div>
          {footer ? <div className="mt-4 shrink-0">{footer}</div> : null}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
