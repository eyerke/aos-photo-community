#!/usr/bin/env python3
"""Fit per-camera base render (baseline EV + monotonic tone curve + optional 3x3) from
linear rawpy decode to Sony's embedded preview JPEG. Standalone record of the fit
that produced engine/aos_engine/basecurves. Not part of the runtime.
Do not point DIRS at private client raws."""
import glob, hashlib, io, json, os, sys
import numpy as np, rawpy
from PIL import Image, ImageDraw, ImageFont
from concurrent.futures import ProcessPoolExecutor
OUT = os.path.dirname(os.path.abspath(__file__))
REC = os.environ.get("AOS_BASECURVE_RECEIPTS") or os.path.join(OUT, "basecurve-receipts")
DIRS = [item for item in (os.environ.get("AOS_BASECURVE_DIRS") or "").split(os.pathsep) if item]
FIT = 384  # fitting resolution (long side)
NB = 256   # LUT size over log2 domain

def srgb_enc(x):
    x = np.clip(x, 0, 1); return np.where(x <= 0.0031308, 12.92*x, 1.055*np.power(x, 1/2.4)-0.055)
def srgb_dec(v):
    v = np.clip(v, 0, 1); return np.where(v <= 0.04045, v/12.92, ((v+0.055)/1.055)**2.4)
def lab(rgb_enc):
    l = srgb_dec(rgb_enc)
    M = np.array([[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]])
    xyz = l @ M.T / np.array([.95047, 1, 1.08883])
    f = np.where(xyz > 216/24389, np.cbrt(xyz), (24389/27*xyz+16)/116)
    return np.stack([116*f[..., 1]-16, 500*(f[..., 0]-f[..., 1]), 200*(f[..., 1]-f[..., 2])], -1)

def decode(path, half=True):
    with rawpy.imread(path) as r:
        cam = r.camera_model if hasattr(r, "camera_model") else None
        flip = int(r.sizes.flip)
        lin = r.postprocess(use_camera_wb=True, user_sat=15360, user_black=512, gamma=(1, 1),
                            no_auto_bright=True, output_bps=16, output_color=rawpy.ColorSpace.sRGB,
                            half_size=half, user_flip=0, demosaic_algorithm=rawpy.DemosaicAlgorithm.LINEAR)
        th = r.extract_thumb()
    jpg = Image.open(io.BytesIO(th.data)).convert("RGB")
    return lin.astype(np.float32)/65535, jpg, flip

def camera_of(path):
    import subprocess
    try:
        o = subprocess.run(["exiftool", "-s3", "-Model", path], capture_output=True, text=True).stdout.strip()
        if o: return o
    except FileNotFoundError: pass
    with rawpy.imread(path) as r:  # fallback: sensor size
        return {6048: "ILCE-7M3", 8000: "ILCE-7RM2"}.get(r.sizes.raw_width, f"w{r.sizes.raw_width}")

def resize(a, size):
    return np.stack([np.asarray(Image.fromarray(a[..., c]).resize(size, Image.BOX)) for c in range(3)], -1)

def load_small(path):
    lin, jpg, _ = decode(path)
    h, w = lin.shape[:2]; s = FIT/max(h, w); size = (round(w*s), round(h*s))
    j = np.asarray(jpg, np.float32)/255
    if (j.shape[0] > j.shape[1]) != (h > w): j = np.rot90(j)  # safety
    return path, camera_of(path), resize(lin, size), resize(j, size)

# ---- model: out = curve(M @ (2^ev * lin)), curve shared on R,G,B, LUT in log2 domain
XS = np.linspace(-14, 0.5, NB)
def apply_curve(x, lut):
    lx = np.log2(np.maximum(x, 2**-14)); return np.interp(lx, XS, lut)
def render(lin, m):
    x = lin*2**m["baseline_ev"]
    if m.get("ccm") is not None: x = np.maximum(x @ np.array(m["ccm"]).T, 0)
    return np.clip(apply_curve(x, np.array(m["lut"])), 0, 1)

