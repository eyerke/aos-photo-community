"""Exercise the production GPU renderer inside macOS WebKit with synthetic pixels.

Run with python3 scripts/verify-mac-gpu.py after installing the UI dependencies.
No library, photo files, network or running engine required.
"""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"

SWIFT = """
import Cocoa
import WebKit

class Result: NSObject, WKScriptMessageHandler {
    func userContentController(_ controller: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        print(message.body)
        exit(message.body as? String == "passed" ? 0 : 1)
    }
}
let app = NSApplication.shared
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
config.userContentController.add(Result(), name: "result")
let view = WKWebView(frame: NSRect(x:0,y:0,width:800,height:480), configuration:config)
let window = NSWindow(contentRect:view.frame,styleMask:[.titled],backing:.buffered,defer:false)
window.title = "Studio Y GPU regression test"
window.contentView = view
window.orderBack(nil)
let url = URL(fileURLWithPath: CommandLine.arguments[1])
view.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
DispatchQueue.main.asyncAfter(deadline:.now()+30) { exit(2) }
app.run()
"""

CHECK = """
const result = text => window.webkit.messageHandlers.result.postMessage(text)
async function image(whiteWidth, fill = "#565860") {
  const source = document.createElement("canvas")
  source.width = 512
  source.height = 256
  const ctx = source.getContext("2d")
  ctx.fillStyle = fill
  ctx.fillRect(0,0,512,256)
  ctx.fillStyle = "white"
  ctx.fillRect(0,0,whiteWidth,256)
  const img = new Image()
  img.src = source.toDataURL()
  document.body.appendChild(img)
  await img.decode()
  return img
}
async function run() {
  const bright = await image(200), dark = await image(0), nearBlack = await image(0, "#020304")
  const output = document.createElement("canvas")
  const renderer = createRenderer(output)
  if (!renderer) throw Error("WebGL2 unavailable")
  const gl = output.getContext("webgl2")
  function sample(img, camera, value, control="Shadows2012") {
    const fit = correction(camera,control,35,value)
    if (!fit || !renderer.draw(img,{tables:[],weight:0,correction:fit})) throw Error("No draw")
    const pixel = new Uint8Array(4)
    gl.readPixels(380,128,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel)
    if (!pixel[3] || !pixel[0]) throw Error("Empty result")
    return pixel.join(",")
  }
  for (const camera of ["ILCE-7M3","ILCE-7RM2"]) {
    for (const value of [3,67]) {
      const expected = sample(bright,camera,value)
      if (sample(nearBlack,camera,value,"Highlights2012") !== "2,3,4,255") throw Error("Near-black highlights changed")
      if (sample(nearBlack,camera,value) !== "2,3,4,255") throw Error("Tint added to a near-black draft")
      if (expected === sample(dark,camera,value)) throw Error("Scene change ignored")
      // Reproduce the WebKit failure where a second 2D canvas sees no pixels.
      const original = CanvasRenderingContext2D.prototype.drawImage
      CanvasRenderingContext2D.prototype.drawImage = () => {}
      try {
        if (sample(bright,camera,value) !== expected) throw Error("Transparent sample changed output")
      } finally {
        CanvasRenderingContext2D.prototype.drawImage = original
      }
    }
  }
  renderer.release()
}
run().then(()=>result("passed"), e=>result(String(e)))
"""


def main():
    with TemporaryDirectory(prefix="studio-gpu-") as folder:
        root = Path(folder)
        src = json.dumps(str(UI / "src/edit/gpuPreview.ts"))
        (root / "entry.ts").write_text("import {createRenderer, correction} from " + src + "\n" + CHECK)
        (root / "test.swift").write_text(SWIFT)
        (root / "index.html").write_text('<!doctype html><body><script src="check.js"></script></body>')
        build = """
          import {build} from 'vite'
          const root = process.argv[1]
          await build({configFile:false, publicDir:false, logLevel:'error',
            build:{outDir:root,emptyOutDir:false,lib:{entry:root+'/entry.ts',
              name:'Check',formats:['iife'],fileName:()=>'check.js'}}})
        """
        subprocess.run(["node", "--input-type=module", "-e", build, folder], cwd=UI, check=True)
        subprocess.run(["swiftc", root / "test.swift", "-o", root / "test"], check=True)
        subprocess.run([root / "test", root / "index.html"], check=True, timeout=45)


if __name__ == "__main__":
    main()
