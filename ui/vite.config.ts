import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// Browser dev adapter. The Vite server attaches the engine token so the
// page itself never sees it. Tauri on macOS talks to the sidecar directly;
// see docs/MACOS.md.
const token = process.env.AOS_ENGINE_TOKEN || "aos-dev-token"
const engine = process.env.AOS_ENGINE_ORIGIN || "http://127.0.0.1:18921"

const proxy = {
  "/engine": {
    target: engine,
    changeOrigin: true,
    rewrite: (path: string) => path.replace(/^\/engine/, ""),
    headers: { Authorization: `Bearer ${token}` },
  },
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: Number(process.env.AOS_UI_PORT || 43123),
    strictPort: true,
    proxy,
  },
  preview: {
    host: "127.0.0.1",
    port: Number(process.env.AOS_UI_PORT || 43123),
    strictPort: true,
    proxy,
  },
})
