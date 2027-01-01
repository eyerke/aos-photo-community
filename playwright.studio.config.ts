import { defineConfig } from "@playwright/test"

if (!process.env.AOS_UI_PORT || process.env.AOS_STUDIO_TEST !== "1") {
  throw new Error("Run engine/.venv/bin/python scripts/verify-studio.py for an isolated catalog")
}
const baseURL = "http://127.0.0.1:" + process.env.AOS_UI_PORT

export default defineConfig({
  testDir: "./tests/e2e",
  testMatch: process.env.AOS_STUDIO_DARKROOM === "1" ? ["darkroom.spec.ts", "pixel-perfect.spec.ts"]
    : process.env.AOS_STUDIO_WELCOME === "1" ? ["welcome.spec.ts"] : process.env.AOS_STUDIO_LIBRARY === "1"
    ? ["assistant.spec.ts", "shoot-workflow.spec.ts", "adjustments.spec.ts", "burst.spec.ts", "compare.spec.ts", "appearance.spec.ts", "finder.spec.ts", "library.spec.ts", "lighting.spec.ts", "inspection.spec.ts", "review.spec.ts", "shortlist-incoming.spec.ts"]
    : ["first-edit.spec.ts", "portraits.spec.ts", "byok.spec.ts", "ballot.spec.ts", "appearance.spec.ts", "group-repair.spec.ts", "backup.spec.ts", "delivery.spec.ts", "folders.spec.ts", "import-preview.spec.ts", "keyboard.spec.ts", "shoots.spec.ts", "shortlist.spec.ts", "sidecars.spec.ts"],
  outputDir: "./test-results/studio",
  workers: 1,
  timeout: 150_000,
  expect: { timeout: 20_000 },
  webServer: { command: process.env.AOS_STUDIO_UI
    ? 'cd ui && node_modules/.bin/vite preview --outDir "$AOS_STUDIO_UI"'
    : "npm run dev --prefix ui", url: baseURL, reuseExistingServer: false },
  use: { baseURL, screenshot: "only-on-failure" },
  projects: [
    { name: "chromium", use: { browserName: "chromium", viewport: { width: 1440, height: 900 } } },
    { name: "webkit", use: { browserName: "webkit", viewport: { width: 1280, height: 760 } } },
  ],
})
