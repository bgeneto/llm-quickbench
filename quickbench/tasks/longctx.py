"""Long-context retrieval with reasoning: multi-hop variable chains and multi-needle aggregation in synthetic filler."""
from ..common import Item, Result, extract_json, fake_name, final_answer, parse_number, fmt_num

SUBJ = ["The archive clerk", "A delivery drone", "The night guard", "An old ferry", "The orchard keeper", "A courier",
        "The council", "The tram driver", "A river barge", "The librarian"]
VERB = ["inspected", "repainted", "moved", "counted", "measured", "repaired", "photographed", "labeled", "weighed", "cleaned"]
OBJ = ["the north gate", "three crates of tiles", "the clock tower", "a box of maps", "the east bridge", "seven lanterns",
       "the pump house", "a cart of bricks", "the market stalls", "two copper kettles"]
WHEN = ["at dawn", "before lunch", "on a rainy afternoon", "after the storm", "late at night", "during the fair"]

APPROX_TOK_PER_SENT = 11.5


def filler(rng, n_sent):
    return [f"{rng.choice(SUBJ)} {rng.choice(VERB)} {rng.choice(OBJ)} {rng.choice(WHEN)}." for _ in range(n_sent)]


def generate(rng, n, tokens=16000, level=2):
    items = []
    for i in range(n):
        n_sent = int(tokens / APPROX_TOK_PER_SENT)
        sents = filler(rng, n_sent)
        if i % 2 == 0:
            # variable chain: V0 = number; V1 = V0 + k1; ... with decoy chains
            hops = {1: 3, 2: 5, 3: 8, 4: 10}[level]
            names = [f"{fake_name(rng).upper()}{rng.randint(10, 99)}" for _ in range(hops + 8)]
            chain, decoys = names[:hops], names[hops:]
            val = rng.randint(100, 900)
            facts = [f"Note: the value of {chain[0]} is {val}."]
            for j in range(1, hops):
                k = rng.randint(2, 30)
                sign = rng.choice([1, -1])
                facts.append(f"Note: {chain[j]} equals {chain[j-1]} {'plus' if sign > 0 else 'minus'} {k}.")
                val += sign * k
            for j, d in enumerate(decoys):
                if level >= 4 and j % 2 == 0:       # branch off the real chain: same parent, different variable
                    par = rng.choice(chain[:-1])
                    facts.append(f"Note: {d} equals {par} {'plus' if rng.random() < .5 else 'minus'} {rng.randint(2, 30)}.")
                else:
                    facts.append(f"Note: the value of {d} is {rng.randint(100, 900)}.")
            positions = sorted(rng.sample(range(n_sent), len(facts)))
            order = facts[:]
            rng.shuffle(order)
            # keep chain facts in random places; content order does not matter for the solver
            for p, f in zip(positions, order):
                sents.insert(p, f)
            q = (f"\n\nUsing only the notes in the text above, what is the value of {chain[-1]}? "
                 "End with a final line `ANSWER: <integer>`.")
            ans = val

            def check(resp, ans=ans):
                v = parse_number(final_answer(resp.text))
                ok = v is not None and float(v) == ans
                return Result(1.0 if ok else 0.0, ok, f"got {fmt_num(v)}, want {ans}")
        else:
            proj = fake_name(rng).upper()
            other = [fake_name(rng).upper() for _ in range(3)]
            codes = [f"{rng.choice('ABCDEFGHJK')}{rng.randint(1000, 9999)}" for _ in range(4)]
            facts = [f"Memo: access code {c} was issued to project {proj}." for c in codes]
            facts += [f"Memo: access code {rng.choice('ABCDEFGHJK')}{rng.randint(1000, 9999)} was issued to project "
                      f"{rng.choice(other)}." for _ in range(6)]
            revoked = codes[1]
            facts.append(f"Memo: access code {revoked} (project {proj}) has been revoked and is no longer valid.")
            body = facts[:-1]
            rng.shuffle(body)
            facts = body + [facts[-1]]           # revocation always comes after every issue memo
            positions = sorted(rng.sample(range(n_sent), len(facts)))
            for p, f in zip(positions, facts):
                sents.insert(p, f)
            q = (f"\n\nList every access code that is currently valid for project {proj}. "
                 'End with a final line `ANSWER: ["CODE1", "CODE2", ...]` (sorted alphabetically).')
            ans = sorted(c for c in codes if c != revoked)

            def check(resp, ans=ans):
                got = extract_json(final_answer(resp.text) or "")
                gs = sorted(str(x).strip().upper() for x in got) if isinstance(got, list) else None
                ok = gs == ans
                score = len(set(gs or []) & set(ans)) / len(ans) - 0.25 * len(set(gs or []) - set(ans))
                return Result(max(0.0, score) if not ok else 1.0, ok, f"got {gs}, want {ans}")
        text = " ".join(sents)
        items.append(Item(f"longctx{tokens // 1000}k-{i:02d}", "long_context",
                          [{"role": "user", "content": text + q}], check, expected=ans,
                          extra={"approx_tokens": tokens}))
    return items
