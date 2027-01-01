"""Fit two Adobe WB controls on one RAW, then verify the actual handoff render."""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from xml.etree import ElementTree as ET

import numpy as np

from . import studio_camera_raw as adobe
from . import studio_color_proof as color
from . import studio_detail, studio_face_light, studio_proofs, xmp
from . import studio_transfer_faces as portraits
from . import studio_transfer_light as light

NO_SIGNAL = "The color response was too uncertain to suggest a new setting."
NO_GAIN = "No safer, closer setting passed the comparison."


def digest(data):
    return hashlib.sha256(data.encode()).digest()


def eligible(reading):
    return (
        reading["reason"] in ("similar", "closer", "farther", "clipping", "face")
        and bool(reading.get("currentCast"))
        and reading["currentGap"] >= 8
        and (reading["reason"] != "closer" or reading["cameraGap"] >= 8)
    )


def _offsets(native, pair):
    if pair[0].size != pair[1].size:
        raise adobe.NoMatch(NO_SIGNAL)
    if abs(native.width / native.height / (pair[0].width / pair[0].height) - 1) > 0.015:
        trimmed = color._common_frame(native, pair[0], [])
        if not trimmed:
            raise adobe.NoMatch(NO_SIGNAL)
        native = trimmed[0]
    size = tuple(max(1, round(256 * d / max(native.size))) for d in native.size)
    planes = [color._lab(im.resize(size)) for im in [native, *pair]]
    use = np.logical_and.reduce([(p[:, :, 0] > 12) & (p[:, :, 0] < 92) for p in planes])
    if use.mean() < 0.25:
        raise adobe.NoMatch(NO_SIGNAL)
    return [np.median((p - planes[0])[use, 1:], axis=0) for p in planes[1:]]


def _step(start, probes, dm, dt):
    # Local Jacobian. Kelvin and tint can both move BOTH axes. Don't
    # extrapolate from a flat or nearly collinear response.
    matrix = np.stack([(probes[0] - start) / dm, (probes[1] - start) / dt], axis=1)
    if (
        not np.isfinite(matrix).all()
        or not np.isfinite(start).all()
        or np.min(np.linalg.norm(matrix * [dm, dt], axis=0)) < 1
        or np.linalg.cond(matrix) > 12
    ):
        raise adobe.NoMatch(NO_SIGNAL)
    delta = np.linalg.solve(matrix, -start)
    return delta * min(1, 100 / max(1, abs(delta[0])), 30 / max(1, abs(delta[1])))


def _backoff(report):
    """Give the tightest measured channel some headroom on the next render."""
    growth = max(
        (
            (risk["after"] - risk["before"])
            / (
                studio_proofs.RGB_GROWTH
                if risk["channel"] == "RGB"
                else studio_proofs.CHANNEL_GROWTH
            )
            for risk in report.get("risks", ())
        ),
        default=0,
    )
    if growth > 0:
        return min(0.60, max(0.24, 0.85 * 0.78 / growth))
    return 0.40 if report["reason"] in ("face", "mixed") else 0.60


def _follow_up(start, measured, probes, dm, dt, applied):
    """Use the measured joint response to update the two single-axis probes.

    This only proposes another trial. A weak response, opposing movement,
    or unstable inverse is not a reason to increase a correction.
    """
    response = measured - start
    if (
        not np.isfinite(response).all()
        or np.linalg.norm(response) < 3
        or np.linalg.norm(measured) >= np.linalg.norm(start)
    ):
        return None
    scale = np.array([70.0, 14.0])
    jac = (
        np.stack([(v - start) / step for v, step in zip(probes, (dm, dt))], axis=1)
        * scale
    )
    delta = np.asarray(applied) / scale
    length = delta @ delta
    if length < 0.01:
        return None
    # Rank-one secant update on the measured direction. Retain the probe
    # estimate perpendicular to the step and damp the correction near zero.
    jac += np.outer(response - jac @ delta, delta) / length
    if not np.isfinite(jac).all() or np.linalg.cond(jac) > 20:
        return None
    step = np.linalg.solve(jac.T @ jac + 4 * np.eye(2), -jac.T @ measured)
    if not np.isfinite(step).all():
        return None
    limit = np.array([130.0, 30.0])
    return np.clip(applied + scale * np.clip(step * 0.9, -1, 1), -limit, limit)


