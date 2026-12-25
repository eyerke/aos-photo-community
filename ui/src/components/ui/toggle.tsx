type Props = {
  checked: boolean
  onCheckedChange: (next: boolean) => void
  labelledBy?: string
  testId?: string
}

/** 36×20 switch. On is accent teal #1F7A7A. Off is a line/strong track. */
export function Toggle({ checked, onCheckedChange, labelledBy, testId }: Props) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-labelledby={labelledBy}
      data-testid={testId}
      onClick={() => onCheckedChange(!checked)}
      className={`relative h-5 w-9 shrink-0 rounded-full transition ${checked ? "bg-[#1F7A7A]" : "border border-[#34343a] bg-transparent"}`}
    >
      <span
        className={`absolute top-0.5 size-4 rounded-full bg-white transition ${checked ? "left-[18px]" : "left-0.5"}`}
      />
    </button>
  )
}
