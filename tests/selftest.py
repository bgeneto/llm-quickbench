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
