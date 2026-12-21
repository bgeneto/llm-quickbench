"""Hardest 'code' level: implement an interpreter for an invented mini-language from a precise spec.

The spec has several non-obvious quirks (each with 2-3 variants picked per item). Hidden tests exercise every
quirk; a generation-time mutation check guarantees that switching any single quirk to another variant changes the
result of at least 2 of the 40 tests. `interpret(lines, cfg)` is the parameterised reference: both the spec text and
the expected outputs derive from the same `cfg`.
"""
import inspect

from ..common import Item, fake_name, fake_word
from .code import run_tests

N_TESTS = 40
MAX_PROMPT = 4800


def interpret(lines, cfg, _info=None):
    """Reference interpreter (self-contained). `_info` (optional dict) receives generator diagnostics."""
    import re
    L = cfg["limit"]
    sens = cfg["mn_case"] == "sensitive"
    fold = cfg["reg_case"] == "insensitive"
    marker = cfg["marker"]
    nargs = {"set": 2, "add": 2, "sub": 2, "mul": 2, "div": 2, "push": 1, "pop": 1, "swap": 2,
             "out": 1, "skip": 3, "rep": 1, "end": 0, "dup": 0, "depth": 0}
    cmps = {"<": lambda x, y: x < y, ">": lambda x, y: x > y, "<=": lambda x, y: x <= y,
            ">=": lambda x, y: x >= y, "==": lambda x, y: x == y, "!=": lambda x, y: x != y}
    table = {}
    for role, word in cfg["mn"].items():
        table[word if sens else word.lower()] = role

    def num(t):
        return int(t) if re.fullmatch(r"-?[0-9]+", t) else None

    # parse: statements are (line number, role or None for unknown, operand tokens)
    st = []
    for no, raw in enumerate(lines, 1):
        s = raw
        if cfg["comment_end"]:
            k = s.find(marker)
            if k >= 0:
                s = s[:k]
        toks = s.split()
        if not toks:
            continue
        if not cfg["comment_end"] and toks[0][0] == marker:
            continue
        role = table.get(toks[0] if sens else toks[0].lower())
        if role is not None and len(toks) - 1 != nargs[role]:
            role = None
        st.append((no, role, toks[1:]))

    # static block matching
    match = {}
    opened = []
    unbalanced = False
    for i, (no, role, a) in enumerate(st):
        if role == "rep":
            opened.append(i)
        elif role == "end":
            if opened:
                j = opened.pop()
                match[j] = i
                match[i] = j
            else:
                unbalanced = True
    if opened:
        unbalanced = True
    if _info is not None:
        bad = unbalanced
        for i, (no, role, a) in enumerate(st):
            if role == "skip":
                for _n, r2, _a in st[i + 1:i + 1 + (num(a[2]) or 0)]:
                    if r2 in ("rep", "end"):
                        bad = True
        _info["bad"] = bad

    regs = {}
    stack = []
    out = []
    frames = {}

    def key(r):
        return r.lower() if fold else r

    def val(t):
        n = num(t)
        return n if n is not None else regs.get(key(t), cfg["unset"])

    def norm(x):
        if cfg["overflow"] == "clamp":
            return max(-L, min(L, x))
        return (x + L) % (2 * L + 1) - L

    def push(v):
        if len(stack) >= cfg["cap"]:
            if cfg["cap_mode"] == "drop_oldest":
                stack.pop(0)
                stack.append(v)
        else:
            stack.append(v)

    ip = 0
    steps = 0
    while ip < len(st) and steps < 3000:
        steps += 1
        cur = ip
        ip += 1
        no, role, a = st[cur]
        if role is None:
            out.append("ERR %d" % (no if cfg["err_lineno"] == "line" else cur + 1))
            if cfg["err_mode"] == "halt":
                break
        elif role == "set":
            regs[key(a[0])] = val(a[1])
        elif role in ("add", "sub", "mul", "div"):
            x = val(a[0])
            v = val(a[1])
            if role == "add":
                r = x + v
            elif role == "sub":
                r = x - v
            elif role == "mul":
                r = x * v
            else:
                if v == 0:
                    out.append("DIV")
                    if cfg["div_zero"] == "halt":
                        break
                    if cfg["div_zero"] == "zero":
                        regs[key(a[0])] = 0
                    continue
                if cfg["div_floor"] == "floor":
                    r = x // v
                else:
                    r = abs(x) // abs(v)
                    if (x < 0) != (v < 0):
                        r = -r
            regs[key(a[0])] = norm(r)
        elif role == "push":
            push(val(a[0]))
        elif role == "pop":
            if stack:
                regs[key(a[0])] = stack.pop()
            else:
                if cfg["pop_empty"] in ("default", "both"):
                    regs[key(a[0])] = cfg["pop_default"]
                if cfg["pop_empty"] in ("keep", "both"):
                    out.append("EMPTY")
        elif role == "swap":
            x = val(a[0])
            y = val(a[1])
            regs[key(a[0])] = y
            regs[key(a[1])] = x
        elif role == "out":
            out.append(val(a[0]))
        elif role == "dup":
            if stack:
                push(stack[-1])
            elif cfg["dup_empty"] == "zero":
                push(0)
        elif role == "depth":
            out.append(len(stack))
        elif role == "skip":
            k = num(a[2]) or 0
            if cmps[cfg["cmp"]](val(a[0]), val(a[1])):
                if cfg["skip_count"] == "code":
                    ip = cur + 1 + k
                else:
                    target = no + k
                    ip = cur + 1
                    while ip < len(st) and st[ip][0] <= target:
                        ip += 1
        elif role == "rep":
            n = val(a[0])
            if cur not in match:
                continue
            if n <= 0 and cfg["rep_nonpos"] == "skip":
                ip = match[cur] + 1
            else:
                frames[cur] = [0, n]
        elif role == "end":
            j = match.get(cur)
            if j is None or j not in frames:
                continue
            f = frames[j]
            f[0] += 1
            count = f[1] if cfg["rep_eval"] == "once" else val(st[j][2][0])
            if f[0] < count:
                ip = j + 1
            else:
                del frames[j]
    if _info is not None:
        _info["steps"] = steps
    return out


