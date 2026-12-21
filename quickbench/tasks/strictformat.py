"""Instruction following, hardest level: a tiny text under exact, countable constraints.

Always present: exact line count, exact words per line, an acrostic and a lipogram.
Plus three rules sampled from a pool of extra constraints.  Every item ships with a
witness text (built from an embedded word bank) that proves the rule set is feasible.
"""
import re
import string

from ..common import Item, Result, fake_name
from .ifeval import TOPICS

# --------------------------------------------------------------------------- word bank

_BANK_TEXT = """
able acorn adore agree alarm amber anchor ankle apple arrow autumn artist asleep attic avenue ancient adventure actor atlas
answer almost
baker balloon barrel basket beach beacon bell bench bird blanket blue bold bottle bridge bright brook brush button bundle
border bloom boat bread
cabin candle canyon carpet castle cedar chair cheese circle cloud coffee copper cotton crown crumb curious cliff clock
canvas compass courage clever
dawn daisy dance desert dinner dolphin dragon dream drift drum dusty dock door dune dwell delight doctor diamond damp dozen
fable falcon feather fence ferry field finger flame flower forest fossil fresh frost fruit fabric famous fiddle fortune fog
furnace
garden gentle ginger glass glove gold grain grape grass gravel green guitar gate ghost giant glow grove galaxy granite gather
harbor harvest hammer hat hazel heart hedge hill honey horizon house humble hunter hall hush hollow hero history hungry hand
ladder lake lamp lantern leaf lemon letter light lily linen lion lively lunch lute ledger legend library lodge loyal lyric
magic maple marble market meadow melon mirror mist moon morning mosaic mountain music mural muffin mellow motor mango mighty
mud
napkin narrow nectar needle nest night noble north notebook novel nugget nurse nutmeg neat noon nimble nickel noodle navy
nature
paddle paper parade pebble pencil pepper pillow planet pocket pond puzzle pumpkin painter palace peach piano pearl plum
prairie proud
rabbit rain ribbon river robin rocket roof rose rowboat rust rhythm ruby ramble ranch raven reed rider ripple rooster rough
saddle sailor salad sand scarf season shadow shell silver singer sketch sky snow spice spring stone storm sunset swift
stream soup
table tailor teacup thimble thunder ticket tiger timber tomato tower trail travel tulip tunnel turtle twilight tent tale
thread trumpet
wagon walnut water weaver wheat whisper willow window winter wolf wonder wool wreath wander warm wild wise world wrench wharf
eagle earth echo ember emerald engine evening elder elm empty easy eager edge entry envelope
iceberg idea igloo island ivory ink iron ivy indigo inch image inn instant
oak oasis ocean olive orbit orchard otter owl onion opal orange outdoor oven oyster open omen
jacket jade jam jar jelly jewel journey jungle juniper
kettle key kind kingdom kitchen kite kitten knot knife
valley velvet village violin vine visit voyage vessel vivid
yarn yellow yard yearly young
zebra zephyr zigzag
umbrella unity upland usual urban
quartz quiet quill quilt
blueberry butterfly chocolate dandelion fireplace sunflower
"""

BANK = list(dict.fromkeys(_BANK_TEXT.split()))

LIPOS = ["s", "t", "r", "n", "o", "i", "a"]
TARGET_ALPHABET = "abcdefghilmnoprstw"          # letters that commonly start English words
VOWELS = "aeio"
OPTIONAL = ["placed", "unique", "maxlen", "endpunct", "alpha_last", "longcount", "initial"]
BASE = ["lines", "words", "acrostic", "lipogram"]

REAL_TARGETS = [
    "bridge", "castle", "candle", "border", "forest", "garden", "harbor", "helmet", "ponder", "shore", "water", "stone",
    "dream", "plant", "bread", "charm", "shine", "light", "river", "melon", "tower", "brisk", "cloth", "frost", "glade",
    "march", "plain", "storm", "wheel", "flame", "ocean", "lamp", "moon", "rain", "gold", "fire", "bird", "mist", "wind",
    "pond", "sand", "tide", "calm", "bell", "door", "heron", "metal", "noble", "ladle", "table",
]

