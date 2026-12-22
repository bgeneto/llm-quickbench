"""Uncertainty of the overall score and paired comparison of two runs (stdlib only).

Everything is computed from run["items"], so older result files work too. The overall score is the
unweighted mean of the category means (categories made only of unsupported items are left out).
"""
import math
import random
import re
import statistics as st

Z95 = 1.96
EXACT_MAX = 16        # at most this many differing items: enumerate all sign flips
SAMPLES = 20000       # otherwise: random sign vectors
TOL = 1e-9
MIN_LIMIT = 256       # reasoning_ended: fewer reasoning tokens than this is not a limit
ALPHA = 0.05


def _by_category(items):
    cats = {}
    for it in items or []:
        if it.get("score") is None or not it.get("category"):
            continue
        cats.setdefault(it["category"], []).append(it)
    # same rule as run.summarize: a category with only unsupported items does not count
    return {c: [float(x["score"]) for x in v] for c, v in cats.items() if not all(x.get("unsupported") for x in v)}


def _var_of_mean(scores):
    n = len(scores)
    mean = sum(scores) / n
    s2 = sum((x - mean) ** 2 for x in scores) / (n - 1) if n > 1 else 0.0
    if n == 1 or s2 <= 1e-12:
        p = (sum(scores) + 1) / (n + 2)          # plus-four style: never exactly zero
        return p * (1 - p) / (n + 2)
    return s2 / n


def overall(items):
    """Overall score from unrounded category means (summarize rounds them first, which can move it by 0.1)."""
    cats = _by_category(items)
    return 100 * sum(sum(v) / len(v) for v in cats.values()) / len(cats) if cats else None


def margin(run):
    """Half-width (points) of a 95% interval of the overall score, or None without usable items."""
    cats = _by_category(run.get("items"))
    if not cats:
        return None
    var = sum(_var_of_mean(v) for v in cats.values()) / len(cats) ** 2
    return Z95 * math.sqrt(var) * 100


def seeds(run):
    """Seeds of a run: one per pooled run, else the single seed of the run."""
    meta = run.get("meta", {})
    if meta.get("pool"):
        return [p["seed"] for p in meta["pool"]]
    return [meta.get("seed")]


def task_set(meta):
    """Name of the tasks a run answered: its profile, with the `hard` runs made before its tasks changed set apart."""
    v = re.match(r"(\d+)\.(\d+)", str(meta.get("version") or ""))
    old = meta.get("profile") == "hard" and v and (int(v[1]), int(v[2])) < (0, 3)
    return "hard before 0.3.0" if old else meta.get("profile")


def _usable(run):
    # pooled ids are already "seed/id"; a plain run gets the same form so both kinds can meet
    pre = "" if run.get("meta", {}).get("pool") else f"{run.get('meta', {}).get('seed')}/"
    return {(pre + it["id"], it.get("category")): it for it in run.get("items") or []
            if it.get("score") is not None and not it.get("unsupported")}


def compare_pair(a, b):
    """Paired comparison of run a against run b (diff = a - b, in points) with a sign-flip permutation test."""
    ma, mb = a.get("meta", {}), b.get("meta", {})
    if ma.get("profile") != mb.get("profile"):
        return {"comparable": False, "reason": "different profile"}
    if task_set(ma) != task_set(mb):
        return {"comparable": False, "reason": "the hard tasks changed in 0.3.0"}
    sa, sb = seeds(a), seeds(b)
    both = [x for x in sa if x in sb]
    if not both:
        pooled = ma.get("pool") or mb.get("pool")
        return {"comparable": False, "reason": "no shared seeds" if pooled else "different seed"}
    ia, ib = _usable(a), _usable(b)
    shared = [k for k in ia if k in ib]
    if not shared:
        return {"comparable": False, "reason": "no shared items"}
    n_c = {}
    for _, cat in shared:
        n_c[cat] = n_c.get(cat, 0) + 1
    C = len(n_c)
    terms = []   # weighted paired differences of the items that differ
    for key in shared:
        d = float(ia[key]["score"]) - float(ib[key]["score"])
        if abs(d) > TOL:
            terms.append(d * 100.0 / (C * n_c[key[1]]))
    total = sum(terms)
    k = len(terms)
    if k == 0:
        return {"comparable": True, "diff": 0.0, "p": 1.0, "n": len(shared), "differing": 0, "clear": False,
                "seeds": both}
    obs = abs(total) - TOL
    if k <= EXACT_MAX:
        sums = [0.0]
        for t in terms:
            sums = [s + t for s in sums] + [s - t for s in sums]
        p = sum(1 for s in sums if abs(s) >= obs) / len(sums)
    else:
        rng = random.Random(0)
        hits = 0
        for _ in range(SAMPLES):
            s = sum(t if bits else -t for t, bits in zip(terms, rng.choices((True, False), k=k)))
            if abs(s) >= obs:
                hits += 1
        p = (hits + 1) / (SAMPLES + 1)
    return {"comparable": True, "diff": total, "p": p, "n": len(shared), "differing": k, "clear": p < ALPHA,
            "seeds": both}