def _light_pressure(native, pair, faces, report):
    """Worst fraction of the brightness/detail budget spent on any one face or globally."""
    pressure = max(
        0, (report["cameraLight"]["gap"] - report["currentLight"]["gap"]) / 3
    )
    if report["trimmed"]:
        trimmed = color._common_frame(native, pair[0], faces)
        if not trimmed:
            return float("inf")
        native, faces = trimmed
    for area in faces:
        try:
            target, old, new = (
                studio_face_light.read(i, area) for i in (native, *pair)
            )
        except ValueError:
            return float("inf")
        for k, tolerance in (("median", 3), ("low", 6), ("high", 6)):
            growth = abs(new[k] - target[k]) - abs(old[k] - target[k])
            pressure = max(pressure, growth / tolerance)
        for k in ("dark", "bright", "red"):
            pressure = max(pressure, (new[k] - old[k]) / 0.5)
    return pressure


def _preserves_light(native, pair, faces, report):
    return _light_pressure(native, pair, faces, report) <= 1


def _recovery_curve(native, image, areas, reading):
    """Propose one bounded curve for the actual white-balanced Adobe image."""
    size = tuple(max(1, round(384 * d / max(native.size))) for d in native.size)
    source, target = (light._luma(light._rgb(im, size)) for im in (image, native))
    rows = light._faces([image, native], areas)
    curve = light._curve(source, target, rows, 1)
    shift = -reading["shift"]
    if abs(shift) < 5:
        return curve

    # When *every* measured face and the scene need light in the same
    # direction, avoid an S curve that moves their shadows the other way.
    # Bound the change by the least affected face, preserving the ends.
    sign = 1 if shift > 0 else -1
    needs = [(goal["median"] - start["median"]) * sign for start, goal in rows]
    if needs and min(needs) >= 6:
        strength = min(abs(shift) * 0.85, min(needs) * 1.5)
        # Smooth midtone shoulder with a small counterweight near the
        # bright end. The editable curve always has black and white anchors.
        weights = (0, 0.2, 0.6, 0.95, 1, 0.75, 0.2, -0.06, 0)
        return [
            sign * round(min(limit, weight * strength))
            for limit, weight in zip(light.LIMITS, weights)
        ]
    if not areas:
        return [sign * max(0, sign * delta) for delta in curve]
    return curve


def _recover_light(
    native, faces, held, base, stamp, render, measure, *, fallback, allow_shadow
):
    report, before, candidate = held
    if not light.open_packet(base):
        return None
    aligned = (
        color._common_frame(native, before, faces)
        if report["trimmed"]
        else (native, faces)
    )
    if not aligned:
        return None
    target, areas = aligned
    try:
        curve = _recovery_curve(target, before, areas, report["cameraLight"])
    except ValueError:
        return None
    if max(map(abs, curve)) < 4:
        return None
    data = {
        "wb": list(candidate),
        "curve": curve,
        "mix": None,
        "base": light._signature(base),
        "source": stamp,
    }
    if not light._valid(data):
        return None

    def verify(trial):
        result = measure(trial)
        if result.get("risks"):
            raise light._Limit(result["risks"])
        if (
            result["reason"] in ("framing", "detail", "detector")
            or result.get("trimmed") != report["trimmed"]
        ):
            raise adobe.NoMatch(NO_SIGNAL)
        if result["reason"] == "face":
            raise adobe.NoMatch(
                "The combined adjustment moved a face further from Studio’s color."
            )
        if result["reason"] != "closer":
            raise adobe.NoMatch(NO_GAIN)
        if result["cameraLight"]["gap"] >= result["currentLight"]["gap"]:
            raise adobe.NoMatch("The curve didn’t bring brightness closer to Studio.")
        if not _preserves_light(native, trial, faces, result):
            raise adobe.NoMatch(
                "The curve could change brightness or lose detail on a face."
            )
        light._judge((target, before, trial[1]), areas, None)
        return result

    # Only recheck a single shadow-channel risk. Each render must clear
    # both the original and WB-only checks. Never suppress an interruption
    # or a stale proof, even when a simpler fallback exists.
    while True:
        trial = render(base, light.packet(base, data))
        try:
            return verify(trial), trial[1], data
        except adobe.NoMatch as exc:
            if allow_shadow and isinstance(exc, light._Limit) and exc.shadow:
                data = dict(data, shadow=exc.shadow)
                allow_shadow = False
                continue
            if not fallback:
                raise
            return None


