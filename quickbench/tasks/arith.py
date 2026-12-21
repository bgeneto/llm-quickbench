"""Multi-step word problems with two interacting quantities and exact answers."""
from fractions import Fraction

from ..common import Item, Result, fake_name, final_answer, parse_number, fmt_num

GOODS = [("coffee", "kg", "bags"), ("rice", "kg", "sacks"), ("cement", "kg", "bags"), ("olive oil", "liters", "cans"),
         ("paint", "liters", "buckets"), ("seeds", "grams", "packets")]


def _gen_problem(rng, steps, cond=False):
    good, unit, pack = rng.choice(GOODS)
    A, B = fake_name(rng) + " Depot", fake_name(rng) + " Market"
    a = Fraction(rng.randrange(200, 2000, 10))
    b = Fraction(rng.randrange(100, 1500, 10))
    lines = [f"{A} starts the week with {a} {unit} of {good} and {B} starts with {b} {unit}."]
    days = ["On Monday", "On Tuesday", "On Wednesday", "On Thursday", "On Friday", "On Saturday", "On Sunday"]
    days += [f"On day {k}" for k in range(8, 20)]
    for d in range(steps):
        day = days[d]
        op = rng.choice(["receive", "sell_pct", "transfer_frac", "transfer_fixed", "lose", "double_ship"]
                        + (["cond", "cond"] if cond else []))
        if op == "cond":
            th = rng.randrange(50, 400, 10)
            q = rng.randrange(10, 90, 5)
            lines.append(f"{day}, if {A} holds more than {B} plus {th} {unit}, {A} sends {q} {unit} to {B}; "
                         f"otherwise {B} sends {q} {unit} to {A}.")
            if a > b + th:
                a, b = a - q, b + q
            else:
                a, b = a + q, b - q
            if a < 0 or b < 0:
                return None
            continue
        tgt = rng.choice(["A", "B"])
        name, other = (A, B) if tgt == "A" else (B, A)
        cur = a if tgt == "A" else b
        if op == "receive":
            k, c = rng.randint(2, 9), rng.choice([5, 10, 12, 15, 20, 25])
            delta = k * c
            lines.append(f"{day}, {name} receives {k} {pack} of {c} {unit} each.")
            cur += delta
        elif op == "sell_pct":
            p = rng.choice([10, 20, 25, 30, 40, 50, 75])
            lines.append(f"{day}, {name} sells {p}% of the {good} it has at that moment.")
            cur -= cur * p / 100
        elif op == "transfer_frac":
            f = rng.choice([Fraction(1, 2), Fraction(1, 3), Fraction(1, 4), Fraction(2, 5), Fraction(3, 4)])
            lines.append(f"{day}, {name} sends {f.numerator}/{f.denominator} of its current stock to {other}.")
            moved = cur * f
            cur -= moved
            if tgt == "A":
                b += moved
            else:
                a += moved
        elif op == "transfer_fixed":
            q = rng.randrange(20, 200, 5)
            lines.append(f"{day}, {other} sends {q} {unit} to {name}.")
            cur += q
            if tgt == "A":
                b -= q
            else:
                a -= q
        elif op == "lose":
            q = rng.randrange(5, 60, 5)
            lines.append(f"{day}, {q} {unit} at {name} are found damaged and thrown away.")
            cur -= q
        else:
            lines.append(f"{day}, {name} buys from a supplier an amount equal to what {other} currently holds.")
            cur += b if tgt == "A" else a
        if tgt == "A":
            a = cur
        else:
            b = cur
        if a < 0 or b < 0 or a.denominator != 1 or b.denominator != 1:
            return None
    q = rngq = rng.choice(["diff", "sum", "share"])
    if q == "diff":
        ans = a - b
        lines.append(f"After these events, how many more {unit} does {A} hold than {B}? (Give a negative number if it holds fewer.)")
    elif q == "sum":
        ans = a + b
        lines.append(f"After these events, how many {unit} do the two places hold together?")
    else:
        k = rng.choice([3, 4, 6, 7, 8])
        ans = (a + b) // k
        lines.append(f"After these events, both places pool all their {good} and split it into {k} equal lots, "
                     f"each a whole number of {unit}, discarding any remainder. How many {unit} go into each lot?")
    return " ".join(lines), ans


def generate(rng, n, level=2):
    items = []
    for i in range(n):
        steps = {1: 4, 2: 7, 3: 10, 4: 13}[level] + i % 3
        while True:
            r = _gen_problem(rng, steps, cond=level >= 4)
            if r:
                break
        text, ans = r
        prompt = text + "\n\nSolve step by step. Finish with a final line in the form `ANSWER: <number>`."

        def check(resp, ans=ans):
            v = parse_number(final_answer(resp.text))
            ok = v is not None and abs(float(v) - float(ans)) < 1e-6
            return Result(1.0 if ok else 0.0, ok, f"got {fmt_num(v)}, want {ans}")

        items.append(Item(f"arith-{i:02d}", "math", [{"role": "user", "content": prompt}], check, expected=int(ans)))
    return items
