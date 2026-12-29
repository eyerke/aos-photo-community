"""Meter subject and environment separately before committing the portrait edit."""
import numpy as np
from .subject_finish import _regions, LUMA


def meter(image, boxes, person, frame):
    """Use exposure metadata as evidence, never as an absolute light reading."""
    if (image.ndim != 3 or image.shape[-1] != 3 or person.shape != image.shape[:2]
            or not image.size or not np.isfinite(image).all() or not np.isfinite(person).all()):
        raise ValueError("Invalid portrait meter input")
    y = image @ LUMA
    high = y > .87
    sky = high[:max(1, len(y)//3)]
    background = person < .15
    foreground = person > .85
    faces = [s for _, s in _regions(image, boxes)]
    stats = np.median([s[:4] for s in faces], axis=0) if faces else np.zeros(4)
    shutter = max(1.e-6, float(frame.get('shutter') or .005))
    iso = max(1, frame.get('iso') or 100)
    aperture = max(.5, frame.get('aperture') or 2)
    ev = np.log2(100*aperture**2/iso/shutter)
    bright = (y > .64) & (y < .96)
    red, _, blue = np.moveaxis(image, -1, 0)
    white = bright & (np.abs(red-blue) < .29)
    cast = np.median((red-blue)[white]) if white.sum() > .015*y.size else 0.
    outside = y[background] if background.mean() > .08 else y
    inside = y[foreground] if foreground.mean() > .02 else y
    return dict(ev=ev, sky=sky.mean(), white=high.mean(), dark=(y < .17).mean(),
                subject=foreground.mean(), bg=np.median(outside), mid=np.median(inside),
                hi=np.percentile(inside, 90), face=stats[1], hot=stats[2], warmth=stats[3],
                cast=cast, key=frame.get('as_shot_temp') or 5500)


def _ramp(x, start, end):
    p = float(np.clip((x-start)/(end-start), 0., 1.))
    return p*p*(3-2*p)


def fit(rows):
    """Estimate separate daylight and shade corrections from personal edits.

    Values are residuals against the frozen base prediction. Sparse lighting
    regimes decline to change the exposure or white balance.
    """
    def typical(samples):
        if len(samples) < 10:
            return [0., 0.]
        shifts = np.median([[r['dE'], r['dT']] for r in samples], axis=0)
        if not np.isfinite(shifts).all():
            raise ValueError('Invalid lighting examples')
        return np.clip(shifts, [-.32, -350], [.32, 350]).round(3).tolist()
    sun = [r for r in rows if r['ev'] > 13]
    shade = [r for r in rows if r['ev'] < 13 and 0 < r['face'] < .52 and r['white'] < .28]
    return dict(sun=typical(sun), shade=typical(shade), counts=[len(sun), len(shade)])


def balance(settings, m, model):
    """Avoid lifting a whole sunlit background to expose a small shaded subject."""
    sun_ev, sun_k = model['sun']
    shade_ev, shade_k = model['shade']
    if (not np.isfinite([sun_ev, sun_k, shade_ev, shade_k]).all()
            or max(abs(sun_ev), abs(shade_ev)) > .32 or max(abs(sun_k), abs(shade_k)) > 350):
        raise ValueError('Invalid lighting fit')
    ev, temp = settings['Exposure2012'], settings['Temperature']
    day = _ramp(m['ev'], 12.6, 14.6)
    bright = _ramp(m['white'], .14, .4)
    day *= _ramp(m["subject"], .01, .065)
    strong = day * max(bright, _ramp(m["hi"], .82, .96))
    sky = day * bright * _ramp(m['sky'], .26, .72)
    face = m['face']
    # Require actual facial detail and headroom. A silhouette alone is ambiguous.
    shaded = (float(face > 0) * _ramp(.59-face, .04, .19) * (1-_ramp(m['hot'], .70, .87))
              * (1-bright) * _ramp(m['ev'], 6., 9.))
    separation = _ramp(m['bg']-face, .04, .23) * _ramp(m['subject'], .035, .2)
    shaded *= max(separation, _ramp(m['bg'], .39, .58), .25)
    recover = shaded * separation * (1-_ramp(m['hi'], .81, .94))
    excess = _ramp(ev, .25, 1.35)
    delta = strong * sun_ev + shaded * shade_ev + .23*recover - .33*sky*excess
    # A cool or neutral scene can contain warm faces. Require a daylight cue
    # before reducing global warmth. Reduce the effect at low scene EV.
    drift = _ramp(temp-m['key'], -200, 450)
    warm = _ramp(m['warmth'], .29, .42)
    correction = (sun_k*strong*(.5+.5*drift) + shade_k*shaded
                  - 260*sky*excess*drift - 300*shaded*warm*drift)
    result = dict(settings)
    result['Exposure2012'] = round(float(np.clip(ev+np.clip(delta, -.60, .4), -5, 5)), 2)
    result['Temperature'] = int(round(np.clip(temp+np.clip(correction, -620, 450), 2000, 16000)))
    if model.get("protect_extremes"):
        _extremes(result, m)
    return result


def _extremes(values, m):
    """Second pass when the global meter has left a person in deep shadow.

    Require a resolved face and separate person evidence. The high percentile
    keeps dark clothing from being mistaken for an unexposed face. Use global
    exposure only with available headroom. Retain highlight roll-off.
    """
    if m['face'] <= 0 or m['subject'] < .01:
        return
    face = _ramp(.59-m['face'], .08, .22) * (1-_ramp(m['hot'], .63, .81))
    deep = (face * _ramp(m['subject'], .035, .14) * _ramp(m['bg']-m['mid'], .17, .39)
            * (1-_ramp(m['hi'], .25, .54)) * (1-_ramp(m['white'], .12, .38))
            * _ramp(m['ev'], 7., 10.))
    # A blue sky and pale stone can fill the frame in open shade. Use only
    # the portion with a small, dim subject and cool non-clipped highlights.
    shade = (face * _ramp(-m['cast'], .03, .1) * _ramp(m['sky'], .30, .68)
             * (1-_ramp(m['hi'], .64, .81)) * (1-_ramp(m['white'], .22, .38))
             * _ramp(m['ev'], 6., 9.) * (1-_ramp(m['ev'], 12., 14.)))
    # Warm mixed room light can look dark in luma while the red channel
    # approaches clipping. Preserve the ambient color instead of neutralizing it.
    amber = ((1-_ramp(m['ev'], 5., 8.)) * _ramp(m['warmth'], .29, .44)
             * _ramp(m['hi'], .68, .85) * _ramp(m['bg'], .42, .67)
             * (1-_ramp(values['Temperature'], 3800, 4900)))
    delta = min(1.45, 1.45*deep+.38*shade) - .44*amber
    values['Exposure2012'] = round(float(np.clip(values['Exposure2012']+delta, -5., 5.)), 2)
    values['Temperature'] = int(round(np.clip(values['Temperature']+800*shade, 2000, 16000)))
    values['Highlights2012'] = int(round(np.clip(values['Highlights2012']-22*deep-12*amber, -100, 100)))
    values['Shadows2012'] = int(round(np.clip(values['Shadows2012']+24*deep, -100, 100)))
