const SHORTCUTS = [
  { group: "Cull", keys: "P", action: "Pick / Keeper", bound: "Cull and loupe" },
  { group: "Cull", keys: "X", action: "Reject", bound: "Cull and loupe" },
  { group: "Cull", keys: "U", action: "Unflag", bound: "Cull and loupe" },
  { group: "Cull", keys: "1–5", action: "Star rating", bound: "Cull and loupe" },
  { group: "Cull", keys: "0", action: "Clear rating", bound: "Cull and loupe" },
  { group: "Cull", keys: "6 / 7 / 8 / 9", action: "Label red / yellow / green / blue", bound: "Cull and loupe" },
  { group: "Cull", keys: "← →", action: "Previous / next photo", bound: "Cull, loupe, and edit" },
  { group: "Cull", keys: "⌥← ⌥→", action: "Previous / next group", bound: "Cull and loupe" },
  { group: "Cull", keys: "Caps Lock", action: "Auto-advance", bound: "Cull and loupe" },
  { group: "Cull", keys: "E / Space", action: "Loupe. Space holds blink original.", bound: "Cull and loupe" },
  { group: "Cull", keys: "Shift+S", action: "Swap open-eye alternate", bound: "Cull and loupe" },
  { group: "Cull", keys: "M", action: "Outline the patched region", bound: "Loupe, when a blink fix is showing" },
  { group: "View", keys: "G or Esc", action: "Grid", bound: "Loupe and compare" },
  { group: "View", keys: "E", action: "Loupe", bound: "Cull" },
  { group: "View", keys: "D", action: "Edit / Develop", bound: "Cull and loupe" },
  { group: "View", keys: "C", action: "2-up Compare", bound: "Cull, loupe, and edit" },
  { group: "View", keys: "Z", action: "100% zoom toggle, drag to pan", bound: "Loupe and edit" },
  { group: "View", keys: "F", action: "Face Focus zoom", bound: "Loupe, face box" },
  { group: "View", keys: "N", action: "Survey", bound: "Cull and loupe" },
  { group: "View", keys: "I", action: "Info overlay", bound: "Cull and loupe" },
  { group: "View", keys: "Shift+Tab", action: "Cinema / Lights-Out", bound: "Anywhere" },
  { group: "View", keys: "?", action: "Keyboard shortcuts", bound: "Anywhere" },
  { group: "Cull", keys: "⌘+ / ⌘−", action: "Bigger or smaller thumbnails", bound: "Cull" },
  { group: "Cull", keys: "⌘1 / ⌘2 / ⌘3", action: "All / Keeper / Reject", bound: "Cull" },
  { group: "Edit", keys: "R", action: "Crop and straighten", bound: "Edit" },
  { group: "Edit", keys: "X", action: "Portrait or landscape crop", bound: "Edit, crop tool" },
  { group: "Edit", keys: "Q", action: "Spot heal", bound: "Edit" },
  { group: "Edit", keys: "\\", action: "Hold for raw Before", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧C", action: "Copy adjustments", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧V", action: "Paste adjustments", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧S", action: "Sync the selection", bound: "Edit" },
  { group: "Edit", keys: "⌘Z", action: "Undo edit slider", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧Z", action: "Redo edit slider", bound: "Edit" },
  { group: "Edit", keys: "⌥⌘Z", action: "Undo to last import", bound: "Cull" },
  { group: "Edit", keys: "⌘⇧C", action: "Run cull", bound: "Cull" },
  { group: "Edit", keys: "⌘⇧E", action: "Run edit", bound: "Edit" },
  { group: "Edit", keys: "⌘⇧W", action: "Write", bound: "Edit" },
  { group: "Edit", keys: "⌘A / ⌘D", action: "Select all / none", bound: "Edit" },
  { group: "Edit", keys: "⌘,", action: "Settings", bound: "Anywhere" },
];

const tabs = [...document.querySelectorAll('[role="tab"]')];
const panels = [...document.querySelectorAll('[role="tabpanel"]')];

function activateTab(next) {
  tabs.forEach((tab) => {
    const selected = tab === next;
    tab.setAttribute("aria-selected", selected ? "true" : "false");
    tab.tabIndex = selected ? 0 : -1;
  });
  panels.forEach((panel) => {
    panel.hidden = panel.getAttribute("aria-labelledby") !== next.id;
  });
}

tabs.forEach((tab, index) => {
  tab.tabIndex = index === 0 ? 0 : -1;
  tab.addEventListener("click", () => activateTab(tab));
  tab.addEventListener("keydown", (event) => {
    const current = tabs.indexOf(tab);
    let target = null;
    if (event.key === "ArrowRight") target = tabs[(current + 1) % tabs.length];
    if (event.key === "ArrowLeft") target = tabs[(current - 1 + tabs.length) % tabs.length];
    if (event.key === "Home") target = tabs[0];
    if (event.key === "End") target = tabs[tabs.length - 1];
    if (!target) return;
    event.preventDefault();
    activateTab(target);
    target.focus();
  });
});

const body = document.getElementById("shortcut-body");
const search = document.getElementById("shortcut-search");
const group = document.getElementById("shortcut-group");
const empty = document.getElementById("shortcut-empty");

function renderShortcuts() {
  const query = search.value.trim().toLowerCase();
  const selected = group.value;
  const rows = SHORTCUTS.filter((row) => {
    const haystack = `${row.keys} ${row.action} ${row.bound} ${row.group}`.toLowerCase();
    const groupOk = selected === "all" || row.group === selected;
    return groupOk && (!query || haystack.includes(query));
  });

  body.replaceChildren(
    ...rows.map((row) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td><kbd></kbd></td><td></td><td></td><td></td>`;
      tr.children[0].querySelector("kbd").textContent = row.keys;
      tr.children[1].textContent = row.action;
      tr.children[2].textContent = row.bound;
      tr.children[3].textContent = row.group;
      return tr;
    }),
  );
  empty.hidden = rows.length > 0;
}

search.addEventListener("input", renderShortcuts);
group.addEventListener("change", renderShortcuts);
renderShortcuts();