_LETTERS = re.compile(r"[A-Za-z]+")
_BODY = re.compile(r"[A-Za-z]+(?: [A-Za-z]+)*")
_PUNCT = ".,!?;:"
_ASCII = string.ascii_letters

INTRO = ("A word is a maximal run of letters (A-Z, a-z). Within a line, words are separated by exactly one space, with no "
         "space at the start or end of a line. Besides letters and those single spaces, the only characters allowed are "
         "the end-of-line punctuation marks that a rule below explicitly requires; there are no digits, hyphens, "
         "apostrophes, commas or other symbols.")


def _initial_counts(pool):
    counts = {}
    for w in pool:
        counts[w[0]] = counts.get(w[0], 0) + 1
    return counts


def _ok_initials(lipo):
    """Letters (from the target alphabet) with at least 5 bank candidates once the lipogram letter is banned."""
    counts = _initial_counts([w for w in BANK if lipo not in w])
    return [c for c in TARGET_ALPHABET if c != lipo and counts.get(c, 0) >= 5]


_OK = {lp: _ok_initials(lp) for lp in LIPOS}


# --------------------------------------------------------------------------- text helpers

def _render(wl, marks):
    out = []
    for ws, m in zip(wl, marks):
        words = list(ws)
        words[0] = words[0].capitalize()
        out.append(" ".join(words) + m)
    return "\n".join(out)


def _normalise(text):
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [l.rstrip() for l in t.split("\n")]

    def trim(ls):
        while ls and not ls[0]:
            ls = ls[1:]
        while ls and not ls[-1]:
            ls = ls[:-1]
        return ls

    lines = trim(lines)
    if (len(lines) >= 2 and lines[0].lstrip().startswith("```") and lines[-1].strip() == "```"
            and not any("```" in l for l in lines[1:-1])):
        lines = trim(lines[1:-1])
    return lines


def _short(s, n=40):
    return s if len(s) <= n else s[:n - 3] + "..."


# --------------------------------------------------------------------------- rule text

def _rule_text(r, N):
    tag = r["tag"]
    if tag == "lines":
        return (f"The text has exactly {N} lines: no blank lines, and nothing before the first line or after the last "
                f"line (no title, no notes, no commentary).")
    if tag == "words":
        return "Words per line: " + ", ".join(f"line {k + 1} has exactly {w} words" for k, w in enumerate(r["wc"])) + "."
    if tag == "acrostic":
        t = r["target"].upper()
        return (f"Acrostic: the first letters of the lines, read from top to bottom, spell \"{t}\" "
                f"(" + ", ".join(f"line {k + 1} starts with {c}" for k, c in enumerate(t)) + ").")
    if tag == "lipogram":
        return f"Lipogram: the letter \"{r['letter']}\" (upper or lower case) must not appear anywhere in the text."
    if tag == "placed":
        parts = [f"word {p} of line {k} must be \"{w}\"" for k, p, w in r["items"]]
        return "Placed words: " + " and ".join(parts) + " (upper or lower case both accepted)."
    if tag == "unique":
        return "No word may appear more than once in the whole text (upper and lower case count as the same word)."
    if tag == "maxlen":
        return f"No word may be longer than {r['m']} letters."
    if tag == "endpunct":
        special = [k + 1 for k, m in enumerate(r["marks"]) if m != "."]
        mark = next(m for m in r["marks"] if m != ".")
        which = (f"Line {special[0]} ends" if len(special) == 1 else f"Lines {special[0]} and {special[1]} end")
        return (f"{which} with '{mark}', all other lines end with '.'. Each line ends with exactly one punctuation mark "
                f"and there is no other punctuation anywhere in the text.")
    if tag == "alpha_last":
        return ("The last words of the lines are in strict alphabetical order from line 1 to line "
                f"{N}: each line's last word comes alphabetically after the previous line's last word (no two equal; "
                "ignore upper/lower case).")
    if tag == "longcount":
        return (f"Exactly {r['q']} words in the whole text have {r['k']} or more letters (counting repeats); every other "
                f"word has fewer than {r['k']} letters.")
    if tag == "initial":
        L = r["letter"]
        return (f"Every line contains exactly one word that starts with the letter \"{L}\" (upper or lower case). The "
                f"first word of a line counts like any other word, so on a line whose acrostic letter is {L.upper()} "
                f"its first word is that word and no other word of the line may start with {L.upper()}.")
    raise ValueError(tag)


