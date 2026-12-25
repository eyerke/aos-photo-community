import { allGroups, SYNC_GROUPS, type SyncGroupId } from "./groups.ts"
import { Button } from "../components/ui/button.tsx"
import { Modal } from "../components/ui/dialog.tsx"

export function SelectiveSyncModal({
  open,
  mode,
  selectedCount,
  sourceName,
  groups,
  busy,
  onOpenChange,
  onGroups,
  onConfirm,
}: {
  open: boolean
  mode: "copy" | "sync"
  selectedCount: number
  sourceName?: string
  groups: Record<SyncGroupId, boolean>
  busy: boolean
  onOpenChange: (open: boolean) => void
  onGroups: (groups: Record<SyncGroupId, boolean>) => void
  onConfirm: () => void
}) {
  const count = SYNC_GROUPS.filter(group=>groups[group.id]).length
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={mode === "copy" ? "Copy settings" : "Sync settings"} testId="selective-sync-sheet"
      footer={<div className="flex items-center justify-end gap-2">
        <Button disabled={busy} onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button variant="primary" data-testid="selective-confirm" disabled={busy || !count} onClick={onConfirm}>
          {busy ? "Working…" : mode === "copy" ? "Copy settings" : `Sync to ${selectedCount-1} ${selectedCount===2?"photo":"photos"}`}
        </Button>
      </div>}>
      <p className="sync-source">
        <strong>{sourceName}</strong>
        {mode==="copy" ? "Paste uses the latest settings from this photo while the editor stays open." : "Only the checked settings will change on the other selected photos."}
      </p>
      <div className="sync-choices">
        <span>{count} of {SYNC_GROUPS.length} settings</span>
        <button disabled={busy} data-testid="selective-check-all" onClick={()=>onGroups(allGroups(true))}>All</button>
        <button disabled={busy} data-testid="selective-check-none" onClick={()=>onGroups(allGroups(false))}>None</button>
      </div>
      <div className="sync-options">
        {SYNC_GROUPS.map(group=><label key={group.id}>
          <input data-testid={`selective-${group.id}`} type="checkbox" disabled={busy} checked={groups[group.id]}
            onChange={event=>onGroups({...groups,[group.id]:event.target.checked})}/>
          {group.label}
        </label>)}
      </div>
    </Modal>
  )
}
