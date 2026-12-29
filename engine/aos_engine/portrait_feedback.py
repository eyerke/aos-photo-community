"""Explicit approvals and reversible suggestions, outside the editing path."""
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
from statistics import median

from .learning import LIMITS
from .portrait_benchmark import digest, validate_split
from .xmp import read_lightroom_sidecar


def _cell(value):
    # Prevent a filename from becoming a spreadsheet formula.
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value


def make_sheet(folder, profile, records):
    """Keep the editable vote sheet separate from immutable measurements."""
    folder = Path(folder)
    validate_split([r['raw'] for r in records], [], [])
    if len({r['name'].casefold() for r in records}) != len(records):
        raise ValueError("Duplicate filenames")
    for r in records:
        name = Path(r['name'])
        if name.name != r['name'] or name.suffix.lower() != '.arw':
            raise ValueError("Expected a Sony RAW filename")
        side = folder/'XMP'/name.with_suffix('.xmp')
        if side.is_symlink() or digest(side) != r['xmp']:
            raise ValueError("Sidecar changed")
    manifest = dict(version=1, profile=digest(profile), records=records)
    with (folder/'Review.json').open('x') as stream:
        json.dump(manifest, stream, allow_nan=False)
    with (folder/'Review.csv').open('x', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['Photo', 'Decision', 'Priority', 'Confidence', 'Reason', 'Sequence',
                         'Exposure EV', 'Temperature K', 'Scene', 'ID'])
        for r in records:
            writer.writerow([_cell(r['name']), '', r['priority'], r['confidence'],
                             ' / '.join(r['reasons']), _cell(' / '.join(r['peers'])),
                             r['exposure'], r['temperature'], r['scene'], r['raw']])
    return manifest


def decisions(folder, corrected=None, sheet=None):
    """Keep, Adjust or Skip. Exclude blank decisions, unapproved and unchanged files."""
    folder = Path(folder)
    review = json.loads((folder/'Review.json').read_text())
    rows = review['records']
    validate_split([r['raw'] for r in rows], [], [])
    index = {r['raw']: r for r in rows}
    seen, votes = set(), []
    with Path(sheet or folder/'Review.csv').open(newline='', encoding='utf-8-sig') as stream:
        for line in csv.DictReader(stream):
            key = line.get('ID')
            if key not in index or key in seen or 'Decision' not in line:
                raise ValueError("Unrecognized or repeated review row")
            seen.add(key)
            row = index[key]
            if line.get('Photo') != _cell(row['name']):
                raise ValueError("Photo and review ID disagree")
            vote = (line['Decision'] or '').strip().lower()
            if not vote:
                continue
            if vote not in {'keep', 'adjust', 'skip'}:
                raise ValueError("Choose Keep, Adjust or Skip")
            name = Path(row['name']).with_suffix('.xmp')
            base = folder/'XMP'/name
            if name.name != str(name) or base.is_symlink() or digest(base) != row['xmp']:
                raise ValueError("Original prediction changed")
            delta = {}
            if vote == 'adjust' and corrected is not None:
                path = Path(corrected)/name
                if path.is_symlink() or path.resolve() == base.resolve():
                    raise ValueError("Supply separate corrected sidecars")
                if path.is_file():
                    old, new = [read_lightroom_sidecar(p, include_detail=True)
                                for p in (base, path)]
                    if not new or not new.get('sliders'):
                        raise ValueError("No develop settings in correction")
                    for k in LIMITS.keys() & new['sliders'].keys() & old['sliders'].keys():
                        value = new['sliders'][k]-old['sliders'][k]
                        if not math.isfinite(value):
                            raise ValueError("Invalid correction")
                        if abs(value) > .0001:
                            delta[k] = round(value, 4)
            votes.append(dict(raw=key, camera=row['camera'], scene=row['scene'],
                              vote=vote, delta=delta, profile=review['profile']))
    if seen != index.keys():
        raise ValueError("Review sheet incomplete. Leave undecided rows blank")
    return votes


def learn(votes):
    """Batch suggestions only. Re-import replaces an earlier decision on the same RAW."""
    latest = {(v['profile'], v['raw']): v for v in votes}
    counts = Counter(v['vote'] for v in latest.values())
    groups = defaultdict(list)
    for v in latest.values():
        if v['vote'] == 'keep' or v['delta']:
            groups[v['profile'], v['camera'], v['scene']].append(v)
    suggestions = []
    for (profile, camera, scene), group in sorted(groups.items()):
        if len(group) < 5:
            continue
        for k, limit in LIMITS.items():
            values = [v['delta'].get(k, 0.) for v in group]
            center = median(values)
            same = sum(x*center > 0 for x in values)
            if same < max(4, .75*len(values)):
                continue
            # Isolated or opposing corrections are never turned into a preference.
            step = min(limit, max(-limit, center)) * len(values)/(len(values)+5)
            suggestions.append(dict(profile=profile, camera=camera, scene=scene, slider=k,
                                    observations=len(values), agreeing=same, delta=round(step, 4)))
    judged = counts['keep']+counts['adjust']
    return dict(reviewed=len(latest), kept=counts['keep'], adjusted=counts['adjust'],
                skipped=counts['skip'], untouched_fraction=counts['keep']/judged if judged else None,
                suggestions=suggestions)