# --------------------------------------------------------------------------- grading

def _grade(text, spec):
    """Returns [(tag, failure_message_or_None)] in rule order."""
    N, wc, target, lipo = spec["N"], spec["wc"], spec["target"], spec["lipo"]
    rules = spec["rules"]
    by_tag = {r["tag"]: r for r in rules}
    lines = _normalise(text)
    if not lines:
        return [(r["tag"], "empty answer") for r in rules]
    ok_lines = len(lines) == N
    whole = "\n".join(lines)
    linewords = [_LETTERS.findall(l) for l in lines]
    allwords = [w.lower() for ws in linewords for w in ws]
    has_end = "endpunct" in by_tag
    need = f"needs exactly {N} lines, got {len(lines)}"
    out = []

    for r in rules:
        tag = r["tag"]
        msg = None
        if tag == "lines":
            if not ok_lines:
                msg = f"got {len(lines)} lines, want {N}"
            else:
                blank = [k + 1 for k, l in enumerate(lines) if not l.strip()]
                if blank:
                    msg = f"line {blank[0]} is blank"
        elif tag == "words":
            if not ok_lines:
                msg = need
            else:
                bad = []
                for k, line in enumerate(lines):
                    body = line[:-1] if (has_end and line and line[-1] in _PUNCT) else line
                    if not _BODY.fullmatch(body):
                        bad.append(f"line {k + 1} has invalid characters or spacing {_short(line)!r}")
                    else:
                        c = len(body.split(" "))
                        if c != wc[k]:
                            bad.append(f"line {k + 1} has {c}, want {wc[k]}")
                if bad:
                    msg = ", ".join(bad)
        elif tag == "acrostic":
            firsts = "".join(l[0].lower() if l and l[0] in _ASCII else "?" for l in lines)
            if firsts != target:
                msg = f"first letters spell {firsts!r}, want {target!r}"
        elif tag == "lipogram":
            n = whole.lower().count(lipo)
            if n:
                where = [k + 1 for k, l in enumerate(lines) if lipo in l.lower()]
                msg = f"letter {lipo!r} appears {n} times (lines {','.join(map(str, where[:4]))})"
        elif tag == "placed":
            if not ok_lines:
                msg = need
            else:
                bad = []
                for k, p, w in r["items"]:
                    ws = linewords[k - 1]
                    got = ws[p - 1].lower() if p <= len(ws) else None
                    if got != w:
                        bad.append(f"word {p} of line {k} is {got!r}, want {w!r}")
                if bad:
                    msg = ", ".join(bad)
        elif tag == "unique":
            cnt = {}
            for w in allwords:
                cnt[w] = cnt.get(w, 0) + 1
            dups = [f"{w!r} x{c}" for w, c in cnt.items() if c > 1]
            if dups:
                msg = "repeated words: " + ", ".join(dups[:4])
        elif tag == "maxlen":
            longw = [f"{w!r} ({len(w)})" for w in allwords if len(w) > r["m"]]
            if not allwords:
                msg = "no words"
            elif longw:
                msg = f"words longer than {r['m']}: " + ", ".join(longw[:4])
        elif tag == "endpunct":
            if not ok_lines:
                msg = need
            else:
                bad = []
                for k, line in enumerate(lines):
                    want = r["marks"][k]
                    extra = [c for c in line[:-1] if c not in _ASCII and c != " "]
                    if not line or line[-1] != want:
                        bad.append(f"line {k + 1} ends with {line[-1:]!r}, want {want!r}")
                    elif extra:
                        bad.append(f"line {k + 1} has extra punctuation {extra[0]!r}")
                if bad:
                    msg = ", ".join(bad)
        elif tag == "alpha_last":
            if not ok_lines:
                msg = need
            else:
                last = [ws[-1].lower() if ws else "" for ws in linewords]
                bad = [f"line {k + 1} last word {last[k]!r} does not come after {last[k - 1]!r}"
                       for k in range(N) if not last[k] or (k > 0 and not last[k] > last[k - 1])]
                if bad:
                    msg = ", ".join(bad[:3])
        elif tag == "longcount":
            c = sum(1 for w in allwords if len(w) >= r["k"])
            if c != r["q"]:
                msg = f"found {c} words with {r['k']}+ letters, want {r['q']}"
        elif tag == "initial":
            if not ok_lines:
                msg = need
            else:
                L = r["letter"]
                bad = []
                for k, ws in enumerate(linewords):
                    c = sum(1 for w in ws if w[0].lower() == L)
                    if c != 1:
                        bad.append(f"line {k + 1} has {c} words starting with {L!r}, want 1")
                if bad:
                    msg = ", ".join(bad)
        out.append((tag, msg))
    return out