def reasoning_ended(run):
    """Ids of items whose reasoning was probably ended by the server (a shared limit); None if it cannot be known."""
    items = run.get("items") or []
    groups, reported, estimated = {}, False, False
    for it in items:
        m = it.get("metrics") or {}
        rt = m.get("reasoning_tokens")
        if not rt or rt <= 0:
            continue
        if m.get("reasoning_tokens_estimated"):
            estimated = True
            continue
        reported = True
        if m.get("finish_reason") in ("stop", "tool_calls"):
            # text_ops has its own token cap, so a server limit that is a share of it falls elsewhere
            groups.setdefault((it.get("seed"), it.get("category") == "text_ops"), []).append((it["id"], rt))
    if not reported and estimated:
        return None
    flagged = set()
    for g in groups.values():
        mx = max(rt for _, rt in g)
        hit = [i for i, rt in g if rt == mx]
        if mx >= MIN_LIMIT and len(hit) >= 2:   # shorter counts are empty or trivial reasoning, not a limit
            flagged.update(hit)
    return [it["id"] for it in items if it["id"] in flagged]


def seeds_note(a, b, res):
    """Which seeds a comparison used, when a or b has others too; "" otherwise."""
    used = res.get("seeds") or []
    if not used or not {*seeds(a), *seeds(b)} - {*used}:
        return ""
    return f"only seed{'s' if len(used) > 1 else ''} {', '.join(map(str, used))}"


def pair_indices(n):
    """Pairs of run indices to compare: all pairs up to 6 runs, otherwise each run against the first."""
    if n <= 6:
        return [(i, j) for i in range(n) for j in range(i + 1, n)]
    return [(0, j) for j in range(1, n)]


def verdict(res):
    if not res.get("comparable"):
        return f"not comparable ({res.get('reason', 'unknown')})"
    return "clear difference" if res.get("clear") else "within noise"


def fmt_p(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def all_pairs(runs):
    """[(i, j, compare_pair result), ...] following pair_indices."""
    return [(i, j, compare_pair(runs[i], runs[j])) for i, j in pair_indices(len(runs))]


def _med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 2) if xs else None


def summarize(records, wall):
    cats = {}
    for r in records:
        cats.setdefault(r["category"], []).append(r)
    per_cat = {}
    for c, rs in cats.items():
        if all(x.get("unsupported") for x in rs):
            per_cat[c] = {"score": None, "pass_rate": None, "n": len(rs), "unsupported": True}
        else:
            per_cat[c] = {"score": round(100 * st.mean(x["score"] for x in rs), 1),
                          "pass_rate": round(100 * st.mean(1.0 if x["passed"] else 0.0 for x in rs), 1),
                          "n": len(rs)}
    scored = [v["score"] for v in per_cat.values() if v["score"] is not None]
    records = [r for r in records if not r.get("unsupported")]
    ms = [r["metrics"] for r in records if r.get("metrics")]
    short = [r["metrics"] for r in records if r.get("metrics") and r["category"] != "long_context"]
    longs = [r["metrics"] for r in records if r.get("metrics") and r["category"] == "long_context"]
    comp = sum(m.get("completion_tokens") or 0 for m in ms)
    n_pass = sum(1 for r in records if r["passed"])
    return {
        "overall_score": round(st.mean(scored), 1),   # macro average over (supported) categories
        "overall_pass_rate": round(100 * n_pass / len(records), 1),
        "categories": per_cat,
        "wall_s": round(wall, 1),
        "items": len(records),
        "errors": sum(1 for r in records if str(r.get("detail", "")).startswith("ERROR")),
        "truncated": sum(1 for m in ms if m.get("finish_reason") == "length"),
        "completion_tokens_total": comp,
        "reasoning_tokens_total": sum(m.get("reasoning_tokens") or 0 for m in ms),
        "tokens_per_item_median": _med([m.get("completion_tokens") for m in ms]),
        "tokens_per_passed_item": round(comp / n_pass) if n_pass else None,
        "ttft_s_median": _med([m.get("ttft_s") for m in short]),
        "ttfa_s_median": _med([m.get("ttfa_s") for m in short]),
        "total_s_median": _med([m.get("total_s") for m in short]),
        "decode_tps_median": _med([m.get("decode_tps") for m in short]),
        "decode_tps_mean_weighted": round(sum(m["completion_tokens"] for m in short if m.get("decode_tps"))
                                          / max(1e-9, sum(m["completion_tokens"] / m["decode_tps"] for m in short if m.get("decode_tps"))), 1),
        "prefill_tps_long": _med([m.get("prefill_tps") for m in longs]),
        "ttft_s_long": _med([m.get("ttft_s") for m in longs]),

    }
