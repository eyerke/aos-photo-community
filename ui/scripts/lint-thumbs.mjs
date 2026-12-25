import { fileURLToPath } from "node:url"
import { readdir, readFile } from "node:fs/promises"
import { join } from "node:path"

const root = fileURLToPath(new URL("../src", import.meta.url))

async function files(dir) {
  const found = []
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) found.push(...(await files(path)))
    else if (/\.(tsx|css)$/.test(entry.name)) found.push(path)
  }
  return found
}

const hits = []
for (const path of await files(root)) {
  const text = await readFile(path, "utf8")
  if (text.includes("object-cover") || text.includes("object-fill") || text.includes("objectFit: \"fill\"") || text.includes("object-fit: fill") || text.includes("object-fit:fill")) {
    hits.push(path)
  }
}

if (hits.length) {
  console.error("Photo frames must letterbox with object-fit: contain. object-cover crops. object-fill stretches.")
  for (const path of hits) console.error(path)
  process.exit(1)
}

console.log("thumbnail fit: no object-cover or object-fill in ui/src")