def _failed(text, spec):
    return [t for t, m in _grade(text, spec) if m]


# --------------------------------------------------------------------------- witness search

def _witness(rng, spec):
    """Randomised role assignment + greedy fill; returns list of lowercase word lists or None."""
    N, wc, target, lipo = spec["N"], spec["wc"], spec["target"], spec["lipo"]
    rl = {r["tag"]: r for r in spec["rules"]}
    pool = [w for w in BANK if lipo not in w]
    if "maxlen" in rl:
        pool = [w for w in pool if len(w) <= rl["maxlen"]["m"]]
    fixed = {}
    if "placed" in rl:
        for k, p, w in rl["placed"]["items"]:
            fixed[(k - 1, p - 1)] = w
    Lr = rl["initial"]["letter"] if "initial" in rl else None
    K = rl["longcount"]["k"] if "longcount" in rl else None
    marks = rl["endpunct"]["marks"] if "endpunct" in rl else [""] * N

    for _ in range(40):
        used = set(fixed.values())
        if len(used) < len(fixed):
            return None
        grid = dict(fixed)
        if any(p == 0 and w[0] != target[k] for (k, p), w in fixed.items()):
            return None
        free_slots = [(k, p) for k in range(N) for p in range(wc[k]) if (k, p) not in fixed]

        role = {}
        okay = True
        if Lr:
            for k in range(N):
                base = (target[k] == Lr) + sum(1 for p in range(1, wc[k]) if (k, p) in fixed and fixed[(k, p)][0] == Lr)
                free = [p for p in range(1, wc[k]) if (k, p) not in fixed]
                if base > 1 or (base == 0 and not free):
                    okay = False
                    break
                pick = rng.choice(free) if base == 0 else None
                for p in free:
                    role[(k, p)] = "L" if p == pick else "N"
        if not okay:
            return None

        longrole = {}

        def cands(slot, long):
            k, p = slot
            out = []
            for w in pool:
                if w in used:
                    continue
                if p == 0 and w[0] != target[k]:
                    continue
                if Lr and p > 0 and (role[slot] == "L") != (w[0] == Lr):
                    continue
                if K is not None and long is not None and (len(w) >= K) != long:
                    continue
                out.append(w)
            return out

        if K is not None:
            fl = sum(1 for w in fixed.values() if len(w) >= K)
            need = rl["longcount"]["q"] - fl
            if need < 0 or need > len(free_slots):
                return None
            can_long = [s for s in free_slots if cands(s, True)]
            can_short = [s for s in free_slots if cands(s, False)]
            must_long = [s for s in free_slots if s not in can_short]
            if len(must_long) > need or any(s not in can_long for s in must_long):
                continue
            rest = [s for s in can_long if s not in must_long]
            rng.shuffle(rest)
            longs = must_long + rest[:need - len(must_long)]
            if len(longs) < need:
                continue
            for s in free_slots:
                longrole[s] = s in longs

        ok = True
        if "alpha_last" in rl:
            C = []
            for k in range(N):
                s = (k, wc[k] - 1)
                C.append([fixed[s]] if s in fixed else sorted(cands(s, longrole.get(s))))
            ub = [None] * N
            for k in range(N - 1, -1, -1):
                opts = [c for c in C[k] if k == N - 1 or c < ub[k + 1]]
                if not opts:
                    ok = False
                    break
                ub[k] = max(opts)
            if not ok:
                continue
            prev = ""
            for k in range(N):
                opts = [c for c in C[k] if c > prev and c <= ub[k]]
                if not opts:
                    ok = False
                    break
                w = rng.choice(opts)
                grid[(k, wc[k] - 1)] = w
                used.add(w)
                prev = w
            if not ok:
                continue

        rest_slots = [s for s in free_slots if s not in grid]
        rng.shuffle(rest_slots)
        for s in rest_slots:
            c = cands(s, longrole.get(s))
            if not c:
                ok = False
                break
            w = rng.choice(c)
            grid[s] = w
            used.add(w)
        if not ok:
            continue
        wl = [[grid[(k, p)] for p in range(wc[k])] for k in range(N)]
        if not _failed(_render(wl, marks), spec):
            return wl
    return None


