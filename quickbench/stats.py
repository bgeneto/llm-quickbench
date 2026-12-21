"""Uncertainty of the overall score and paired comparison of two runs (stdlib only).

Everything is computed from run["items"], so older result files work too. The overall score is the
unweighted mean of the category means (categories made only of unsupported items are left out).
"""
import math
import random

Z95 = 1.96
EXACT_MAX = 16        # at most this many differing items: enumerate all sign flips
SAMPLES = 20000       # otherwise: random sign vectors
TOL = 1e-9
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


def margin(run):
    """Half-width (points) of a 95% interval of the overall score, or None without usable items."""
    cats = _by_category(run.get("items"))
    if not cats:
        return None
    var = sum(_var_of_mean(v) for v in cats.values()) / len(cats) ** 2
    return Z95 * math.sqrt(var) * 100


def _usable(run):
    return {(it["id"], it.get("category")): it for it in run.get("items") or []
            if it.get("score") is not None and not it.get("unsupported")}


def compare_pair(a, b):
    """Paired comparison of run a against run b (diff = a - b, in points) with a sign-flip permutation test."""
    ma, mb = a.get("meta", {}), b.get("meta", {})
    if ma.get("profile") != mb.get("profile"):
        return {"comparable": False, "reason": "different profile"}
    if ma.get("seed") != mb.get("seed"):
        return {"comparable": False, "reason": "different seed"}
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
        return {"comparable": True, "diff": 0.0, "p": 1.0, "n": len(shared), "differing": 0, "clear": False}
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
    return {"comparable": True, "diff": total, "p": p, "n": len(shared), "differing": k, "clear": p < ALPHA}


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
