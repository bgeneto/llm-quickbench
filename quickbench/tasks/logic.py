"""Zebra-style deduction puzzles generated with a unique solution (verified by brute force)."""
import re
from itertools import permutations

from ..common import FIRST, Item, Result, final_answer, norm

ATTRS = {
    "color": ["red", "green", "blue", "yellow", "white", "orange"],
    "drink": ["tea", "coffee", "milk", "juice", "water", "cocoa"],
    "pet": ["cat", "dog", "parrot", "fish", "turtle", "rabbit"],
    "job": ["baker", "pilot", "nurse", "painter", "chemist", "tailor"],
}
PHRASE = {
    "name": lambda v: v,
    "color": lambda v: f"the person in the {v} house",
    "drink": lambda v: f"the {v} drinker",
    "pet": lambda v: f"the {v} owner",
    "job": lambda v: f"the {v}",
}


def _desc(attr, val):
    return PHRASE[attr](val)


def _cap(s):
    return s[0].upper() + s[1:]


def count_solutions(attrs, perms, clues, limit=2):
    """Backtracking over attributes; each clue is checked once all its attributes are assigned."""
    order = list(attrs)
    by_depth = {a: [] for a in order}
    for c in clues:
        last = max(c[2], key=order.index)
        by_depth[last].append(c[1])
    found = 0
    assign = {}

    def rec(k):
        nonlocal found
        if k == len(order):
            found += 1
            return found >= limit
        a = order[k]
        for p in perms[a]:
            assign[a] = p
            if all(fn(assign) for fn in by_depth[a]):
                if rec(k + 1):
                    return True
        assign.pop(a, None)
        return False

    rec(0)
    return found


def generate(rng, n, level=2):
    items = []
    for i in range(n):
        size, n_attr = {1: [(4, 3), (4, 3), (5, 2)], 2: [(5, 3), (4, 4), (5, 3)], 3: [(5, 4), (6, 3), (5, 4)], 4: [(6, 3), (5, 4), (6, 3)]}[level][i % 3]
        attrs = ["name"] + rng.sample(list(ATTRS), n_attr - 1 if n_attr > 1 else 1)
        vals = {"name": rng.sample(FIRST, size)}
        for a in attrs[1:]:
            vals[a] = rng.sample(ATTRS[a], size)
        # solution: attr -> list by house position (index 0 = house 1)
        sol = {a: rng.sample(vals[a], size) for a in attrs}

        perms = {a: list(permutations(vals[a])) for a in attrs}

        def random_clue():
            kind = rng.choice(["pos", "same", "next", "left", "not_same", "before", "pos", "same"])
            a1, a2 = rng.sample(attrs, 2)
            c = _clue(kind, a1, a2)
            return (c[0], c[1], {a1} if kind == "pos" else {a1, a2})

        def _clue(kind, a1, a2):
            if kind == "pos":
                v = rng.choice(vals[a1]); p = sol[a1].index(v)
                return (f"{_cap(_desc(a1, v))} lives in house {p+1}.", lambda s, a1=a1, v=v, p=p: s[a1].index(v) == p)
            if kind == "same":
                h = rng.randrange(size); v1, v2 = sol[a1][h], sol[a2][h]
                return (f"{_cap(_desc(a1, v1))} is also {_desc(a2, v2)}." if a2 != "name" else f"{_cap(_desc(a1, v1))} is {v2}.",
                        lambda s, a1=a1, a2=a2, v1=v1, v2=v2: s[a1].index(v1) == s[a2].index(v2))
            if kind == "not_same":
                h1, h2 = rng.sample(range(size), 2); v1, v2 = sol[a1][h1], sol[a2][h2]
                return (f"{_cap(_desc(a1, v1))} is not {_desc(a2, v2)}.",
                        lambda s, a1=a1, a2=a2, v1=v1, v2=v2: s[a1].index(v1) != s[a2].index(v2))
            if kind == "next":
                h = rng.randrange(size - 1); hh = h + rng.choice([0, 1]); o = h + 1 if hh == h else h
                v1, v2 = sol[a1][hh], sol[a2][o]
                return (f"{_cap(_desc(a1, v1))} lives right next to {_desc(a2, v2)}.",
                        lambda s, a1=a1, a2=a2, v1=v1, v2=v2: abs(s[a1].index(v1) - s[a2].index(v2)) == 1)
            if kind == "left":
                h = rng.randrange(size - 1); v1, v2 = sol[a1][h], sol[a2][h + 1]
                return (f"{_cap(_desc(a1, v1))} lives immediately to the left of {_desc(a2, v2)}.",
                        lambda s, a1=a1, a2=a2, v1=v1, v2=v2: s[a1].index(v1) + 1 == s[a2].index(v2))
            h1, h2 = sorted(rng.sample(range(size), 2)); v1, v2 = sol[a1][h1], sol[a2][h2]
            return (f"{_cap(_desc(a1, v1))} lives somewhere to the left of {_desc(a2, v2)}.",
                    lambda s, a1=a1, a2=a2, v1=v1, v2=v2: s[a1].index(v1) < s[a2].index(v2))

        # Build clues until unique, then drop redundant ones (harder puzzle).
        clues = []
        for _ in range(300):
            c = random_clue()
            if not c[1](sol):
                continue
            clues.append(c)
            if len(clues) >= 4 and count_solutions(attrs, perms, clues) == 1:
                break
        rng.shuffle(clues)
        kept = list(clues)
        for c in list(clues):
            trial = [k for k in kept if k is not c]
            if count_solutions(attrs, perms, trial) == 1:
                kept = trial
        # question: who has attribute X? (ask for a name)
        qa = rng.choice(attrs[1:])
        qv = rng.choice(vals[qa])
        ans = sol["name"][sol[qa].index(qv)]
        qtext = f"who is {_desc(qa, qv)}"
        if level >= 4:                       # chained: ask another attribute of that person
            qb = rng.choice([a for a in attrs[1:] if a != qa])
            ans = sol[qb][sol[qa].index(qv)]
            qtext = f"what is the {qb} of {_desc(qa, qv)}"
        lines = [f"There are {size} houses in a row, numbered 1 to {size} from left to right. "
                 f"Each house has one resident, and each resident has a different " + ", ".join(attrs[1:]) + "."]
        lines += [f"Residents: {', '.join(sorted(vals['name']))}."]
        for a in attrs[1:]:
            lines.append(f"Possible {a}s: {', '.join(sorted(vals[a]))}.")
        lines.append("Clues:")
        lines += [f"{j+1}. {c[0]}" for j, c in enumerate(kept)]
        lines.append(f"\nQuestion: {qtext}? Reason it out, then end with a final line `ANSWER: <single word>`.")

        assert count_solutions(attrs, perms, kept) == 1, "puzzle not unique"

        def check(resp, ans=ans):
            a = final_answer(resp.text)
            ok = a is not None and re.sub(r"[^a-zà-ÿ]", "", norm(a)) == re.sub(r"[^a-zà-ÿ]", "", ans.lower())
            return Result(1.0 if ok else 0.0, ok, f"got {a!r}, want {ans}")

        items.append(Item(f"logic-{i:02d}", "logic", [{"role": "user", "content": "\n".join(lines)}], check,
                          expected=ans, extra={}))
    return items
