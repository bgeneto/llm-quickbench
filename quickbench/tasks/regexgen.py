"""Regex synthesis: write one lookaround-free regex for a described language over {a,b}(c); graded exhaustively."""
import itertools
import json
import re
import subprocess
import sys
import tempfile

from ..common import Item, Result

MAX_LEN = 250          # limit told to the model
REF_MAX = 160          # longest reference regex we accept
REF_MIN = 20           # shorter references mean near-trivial items (e.g. starts-with implying most of the other condition)
KINDS = ["parity", "mod3", "avoid", "contain", "starts", "ends", "lenmod", "followed", "runs", "firstlast"]
ALLOWED_EXTRA = set(".[]()|*+?{},:^-0123456789")


def _test_len(alpha):
    return 11 if len(alpha) == 2 else 7


_STR_CACHE = {}


def all_strings(alpha, L):
    """All strings over alpha of length 0..L, in length-then-lexicographic order."""
    key = (alpha, L)
    if key not in _STR_CACHE:
        _STR_CACHE[key] = tuple("".join(t) for n in range(L + 1) for t in itertools.product(alpha, repeat=n))
    return _STR_CACHE[key]


# ---------------------------------------------------------------- conditions
class Cond:
    """A language condition: English text, plain-Python predicate and a DFA (init/step/acc)."""

    def __init__(self, kind, desc, pred, init, step, acc):
        self.kind, self.desc, self.pred, self.init, self.step, self.acc = kind, desc, pred, init, step, acc


def _kmp_step(w):
    cache = {}

    def step(st, ch):
        if (st, ch) not in cache:
            s = w[:st] + ch
            cache[(st, ch)] = next(k for k in range(min(len(s), len(w)), -1, -1) if s.endswith(w[:k]))
        return cache[(st, ch)]
    return step


