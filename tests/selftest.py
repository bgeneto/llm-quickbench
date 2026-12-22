"""Oracle self-test: a correct answer must pass every checker, a wrong one must fail."""
import json, re, sys
sys.path.insert(0, ".")
from quickbench.common import Response
from quickbench.suite import build


def R(content="", tool_calls=None):
    return Response(content, "", tool_calls or [], "stop")


bad = 0
items = build("standard", 2027, long_tokens=[4000]) + build("quick", 7)
for seed in (2027, 1, 2, 3, 4, 5):
    items += build("hard", seed)
for it in items:
    e, c = it.expected, it.category
    good = None
    wrong = R("ANSWER: 123456789")
    if "oracle" in it.extra:                    # hard generators ship a right and an almost-right answer
        good, wrong = (R("", a) if c == "tools" else R(a) for a in (it.extra["oracle"], it.extra["near_miss"]))
    elif c in ("math", "science", "logic"):
        good = R(f"work...\nANSWER: {e}")
    elif c == "state":
        good = R("ANSWER: " + (json.dumps(e) if isinstance(e, (list, dict)) else str(e)))
    elif c == "vision":
        good = R(json.dumps(e))
    elif c == "text_ops":
        good = R(f"ANSWER: {e}")
    elif c == "long_context":
        good = R("ANSWER: " + (json.dumps(e) if isinstance(e, list) else str(e)))
    elif c == "extraction":
        good = R("```json\n" + json.dumps(e, ensure_ascii=False) + "\n```")
    elif c == "structured":
        good = R(json.dumps({"team": e["team"], "budget_total": e["total"],
                             "members": [{"name": n, "role": r, "hours": h} for n, (r, h) in e["members"].items()]}))
    elif c == "tools":
        if e:
            good = R("", [{"id": f"c{i}", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(e)])
        else:
            a, b = map(int, re.findall(r"(\d+) times (\d+)", it.messages[-1]["content"])[0])
            good = R(f"It is {a*b}.")
    if good is None:
        continue
    g = it.check(good)
    w = it.check(wrong)
    empty = it.check(R(""))                     # an empty reply must fail without raising
    if not g.passed or w.passed or empty.passed:
        bad += 1
        print("FAIL", it.id, g, w)
print(f"{len(items)} items built; oracle failures: {bad}")
# code harness: reference via exec of correct and wrong solutions
from quickbench.tasks.code import run_tests
print(run_tests("```python\ndef solve(xs):\n    return sorted(xs)\n```", [([3, 1], [1, 3]), ([], [])]))

# pooling, comparison and server-ended reasoning: synthetic runs, no files
from quickbench.pool import pool
from quickbench.stats import compare_pair, margin, reasoning_ended, seeds_note, summarize


def mk(name, seed, scores, profile="hard", date="2026-01-01 10:00:00", **mt):
    its = [{"id": f"{c}-{i}", "category": c, "score": s, "passed": s >= 1, "metrics": {"completion_tokens": 10, **mt}}
           for i, (c, s) in enumerate(scores)]
    meta = {"name": name, "seed": seed, "profile": profile, "date": date, "wall_s": 10.0, "notes": "", "model": "m"}
    return {"meta": meta, "summary": summarize(its, 10.0), "items": its}


def fails(runs):
    try:
        pool(runs)
    except ValueError as e:
        return str(e)


def sc(k):    # 24 items in 3 categories, every third one differs between the models
    return [(c, float((i + k * (i % 3 == 0)) % 2)) for c in "abc" for i in range(8)]


def plain(name, seed, k):
    return mk(name, seed, sc(k))


def manual(name, seeds_, k):    # what pooling should equal: one plain run with the ids "seed/id"
    its = [dict(it, id=f"{s}/{it['id']}") for s in seeds_ for it in mk(name, s, sc(k))["items"]]
    return {"meta": {"profile": "hard", "seed": 999}, "items": its}


A = [plain(f"x-s{s}", s, 0) for s in (11, 12, 13)]
B = [plain(f"y-s{s}", s, 1) for s in (11, 12, 13)]
pa, pb = pool(A), pool(B)
assert pa["items"][0]["id"] == "11/a-0" and pa["items"][0]["seed"] == 11 and len(pa["items"]) == 72
assert pa["meta"]["seed"] == "11, 12, 13" and pa["meta"]["name"] == "x" and pa["meta"]["wall_s"] == 30.0
assert pa["meta"]["date"] == "2026-01-01 10:00:00" and [p["seed"] for p in pa["meta"]["pool"]] == [11, 12, 13]
thirds = pool([mk(f"r-s{s}", s, [(c, float(i < k)) for c, k in (("a", 0), ("b", 2), ("c", 2)) for i in range(3)]) for s in (1, 2)])
assert thirds["summary"]["overall_score"] == 44.4     # exact mean of 0, 2/3, 2/3; rounding the categories first gives 44.5
assert pa["meta"]["pool"][0]["margin"] == margin(A[0]) and margin(pa) is not None
assert A[0]["items"][0]["id"] == "a-0" and "pool" not in A[0]["meta"]          # inputs are untouched
c1, c2 = compare_pair(pa, pb), compare_pair(manual("x", (11, 12, 13), 0), manual("y", (11, 12, 13), 1))
assert all(c1[k] == c2[k] for k in ("diff", "p", "n", "differing", "clear")) and c1["seeds"] == [11, 12, 13] and c1["n"] == 72
part = compare_pair(pa, pool([plain("y-s12", 12, 1), plain("y-s13", 13, 1), plain("y-s14", 14, 1)]))
assert part["comparable"] and part["seeds"] == [12, 13] and part["n"] == 48
assert seeds_note(pa, pool(B[1:]), part) == "only seeds 12, 13" and seeds_note(pa, pb, c1) == "" and seeds_note(A[0], B[0], {"seeds": [11]}) == ""
no = compare_pair(pa, pool([plain("y-s1", 1, 1)]))
assert no == {"comparable": False, "reason": "no shared seeds"}, no
assert compare_pair(pa, plain("y-s1", 1, 1))["reason"] == "no shared seeds"
mixed, ref = compare_pair(pa, B[1]), compare_pair(A[1], B[1])
assert mixed["seeds"] == [12] and mixed["n"] == 24 == ref["n"] and ref["seeds"] == [12] and abs(ref["diff"] - mixed["diff"]) < 1e-9
assert compare_pair(plain("x", 1, 0), plain("y", 2, 0)) == {"comparable": False, "reason": "different seed"}
assert compare_pair(pool(A[:1]), mk("o", 11, sc(0), profile="quick"))["reason"] == "different profile"
old, new = (mk(f"v-s{s}", s, sc(0)) for s in (11, 12))                         # the hard tasks changed in 0.3.0
old["meta"]["version"], new["meta"]["version"] = "0.2.0", "0.3.0"
assert "before 0.3.0" in fails([old, new]) and "0.3.0" in compare_pair(old, dict(new, meta=dict(new["meta"], seed=11)))["reason"]
assert "profile" in fails([A[0], mk("o", 12, sc(0), profile="quick")])
e = fails([A[0], plain("x-again", 11, 0)])
assert "11" in e and "x-s11" in e and "x-again" in e and "\n" not in e, e
names = lambda *n: pool([plain(x, int((re.findall(r"-s(\d+)$", x) or [4242])[0]), 0) for x in n])["meta"]["name"]
assert names("m-s11", "m-s12", "m-s13") == "m" and names("solo") == "solo" and names("glimmer15", "glimmer15-s2") == "glimmer15"
assert names("cal-qwen4-q4ks-bf16-medium-s11", "cal-qwen4-q4ks-bf16-medium-s4242") == "cal-qwen4-q4ks-bf16-medium"
assert names("qwen4-35", "qwen4-35-s2") == "qwen4-35" and names("m-s1", "m-s11") == "m" and names("a", "b-s1") == "a"
assert names("cal-glimmer-iq3xxs-medium", "cal-glimmer-iq3xxs-medium-s11") == "cal-glimmer-iq3xxs-medium"
assert pool(A, "mine")["meta"]["name"] == "mine" and pool(A[:1])["meta"]["seed"] == "11"


def rr(*spec):    # (reasoning tokens, finish_reason[, category, seed, estimated])
    its = []
    for n, (rt, fin, *o) in enumerate(spec):
        cat, sd, est = (o + ["a", None, False][len(o):])
        its.append({"id": f"i{n}", "category": cat, "seed": sd,
                    "metrics": {"reasoning_tokens": rt, "finish_reason": fin, "reasoning_tokens_estimated": est}})
    return {"items": its + [{"id": "nom"}, {"id": "empty", "metrics": {}}]}


S = "stop"
assert reasoning_ended(rr((900, S), (900, S), (500, S), (100, S))) == ["i0", "i1"]
assert reasoning_ended(rr((900, S), (500, S), (500, S))) == []                              # one highest item
assert reasoning_ended(rr((900, "length"), (900, "length"), (500, S), (400, S))) == []      # truncated, not ended
assert reasoning_ended(rr((900, "tool_calls"), (900, S), (300, S))) == ["i0", "i1"]
assert reasoning_ended(rr((900, S, "a", 1), (900, S, "a", 2), (700, S, "a", 1), (700, S, "a", 2))) == []   # per seed
assert reasoning_ended(rr((900, S, "a", 1), (900, S, "a", 1), (700, S, "a", 2), (700, S, "a", 2))) == ["i0", "i1", "i2", "i3"]
assert reasoning_ended(rr((900, S, "a"), (900, S, "text_ops"), (900, S, "text_ops"), (800, S, "a"))) == ["i1", "i2"]
assert reasoning_ended(rr((200, S), (200, S), (100, S))) == []                              # too small to be a limit
assert reasoning_ended(rr((900, S, "a", None, True), (900, S, "a", None, True))) is None    # counts are estimates
assert reasoning_ended(rr((0, S), (None, S))) == [] and reasoning_ended({"items": []}) == []
assert reasoning_ended(rr((900, S, "a", None, True), (900, S, "a", None, True), (300, S), (200, S))) == []             # reported ones win
print("pool/stats checks passed")
