function paint(input: HTMLInputElement) {
  if (input.type !== "range") return
  const min = Number(input.min || 0)
  const max = Number(input.max || 100)
  const span = max - min
  const pct = span === 0 ? 0 : ((Number(input.value) - min) / span) * 100
  input.style.setProperty("--range-fill", `${Math.max(0, Math.min(100, pct))}%`)
}

function paintAll(root: ParentNode = document) {
  root.querySelectorAll<HTMLInputElement>('input[type="range"]').forEach(paint)
}

export function installRangeFill() {
  paintAll()

  const onValue = (event: Event) => {
    if (event.target instanceof HTMLInputElement) paint(event.target)
  }
  document.addEventListener("input", onValue, true)
  document.addEventListener("change", onValue, true)

  const desc = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")
  if (desc?.get && desc.set) {
    Object.defineProperty(HTMLInputElement.prototype, "value", {
      configurable: true,
      enumerable: desc.enumerable ?? true,
      get() {
        return desc.get!.call(this)
      },
      set(next: string) {
        desc.set!.call(this, next)
        if (this instanceof HTMLInputElement && this.type === "range") paint(this)
      },
    })
  }

  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "childList") {
        record.addedNodes.forEach((node) => {
          if (node instanceof HTMLInputElement) paint(node)
          else if (node instanceof Element) paintAll(node)
        })
      } else if (record.target instanceof HTMLInputElement) {
        paint(record.target)
      }
    }
  })
  observer.observe(document.documentElement, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ["value", "min", "max", "type"],
  })
}