class _Retry(Exception):
    pass


# --------------------------------------------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------------------------------------------
OPTIONAL = ["add", "sub", "mul", "div", "pop", "swap", "skip", "rep", "dup", "depth"]
MARKERS = ["#", ";", "%", "~", "!", "@"]
LETTERS = "cdfghmnpqstuwxyz"   # never a placeholder letter (A B K R V) in either case
NEIGHBOR = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "!=", "!=": "=="}


def _make_cfg(rng):
    while True:
        # every item has jumps and loops, and pop (without it the stack contents cannot be observed)
        drop = rng.sample([r for r in OPTIONAL if r not in ("skip", "rep", "pop")], 3)
        keep = [r for r in OPTIONAL if r not in drop]
        if "add" in keep or "sub" in keep:
            break
    roles = ["set", "push", "out"] + keep
    rng.shuffle(roles)
    ordered = []
    for r in roles:
        ordered.append(r)
        if r == "rep":
            ordered.append("end")
    words, mn = [], {}
    for r in ordered:
        w = fake_word(rng)
        while w in words:
            w = fake_word(rng)
        words.append(w)
        mn[r] = w
    l1, l2 = rng.sample(LETTERS, 2)
    regs = [l1, l2, l1.upper(), l2.upper()]
    unset = rng.choice([-7, -3, -2, 2, 3, 4, 5, 6, 7, 9])
    pop_default = rng.choice([x for x in (-4, -1, 1, 8, 11, 12) if x != unset])
    return {
        "name": fake_name(rng),
        "mn": mn,
        "regs": regs,
        "marker": rng.choice(MARKERS),
        "comment_end": rng.random() < 0.5,
        "mn_case": rng.choice(["insensitive", "sensitive"]),
        "reg_case": "sensitive",
        "limit": rng.choice([50, 99, 100, 127, 200]),
        "overflow": rng.choice(["clamp", "wrap"]),
        "div_floor": rng.choice(["floor", "trunc"]),
        "div_zero": rng.choice(["zero", "keep", "halt"]),
        "unset": unset,
        "pop_empty": rng.choice(["default", "keep", "both"]),
        "pop_default": pop_default,
        "cap": rng.choice([3, 4]),
        "cap_mode": rng.choice(["drop_oldest", "ignore"]),
        "skip_count": "code",
        "rep_eval": rng.choice(["once", "each"]),
        "rep_nonpos": "skip",
        "err_mode": rng.choice(["continue", "halt"]),
        "err_lineno": "line",
        "dup_empty": "nop",
        "cmp": rng.choice(["<", ">", "<=", ">=", "==", "!="]),
    }


