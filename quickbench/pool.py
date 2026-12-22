"""Pool several result files of one model (different seeds) into a single ordinary run (stdlib only).

The pooled run has the same shape as a result file: {"meta", "summary", "items"}. Item ids become "seed/id" and every
item gets its "seed", so the stats and the reports need no special case besides meta["pool"] (one entry per run).
"""
import json
import os
import re

from .stats import margin, overall, summarize, task_set

SEP = " / "


def _join(vals):
    seen = []
    for v in vals:
        t = "–" if v is None else str(v)
        if t not in seen:
            seen.append(t)
    return SEP.join(seen)


def _merge(metas):
    """Field by field: equal values stay, dicts are merged recursively, different values are joined as text."""
    out = {}
    for k in dict.fromkeys(k for m in metas for k in m):
        vals = [m.get(k) for m in metas]
        if all(v == vals[0] for v in vals):
            out[k] = vals[0]
        elif all(isinstance(v, dict) for v in vals):
            out[k] = _merge(vals)
        else:
            out[k] = _join(vals)
    return out


def derive_name(names, seeds):
    if len(names) == 1:
        return names[0]
    # drop each run's own seed suffix ("m-s11" -> "m"), then keep what the names have in common
    base = os.path.commonprefix([re.sub(rf"[-_. ]+(s|seed)?[-_. ]*{s}$", "", n) for n, s in zip(names, seeds)])
    return base.rstrip("-_. ") or names[0]


def _wall(run):
    return (run.get("meta") or {}).get("wall_s") or (run.get("summary") or {}).get("wall_s") or 0


def pool(runs, name=None):
    metas = [r.get("meta") or {} for r in runs]
    profiles = list(dict.fromkeys(task_set(m) for m in metas))
    if len(profiles) > 1:
        raise ValueError(f"cannot pool runs of different profiles: {', '.join(str(p) for p in profiles)}")
    seen = {}
    for m in metas:
        if m.get("seed") in seen:
            raise ValueError(f"cannot pool: seed {m.get('seed')} appears twice ({seen[m.get('seed')]} and {m.get('name')})")
        seen[m.get("seed")] = m.get("name")
    items = [dict(it, id=f"{m.get('seed')}/{it['id']}", seed=m.get("seed")) for r, m in zip(runs, metas)
             for it in r.get("items") or []]
    wall = sum(_wall(r) for r in runs)
    meta = _merge(metas)
    dates = sorted({m["date"] for m in metas if m.get("date")})
    notes = list(dict.fromkeys(m["notes"] for m in metas if m.get("notes")))
    meta.update(
        name=name or derive_name([m.get("name") or "" for m in metas], [m.get("seed") for m in metas]),
        seed=", ".join(str(m.get("seed")) for m in metas),
        date=(dates[0] if len(dates) == 1 else f"{dates[0]} – {dates[-1]}") if dates else None,
        wall_s=round(wall, 1), notes=" | ".join(notes),
        pool=[{"seed": m.get("seed"), "name": m.get("name"), "date": m.get("date"),
               "score": (r.get("summary") or {}).get("overall_score"), "margin": margin(r)}
              for r, m in zip(runs, metas)])
    summary = summarize(items, wall)
    # the exact score, the one compare_pair works with; a single run keeps the score it was reported with
    exact = overall(items) if len(runs) > 1 else (runs[0].get("summary") or {}).get("overall_score")
    if exact is not None:
        summary["overall_score"] = round(exact, 1)
    return {"meta": meta, "summary": summary, "items": items}


def add_run_args(ap):
    ap.add_argument("runs", nargs="*", help="result .json files, one run each")
    ap.add_argument("--pool", action="append", nargs="+", default=[], metavar=("[NAME] FILE", "FILE"),
                    help="pool result files of one model (different seeds) into one run, optionally named; "
                         "repeatable, e.g. --pool qwen4 a-s11.json a-s12.json --pool b-s11.json b-s12.json "
                         "(put it after the plain files)")


def _read(ap, path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        ap.error(f"cannot read {path}: {e}")


def load_runs(ap, a):
    """Runs to report on: the files as they are, or with --pool every file/group as one pooled run."""
    if not a.runs and not a.pool:
        ap.error("no result files given")
    if not a.pool:
        return [_read(ap, p) for p in a.runs]
    out = []
    for p in a.runs:          # plain files become pools of one so that ids and seeds line up with the groups
        out.append(_pool(ap, [_read(ap, p)]))
    for g in a.pool:
        name = None if g[0].lower().endswith(".json") else g[0]
        files = g if name is None else g[1:]
        if not files:
            ap.error(f"--pool group '{name}' has no files")
        out.append(_pool(ap, [_read(ap, p) for p in files], name))
    return out


def _pool(ap, runs, name=None):
    try:
        return pool(runs, name)
    except ValueError as e:
        ap.error(str(e))
