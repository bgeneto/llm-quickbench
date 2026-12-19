"""Character-level text transformations on invented words (hard for tokenized models, trivially checkable)."""
from ..common import Item, Result, fake_word, final_answer

VOW = "aeiou"


def caesar(s, k):
    out = []
    for c in s:
        if "a" <= c <= "z":
            out.append(chr((ord(c) - 97 + k) % 26 + 97))
        elif "A" <= c <= "Z":
            out.append(chr((ord(c) - 65 + k) % 26 + 65))
        else:
            out.append(c)
    return "".join(out)


OPS = [
    (lambda r: (k := r.randint(1, 5)) and (f"shift every letter forward by {k} in the alphabet, keeping its case (Caesar cipher, z wraps to a)",
                                           lambda ws, k=k: [caesar(w, k) for w in ws])),
    (lambda r: ("reverse the letters of every word (keep the word order)", lambda ws: [w[::-1] for w in ws])),
    (lambda r: ("reverse the order of the words", lambda ws: ws[::-1])),
    (lambda r: ("swap the first and last letter of every word", lambda ws: [w[-1] + w[1:-1] + w[0] if len(w) > 1 else w for w in ws])),
    (lambda r: ("write every vowel (a, e, i, o, u) in uppercase", lambda ws: ["".join(c.upper() if c.lower() in VOW else c for c in w) for w in ws])),
    (lambda r: ("sort the words by length (shortest first); words of equal length keep their current relative order",
                lambda ws: sorted(ws, key=len))),
    (lambda r: ("delete the second letter of every word that has more than 4 letters",
                lambda ws: [w[0] + w[2:] if len(w) > 4 else w for w in ws])),
    (lambda r: ("move the first letter of every word to its end", lambda ws: [w[1:] + w[0] for w in ws])),
]


def generate(rng, n, level=3):
    items = []
    for i in range(n):
        words = [fake_word(rng, rng.randint(2, 4)) for _ in range(rng.randint(4, 6) + (level >= 4) * 2)]
        k = {1: 1, 2: 2, 3: 3, 4: 4}[level] + (i % 2 if level < 4 else 0)
        chosen = [p(rng) for p in rng.sample(OPS, k)]
        ws = list(words)
        for _, f in chosen:
            ws = f(ws)
        want = " ".join(ws)
        steps = "\n".join(f"  {j+1}. {d}" for j, (d, _) in enumerate(chosen))
        prompt = (f'Start from this text of made-up words:\n\n"{" ".join(words)}"\n\n'
                  f"Apply these transformations in order, each to the result of the previous one:\n{steps}\n\n"
                  "Work carefully, letter by letter. Finish with a final line `ANSWER: <resulting text>` "
                  "(words separated by single spaces, case matters, no quotes).")

        def check(resp, want=want):
            a = (final_answer(resp.text) or "").strip().strip('"').strip("'")
            ok = a.split() == want.split()
            wa, ww = a.split(), want.split()
            part = sum(x == y for x, y in zip(wa, ww)) / len(ww)
            return Result(1.0 if ok else part * 0.5, ok, f"got {a!r}, want {want!r}")

        # capped: models that lose track here tend to loop until max_tokens, which only costs time
        items.append(Item(f"textops-{i:02d}", "text_ops", [{"role": "user", "content": prompt}], check, expected=want,
                          max_tokens=8192))
    return items