def _mutants(cfg):
    """All (key, alternative value) switches that are relevant for this item."""
    has = cfg["mn"].__contains__
    ms = []

    def cat(k, opts, cond=True):
        if cond:
            for o in opts:
                if o != cfg[k]:
                    ms.append((k, o))

    cat("mn_case", ["insensitive", "sensitive"])
    cat("reg_case", ["sensitive", "insensitive"])
    cat("comment_end", [False, True])
    cat("err_mode", ["continue", "halt"])
    cat("err_lineno", ["line", "stmt"])
    ms.append(("unset", 0))
    cat("div_floor", ["floor", "trunc"], has("div"))
    cat("div_zero", ["zero", "keep", "halt"], has("div"))
    cat("overflow", ["clamp", "wrap"])
    ms.append(("limit", cfg["limit"] + 1))
    cat("pop_empty", ["default", "keep", "both"], has("pop"))
    if has("pop") and cfg["pop_empty"] != "keep":
        ms.append(("pop_default", 0))
    cat("cap_mode", ["drop_oldest", "ignore"])
    ms.append(("cap", cfg["cap"] - 1))
    ms.append(("cap", cfg["cap"] + 1))
    cat("dup_empty", ["nop", "zero"], has("dup"))
    cat("skip_count", ["code", "all"], has("skip"))
    if has("skip"):
        ms.append(("cmp", NEIGHBOR[cfg["cmp"]]))
    cat("rep_eval", ["once", "each"], has("rep"))
    cat("rep_nonpos", ["skip", "once"], has("rep"))
    return ms


# --------------------------------------------------------------------------------------------------------------
# program generator
# --------------------------------------------------------------------------------------------------------------
WEIGHTS = {"set": 3, "add": 2, "sub": 2, "mul": 1.5, "div": 2, "push": 2.5, "pop": 2, "swap": 1, "out": 4,
           "skip": 1.5, "rep": 1.2, "dup": 1, "depth": 1}
DEFAULT_BIAS = dict(w={}, big=0.15, neg=0.25, upper=0.12, blank=0.07, comment=0.09, unk=0.04, wrong=0.03,
                    trail=0.07, zero=0.05, eq=0.2, hot=0.6, repzero=0.1, lit_rep=0.6, dec=0.3, hotcase=False)
_SW = {"div": 6, "set": 2, "out": 3}
_OW = {"add": 3, "mul": 4, "sub": 3, "out": 3}
_SK = {"skip": 6, "out": 3}
_CAP = {"push": 6, "dup": 3, "depth": 2, "pop": 2}
_ERR = dict(unk=0.25, wrong=0.1, blank=0.2, comment=0.2)
PROFILES = {
    "div_floor": dict(w=_SW, neg=0.5, big=0.05),
    "div_zero": dict(w=_SW, zero=0.4),
    "overflow": dict(w=_OW, big=0.5),
    "limit": dict(w=_OW, big=0.5),
    "pop_empty": dict(w={"pop": 6, "push": 0.7, "out": 3}),
    "pop_default": dict(w={"pop": 6, "push": 0.7, "out": 3}),
    "unset": dict(w={"set": 0.3, "out": 3, "add": 2}, hot=0.4),
    "cap_mode": dict(w=_CAP),
    "cap": dict(w=_CAP),
    "dup_empty": dict(w={"dup": 5, "pop": 2.5, "push": 0.4, "depth": 3}),
    "skip_count": dict(w=_SK, blank=0.25, comment=0.25, eq=0.4),
    "cmp": dict(w=_SK, eq=0.6),
    "rep_eval": dict(w={"rep": 5, "sub": 3, "add": 2, "out": 3}, lit_rep=0.3, dec=0.8),
    "rep_nonpos": dict(w={"rep": 5, "out": 3}, repzero=0.5),
    "err_mode": _ERR,
    "err_lineno": _ERR,
    "comment_end": dict(trail=0.4, comment=0.15),
    "mn_case": dict(upper=0.6),
    "reg_case": dict(hotcase=True, hot=0.9, w={"set": 3, "out": 4}),
}
COMMENT_WORDS = ["note", "todo", "loop", "fix", "check", "here", "later", "5", "x"]


