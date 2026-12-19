"""Code generation: a randomly composed list/string pipeline, graded by hidden tests run in a subprocess."""
import json
import re
import subprocess
import sys
import tempfile

from ..common import Item, Result

# Each primitive: (description, python implementation over list[int])
INT_PRIMS = [
    (lambda r: (k := r.randint(2, 5), m := r.randrange(0, k)) and
     (f"keep only the numbers whose remainder when divided by {k} is {m} (Python's % semantics, so -1 % 3 == 2)",
      lambda xs, k=k, m=m: [x for x in xs if x % k == m])),
    (lambda r: (a := r.choice([2, 3, -1, -2]), b := r.randint(-5, 5)) and
     (f"replace every number x by {a}*x{'+' if b >= 0 else '-'}{abs(b)}", lambda xs, a=a, b=b: [a * x + b for x in xs])),
    (lambda r: ("replace the list by its running (prefix) sums", lambda xs: [sum(xs[:i + 1]) for i in range(len(xs))])),
    (lambda r: ("replace the list by the differences between consecutive elements (next minus current); "
                "a list with fewer than 2 elements becomes empty",
                lambda xs: [xs[i + 1] - xs[i] for i in range(len(xs) - 1)])),
    (lambda r: ("remove duplicates, keeping the first occurrence of each value",
                lambda xs: list(dict.fromkeys(xs)))),
    (lambda r: (k := r.randint(1, 4)) and
     (f"rotate the list left by {k} positions (an empty list stays empty; rotate by k modulo the length)",
      lambda xs, k=k: xs[k % len(xs):] + xs[:k % len(xs)] if xs else [])),
    (lambda r: ("sort the numbers by the sum of the digits of their absolute value, ascending; "
                "ties are broken by the number itself, ascending",
                lambda xs: sorted(xs, key=lambda x: (sum(map(int, str(abs(x)))), x)))),
    (lambda r: (k := r.randint(2, 3)) and
     (f"split the list into consecutive chunks of {k} elements (the last chunk may be shorter) and replace "
      "each chunk by the product of its elements",
      lambda xs, k=k: [__import__('math').prod(xs[i:i + k]) for i in range(0, len(xs), k)])),
    (lambda r:
     ("remove every element that is smaller than the element immediately before it in the current list "
      "(compare each element with its original predecessor; the first element is always kept)",
      lambda xs: [x for i, x in enumerate(xs) if i == 0 or x >= xs[i - 1]])),
    (lambda r: ("reverse the order of the list, then negate every element at an even index (0, 2, 4, ...)",
                lambda xs: [(-x if i % 2 == 0 else x) for i, x in enumerate(xs[::-1])])),
]


def _inputs(rng, n=25):
    cases = [[], [0], [7], [-4, -4]]
    while len(cases) < n:
        cases.append([rng.randint(-20, 40) for _ in range(rng.randint(2, 12))])
    return cases


def generate(rng, n, level=2):
    items = []
    for i in range(n):
        steps = {1: 2, 2: 3, 3: 4, 4: 5}[level] + i % 2
        chosen = [p(rng) for p in rng.sample(INT_PRIMS, steps)]
        descs = [c[0] for c in chosen]
        fns = [c[1] for c in chosen]

        def ref(xs, fns=fns):
            for f in fns:
                xs = f(list(xs))
            return xs

        cases = _inputs(rng)
        tests = [(c, ref(c)) for c in cases]
        spec = "\n".join(f"  {j+1}. {d}" for j, d in enumerate(descs))
        example = tests[5]
        prompt = (
            "Write a Python function `solve(xs: list[int]) -> list[int]` that applies these steps in order, "
            "each step to the result of the previous one:\n" + spec +
            f"\n\nExample: solve({example[0]}) == {example[1]}\n\n"
            "Return only the function (imports allowed) in a single ```python code block. No explanations needed.")

        def check(resp, tests=tests):
            return run_tests(resp.text, tests)

        items.append(Item(f"code-{i:02d}", "code", [{"role": "user", "content": prompt}], check,
                          expected=f"{len(tests)} hidden tests"))
    return items


HARNESS = r"""
import json, sys
src = open(sys.argv[1]).read()
tests = json.load(open(sys.argv[2]))
ns = {}
exec(src, ns)
ok = 0
for xs, want in tests:
    try:
        if ns["solve"](list(xs)) == want:
            ok += 1
    except Exception:
        pass
print(json.dumps({"ok": ok, "n": len(tests)}))
"""


def run_tests(text, tests, timeout=10):
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    if not blocks:
        return Result(0.0, False, "no code block")
    src = blocks[-1]
    with tempfile.TemporaryDirectory() as d:
        open(f"{d}/sol.py", "w").write(src)
        json.dump(tests, open(f"{d}/tests.json", "w"))
        open(f"{d}/h.py", "w").write(HARNESS)
        try:
            out = subprocess.run([sys.executable, "-I", f"{d}/h.py", f"{d}/sol.py", f"{d}/tests.json"],
                                 capture_output=True, text=True, timeout=timeout, cwd=d)
        except subprocess.TimeoutExpired:
            return Result(0.0, False, "timeout")
        try:
            r = json.loads(out.stdout.strip().splitlines()[-1])
        except Exception:  # syntax error, missing solve, ...
            return Result(0.0, False, "error: " + out.stderr.strip()[-200:])
    frac = r["ok"] / r["n"]
    return Result(frac, r["ok"] == r["n"], f"{r['ok']}/{r['n']} tests")