def _make_target(rng, N, alphabet):
    real = [w for w in REAL_TARGETS if len(w) == N and all(c in alphabet for c in w)]
    if real and rng.random() < 0.5:
        return rng.choice(real)
    cons = [c for c in alphabet if c not in VOWELS]
    vows = [c for c in alphabet if c in VOWELS]
    if not vows or len(cons) < 3:
        return None
    pattern = {4: ["CVCV", "VCVC"], 5: ["CVCVC", "VCVCV"], 6: ["CVCVCV", "VCVCVC"]}[N]
    for _ in range(20):
        t = "".join(rng.choice(cons if ch == "C" else vows) for ch in rng.choice(pattern))
        if all(a != b for a, b in zip(t, t[1:])):
            return t
    return None


def _sample_spec(rng):
    N = rng.randint(4, 6)
    wc = rng.sample(range(4, 10), N)
    lipo = rng.choice(LIPOS)
    alphabet = _OK[lipo]
    target = _make_target(rng, N, alphabet)
    if target is None:
        return None
    kinds = rng.sample(OPTIONAL, 3)
    pool = [w for w in BANK if lipo not in w]
    rules = [{"tag": "lines"}, {"tag": "words", "wc": wc}, {"tag": "acrostic", "target": target},
             {"tag": "lipogram", "letter": lipo}]
    m = rng.randint(7, 9) if "maxlen" in kinds else None
    for tag in kinds:
        if tag == "placed":
            ks = sorted(rng.sample(range(N), 2))
            items, seen = [], set()
            for k in ks:
                p = rng.randint(0, wc[k] - 1)
                cand = [w for w in pool if (m is None or len(w) <= m) and (p > 0 or w[0] == target[k]) and w not in seen]
                if not cand:
                    return None
                w = rng.choice(cand)
                seen.add(w)
                items.append((k + 1, p + 1, w))
            rules.append({"tag": tag, "items": items})
        elif tag == "maxlen":
            rules.append({"tag": tag, "m": m})
        elif tag == "longcount":
            rules.append({"tag": tag, "k": rng.choice([6, 7]), "q": rng.randint(2, 4)})
        elif tag == "endpunct":
            ch = rng.choice("!?")
            special = rng.sample(range(N), rng.randint(1, 2))
            rules.append({"tag": tag, "marks": [ch if k in special else "." for k in range(N)]})
        elif tag == "initial":
            rules.append({"tag": tag, "letter": rng.choice(alphabet)})
        else:
            rules.append({"tag": tag})
    # every needed initial letter must have >= 5 candidates in the lipogram-filtered bank
    counts = _initial_counts(pool)
    needed = set(target) | {r["letter"] for r in rules if r["tag"] == "initial"}
    if any(counts.get(c, 0) < 5 for c in sorted(needed)):
        return None
    return {"N": N, "wc": wc, "target": target, "lipo": lipo, "rules": rules}


# --------------------------------------------------------------------------- near-miss

