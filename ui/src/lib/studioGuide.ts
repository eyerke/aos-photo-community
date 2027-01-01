import { SHORTCUTS, type ShortcutRow } from "../shortcuts.tsx"
import { topics } from "./settingsTopics.ts"

type Guide = { text: string; keys?: ShortcutRow[]; link?: [string, string] }
export function answerGuide(question: string, sid: string, current?: string): Guide | undefined {
  const q = question.toLowerCase().trim()
  if (
    !/^(how |why |what |which |where |can (i|you) |does |is |do i |help|explain|teach|shortcut|keyboard|tell me about|tips)|\bshortcut(s)?\b/.test(
      q,
    )
  )
    return
  if (
    /how many|per camera|which (lens|camera)|histogram|metadata for|this image|this photo|what.s in|how much|what.s left/.test(
      q,
    ) &&
    !/shortcut|lightroom|how (can|do)/.test(q)
  )
    return
  const shoot = "/shoots/" + sid
  const edit = shoot + "/edit" + (current ? "/" + current : "")
  const keys = (pattern: RegExp) => SHORTCUTS.filter((k) => pattern.test(k.action)).slice(0, 5)
  const page = (title: string, path: string): [string, string] =>
    sid ? [title, path] : ["Import photos", "/import"]
  if (/lightroom|sidecar|xmp/.test(q))
    return {
      text: "Open Finish in Lightroom and review the destination and conflicts. Lightroom needs a matching XMP beside each RAW.\n\nIn Classic, select those photos in Library, then choose Metadata → Read Metadata from File. Back up newer catalog changes first. Reading can replace them.",
      keys: keys(/Lightroom/),
      link: page("Review Lightroom output", shoot + "/write"),
    }
  if (/portrait 20[45]|profile version/.test(q))
    return {
      text: "Portrait reviews use a separate frozen profile. Pick the profile for a new review before choosing your RAW folder. The regular editor uses its own selected preset. Approval in a review never changes a frozen profile.",
      keys: keys(/Approve untouched|review decision/),
      link: ["Review and profiles", "/review"],
    }
  if (/(^| )mcp|external agent|agent session/.test(q))
    return {
      text: "Open Agents to share one shoot for 30 minutes or keep library access on until you disconnect. Start with counts. Photo details and small previews are optional. Agents can propose changes. You review them in Studio and can disconnect at any time.",
      link: ["External agents", "/assistant?tab=agents"],
    }
  if (/match.*(look|photo|reference)|reference photo/.test(q)) return {text:"Open a photo. Add a finished picture with the photo button, or paste one into chat. Try Subtle or Strong, compare with Before, then apply. You can also say “Edit the reception like this photo” and check the group first."}
  if (/look library|reference|portfolio/.test(q))
    return {
      text: "Paste a public portfolio page you control. Choose the images that define your style and add them to your Look Library. Attach an edited frame and ask “Match my look” to preview a brightness change. A finished JPEG can’t reveal the original slider settings.",
      link: ["Look Library", "/assistant?tab=looks"],
    }
  if (/train|learn|personal style|favorites?|favourites?|preset/.test(q))
    return {
      text: "Set up your style from finished edits. The Look Library is a separate way to choose visual references. Review the learning switch in setup before enabling future corrections.",
      keys: keys(/favorite|preset/i),
      link: ["Set up your style", "/onboarding"],
    }
  if (/backup|back up|card|workflow|automati/.test(q))
    return {
      text: "Choose two independent backup drives and review the copy plan. A saved workflow remembers the steps. Choose DCIM on an identifiable removable card to arm one run when that exact card returns. Keep Studio open. A changed card needs a fresh review.",
      link: ["Workflows", "/assistant?tab=workflow"],
    }
  if (/(story|album|wedding)/.test(q))
    return {
      text: "Ask for a story length, then confirm the draft. Studio spreads frames across the day and checks for similar photos and variety. Open a frame to swap it with a nearby one. This won’t change your ratings.",
      link: ["Story tools", "/assistant?tab=story"],
    }
  if (/model|openai|api key|byok|offline|privacy|cloud/.test(q))
    return {
      text: "The local assistant can search the shoot and prepare edits on this Mac. Optional OpenAI planning sends your question only when enabled. Photo critique has separate consent. Manage the provider key in Settings.",
      link: ["Provider settings", "/settings?section=Providers"],
    }
  if (/cull|flag|reject|stars?|rat(e|ing)|shortlist/.test(q))
    return {
      text: "Flag photographs to keep them on your shortlist. Use stars to rate them separately. The selection for a batch action is temporary.",
      keys: keys(/^Flag$|^Reject$|Unflag|Star rating|Clear rating/),
      link: page("Open Cull", shoot + "/cull"),
    }
  if (/crop|straighten|heal|blemish|original|before and after/.test(q))
    return {
      text: "Open the editor and choose the photograph you want to change. These shortcuts apply while the editor has focus.",
      keys: keys(/Crop and straighten|Spot heal|Hold for|landscape crop/),
      link: page("Open editor", edit),
    }
  if (/copy|paste|sync|transfer/.test(q))
    return {
      text: "Start with the finished photo in Edit. Copy its settings, choose the destination photographs and review which adjustments to transfer.",
      keys: keys(/copy|paste|sync/i),
      link: page("Open editor", edit),
    }
  if (/compare|loupe|survey|zoom/.test(q))
    return {
      text: "In Cull, choose Compare to check photographs together. Loupe gives you one larger view. Use Survey for a group.",
      keys: keys(/compare|loupe|survey|zoom/i),
      link: page("Compare in Cull", shoot + "/cull"),
    }
  if (/shortcut|keyboard|key for/.test(q)) {
    const terms = q
      .split(/\W+/)
      .filter(
        (v) =>
          v.length > 2 && !/^(the|what|for|are|how|keyboard|shortcut|shortcuts|can|you|use|show)$/.test(v),
      )
    const rows = SHORTCUTS.filter((r) =>
      terms.some((t) => (r.action + " " + r.bound).toLowerCase().includes(t)),
    ).slice(0, 7)
    return {
      text: "Press ? outside a text field for the full shortcut guide.",
      keys: rows.length ? rows : SHORTCUTS.filter((k) => k.bound === "Anywhere").slice(0, 6),
    }
  }
  for (const [section, label, keywords] of topics) {
    if ([label.toLowerCase(), ...keywords.split(" ")].some((k) => k.length > 3 && q.includes(k)))
      return {
        text: label + " is in Settings → " + section + ".",
        link: ["Open " + section, "/settings?section=" + section],
      }
  }
  if (/help|what can|how do i start/.test(q))
    return {
      text: "I can find photos, inspect lighting, preview an edit, build a story or prepare a card workflow. Attach a photo with +, or ask how to use a tool. Try “Find five-star portraits” or “How do I finish in Lightroom?”",
    }
}
