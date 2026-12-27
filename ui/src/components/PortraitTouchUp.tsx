import { DEFAULT_RECIPE, type usePortraitTouchUp, type TouchRecipe } from "./usePortraitTouchUp.ts"
import { useState } from "react"

import { FitPhoto, type FitPlacement } from "./FitPhoto.tsx"
import { Button } from "./ui/button.tsx"
import { previewUrl } from "../lib/api.ts"

const PRESETS = [
  { id: "off", label: "Off", amount: 0 },
  { id: "light", label: "Light 35%", amount: 35 },
  { id: "natural", label: "Natural 70%", amount: 70 },
  { id: "editorial", label: "Editorial 100%", amount: 100 },
] as const

const LAYERS: { file: string; mode: "normal" | "soft-light"; key: keyof TouchRecipe }[] = [
  { file: "Heal.png", mode: "normal", key: "acne" },
  { file: "DodgeBurn_SoftLight.png", mode: "soft-light", key: "smooth" },
  { file: "WhiteTeeth.png", mode: "normal", key: "teeth" },
  { file: "EyePop.png", mode: "normal", key: "eyes" },
  { file: "StrayHairs.png", mode: "normal", key: "flyaways" },
]

function layerUrl(photoId: string, file: string, face: string, rev: number): string {
  const query = new URLSearchParams({ face, rev: String(rev) })
  return `/engine/photos/${photoId}/retouch/layers/${file}?${query}`
}

export function TouchUpStage({
  photoId,
  state,
}: {
  photoId: string
  state: ReturnType<typeof usePortraitTouchUp>
}) {
  const show = state.ready && !state.compare
  const [placed, setPlaced] = useState<FitPlacement | null>(null)
  const smoothPreset = PRESETS.find((preset) => preset.amount === state.recipe.smooth.amount)
  const smoothSummary = state.recipe.smooth.enabled
    ? smoothPreset
      ? smoothPreset.label.toUpperCase()
      : `SMOOTH ${state.recipe.smooth.amount}%`
    : "SMOOTH OFF"

  return (
    <div
      className="absolute inset-0 overflow-hidden rounded-[4px] border border-[var(--line)] bg-[#0c0d12]"
      style={{ position: "absolute", inset: 0 }}
      data-testid="touchup-stage"
      data-photo-stage=""
      data-compare={state.compare ? "true" : "false"}
    >
      <FitPhoto src={previewUrl(photoId)} alt="Portrait" testId="touchup-image" className="absolute inset-0" onPlacement={setPlaced} />
      {show &&
        placed &&
        LAYERS.map((layer) => {
          const row = state.recipe[layer.key]
          const opacity = row.enabled ? row.amount / 100 : 0
          if (opacity <= 0) return null
          return (
            <img
              key={layer.file}
              src={layerUrl(photoId, layer.file, state.face, state.rev)}
              alt=""
              data-photo-img=""
              draggable={false}
              className="pointer-events-none absolute"
              style={{
                left: placed.left,
                top: placed.top,
                width: placed.width,
                height: placed.height,
                maxWidth: "none",
                maxHeight: "none",
                objectFit: "contain",
                opacity,
                mixBlendMode: layer.mode,
              }}
            />
          )
        })}
      <div className="pointer-events-none absolute left-4 top-4 rounded-[4px] border border-[var(--line)] bg-[var(--well)]/85 px-[10px] py-[5px] font-mono text-[10px] font-medium tracking-wide text-[var(--ink)]">
        {state.compare ? "Original · Before RAW" : "Portrait Touch-Up"}
      </div>
      {!state.compare && (
        <div className="pointer-events-none absolute right-4 top-4 rounded-[4px] border border-[#3fb2a8] bg-[var(--accent-soft)]/90 px-[10px] py-[5px] font-mono text-[10px] font-medium tracking-wide text-[var(--accent-tint)]">
          ✨ TOUCHED UP · {smoothSummary} · ZERO-SEAM
        </div>
      )}
      <div className="pointer-events-none absolute bottom-3 left-1/2 flex -translate-x-1/2 items-center gap-[10px] whitespace-nowrap rounded-full border border-[var(--line)] bg-[var(--well)]/90 px-[14px] py-[6px] font-mono text-[11px]">
        <span className="font-medium text-[var(--ink)]">Hold [ \ ] Before/After</span>
        <span className="text-[var(--faint)]">·</span>
        <span className="font-medium text-[var(--accent-tint)]">16-bit Zero-Seam Feather</span>
      </div>
    </div>
  )
}