def refine(inputs, reading, original, check, *, allow_curve=False, allow_shadow=False):
    _, raw, path, stamp, base = inputs
    desc = xmp._description(ET.fromstring(base))
    k, t = (int(desc.get(xmp._q("crs", name))) for name in ("Temperature", "Tint"))
    if not color._valid_match(k, t):
        raise adobe.NoMatch(NO_SIGNAL)
    native = studio_detail.oriented(raw)
    faces = studio_face_light.regions(native)
    if faces is None or len(faces) != reading["faces"]:
        raise ValueError(color.STALE)

    def render(left, right):
        check()
        pair = adobe.render(path, stamp, left, right)
        if left == base and digest(studio_detail.photo(pair[0], 1120)) != original:
            raise ValueError(color.STALE)
        return pair

    def measure(pair):
        return color.measure(native, pair, faces, verify_level="StudioLevelV1" in base)

    reference = render(base, color.packet(base))
    if color.readings(measure(reference)) != color.readings(reading):
        raise ValueError(color.STALE)
    start, _ = _offsets(native, reference)
    mired = 1e6 / k
    dm = 30 if start[1] > 0 else -30
    dt = -12 if start[0] > 0 else 12
    if not 20 <= mired + dm <= 500:
        dm = -dm
    if abs(t + dt) > 150:
        dt = -dt
    probes = render(
        color.packet(base, (round(1e6 / (mired + dm)), t)),
        color.packet(base, (k, t + dt)),
    )
    if probes[0].size != reference[0].size:
        raise adobe.NoMatch(NO_SIGNAL)
    offsets = _offsets(native, probes)
    step = _step(start, offsets, dm, dt)
    proposed = step * 0.85
    failed = "uncertain"
    best = None
    held = None
    previous = None

    def beats_alternatives(image):
        # Recompute each comparison on common pixels. Never displace an
        # already available alternative based only on a global score.
        alternatives = [reference[1]] if reading["reason"] == "closer" else []
        if best:
            alternatives.append(best[1])
        for before in alternatives:
            pair = (before, image)
            relative = measure(pair)
            if relative["reason"] != "closer" or not _preserves_light(
                native, pair, faces, relative
            ):
                return False
        return True

    for attempt in range(2):
        candidate = (
            round(1e6 / max(20, min(500, mired + proposed[0]))),
            round(max(-150, min(150, t + proposed[1]))),
        )
        if candidate == (k, t) or candidate == previous:
            break
        previous = candidate
        trial = render(base, color.packet(base, candidate))
        result = measure(trial)
        failed = result["reason"]
        if failed == "closer":
            pressure = _light_pressure(native, trial, faces, result)
            if pressure > 1:
                failed = "light"
                if not np.isfinite(pressure):
                    break
                if allow_curve and (
                    held is None or result["cameraGap"] < held[0]["cameraGap"]
                ):
                    held = result, trial[1], candidate
                # Back off less on a marginal miss. A retry still has to
                # pass exactly the same limits on its own Adobe render.
                proposed = step * min(0.60, max(0.40, 0.85 * 0.78 / pressure))
                continue
        if failed == "closer":
            if not beats_alternatives(trial[1]):
                failed = "similar"
            if failed == "closer" and result["cameraGap"] < reading["currentGap"]:
                best = result, trial[1], candidate
            if attempt or result["cameraGap"] < 12:
                break
            follow = _follow_up(
                start,
                _offsets(native, trial)[1],
                offsets,
                dm,
                dt,
                np.array([1e6 / candidate[0] - mired, candidate[1] - t]),
            )
            if follow is None:
                break
            proposed = follow
        elif failed in ("clipping", "mixed", "face"):
            proposed = step * _backoff(result)
        else:
            break
    if held and (best is None or held[0]["cameraGap"] < best[0]["cameraGap"]):
        # Additional renders only after an explicit in-app request.
        # Preserve the best verified WB fallback if this loses.
        joint = _recover_light(
            native,
            faces,
            held,
            base,
            stamp,
            render,
            measure,
            fallback=best is not None,
            allow_shadow=allow_shadow,
        )
        if joint and beats_alternatives(joint[1]):
            result, image, transfer = joint
            return dict(
                result,
                camera=studio_detail.photo(image, 1120),
                temperature=transfer["wb"][0],
                tint=transfer["wb"][1],
                curve=transfer["curve"],
                _transfer=transfer,
                _wb_hash=light._hash(studio_detail.photo(held[1], 1120)),
                **(
                    {"shadowChannel": transfer["shadow"]}
                    if "shadow" in transfer
                    else {}
                ),
            )
        if joint and best is None:
            raise adobe.NoMatch(
                "The curve didn’t improve on the camera setting without risking detail."
            )
        if best is None:
            failed = "light"
    if best:
        result, image, candidate = best
        return dict(
            result,
            camera=studio_detail.photo(image, 1120),
            temperature=candidate[0],
            tint=candidate[1],
        )
    reason = {
        "clipping": "The refined setting could lose highlight or shadow detail.",
        "face": "The refined setting moved a face further from Studio’s color.",
        "mixed": "The refined setting made some parts of the photo worse.",
        "light": "The refined setting could change brightness or lose facial detail.",
    }.get(failed, NO_GAIN)
    raise adobe.NoMatch(reason)


