"""Instruction following: random combinations of verifiable format constraints."""
import json
import re

from ..common import Item, Result, fake_name

TOPICS = [
    "the daily routine of a lighthouse keeper on the island of {n}",
    "why the town of {n} switched its streetlights to solar power",
    "a short guide to brewing tea for the {n} mountain festival",
    "the rivalry between two bakeries on {n} Street",
    "how a small museum in {n} protects old maps from humidity",
    "a beginner's plan to learn the {n} board game",
    "the history of the {n} river ferry",
    "tips for a student moving to the city of {n}",
]

KEYWORDS = ["copper", "lantern", "harvest", "granite", "orbit", "velvet", "compass", "meadow", "anchor", "ember",
            "quartz", "ledger", "tide", "saffron", "mosaic", "beacon"]
FORBID = ["very", "really", "also", "just", "many", "great", "important", "thing"]
PT_STOP = {"de", "que", "e", "o", "a", "do", "da", "em", "um", "para", "com", "não", "uma", "os", "no", "se", "na", "por", "mais", "as", "dos", "como", "mas", "ao", "das"}
EN_STOP = {"the", "of", "and", "to", "in", "is", "that", "it", "for", "with", "as", "was", "on", "are", "by", "this", "be", "at", "from", "or", "an", "which", "you", "not"}

WORD_RE = re.compile(r"[A-Za-zÀ-ÿ0-9']+")


def words(t):
    return WORD_RE.findall(t)


def make_constraints(rng, want_range=(3, 5)):
    """Returns list of (instruction, checker(text)->bool, tag)."""
    pool = []

    n = rng.randint(3, 6)
    pool.append(("bullets", f"Use exactly {n} bullet points, each on its own line starting with '- '.",
                 lambda t, n=n: len([l for l in t.splitlines() if l.lstrip().startswith("- ")]) == n))

    kws = rng.sample(KEYWORDS, 2)
    pool.append(("keywords", f"Include the words '{kws[0]}' and '{kws[1]}' somewhere in the response.",
                 lambda t, k=kws: all(re.search(rf"\b{w}\b", t, re.I) for w in k)))

    fw = rng.choice(FORBID)
    pool.append(("forbid", f"Do not use the word '{fw}' anywhere.",
                 lambda t, w=fw: not re.search(rf"\b{w}\b", t, re.I)))

    lo = rng.choice([60, 80, 100, 120]); hi = lo + rng.choice([30, 40, 50])
    pool.append(("wordcount", f"The response must contain between {lo} and {hi} words.",
                 lambda t, lo=lo, hi=hi: lo <= len(words(t)) <= hi))

    pool.append(("lowercase", "Write the entire response in lowercase letters only (no capital letters at all).",
                 lambda t: t == t.lower()))

    end = rng.choice(["Is there anything else?", "That is all for now.", "End of report.", "Thanks for reading."])
    pool.append(("end", f"End your response with the exact phrase \"{end}\" and nothing after it.",
                 lambda t, e=end: t.rstrip().endswith(e)))

    pool.append(("title", "Start with a title wrapped in double angular brackets, such as <<my title>>.",
                 lambda t: re.match(r"\s*<<[^<>\n]+>>", t) is not None))

    p = rng.randint(2, 4)
    pool.append(("paragraphs", f"Write exactly {p} paragraphs, separated from each other by a line containing only ***.",
                 lambda t, p=p: len([s for s in re.split(r"\n\s*\*\*\*\s*\n", t.strip()) if s.strip()]) == p
                 and len(re.findall(r"^\s*\*\*\*\s*$", t, re.M)) == p - 1))

    k = rng.randint(2, 4)
    pool.append(("placeholders", f"Include at least {k} placeholders in square brackets, like [name].",
                 lambda t, k=k: len(re.findall(r"\[[^\[\]\n]+\]", t)) >= k))

    pool.append(("nocomma", "Do not use any commas in the response.", lambda t: "," not in t))

    pool.append(("portuguese", "Write the response in Brazilian Portuguese.",
                 lambda t: sum(w.lower() in PT_STOP for w in words(t)) > 2 * sum(w.lower() in EN_STOP for w in words(t)) + 2))

    caps = rng.randint(2, 3)
    pool.append(("capswords", f"Include exactly {caps} words written in ALL CAPITAL letters (words of at least 3 letters).",
                 lambda t, c=caps: len([w for w in words(t) if len(w) >= 3 and w.isalpha() and w.isupper()]) == c))

    kw = rng.choice(KEYWORDS)
    times = rng.randint(2, 4)
    pool.append(("exact_count", f"Use the word '{kw}' exactly {times} times (no more, no less).",
                 lambda t, kw=kw, times=times: len(re.findall(rf"\b{kw}\b", t, re.I)) == times))
    mx = rng.choice([8, 9, 10])
    pool.append(("maxwordlen", f"Do not use any word longer than {mx} letters.",
                 lambda t, mx=mx: all(len(w) <= mx for w in words(t))))
    nq = rng.randint(1, 3)
    pool.append(("questions", f"Exactly {nq} sentence{'s' if nq > 1 else ''} must end with a question mark.",
                 lambda t, nq=nq: t.count("?") == nq))

    conflicts = {
        "lowercase": {"capswords", "end"},
        "capswords": {"lowercase"},
        "bullets": {"paragraphs"},
        "paragraphs": {"bullets"},
        "end": {"lowercase", "questions"},
        "questions": {"end"},
        "exact_count": {"keywords", "portuguese"},
        "portuguese": {"keywords", "forbid"},   # English keywords in a Portuguese text is an odd ask
        "keywords": {"portuguese"},
        "forbid": {"portuguese"},
    }
    rng.shuffle(pool)
    chosen, tags = [], set()
    want = rng.randint(*want_range)
    for tag, instr, fn in pool:
        if tag in tags or any(c in tags for c in conflicts.get(tag, set())):
            continue
        chosen.append((tag, instr, fn)); tags.add(tag)
        if len(chosen) == want:
            break
    return chosen


def generate(rng, n, level=2):
    items = []
    for i in range(n):
        topic = rng.choice(TOPICS).format(n=fake_name(rng))
        cons = make_constraints(rng, {1: (2, 3), 2: (3, 5), 3: (5, 6), 4: (6, 7)}[level])
        prompt = f"Write about {topic}.\n\nFollow ALL of these rules:\n" + "\n".join(
            f"{j+1}. {c[1]}" for j, c in enumerate(cons)) + "\n\nOutput only the requested text."

        def check(resp, cons=cons):
            t = resp.text
            ok = [c[2](t) for c in cons]
            failed = [c[0] for c, o in zip(cons, ok) if not o]
            return Result(sum(ok) / len(ok), all(ok), "failed: " + ",".join(failed) if failed else "all ok")

        items.append(Item(f"ifeval-{i:02d}", "instruction", [{"role": "user", "content": prompt}], check,
                          expected=[c[0] for c in cons]))
    return items