def make_cond(kind, alpha, rng):
    def word():
        return "".join(rng.choice(alpha) for _ in range(rng.choice([2, 2, 3])))

    if kind == "parity":
        x, p = rng.choice(alpha), rng.randint(0, 1)
        return Cond(kind, f"the number of `{x}` letters is {'even' if p == 0 else 'odd'} (zero counts as even)",
                    lambda s: s.count(x) % 2 == p, 0, lambda st, ch: st ^ (ch == x), lambda st: st == p)
    if kind == "mod3":
        x, r = rng.choice(alpha), rng.randint(0, 2)
        return Cond(kind, f"the number of `{x}` letters leaves remainder {r} when divided by 3 (zero occurrences means remainder 0)",
                    lambda s: s.count(x) % 3 == r, 0, lambda st, ch: (st + (ch == x)) % 3, lambda st: st == r)
    if kind in ("avoid", "contain", "ends"):
        w = word()
        m, kst = len(w), _kmp_step(w)
        if kind == "avoid":
            return Cond(kind, f'it never contains "{w}" as a contiguous substring', lambda s: w not in s, 0,
                        lambda st, ch: -1 if st == -1 or kst(st, ch) == m else kst(st, ch), lambda st: st != -1)
        if kind == "contain":
            return Cond(kind, f'it contains "{w}" as a contiguous substring at least once', lambda s: w in s, 0,
                        lambda st, ch: m if st == m else kst(st, ch), lambda st: st == m)
        return Cond(kind, f'it ends with "{w}" (so it has at least {m} letters)', lambda s: s.endswith(w), 0,
                    kst, lambda st: st == m)
    if kind == "starts":
        w = word()
        m = len(w)
        return Cond(kind, f'it starts with "{w}" (so it has at least {m} letters)', lambda s: s.startswith(w), 0,
                    lambda st, ch: st if st in (-1, m) else (st + 1 if ch == w[st] else -1), lambda st: st == m)
    if kind == "lenmod":
        k = rng.randint(2, 3)
        r = rng.randrange(k)
        return Cond(kind, f"its length leaves remainder {r} when divided by {k} (the empty string has length 0)",
                    lambda s: len(s) % k == r, 0, lambda st, ch: (st + 1) % k, lambda st: st == r)
    if kind == "followed":
        x = rng.choice(alpha)
        y = rng.choice([c for c in alpha if c != x])

        def pred(s):
            return all(i + 1 < len(s) and s[i + 1] == y for i, c in enumerate(s) if c == x)

        def step(st, ch):
            if st == -1:
                return -1
            if st == 1:
                return 0 if ch == y else -1
            return 1 if ch == x else 0
        return Cond(kind, f"every `{x}` is immediately followed by the letter `{y}` (so the string cannot end with `{x}`)", pred, 0,
                    step, lambda st: st == 0)
    if kind == "runs":
        def step(st, ch):
            if st == -1:
                return -1
            enc = lambda c, run: 1 + alpha.index(c) * 2 + run - 1
            if st == 0:
                return enc(ch, 1)
            last, run = alpha[(st - 1) // 2], (st - 1) % 2 + 1
            if ch != last:
                return enc(ch, 1)
            return -1 if run == 2 else enc(ch, 2)
        return Cond(kind, "it has no run of three or more identical letters in a row (e.g. no `" + alpha[0] * 3 + "`)",
                    lambda s: not any(c * 3 in s for c in alpha), 0, step, lambda st: st != -1)
    if kind == "firstlast":
        eq = rng.random() < 0.5

        def step(st, ch):
            if st == 0:
                return 1 + alpha.index(ch) * 2 + 1
            return 1 + (st - 1) // 2 * 2 + (ch == alpha[(st - 1) // 2])
        if eq:
            return Cond(kind, "it is non-empty and its first and last letters are the same (a one-letter string qualifies, "
                        "the empty string does not)", lambda s: len(s) > 0 and s[0] == s[-1], 0, step,
                        lambda st: st != 0 and (st - 1) % 2 == 1)
        return Cond(kind, "it has at least two letters and its first and last letters are different (the empty string and "
                    "one-letter strings do not qualify)", lambda s: len(s) > 0 and s[0] != s[-1], 0, step,
                    lambda st: st != 0 and (st - 1) % 2 == 0)
    raise ValueError(kind)


# ---------------------------------------------------------------- DFA tools
def product_dfa(alpha, conds):
    start = tuple(c.init for c in conds)
    idx, order, delta = {start: 0}, [start], []
    i = 0
    while i < len(order):
        row = []
        for ch in alpha:
            nxt = tuple(c.step(s, ch) for c, s in zip(conds, order[i]))
            if nxt not in idx:
                idx[nxt] = len(order)
                order.append(nxt)
            row.append(idx[nxt])
        delta.append(row)
        i += 1
    return delta, [all(c.acc(s) for c, s in zip(conds, st)) for st in order]


def minimize(dfa):
    """Moore partition refinement; result is renumbered in BFS order (start = 0)."""
    delta, acc = dfa
    blk = [int(a) for a in acc]
    while True:
        sigs = [(blk[s], tuple(blk[t] for t in delta[s])) for s in range(len(delta))]
        ids = {}
        new = [ids.setdefault(sg, len(ids)) for sg in sigs]
        if len(ids) == len(set(blk)):
            break
        blk = new
    rep = {}
    for s in range(len(delta)):
        rep.setdefault(blk[s], s)
    order, idx = [rep[blk[0]]], {blk[0]: 0}
    i = 0
    while i < len(order):
        for t in delta[order[i]]:
            if blk[t] not in idx:
                idx[blk[t]] = len(order)
                order.append(rep[blk[t]])
        i += 1
    return [[idx[blk[t]] for t in delta[s]] for s in order], [acc[s] for s in order]


def is_infinite(dfa):
    delta, acc = dfa
    k = len(delta)
    co = {s for s in range(k) if acc[s]}
    changed = True
    while changed:
        changed = False
        for s in range(k):
            if s not in co and any(t in co for t in delta[s]):
                co.add(s)
                changed = True
    keep = set(co)                      # all states are reachable; peel off states without successors inside `keep`
    changed = True
    while changed:
        changed = False
        for s in sorted(keep):
            if not any(t in keep for t in delta[s]):
                keep.discard(s)
                changed = True
    return bool(keep)


def count_accepted(dfa, L):
    delta, acc = dfa
    vec, total = [1] + [0] * (len(delta) - 1), 0
    for _ in range(L + 1):
        total += sum(v for s, v in enumerate(vec) if acc[s])
        nv = [0] * len(delta)
        for s, v in enumerate(vec):
            for t in delta[s]:
                nv[t] += v
        vec = nv
    return total


def run_dfa(dfa, s, alpha):
    delta, acc = dfa
    st = 0
    for ch in s:
        st = delta[st][alpha.index(ch)]
    return acc[st]


# ---------------------------------------------------------------- regex construction (state elimination)
class X:
    """Regex node; p = precedence (1 alt, 2 concat, 3 atom/postfix)."""
    __slots__ = ("k", "s", "p", "n", "chars", "parts")

    def __init__(self, k, s, p, n, chars=None, parts=None):
        self.k, self.s, self.p, self.n, self.chars, self.parts = k, s, p, n, chars, parts


class Ops:
    def __init__(self, alpha):
        self.alpha = alpha
        self.eps = X("eps", "", 3, True)

    def sym(self, chars):
        chars = tuple(sorted(set(chars)))
        s = chars[0] if len(chars) == 1 else ("." if len(chars) == len(self.alpha) else "[" + "".join(chars) + "]")
        return X("chr", s, 3, False, chars=chars)

    @staticmethod
    def _wrap(x, need=3):
        return x.s if x.p >= need else "(" + x.s + ")"

    def _alts(self, x):
        if x.k == "eps":
            return [], True
        if x.k == "opt":
            return self._alts(x.parts[0])[0], True
        if x.k == "alt":
            return list(x.parts), False
        return [x], False

    def alt(self, a, b):
        if a is None or b is None:
            return b if a is None else a
        la, ea = self._alts(a)
        lb, eb = self._alts(b)
        chars = [c for x in la + lb if x.k == "chr" for c in x.chars]
        rest = {}
        for x in la + lb:
            if x.k != "chr":
                rest.setdefault(x.s, x)
        items = ([self.sym(chars)] if chars else []) + [rest[k] for k in sorted(rest, key=lambda t: (len(t), t))]
        has_eps = ea or eb
        if not items:
            return self.eps if has_eps else None
        r = items[0] if len(items) == 1 else X("alt", "|".join(x.s for x in items), 1, any(x.n for x in items), parts=items)
        if has_eps and not r.n:
            if r.k == "plus":
                return self.star(r.parts[0])
            return X("opt", self._wrap(r) + "?", 3, True, parts=[r])
        return r

    def cat(self, a, b):
        if a is None or b is None:
            return None
        if a.k == "eps":
            return b
        if b.k == "eps":
            return a
        parts = []
        for x in (a.parts if a.k == "cat" else [a]) + (b.parts if b.k == "cat" else [b]):
            if parts:
                m = self._merge(parts[-1], x)
                if m is not None:
                    parts[-1] = m
                    continue
            parts.append(x)
        if len(parts) == 1:
            return parts[0]
        return X("cat", "".join(self._wrap(x, 2) for x in parts), 2, all(x.n for x in parts), parts=parts)

    def _merge(self, p, q):
        """x* x* -> x*, x* x+ -> x+, x x* -> x+, x* x -> x+ (None if p q do not combine)."""
        bp = p.parts[0] if p.k in ("star", "plus") else None
        bq = q.parts[0] if q.k in ("star", "plus") else None
        if bp is not None and bq is not None and bp.s == bq.s:
            return p if "star" == q.k or p.k == "plus" else q
        if p.k == "star" and q.s == bp.s:
            return self.plus(q)
        if q.k == "star" and p.s == bq.s:
            return self.plus(p)
        return None

    def plus(self, a):
        return X("plus", self._wrap(a) + "+", 3, a.n, parts=[a])

    def star(self, a):
        if a is None or a.k == "eps":
            return self.eps
        if a.k == "star":
            return a
        if a.k in ("plus", "opt"):
            a = a.parts[0]
        return X("star", self._wrap(a) + "*", 3, True, parts=[a])


def best_regex(dfa, alpha, rng, tries=40, cap=400):
    """Shortest regex found over greedy + random elimination orders (None if the language is empty)."""
    delta, acc = dfa
    k = len(delta)
    co = {s for s in range(k) if acc[s]}
    changed = True
    while changed:
        changed = False
        for s in range(k):
            if s not in co and any(t in co for t in delta[s]):
                co.add(s)
                changed = True
    useful = sorted(co)
    ops = Ops(alpha)
    orders = [list(useful), list(reversed(useful))]
    for _ in range(tries):
        o = list(useful)
        rng.shuffle(o)
        orders.append(o)
    best = None
    for o in orders:
        r = _elim_order(dfa, ops, useful, o, min(cap, 3 * len(best) if best else cap))
        if r is not None and (best is None or (len(r), r) < (len(best), best)):
            best = r
    return best


def _elim_order(dfa, ops, useful, order, cap):
    """State elimination in the given order; None if some intermediate regex gets longer than cap."""
    delta, acc = dfa
    k = len(delta)
    S, F = k, k + 1
    ok = set(useful)
    R = {}
    for s in useful:
        for ci, ch in enumerate(ops.alpha):
            t = delta[s][ci]
            if t in ok:
                R[(s, t)] = ops.alt(R.get((s, t)), ops.sym(ch))
        if acc[s]:
            R[(s, F)] = ops.eps
    R[(S, 0)] = ops.eps
    nodes = sorted(useful) + [S, F]
    for q in order:
        loop = R.pop((q, q), None)
        sl = ops.star(loop) if loop is not None else ops.eps
        ins = [(p, R.pop((p, q))) for p in nodes if p != q and (p, q) in R]
        outs = [(t, R.pop((q, t))) for t in nodes if t != q and (q, t) in R]
        for p, rp in ins:
            for t, rt in outs:
                R[(p, t)] = ops.alt(R.get((p, t)), ops.cat(ops.cat(rp, sl), rt))
                if len(R[(p, t)].s) > cap:
                    return None
    r = R.get((S, F))
    return r.s if r is not None else None


# ---------------------------------------------------------------- item generation
def _pick(rng, pool, k=3):
    return rng.sample(pool, k) if len(pool) >= k else list(pool)


def _examples(rng, strings, ok, only1, only2, L):
    """3 accepted strings of different lengths and 3 near-miss rejected ones (annotated with the failed condition)."""
    lo, hi = 2, min(8, L)
    acc = [s for s, o in zip(strings, ok) if o and lo <= len(s) <= hi]
    by_len = {}
    for s in acc:
        by_len.setdefault(len(s), []).append(s)
    lens = _pick(rng, sorted(by_len), 3)
    good = [rng.choice(by_len[n]) for n in sorted(lens)]
    for s in _pick(rng, [s for s in acc if s not in good], 3 - len(good)):
        good.append(s)
    p1 = [s for s in only1 if lo <= len(s) <= hi]     # satisfy condition 1, fail condition 2
    p2 = [s for s in only2 if lo <= len(s) <= hi]
    bad = []
    for i in range(3):
        pools = [(p, c) for p, c in ((p1, 2), (p2, 1)) if p]
        if not pools:
            break
        pool, failed = pools[i % len(pools)] if i < 2 else rng.choice(pools)
        cand = [s for s in pool if all(s != b[0] for b in bad)]
        if cand:
            bad.append((rng.choice(cand), 2 if pool is p1 else 1))
    return good, bad


def _try(rng, usage, slack, seen):
    alpha = "ab" if rng.random() < 0.85 else "abc"
    lo = min(usage.values())
    pool1 = [k for k in KINDS if usage[k] <= lo + slack]
    k1 = rng.choice(pool1)
    pool2 = [k for k in KINDS if k != k1 and usage[k] <= lo + slack]
    if not pool2:
        return None
    k2 = rng.choice(pool2)
    conds = [make_cond(k1, alpha, rng), make_cond(k2, alpha, rng)]
    desc = (alpha, tuple(c.desc for c in sorted(conds, key=lambda c: c.desc)))
    if desc in seen:
        return None
    dfa = minimize(product_dfa(alpha, conds))
    L = _test_len(alpha)
    if not 5 <= len(dfa[0]) <= 8 or not is_infinite(dfa):
        return None
    total = (2 ** (L + 1) - 1) if len(alpha) == 2 else (3 ** (L + 1) - 1) // 2
    if not 0.02 <= count_accepted(dfa, L) / total <= 0.60:
        return None
    strings = all_strings(alpha, L)
    pa, pb = conds[0].pred, conds[1].pred
    a_ok, b_ok = [pa(s) for s in strings], [pb(s) for s in strings]
    ok = [x and y for x, y in zip(a_ok, b_ok)]
    only1 = [s for s, x, y in zip(strings, a_ok, b_ok) if x and not y]
    only2 = [s for s, x, y in zip(strings, a_ok, b_ok) if y and not x]
    if not any(ok) or not only1 or not only2:
        return None                                   # empty, or one condition implies the other
    for s, o in zip(strings, ok):
        assert run_dfa(dfa, s, alpha) == o, f"DFA/predicate mismatch on {s!r} ({k1}, {k2})"
    ref = best_regex(dfa, alpha, rng, tries=6)
    if ref is None or len(ref) > REF_MAX + 60:
        return None
    ref = best_regex(dfa, alpha, rng, tries=40)
    if ref is None or not REF_MIN <= len(ref) <= REF_MAX:
        return None
    rx = re.compile(ref)
    for s, o in zip(strings, ok):
        assert bool(rx.fullmatch(s)) == o, f"reference regex wrong on {s!r}: {ref}"
    near = None
    for c in conds:
        r = best_regex(minimize(product_dfa(alpha, [c])), alpha, rng, tries=12)
        if r is not None and len(r) <= MAX_LEN and (near is None or len(r) < len(near)):
            near = r
    if near is None:
        return None
    good, bad = _examples(rng, strings, ok, only1, only2, L)
    return dict(alpha=alpha, conds=conds, dfa=dfa, ref=ref, near=near, ok=ok, L=L, good=good, bad=bad, desc=desc)


def _prompt(c):
    alpha, L = c["alpha"], c["L"]
    al = "{" + ", ".join(alpha) + "}"
    letters = ", ".join(f"`{x}`" for x in alpha)
    n = len(all_strings(alpha, L))
    empty = "IS" if c["ok"][0] else "is NOT"
    conds = "\n".join(f"  {i + 1}. {x.desc}" for i, x in enumerate(c["conds"]))
    good = ", ".join(f'"{s}"' for s in c["good"])
    bad = ", ".join(f'"{s}" (fails condition {f})' for s, f in c["bad"])
    return (
        f"Write ONE regular expression for this language over the alphabet {al}: the set of all strings over {al} "
        f"(of any length, the empty string included) that satisfy BOTH of the following conditions:\n{conds}\n\n"
        f"The empty string {empty} in the language.\n"
        f"Examples in the language: {good}\n"
        f"Examples NOT in the language: {bad}\n\n"
        f"Your expression will be tested with Python's `re.fullmatch` against EVERY string over {al} of length 0 to {L} "
        f"({n} strings). It must match exactly the strings of the language and nothing else; a single wrong string means "
        "failure, so verify your expression carefully.\n\n"
        "Restrictions: use only the letters " + letters + ", `.`, character classes `[...]`, groups `(...)` or `(?:...)`, "
        f"alternation `|` and the quantifiers `*`, `+`, `?`, `{{m,n}}`. No lookahead/lookbehind, no backreferences, no "
        f"backslashes, no flags, no spaces. At most {MAX_LEN} characters.\n\n"
        "Finish your reply with the final regular expression alone on one line inside a final ``` code block "
        "(no quotes, no `r` prefix, no slashes, nothing else in the block).")


def generate(rng, n, level=5):
    items, usage, seen = [], {k: 0 for k in KINDS}, set()
    for i in range(n):
        for attempt in range(1, 20001):
            c = _try(rng, usage, attempt // 40, seen)
            if c is not None:
                break
        else:
            raise RuntimeError("regexgen: could not generate an item")
        seen.add(c["desc"])
        for cd in c["conds"]:
            usage[cd.kind] += 1
        alpha, L = c["alpha"], c["L"]
        accepted = [s for s, o in zip(all_strings(alpha, L), c["ok"]) if o]

        def check(resp, alpha=alpha, L=L, accepted=accepted):
            try:
                return grade(resp.text, alpha, L, accepted)
            except Exception as e:                       # never raise out of a checker
                return Result(0.0, False, f"grader error: {type(e).__name__}: {e}"[:200])

        items.append(Item(
            f"regex-{i:02d}", "regex", [{"role": "user", "content": _prompt(c)}], check, expected=c["ref"], max_tokens=8192,
            extra={"oracle": f"A regex for this language:\n```\n{c['ref']}\n```",
                   "near_miss": f"Here is my regex:\n```\n{c['near']}\n```",
                   "kinds": [cd.kind for cd in c["conds"]], "states": len(c["dfa"][0])}))
    return items


# ---------------------------------------------------------------- answer extraction
_TAG = re.compile(r"[A-Za-z][A-Za-z0-9_+#-]*$")
_MARK = re.compile(r"(?:ANSWER|RESPONSE|REGEX)\s*[:：]\s*(.+)", re.I)


def _blocks(text):
    parts = text.split("```")
    out = []
    for j in range(1, len(parts) - 1, 2):             # closed fences only
        lines = parts[j].split("\n")
        if len(lines) > 1 and (not lines[0].strip() or _TAG.match(lines[0].strip())) and any(x.strip() for x in lines[1:]):
            lines = lines[1:]
        out.append([x.strip() for x in lines if x.strip()])
    return out


def _unwrap(s):
    s = s.strip()
    for _ in range(3):
        t = s
        if len(t) >= 2 and t[0] == t[-1] == "`":
            t = t.strip("`").strip()
        m = re.fullmatch(r"""[rR]?(["'])(.*)\1""", t)
        if m:
            t = m.group(2)
        if len(t) >= 2 and t[0] == t[-1] == "/":
            t = t[1:-1]
        if t == s:
            break
        s = t
    if s.startswith("^"):
        s = s[1:]
    if s.endswith("$") and not s.endswith("\\$"):
        s = s[:-1]
    return s


def extract_regex(text):
    """-> (regex or None, error detail or None). Uses the last fenced block, else the text after the last marker."""
    text = text or ""
    blocks = _blocks(text)
    if blocks:
        lines = blocks[-1]
        if not lines:
            return None, "the final code block is empty"
        if len(lines) > 1:
            return None, f"the final code block has {len(lines)} non-empty lines (expected the regex alone on one line)"
        raw = lines[0]
    else:
        m = _MARK.findall(text)
        if not m:
            return None, "no code block and no 'ANSWER:'/'Regex:' line found"
        raw = m[-1].strip().strip("`").strip()
    rx = _unwrap(raw)
    if not rx:
        return None, "empty regex"
    return rx, None


def check_restrictions(rx, alpha):
    if len(rx) > MAX_LEN:
        return f"regex too long ({len(rx)} > {MAX_LEN} characters)"
    if "\\" in rx:
        return "regex contains a backslash (not allowed)"
    if re.search(r"\(\?(?!:)", rx):
        return "regex uses '(?' not followed by ':' (lookaround, flags or named groups are not allowed)"
    if " " in rx or "\t" in rx:
        return "regex contains whitespace (not allowed)"
    bad = []
    for ch in rx:
        if ch not in alpha and ch not in ALLOWED_EXTRA and ch not in bad:
            bad.append(ch)
    if bad:
        return "regex uses characters outside the allowed set: " + " ".join(repr(c) for c in bad[:6])
    return None


# ---------------------------------------------------------------- exhaustive grading in a subprocess
HARNESS = r"""
import itertools, json, re, sys
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
except Exception:
    pass
pat = open(sys.argv[1]).read()
cfg = json.load(open(sys.argv[2]))
try:
    rx = re.compile(pat)
except BaseException as e:
    print(json.dumps({"err": "invalid regex: " + type(e).__name__ + ": " + str(e)[:100]})); sys.exit(0)
acc = set(cfg["accepted"])
fp = fn = None
nfp = nfn = n = 0
try:
    for L in range(cfg["L"] + 1):
        for t in itertools.product(cfg["alpha"], repeat=L):
            s = "".join(t)
            n += 1
            got = rx.fullmatch(s) is not None
            want = s in acc
            if got and not want:
                nfp += 1
                if fp is None: fp = s
            elif want and not got:
                nfn += 1
                if fn is None: fn = s
except BaseException as e:
    print(json.dumps({"err": "runtime error: " + type(e).__name__ + ": " + str(e)[:100]})); sys.exit(0)
print(json.dumps({"n": n, "nfp": nfp, "nfn": nfn, "fp": fp, "fn": fn}))
"""


def grade(text, alpha, L, accepted, timeout=10):
    rx, err = extract_regex(text)
    if err:
        return Result(0.0, False, err)
    err = check_restrictions(rx, alpha)
    if err:
        return Result(0.0, False, err)
    with tempfile.TemporaryDirectory() as d:
        open(f"{d}/pat.txt", "w").write(rx)
        json.dump({"alpha": alpha, "L": L, "accepted": list(accepted)}, open(f"{d}/cfg.json", "w"))
        open(f"{d}/h.py", "w").write(HARNESS)
        try:
            out = subprocess.run([sys.executable, "-I", f"{d}/h.py", f"{d}/pat.txt", f"{d}/cfg.json"],
                                 capture_output=True, text=True, timeout=timeout, cwd=d)
        except subprocess.TimeoutExpired:
            return Result(0.0, False, f"timeout (> {timeout}s, probably catastrophic backtracking): {rx[:80]}")
        try:
            r = json.loads(out.stdout.strip().splitlines()[-1])
        except Exception:
            return Result(0.0, False, "crash: " + out.stderr.strip()[-200:])
    if "err" in r:
        return Result(0.0, False, r["err"])
    wrong = r["nfp"] + r["nfn"]
    if wrong == 0:
        return Result(1.0, True, f"all {r['n']} strings correct")
    return Result(0.0, False, f"{wrong}/{r['n']} strings wrong; shortest wrongly accepted: "
                              f"{r['fp']!r}; shortest wrongly rejected: {r['fn']!r}")
