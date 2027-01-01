// Compile in a private workspace so overlapping runs never share stale JS.
import { spawn } from "node:child_process"
import { mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join } from "node:path"

const tests = readdirSync("src", { recursive: true }).filter((file) => file.endsWith(".test.ts")).sort()
if (!tests.length) throw Error("No UI tests found")
const compiler = createRequire(import.meta.url).resolve("typescript/bin/tsc")
const scratch = mkdtempSync(join(tmpdir(), "studio-y-tests-"))
let child
let stopped = false
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(signal, () => {
    stopped = true
    process.exitCode = 1
    child?.kill(signal)
  })
}

function run(args) {
  return new Promise((resolve, reject) => {
    child = spawn(process.execPath, args, { stdio: "inherit" })
    child.once("error", reject)
    child.once("close", (code) => {
      child = undefined
      if (code !== 0) process.exitCode = code ?? 1
      resolve()
    })
  })
}

try {
  writeFileSync(join(scratch, "package.json"), '{"type":"module"}')
  await run([
    compiler, "--ignoreConfig", "--types", "node", "--module", "nodenext", "--moduleResolution", "nodenext",
    "--target", "es2022", "--rootDir", "src", "--outDir", scratch, "--rewriteRelativeImportExtensions",
    ...tests.map((file) => join("src", file)),
  ])
  if (!stopped && !process.exitCode) {
    await run(["--test", ...tests.map((file) => join(scratch, file.replace(/\.ts$/, ".js")))])
  }
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