class _Gen:
    def __init__(self, rng, cfg, bias):
        self.r = rng
        self.cfg = cfg
        self.b = dict(DEFAULT_BIAS)
        self.b.update(bias)
        self.roles = [r for r in cfg["mn"] if r != "end"]
        self.simple = [r for r in self.roles if r not in ("rep", "skip")]
        regs = cfg["regs"]
        self.hot = [regs[0], regs[2]] if self.b["hotcase"] else rng.sample(regs, 2)
        self.known = list(cfg["mn"].values())

    # operands
    def reg(self):
        r = self.r
        return r.choice(self.hot) if r.random() < self.b["hot"] else r.choice(self.cfg["regs"])

    def lit(self):
        r, L = self.r, self.cfg["limit"]
        if r.random() < self.b["big"]:
            v = r.randint(L // 3, L)
            return str(v if r.random() < 0.6 else -v)
        v = r.randint(0, 12)
        return str(-v if r.random() < self.b["neg"] else v)

    def val(self):
        return self.reg() if self.r.random() < 0.5 else self.lit()

    # formatting
    def mn(self, role):
        w = self.cfg["mn"][role]
        p = self.b["upper"]
        if self.cfg["mn_case"] == "sensitive":
            if role in ("rep", "end"):
                return w
            p *= 0.5
        if self.r.random() < p:
            c = self.r.randint(0, 2)
            return [w.upper(), w.capitalize(), "".join(ch.upper() if i % 2 else ch for i, ch in enumerate(w))][c]
        return w

    def fmt(self, toks):
        r = self.r
        s = " " * r.randint(1, 4) if r.random() < 0.25 else ""
        s += toks[0]
        for t in toks[1:]:
            s += (" " * r.randint(2, 3)) if r.random() < 0.15 else " "
            s += t
        if r.random() < 0.15:
            s += " " * r.randint(1, 3)
        return s

    def fill(self, out):
        r, b = self.r, self.b
        if r.random() < b["blank"]:
            out.append(r.choice(["", "", "   ", " "]))
        if r.random() < b["comment"]:
            mk = self.cfg["marker"]
            words = [r.choice(COMMENT_WORDS + self.known + self.cfg["regs"]) for _ in range(r.randint(1, 3))]
            s = mk + (" " if r.random() < 0.7 else "") + " ".join(words)
            out.append((" " * r.randint(1, 3) if r.random() < 0.2 else "") + s)

    # statements
    def toks(self, role):
        m = self.mn(role)
        b = self.b
        if role == "set":
            return [m, self.reg(), self.val()]
        if role in ("add", "sub"):
            return [m, self.reg(), self.lit() if self.r.random() < 0.7 else self.val()]
        if role == "mul":
            v = self.lit() if (b["big"] > 0.3 or self.r.random() < 0.15) else str(self.r.randint(-3, 4))
            return [m, self.reg(), v if self.r.random() < 0.8 else self.reg()]
        if role == "div":
            x = self.r.random()
            if x < b["zero"]:
                d = "0"
            elif x < 0.3 + b["zero"]:
                d = self.reg()
            else:
                d = str(self.r.choice([-1, 1]) * self.r.randint(1, 6))
            return [m, self.reg(), d]
        if role in ("push", "out"):
            return [m, self.val()]
        if role == "pop":
            return [m, self.reg()]
        if role == "swap":
            a = self.reg()
            c = self.r.choice(self.cfg["regs"])
            while c == a:
                c = self.r.choice(self.cfg["regs"])
            return [m, a, c]
        return [m]            # dup, depth

    def decorate(self, toks, role):
        r, b = self.r, self.b
        x = r.random()
        if x < b["unk"]:
            w = fake_word(r)
            while w in self.known:
                w = fake_word(r)
            return [w] + [r.choice([self.reg(), self.lit()]) for _ in range(r.randint(0, 3))]
        x -= b["unk"]
        if x < b["wrong"]:
            if len(toks) > 1 and r.random() < 0.5:
                return toks[:-1]
            return toks + [self.lit()]
        x -= b["wrong"]
        if x < b["trail"]:
            mk = self.cfg["marker"]
            return toks + ([mk, r.choice(COMMENT_WORDS)] if r.random() < 0.5 else [mk + r.choice(COMMENT_WORDS)])
        return toks

    def stmt(self, role):
        return self.fmt(self.decorate(self.toks(role), role))

    def pick(self, depth):
        ws = []
        for r in self.roles:
            if r == "rep" and depth >= 2:
                continue
            ws.append((r, WEIGHTS[r] * self.b["w"].get(r, 1)))
        x = self.r.random() * sum(w for _, w in ws)
        for r, w in ws:
            x -= w
            if x <= 0:
                return r
        return ws[-1][0]

    def block(self, out, target, depth):
        r, b = self.r, self.b
        while len(out) < target:
            self.fill(out)
            role = self.pick(depth)
            if role == "skip":
                k = r.randint(1, 3)
                a = self.val()
                x = r.random()
                if x < b["eq"]:
                    c = a
                elif x < b["eq"] * 1.7 and a.lstrip("-").isdigit():
                    c = str(int(a) + r.choice([-1, 1]))
                else:
                    c = self.val()
                out.append(self.fmt(self.decorate([self.mn("skip"), a, c, str(k)], "skip")))
                for _ in range(k):
                    self.fill(out)
                    out.append(self.stmt(r.choice(self.simple)))
            elif role == "rep":
                x = r.random()
                if x < b["repzero"]:
                    cnt = str(r.choice([0, -1, -2]))
                elif r.random() < b["lit_rep"]:
                    cnt = str(r.randint(1, 4))
                else:
                    cnt = self.reg()
                out.append(self.fmt([self.mn("rep"), cnt]))
                if not cnt.lstrip("-").isdigit() and r.random() < b["dec"]:
                    out.append(self.fmt([self.mn("sub"), cnt, "1"] if "sub" in self.cfg["mn"]
                                        else [self.mn("add"), cnt, "-1"]))
                self.block(out, len(out) + r.randint(1, 4), depth + 1)
                self.fill(out)
                out.append(self.fmt([self.mn("end")]))
            else:
                out.append(self.stmt(role))
        return out


def _gen(rng, cfg, bias, lo=3, hi=22):
    g = _Gen(rng, cfg, bias)
    out = []
    n = 0 if (not bias and rng.random() < 0.03) else rng.randint(lo, hi)
    g.block(out, n, 0)
    if rng.random() < 0.3:
        g.fill(out)
    return out


def _idiom(rng, cfg, key):
    """Program around a sequence that exposes a rule random programs rarely reach (full stack, overflow)."""
    g, mn, L, cap = _Gen(rng, cfg, {}), cfg["mn"], cfg["limit"], cfg["cap"]
    if key in ("cap", "cap_mode"):
        seq = [[mn["push"], str(v)] for v in rng.sample(range(1, L + 1), cap + rng.randint(1, 2))]
        for _ in range(rng.randint(2, cap + 1)):
            r = g.reg()
            seq += [[mn["pop"], r], [mn["out"], r]]
    else:
        r, op = g.reg(), rng.choice([o for o in ("add", "sub") if o in mn])
        v = rng.randint(L - 9, L)
        seq = [[mn["set"], r, str(v if op == "add" else -v)], [mn[op], r, str(rng.randint(10, 20))], [mn["out"], r]]
    return _gen(rng, cfg, {}, 2, 6) + [g.fmt(t) for t in seq] + _gen(rng, cfg, {}, 2, 5)


def _run(lines, cfg):
    """Expected output, or None if the program violates the guarantees promised in the spec."""
    if len(lines) > 25:
        return None
    info = {}
    out = interpret(lines, cfg, info)
    if info["bad"] or info["steps"] >= 2000 or len(out) > 60:
        return None
    return out


def _build_tests(rng, cfg, muts):
    mcfgs = [dict(cfg, **{k: v}) for k, v in muts]
    tests, seen, cnt = [], [], [0] * len(muts)

    def add(lines, exp):
        tests.append((lines, exp))
        seen.append(tuple(lines))
        for j, mc in enumerate(mcfgs):
            if interpret(lines, mc) != exp:
                cnt[j] += 1

    add([], [])
    tries = 0
    while len(tests) < 14 and tries < 400:
        tries += 1
        prog = _gen(rng, cfg, {})
        exp = _run(prog, cfg)
        if exp is None or tuple(prog) in seen or (len(exp) < 3 and rng.random() < 0.8):
            continue
        add(prog, exp)
    for j, (k, v) in enumerate(muts):
        tries = 0
        while cnt[j] < 2:
            tries += 1
            if tries > 150:
                raise _Retry()
            if k in ("cap", "cap_mode", "overflow", "limit") and rng.random() < 0.7:
                prog = _idiom(rng, cfg, k)
            else:
                prog = _gen(rng, cfg, PROFILES[k], 8, 24)
            exp = _run(prog, cfg)
            if exp is None or tuple(prog) in seen or interpret(prog, mcfgs[j]) == exp:
                continue
            add(prog, exp)
    if len(tests) > 32:
        raise _Retry()
    tries = 0
    while len(tests) < N_TESTS:
        tries += 1
        if tries > 600:
            raise _Retry()
        prog = _gen(rng, cfg, {})
        exp = _run(prog, cfg)
        if exp is None or tuple(prog) in seen or (len(exp) < 3 and rng.random() < 0.85):
            continue
        add(prog, exp)
    rng.shuffle(tests)
    return tests


def _make_example(rng, cfg, muts):
    mcfgs = [dict(cfg, **{k: v}) for k, v in muts]
    best = None
    for _ in range(500):
        prog = _gen(rng, cfg, dict(comment=0.15, blank=0.08), 6, 12)
        if not 8 <= len(prog) <= 14:
            continue
        exp = _run(prog, cfg)
        if (exp is None or not 3 <= len(exp) <= 12 or any(s != s.strip() for s in prog)
                or sum(isinstance(x, str) for x in exp) > 1):
            continue
        keys = []
        for (k, _v), mc in zip(muts, mcfgs):
            if k not in keys and interpret(prog, mc) != exp:
                keys.append(k)
        if 2 <= len(keys) <= 4:
            return prog, exp
        if best is None and keys:
            best = (prog, exp)
    if best is None:
        raise _Retry()
    return best


# --------------------------------------------------------------------------------------------------------------
# spec text
# --------------------------------------------------------------------------------------------------------------
ARGS = {"set": "R V", "add": "R V", "sub": "R V", "mul": "R V", "div": "R V", "push": "V", "pop": "R",
        "swap": "R1 R2", "out": "V", "skip": "A B K", "rep": "V", "end": "", "dup": "", "depth": ""}


def _spec(cfg, ex_lines, ex_out):
    mn = cfg["mn"]
    has = mn.__contains__

    def m(r):
        return "`%s`" % mn[r]

    L, mk, regs = cfg["limit"], cfg["marker"], cfg["regs"]
    desc = {
        "set": "R = V", "add": "R = R + V", "sub": "R = R - V", "mul": "R = R * V",
        "div": "R = R / V (integer division, see rules)", "push": "put V on top of the stack",
        "pop": "remove the top of the stack and store it in R",
        "swap": "exchange the values of R1 and R2 (always two different registers)",
        "out": "output the value of V",
        "skip": "if A %s B, skip the next K instruction lines" % cfg["cmp"],
        "rep": "start a block, closed by the matching %s line" % mn.get("end", "end"),
        "end": "close the block opened by the matching %s line" % mn.get("rep", "rep"),
        "dup": "push a copy of the top of the stack", "depth": "output the number of values on the stack",
    }
    head = (
        f'Write a Python function `solve(lines: list[str]) -> list` that interprets a program in the toy language '
        f'"{cfg["name"]}" and returns everything it outputs, in order (integers as int, messages as str). '
        '`lines` holds the program, one source line per element, without newline characters. '
        "Execution starts at the first instruction line and goes down, one instruction line at a time, until the "
        f"last one is done. There are four integer registers ({', '.join(regs)}) and one stack of integers.\n\n"
        "Instructions (R, R1, R2 = a register; V, A, B = a value, i.e. an integer literal such as 7 or -3, or a "
        "register; K = a positive integer literal):\n")
    rows = []
    for r in mn:
        rows.append("  " + f"{mn[r]} {ARGS[r]}".strip().ljust(20) + " " + desc[r])
    table = "\n".join(rows)

    rules = []
    if cfg["comment_end"]:
        rules.append(f'Comments: the marker is "{mk}". On every line, the marker and everything after it is '
                     'ignored; the rest of the line is processed normally.')
    else:
        rules.append(f'Comments: the marker is "{mk}". A line whose first non-space character is the marker is a '
                     'comment line. Anywhere else the marker is an ordinary character, part of a token.')
    rules.append("Blank lines (empty, or only spaces once comments are removed) and comment lines do nothing and "
                 "are not instruction lines; every other line is an instruction line, even an invalid one. Tokens "
                 "are separated by one or more spaces; leading and trailing spaces are allowed.")
    if cfg["mn_case"] == "insensitive":
        w0 = mn["set"]
        rules.append(f'Mnemonics are case-insensitive ("{w0.upper()}", "{w0.capitalize()}" and "{w0}" are the '
                     f"same). Register names are case-sensitive: {regs[0]} and {regs[2]} are different registers.")
    else:
        rules.append("Mnemonics must be written exactly as in the table; any other capitalisation makes the line "
                     f"an unknown instruction. Register names are case-sensitive: {regs[0]} and {regs[2]} are "
                     "different registers.")
    rules.append(f"A register that was never assigned reads as {cfg['unset']} wherever its value is read (as a value, as "
                 "the register operand of an arithmetic instruction, in a swap, ...). Reading does not assign it; every instruction that writes a "
                 "register assigns it.")
    err = ("execution continues with the next instruction line" if cfg["err_mode"] == "continue"
           else "the program stops immediately (nothing more is executed)")
    rules.append("An instruction line is unknown if its first token is not a mnemonic of the table, or if it does "
                 "not have exactly the number of operands shown in the table (when the count is right the operands "
                 "are always valid). Executing an unknown line outputs the string \"ERR n\", where n is the "
                 "1-based position of that line in `lines` (blank and comment lines are counted), and then " + err +
                 ".")
    ops = ", ".join(m(r) for r in ("add", "sub", "mul", "div") if has(r))
    if cfg["overflow"] == "clamp":
        ov = "values above %d become %d and values below -%d become -%d" % (L, L, L, L)
    else:
        ov = (f"a result x is replaced by ((x + {L}) mod {2 * L + 1}) - {L}, where mod is the mathematical "
              f"non-negative remainder (Python's % on ints)")
    rules.append(f"The result of each of {ops} is brought into [-{L}, {L}] before it is stored: {ov}. Literals in programs "
                 f"always lie in [-{L}, {L}].")
    if has("div"):
        dz = {"zero": 'R is set to 0 and the string "DIV" is output',
              "keep": 'R keeps its value and the string "DIV" is output',
              "halt": 'the string "DIV" is output, R keeps its value and the program stops immediately'}[
            cfg["div_zero"]]
        rd = ("rounded toward negative infinity (-7 / 2 = -4)" if cfg["div_floor"] == "floor"
              else "rounded toward zero (-7 / 2 = -3)")
        rules.append(f"{m('div')} divides as integers, {rd}. If V is 0, {dz}.")
    stack = [f"The stack starts empty and holds at most {cfg['cap']} values."]
    full = ("the oldest (bottom) value is discarded and the new one is put on top" if cfg["cap_mode"] == "drop_oldest"
            else "the instruction does nothing")
    stack.append(f"{m('push')}{' and ' + m('dup') if has('dup') else ''}: if the stack is full, {full}.")
    if has("dup"):
        stack.append(f"{m('dup')} on an empty stack does nothing.")
    if has("pop"):
        pe = {"default": f"R is set to {cfg['pop_default']}",
              "keep": 'R keeps its value and the string "EMPTY" is output',
              "both": f'R is set to {cfg["pop_default"]} and the string "EMPTY" is output'}[cfg["pop_empty"]]
        stack.append(f"{m('pop')} on an empty stack: {pe}.")
    rules.append(" ".join(stack))
    if has("skip"):
        rules.append(f"{m('skip')}: when the comparison holds, the next K instruction lines are skipped completely "
                     "(not executed, no output, not even ERR) and execution resumes after them. Only instruction "
                     "lines are counted: blank and comment lines never are, unknown lines are. If fewer than K "
                     "instruction lines remain, the program ends." +
                     (f" None of those K lines is ever a {m('rep')} or {m('end')} line." if has("rep") else ""))
    if has("rep"):
        if cfg["rep_eval"] == "once":
            ev = (f"V is read once, at that moment: if it is <= 0 the whole block is skipped (execution continues "
                  f"after the matching {m('end')} line); otherwise the body runs exactly that many times in total, "
                  "whatever happens to V inside the body.")
        else:
            ev = (f"V is read: if it is <= 0 the whole block is skipped (execution continues after the matching "
                  f"{m('end')} line); otherwise the body runs once. Each time the matching {m('end')} line is "
                  "reached, V is read again: if the number of passes completed so far is less than the value just "
                  f"read, the body runs again, otherwise execution continues after the {m('end')} line.")
        rules.append(f"{m('rep')} / {m('end')}: blocks may nest and are always balanced. When a {m('rep')} line "
                     f"executes, {ev}")
    rules.append("Every program terminates: no test executes more than 2000 instruction lines (skipped lines "
                 "do not count).")
    order = list(range(len(rules)))
    return head, table, rules, order


def _build_prompt(rng, cfg, ex_lines, ex_out):
    head, table, rules, order = _spec(cfg, ex_lines, ex_out)
    rng.shuffle(order)
    ex = ("solve([\n" + ",\n".join("    " + _q(s) for s in ex_lines) + "\n]) == " + repr(ex_out))
    return (head + table + "\n\nRules (all of them apply):\n" + "\n".join("- " + rules[i] for i in order) +
            "\n\nExample:\n" + ex +
            "\n\nReturn only the function (imports allowed) in a single ```python code block. No explanations "
            "needed.")


def _q(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _standalone(cfg):
    return (inspect.getsource(interpret) + "\n\nCFG = " + repr(cfg) +
            "\n\n\ndef solve(lines):\n    return interpret(lines, CFG)\n")


def _answer(cfg):
    return "```python\n" + _standalone(cfg) + "```"


def _build_item(rng):
    cfg = _make_cfg(rng)
    muts = _mutants(cfg)
    tests = _build_tests(rng, cfg, muts)
    ex_lines, ex_out = _make_example(rng, cfg, muts)
    prompt = _build_prompt(rng, cfg, ex_lines, ex_out)
    if len(prompt) > MAX_PROMPT:
        raise _Retry()
    k, v = rng.choice(muts)
    return prompt, tests, _answer(cfg), _answer(dict(cfg, **{k: v}))


def generate(rng, n, level=5):
    items = []
    for i in range(n):
        for _ in range(60):
            try:
                prompt, tests, oracle, near = _build_item(rng)
                break
            except _Retry:
                continue
        else:
            raise RuntimeError("minilang: could not build an item")

        def check(resp, tests=tests):
            return run_tests(resp.text, tests)

        items.append(Item(f"code-{i:02d}", "code", [{"role": "user", "content": prompt}], check,
                          expected=f"{len(tests)} hidden tests", max_tokens=8192,
                          extra={"oracle": oracle, "near_miss": near}))
    return items