def _variant(wb):
    return "current" if wb == "current" else "camera" if wb == "asShot" else "refined"


class Review:
    """Per-photo, in-memory approval boundary shared by single and set reviews."""

    def __init__(self, version, stamp, base, result):
        self.version = version
        self.stamp = stamp
        self.packet = digest(base)
        self.reference = digest(result["current"])
        self.expires = time.monotonic() + 600
        self.key = secrets.token_hex(20)
        self.reading = color.readings(result)
        self.options = {}
        self.light_inputs = {}
        self.face_inputs = {}
        self.recheck = {}
        self.regions = result.pop("_regions", None)
        self.targets = {
            entry["id"]: i for i, entry in enumerate(result.get("faceTargets", []))
        }
        self.allow_faces = result.pop("allowFaces", False)
        self.allow_light = result.pop("allowLight", False)
        if self.allow_light and eligible(self.reading):
            result["canRefineLight"] = True
            result["canRefineShadows"] = True
        if self.allow_light and result["reason"] in (
            "similar",
            "farther",
            "closer",
            "clipping",
        ):
            self._light_option(result, "current", "current")
        self.lock = threading.Lock()
        if result["reason"] == "closer":
            self._offer(result, None)

    def _face_option(self, result, side, wb, reading, curve=None):
        if not self.allow_faces or not portraits.possible(reading):
            return
        label = curve.label if curve else _variant(wb)
        options = self.reading.setdefault("faceOptions", [])
        if label in options:
            return
        key = secrets.token_hex(20)
        result[side + "FaceKey"] = key
        self.face_inputs[key] = (wb, light._hash(result[side]), curve)
        options.append(label)

    def _light_option(self, result, side, wb):
        self._face_option(result, side, wb, result.get(side + "Light"))
        if self.allow_light and light.possible(
            result.get(side + "Light"), result.get(side + "Gap")
        ):
            key = secrets.token_hex(20)
            result[side + "LightKey"] = key
            self.light_inputs[key] = (wb, light._hash(result[side]))
            self.reading.setdefault("lightOptions", []).append(_variant(wb))

    def _offer(self, result, setting, *, wb_hash=None):
        if not isinstance(setting, dict):
            self._light_option(
                result, "camera", "asShot" if setting is None else list(setting)
            )
        elif wb_hash and "curve" in setting and "brushes" not in setting:
            reading = result.get("after") or result.get("cameraLight")
            if portraits.possible(reading):
                proof = portraits.CurveProof(
                    "balanced" if "after" in result else "refined",
                    setting,
                    wb_hash,
                    tuple(reading["faces"]),
                )
                self._face_option(result, "camera", setting["wb"], reading, proof)
        ticket = secrets.token_hex(20)
        self.options[ticket] = setting
        result["ticket"] = ticket

    def verify(self, changes, sid, fid):
        if time.monotonic() >= self.expires:
            raise ValueError(color.STALE)
        inputs = color._inputs(changes, sid, fid, self.version)
        if inputs[3] != self.stamp or digest(inputs[4]) != self.packet:
            raise ValueError(color.STALE)
        return inputs

    def improve(self, fid, check, *, allow_curve=False, allow_shadow=False):
        if not self.lock.acquire(blocking=False):
            raise ValueError("This photo is already being refined.")
        try:
            if (
                not eligible(self.reading)
                or "refined" in self.reading
                or (allow_curve and not self.allow_light)
                or (allow_shadow and not allow_curve)
            ):
                raise ValueError(color.STALE)
            inputs = check()
            try:
                result = refine(
                    inputs,
                    self.reading,
                    self.reference,
                    check,
                    allow_curve=allow_curve,
                    allow_shadow=allow_shadow,
                )
            except adobe.NoMatch as exc:
                check()
                self.reading["refined"] = {"available": False}
                return {"frame": fid, "unavailable": str(exc)}
            check()
            transfer = result.pop("_transfer", None)
            self._offer(
                result,
                transfer or (result["temperature"], result["tint"]),
                wb_hash=result.pop("_wb_hash", None),
            )
            self.reading["refined"] = {
                "available": True,
                "gap": result["cameraGap"],
                "light": result["cameraLight"],
                "cast": result["cameraCast"],
                "coverage": result["coverage"],
                "faces": result["faces"],
                **({"pointCurve": True} if transfer else {}),
                **({"shadowCurve": True} if "shadowChannel" in result else {}),
            }
            return dict(result, frame=fid)
        finally:
            self.lock.release()

    def match_faces(self, fid, key, check, engine, *, targets=None):
        if not self.lock.acquire(blocking=False):
            raise ValueError("This comparison is already running.")
        try:
            if not isinstance(key, str) or key not in self.face_inputs:
                raise ValueError(color.STALE)
            wb, reference, curve = self.face_inputs[key]
            selected = None
            if targets is not None:
                if (
                    key in self.recheck
                    or not isinstance(targets, list)
                    or not 1 <= len(targets) <= len(self.targets)
                    or any(
                        not isinstance(t, str) or t not in self.targets for t in targets
                    )
                    or len(set(targets)) != len(targets)
                ):
                    raise ValueError(color.STALE)
                selected = {self.targets[t] for t in targets}
            inputs = check()
            label = curve.label if curve else _variant(wb)
            frame = engine.get_frame(fid)
            crop = json.loads(engine.prediction(fid).get("crop_json") or "{}")
            try:
                previous = self.recheck.get(key)
                subset = (previous[1], previous[3]) if previous else None
                data, layout, result = portraits.solve(
                    inputs,
                    wb,
                    reference,
                    check,
                    frame,
                    crop,
                    subset,
                    curve=curve,
                    original_hash=self.reference.hex(),
                    selected=selected,
                    regions=self.regions,
                )
            except adobe.NoMatch as error:
                check()
                if previous:
                    return {"frame": fid, "unavailable": str(error)}
                self.reading.setdefault("faceTrials", {})[label] = {
                    "available": False,
                    "reason": str(error),
                }
                if selected and len(self.targets) > 1:
                    # A held subset must not prevent trying a different person.
                    return {"frame": fid, "unavailable": str(error), "retryFaces": True}
                self.reading["faceOptions"].remove(label)
                del self.face_inputs[key]
                return {"frame": fid, "unavailable": str(error)}
            check()
            self._offer(result, data)
            self.reading.setdefault("faceTrials", {})[label] = {
                "available": True,
                **({"pointCurve": True, "whiteBalance": _variant(wb)} if curve else {}),
                "before": result["before"]["faces"],
                "after": result["after"]["faces"],
                "adjusted": [i + 1 for i, v in enumerate(result["amounts"]) if v],
                "spill": result["spill"],
                "colorBefore": result["colorBefore"],
                "colorAfter": result["colorAfter"],
            }
            self.allow_faces = False
            self.reading["faceOptions"] = []
            self.face_inputs.clear()
            self.recheck.clear()
            # Each key permits one exact subset of the measured brushes.
            # Successful reproofs supersede the previous delivery ticket.
            if previous:
                del self.options[previous[0]]
            full = previous[2] if previous else tuple(result["amounts"])
            result["faceKeys"] = []
            for i, step in enumerate(full):
                other = result["amounts"].copy()
                other[i] = 0 if other[i] else step
                if not step or not any(other):
                    result["faceKeys"].append(None)
                    continue
                key = secrets.token_hex(20)
                result["faceKeys"].append(key)
                self.face_inputs[key] = (wb, reference, curve)
                self.recheck[key] = (result["ticket"], layout, full, other)
            return dict(result, frame=fid)
        finally:
            self.lock.release()

    def light_check(self):
        """Recommend a preview to test, never an approval or a fallback edit."""
        r = self.reading
        if (
            not self.light_inputs
            or time.monotonic() >= self.expires
            or r.get("lightTrials")
            or any(t["available"] for t in r.get("faceTrials", {}).values())
        ):
            return None
        # Stay with the strongest verified color option. Never silently move
        # back to a different white balance if that option cannot be checked.
        if r.get("refined", {}).get("available"):
            start, reading = "refined", r["refined"]["light"]
        elif r["reason"] == "closer":
            start, reading = "camera", r["cameraLight"]
        else:
            start, reading = "current", r["currentLight"]
        if start not in r["lightOptions"]:
            return None
        original = r["currentLight"]
        if len(reading["faces"]) != len(original.get("faces", [])):
            return None
        face = any(
            abs(after) - abs(before) > 3
            for before, after in zip(original.get("faces", []), reading["faces"])
        )
        return {
            "start": start,
            "gap": reading["gap"],
            "attention": "face"
            if face
            else "brightness"
            if reading["gap"] - original["gap"] > 3
            else "difference",
        }

    def match_light(self, fid, key, check, *, recommended=False, capture=None):
        if not self.lock.acquire(blocking=False):
            raise ValueError("This comparison is already running.")
        try:
            if not isinstance(key, str) or key not in self.light_inputs:
                raise ValueError(color.STALE)
            wb, reference = self.light_inputs[key]
            label = _variant(wb)
            if recommended and (self.light_check() or {}).get("start") != label:
                raise ValueError(color.STALE)
            inputs = check()
            try:
                data, result = light.solve(
                    inputs, wb, reference, check, original_hash=self.reference.hex(),
                    **({"capture": capture} if capture else {}),
                )
            except adobe.NoMatch as error:
                check()
                self.reading.setdefault("lightTrials", {})[label] = {
                    "available": False,
                    "reason": str(error),
                }
                self.reading["lightOptions"].remove(label)
                del self.light_inputs[key]
                return {"frame": fid, "unavailable": str(error)}
            check()
            self._offer(result, data, wb_hash=reference)
            self.reading.setdefault("lightTrials", {})[label] = {
                "available": True,
                **{
                    k: v
                    for k, v in result.items()
                    if k
                    in (
                        "before",
                        "after",
                        "colorBefore",
                        "colorAfter",
                        "hueBefore",
                        "hueAfter",
                        "coverage",
                    )
                },
            }
            if result["mix"]:
                self.reading["lightTrials"][label]["hue"] = result["mix"][0]
            self.reading["lightOptions"] = []
            self.light_inputs.clear()
            self.allow_light = False
            return dict(result, frame=fid)
        finally:
            self.lock.release()