def mask(lin, j):
    return (lin.max(-1) < 0.97) & (j.max(-1) < 0.985) & (j.min(-1) > 0.015)

def fit_curve(x, y):
    lx = np.log2(np.maximum(x, 2**-14)); idx = np.clip(np.searchsorted(XS, lx), 0, NB-1)
    lut = np.full(NB, np.nan)
    for b in range(NB):
        sel = y[idx == b]
        if sel.size >= 30: lut[b] = np.median(sel)
    ok = ~np.isnan(lut); lut = np.interp(XS, XS[ok], lut[ok])
    lut[XS > XS[ok].max()] = np.interp(XS[XS > XS[ok].max()], [XS[ok].max(), 0], [lut[ok][-1], 1.0])
    from scipy.ndimage import uniform_filter1d
    lut = uniform_filter1d(lut, 7); lut = np.maximum.accumulate(lut); lut[0] = 0  # monotonic
    return np.clip(lut, 0, 1)

def inv_curve(y, lut):
    u, i = np.unique(lut, return_index=True); return 2**np.interp(y, u, XS[i])

def fit(items, use_ccm):
    L = np.concatenate([i[2][mask(i[2], i[3])] for i in items]); J = np.concatenate([i[3][mask(i[2], i[3])] for i in items])
    rng = np.random.default_rng(0); sel = rng.choice(len(L), min(len(L), 400000), replace=False); L, J = L[sel], J[sel]
    # baseline EV: midtone exposure ratio vs JPEG decoded linear
    yl = L @ [.2126, .7152, .0722]; yj = srgb_dec(J) @ [.2126, .7152, .0722]
    mid = (yj > .05) & (yj < .4) & (yl > 1e-4)
    ev = float(np.median(np.log2(yj[mid]/yl[mid])))
    m = {"baseline_ev": ev, "ccm": None}
    X = L*2**ev
    lut = fit_curve(X.ravel(), J.ravel())
    if use_ccm:
        for _ in range(3):
            T = inv_curve(J, lut)
            M = np.linalg.lstsq(X, T, rcond=None)[0].T
            M = M/ (M.sum(1, keepdims=True).mean())  # keep neutral scale ~1
            Xm = np.maximum(X @ M.T, 0); lut = fit_curve(Xm.ravel(), J.ravel())
        m["ccm"] = M.tolist()
    m["lut"] = lut.tolist(); return m

def baseline_render(lin):  # current engine-ish: no lift, pure sRGB encode of linear
    return srgb_enc(lin)

def metrics(items, fn):
    de, rgb, ml, mj = [], [], [], []
    for _, _, lin, j in items:
        o = fn(lin); k = mask(lin, j)
        de.append(np.linalg.norm(lab(o)[k]-lab(j)[k], axis=-1).mean()); rgb.append(np.abs(o[k]-j[k]).mean()*255)
        ml.append(np.median(o @ [.299, .587, .114])*255); mj.append(np.median(j @ [.299, .587, .114])*255)
    return {"mean_dE76": round(float(np.mean(de)), 2), "mean_abs_rgb_err_0_255": round(float(np.mean(rgb)), 2),
            "median_luma_render": round(float(np.median(ml)), 1), "median_luma_sony_jpeg": round(float(np.median(mj)), 1)}

def receipt(path, m, tag):
    lin, jpg, flip = decode(path, half=False)
    o = (render(lin, m)*255+.5).astype(np.uint8); im = Image.fromarray(o)
    rot = {3: Image.ROTATE_180, 5: Image.ROTATE_90, 6: Image.ROTATE_270}.get(flip)
    if rot is not None: im = im.transpose(rot); jpg = jpg.transpose(rot) if jpg.size != im.size and (jpg.size[0] > jpg.size[1]) != (im.size[0] > im.size[1]) else jpg
    def fit1500(i): s = 1500/max(i.size); return i.resize((round(i.size[0]*s), round(i.size[1]*s)), Image.LANCZOS)
    a, b = fit1500(im), fit1500(jpg).resize(fit1500(im).size, Image.LANCZOS)
    H = 60; c = Image.new("RGB", (a.width*2+20, a.height+H), "white"); c.paste(a, (0, H)); c.paste(b, (a.width+20, H))
    d = ImageDraw.Draw(c)
    try: f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
    except OSError: f = ImageFont.load_default()
    d.text((10, 14), f"AOS fitted base render ({tag})", fill="black", font=f)
    d.text((a.width+30, 14), "Sony embedded JPEG", fill="black", font=f)
    out = os.path.join(REC, os.path.splitext(os.path.basename(path))[0]+"_fitted_vs_sony.jpg")
    c.save(out, quality=92); return out