export function TouchUpPanel({
  state,
  onSave,
}: {
  state: ReturnType<typeof usePortraitTouchUp>
  onSave: () => void
}) {
  const smoothPreset = PRESETS.find((preset) => preset.amount === state.recipe.smooth.amount)?.id

  return (
    <section
      className="flex flex-col gap-[10px] rounded-[6px] border border-[var(--line)] bg-[var(--panel)] p-[14px] text-[var(--ink)]"
      data-testid="touchup-panel"
    >
      <div>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-[6px]">
            <h2 className="text-[15px] font-semibold leading-tight text-[var(--ink)]">Portrait Touch-Up</h2>
            <span className="inline-flex items-center justify-center rounded-full bg-[var(--accent-soft)] px-[8px] py-[2px] text-[10px] font-medium text-[var(--accent-tint)]">
              5 Controls
            </span>
          </div>
          <button
            type="button"
            data-testid="touchup-reset"
            onClick={() => state.setRecipe(DEFAULT_RECIPE)}
            className="text-[11px] font-medium text-[var(--accent-tint)] transition hover:text-[#5ad0c6]"
          >
            Reset All
          </button>
        </div>
        <p className="mt-1 text-[11px] text-[var(--muted)]">Hold \ or Space to compare with the original.</p>
      </div>

      {state.faces.length > 1 && (
        <div className="flex flex-wrap gap-[6px]" role="tablist" data-testid="touchup-faces">
          <button
            type="button"
            onClick={() => state.setFace("all")}
            className={`rounded-full px-[10px] py-[5px] text-[11px] transition ${
              state.face === "all"
                ? "bg-[#1f7a7a] font-semibold text-white"
                : "border border-[var(--line)] bg-[var(--raised)] font-medium text-[var(--ink)] hover:border-[#3fb2a8]"
            }`}
          >
            All Faces ({state.faces.length})
          </button>
          {state.faces.map((face, index) => {
            const active = state.face === String(face.index)
            return (
              <button
                key={face.index}
                type="button"
                onClick={() => state.setFace(String(face.index))}
                className={`rounded-full px-[10px] py-[5px] text-[11px] transition ${
                  active
                    ? "bg-[#1f7a7a] font-semibold text-white"
                    : "border border-[var(--line)] bg-[var(--raised)] font-medium text-[var(--ink)] hover:border-[#3fb2a8]"
                }`}
              >
                Face {index + 1}
              </button>
            )
          })}
        </div>
      )}

      {state.loading && <p className="text-[12px] text-[var(--muted)]">Preparing touch-up layers…</p>}
      {state.ready && state.faces.every((face) => face.detected === false) && (
        <p className="text-[12px] text-[var(--warn)]" data-testid="touchup-no-face" role="status">
          No face detected on this frame. Touch-up still runs on the full photo, and the original stays untouched.
        </p>
      )}
      {state.ready && state.faces.length === 0 && (
        <p className="text-[12px] text-[var(--warn)]" data-testid="touchup-no-face" role="status">
          No face detected on this frame. Touch-up still runs on the full photo, and the original stays untouched.
        </p>
      )}
      {state.error && (
        <p className="text-[12px] text-[var(--bad)]" role="alert">
          {state.error}
        </p>
      )}

      <div className="flex flex-col gap-[7px]">
        <Control
          label="Acne Removal"
          enabled={state.recipe.acne.enabled}
          amount={state.recipe.acne.amount}
          onToggle={(enabled) => state.patch("acne", { enabled })}
          onAmount={(amount) => state.patch("acne", { amount, enabled: amount > 0 })}
          testId="acne-removal"
        />

        <div
          data-testid="smooth-skin"
          className="flex flex-col gap-[6px] rounded-[6px] border border-[var(--line)] bg-[var(--raised)] px-[10px] py-[8px]"
        >
          <div className="flex items-center justify-between text-[12px]">
            <span className="font-medium text-[var(--ink)]">Smooth Skin</span>
            <span className="num font-mono text-[11px] font-medium text-[var(--accent-tint)]">{state.recipe.smooth.amount}%</span>
          </div>
          <div className="grid grid-cols-4 gap-1 rounded-[5px] border border-[var(--line)] bg-[var(--well)] p-[3px]">
            {PRESETS.map((preset) => {
              const active = smoothPreset === preset.id
              return (
                <button
                  key={preset.id}
                  type="button"
                  data-testid={`smooth-${preset.id}`}
                  className={`rounded-[4px] px-[6px] py-[3px] text-center text-[10px] whitespace-nowrap transition ${
                    active ? "bg-[#1f7a7a] font-semibold text-white" : "font-medium text-[var(--muted)] hover:text-[var(--ink)]"
                  }`}
                  onClick={() => state.patch("smooth", { amount: preset.amount, enabled: preset.amount > 0 })}
                >
                  {preset.label}
                </button>
              )
            })}
          </div>
          <div className="relative flex h-5 items-center">
            <input
              data-testid="smooth-slider"
              type="range"
              min={0}
              max={100}
              value={state.recipe.smooth.amount}
              onChange={(event) => {
                const amount = Number(event.target.value)
                state.patch("smooth", { amount, enabled: amount > 0 })
              }}
              className="w-full"
            />
          </div>
        </div>

        <Control
          label="Whiten Teeth"
          enabled={state.recipe.teeth.enabled}
          amount={state.recipe.teeth.amount}
          onToggle={(enabled) => state.patch("teeth", { enabled })}
          onAmount={(amount) => state.patch("teeth", { amount, enabled: amount > 0 })}
          testId="whiten-teeth"
        />

        <Control
          label="Eye Pop"
          enabled={state.recipe.eyes.enabled}
          amount={state.recipe.eyes.amount}
          onToggle={(enabled) => state.patch("eyes", { enabled })}
          onAmount={(amount) => state.patch("eyes", { amount, enabled: amount > 0 })}
          testId="eye-pop"
        />

        <Control
          label="Hair Flyaways"
          enabled={state.recipe.flyaways.enabled}
          amount={state.recipe.flyaways.amount}
          onToggle={(enabled) => state.patch("flyaways", { enabled })}
          onAmount={(amount) => state.patch("flyaways", { amount, enabled: amount > 0 })}
          testId="hair-flyaways"
        />
      </div>

      <div className="flex flex-col gap-[4px] rounded-[6px] border border-[var(--line)] bg-[var(--well)] px-[10px] py-[8px]">
        <div className="flex items-start justify-between gap-2">
          <span className="text-[11px] font-medium text-[var(--ink)]">Non-Destructive Virtual Copy + Sidecar XMP</span>
          <span className="font-mono text-[10px] font-medium text-[var(--good)]">LOCAL</span>
        </div>
        <p className="text-[10px] text-[var(--muted)]">Saves a new copy alongside your original photo</p>
      </div>

      <div className="flex flex-col gap-[8px] border-t border-[var(--line)] pt-[10px]">
        <Button
          data-testid="save-retouched-copy"
          variant="primary"
          disabled={state.saving || !state.ready}
          onClick={onSave}
          className="h-[38px] w-full justify-center rounded-[6px] bg-[#1f7a7a] text-[12px] font-semibold text-white hover:bg-[#258e8e]"
        >
          Save Retouched Copy
        </Button>
      </div>
    </section>
  )
}

