import { allGroups, SYNC_GROUPS, type SyncGroupId } from "./groups.ts"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"

export function SelectiveSyncModal({
  open,
  mode,
  selectedCount,
  groups,
  busy,
  onOpenChange,
  onGroups,
  onConfirm,
}: {
  open: boolean
  mode: "copy" | "sync"
  selectedCount: number
  groups: Record<SyncGroupId, boolean>
  busy: boolean
  onOpenChange: (open: boolean) => void
  onGroups: (groups: Record<SyncGroupId, boolean>) => void
  onConfirm: () => void
}) {
  const none = SYNC_GROUPS.every((group) => !groups[group.id])
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={mode === "copy" ? "Copy settings" : "Sync settings"} testId="selective-sync-sheet">
      <p>
        {mode === "copy"
          ? "Copy only the checked groups from this photo."
          : `${selectedCount} photos. Sync only the checked groups from the open photo.`}
      </p>
      <div className="mt-3 flex gap-2">
        <Button size="sm" data-testid="selective-check-all" onClick={() => onGroups(allGroups(true))}>
          Check All
        </Button>
        <Button size="sm" data-testid="selective-check-none" onClick={() => onGroups(allGroups(false))}>
          Check None
        </Button>
      </div>
      <ul className="mt-3 space-y-1.5">
        {SYNC_GROUPS.map((group) => (
          <li key={group.id}>
            <label className="flex items-center gap-2 text-[13px] text-[var(--ink)]">
              <input
                data-testid={`selective-${group.id}`}
                type="checkbox"
                checked={groups[group.id]}
                onChange={(event) => onGroups({ ...groups, [group.id]: event.target.checked })}
              />
              {group.label}
            </label>
          </li>
        ))}
      </ul>
      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button variant="primary" data-testid="selective-confirm" disabled={busy || none} onClick={onConfirm}>
          {busy ? "Working…" : mode === "copy" ? "Copy" : "Sync"}
        </Button>
      </div>
    </Modal>
  )
}