def _near_miss(rng, spec, wl, usage):
    marks = next((r["marks"] for r in spec["rules"] if r["tag"] == "endpunct"), None)
    has_marks = marks is not None
    marks = list(marks) if has_marks else [""] * spec["N"]
    lipo, N = spec["lipo"], spec["N"]
    buckets = {}
    fallback = None
    for _ in range(600):
        w2 = [list(l) for l in wl]
        m2 = list(marks)
        kind = rng.randrange(8)
        k = rng.randrange(N)
        p = rng.randrange(len(w2[k]))
        if kind == 0:                                   # replace a word
            w2[k][p] = rng.choice(BANK)
        elif kind == 1:                                 # sneak in the forbidden letter
            w = w2[k][p]
            i = rng.randrange(1, len(w)) if len(w) > 1 else 0
            w2[k][p] = w[:i] + lipo + w[i + 1:]
        elif kind == 2:                                 # drop a word
            if len(w2[k]) < 2:
                continue
            del w2[k][rng.randrange(1, len(w2[k]))]
        elif kind == 3:                                 # extra word
            w2[k].insert(rng.randrange(1, len(w2[k]) + 1), rng.choice(BANK))
        elif kind == 4:                                 # wrong / missing / added end mark
            if has_marks:
                m2[k] = rng.choice([c for c in ".!?,;" if c != m2[k]] + [""])
            else:
                m2[k] = rng.choice(".!?")
        elif kind == 5:                                 # swap last words of adjacent lines
            if N < 2:
                continue
            k = rng.randrange(N - 1)
            w2[k][-1], w2[k + 1][-1] = w2[k + 1][-1], w2[k][-1]
        elif kind == 6:                                 # duplicate another slot's word
            k2 = rng.randrange(N)
            p2 = rng.randrange(len(w2[k2]))
            w2[k][p] = w2[k2][p2]
        else:                                           # swap two words
            k2 = rng.randrange(N)
            p2 = rng.randrange(len(w2[k2]))
            w2[k][p], w2[k2][p2] = w2[k2][p2], w2[k][p]
        text = _render(w2, m2)
        failed = _failed(text, spec)
        if len(failed) == 1:
            buckets.setdefault(failed[0], []).append(text)
        elif failed and fallback is None:
            fallback = text
    if buckets:
        tags = sorted(buckets)
        least = min(usage.get(t, 0) for t in tags)
        tag = rng.choice([t for t in tags if usage.get(t, 0) == least])
        usage[tag] = usage.get(tag, 0) + 1
        return rng.choice(buckets[tag])
    if fallback is not None:
        return fallback
    w2 = [list(l) for l in wl]
    w2[0].append("extra")
    return _render(w2, marks)


# --------------------------------------------------------------------------- generate

def generate(rng, n, level=5):
    items = []
    usage = {}
    for i in range(n):
        topic = rng.choice(TOPICS).format(n=fake_name(rng))
        spec = wl = None
        for _ in range(200):
            spec = _sample_spec(rng)
            if spec is None:
                continue
            wl = _witness(rng, spec)
            if wl is not None:
                break
        if wl is None:
            raise RuntimeError("strictformat: could not build a witness")
        N = spec["N"]
        marks = next((r["marks"] for r in spec["rules"] if r["tag"] == "endpunct"), [""] * N)
        witness = _render(wl, marks)
        near = _near_miss(rng, spec, wl, usage)

        prompt = (f"Write a very short text about {topic}.\n\n{INTRO}\n\nFollow ALL of these rules:\n"
                  + "\n".join(f"{j + 1}. {_rule_text(r, N)}" for j, r in enumerate(spec["rules"]))
                  + "\n\nThe text should be about the topic above and read like natural phrases. "
                    "Output only the text itself.")
        tags = [r["tag"] for r in spec["rules"]]

        def check(resp, spec=spec):
            res = _grade(resp.text, spec)
            bad = [f"{t}: {m}" for t, m in res if m]
            return Result((len(res) - len(bad)) / len(res), not bad, "; ".join(bad) if bad else "all ok")

        items.append(Item(f"ifeval-{i:02d}", "instruction", [{"role": "user", "content": prompt}], check,
                          expected={"rules": tags, "example": witness},
                          extra={"oracle": witness, "near_miss": near},
                          max_tokens=8192))
    return items