function Control({
  label,
  enabled,
  amount,
  onToggle,
  onAmount,
  testId,
}: {
  label: string
  enabled: boolean
  amount: number
  onToggle: (enabled: boolean) => void
  onAmount: (amount: number) => void
  testId: string
}) {
  return (
    <div
      data-testid={testId}
      className="flex flex-col gap-[6px] rounded-[6px] border border-[var(--line)] bg-[var(--raised)] px-[10px] py-[8px]"
    >
      <label className="flex cursor-pointer items-center justify-between gap-2 text-[12px]">
        <span className="font-medium text-[var(--ink)]">{label}</span>
        <span className="flex items-center gap-[8px]">
          <span className={`num font-mono text-[11px] font-medium ${enabled ? "text-[var(--accent-tint)]" : "text-[var(--faint)]"}`}>
            {amount}%
          </span>
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => onToggle(event.target.checked)}
            className="peer sr-only"
          />
          <span
            aria-hidden="true"
            className={`flex h-[15px] w-[28px] shrink-0 items-center rounded-full px-[2px] transition ${
              enabled ? "justify-end bg-[var(--accent)]" : "justify-start bg-[var(--line-strong)]"
            }`}
          >
            <span className={`size-[11px] rounded-full ${enabled ? "bg-[var(--well)]" : "bg-[#9e9b95]"}`} />
          </span>
        </span>
      </label>
      <div className="relative flex h-5 items-center">
        <input
          type="range"
          min={0}
          max={100}
          value={amount}
          onChange={(event) => onAmount(Number(event.target.value))}
          className="w-full"
        />
      </div>
    </div>
  )
}