def main():
    os.makedirs(REC, exist_ok=True)
    files, seen = [], set()
    for d in DIRS:
        for p in sorted(glob.glob(d+"/**/*.[aA][rR][wW]", recursive=True)):
            h = hashlib.md5(open(p, "rb").read(1 << 20)).hexdigest()
            if h not in seen: seen.add(h); files.append(p)
    print(len(files), "unique ARWs", flush=True)
    with ProcessPoolExecutor(6) as ex: items = list(ex.map(load_small, files))
    cams = sorted({i[1] for i in items}); report = {"n_files": len(files), "cameras": {}}
    for cam in cams:
        its = [i for i in items if i[1] == cam]
        test = its[::5] if len(its) >= 5 else its[-1:]; train = [i for i in its if i not in test] or its
        m_curve = fit(train, False); m_ccm = fit(train, True)
        r = {"n_train": len(train), "n_heldout": len(test), "heldout_metrics": {
            "before_linear_srgb_no_lift": metrics(test, baseline_render),
            "after_ev_plus_curve": metrics(test, lambda x: render(x, m_curve)),
            "after_ev_curve_ccm": metrics(test, lambda x: render(x, m_ccm))}}
        use = m_ccm if r["heldout_metrics"]["after_ev_curve_ccm"]["mean_dE76"] < r["heldout_metrics"]["after_ev_plus_curve"]["mean_dE76"] - 0.5 else m_curve
        r["chosen"] = "ev+curve+ccm" if use is m_ccm else "ev+curve"
        r["baseline_ev"] = round(use["baseline_ev"], 3)
        model = dict(use, camera=cam, lut_x_log2_linear=XS.tolist(), decode=dict(use_camera_wb=True, user_sat=15360, user_black=512,
                     gamma=[1, 1], no_auto_bright=True, output_color="sRGB", demosaic="LINEAR"),
                     note="out_srgb_encoded = interp(log2(max(ccm@(lin*2^baseline_ev),2^-14)), lut_x_log2_linear, lut)")
        fp = os.path.join(OUT, f"basecurve_{cam}.json"); json.dump(model, open(fp, "w"), indent=1)
        # also a 4096-entry linear->sRGB LUT CSV
        x = np.linspace(0, 1, 4096); np.savetxt(os.path.join(OUT, f"basecurve_{cam}_lut4096.csv"),
                     np.c_[x, apply_curve(x, np.array(use["lut"]))], delimiter=",", header="linear_in,srgb_out", fmt="%.6f")
        r["curve_file"] = fp; report["cameras"][cam] = r; report["cameras"][cam]["_model"] = use
        print(cam, json.dumps({k: v for k, v in r.items() if k != "_model"}, indent=1), flush=True)
    # receipts
    picks = [p for p in files if p.endswith("a7iii-dsc0009.ARW")] + [p for p in files if "a7rii" in p.lower()][:1]
    others = [p for p in files if "sample_wedding" in p or "sample_portrait" in p]; picks += others[len(others)//3:len(others)//3+1]
    rec = []
    for p in picks:
        cam = next(i[1] for i in items if i[0] == p); rec.append(receipt(p, report["cameras"][cam]["_model"], cam))
    for c in report["cameras"].values(): c.pop("_model")
    report["receipts"] = rec; json.dump(report, open(os.path.join(OUT, "report.json"), "w"), indent=1); print(json.dumps(rec, indent=1))

if __name__ == "__main__": main()
