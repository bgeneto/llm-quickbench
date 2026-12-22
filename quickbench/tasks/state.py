"""State tracking: follow a long sequence of operations on stacks or registers."""
from ..common import Item, Result, extract_json, final_answer, parse_number, fmt_num

ITEMS = ["lemon", "brick", "violin", "acorn", "ticket", "spoon", "marble", "kite", "candle", "button", "feather", "key"]


def gen_stacks(rng, n_ops, all_stacks=False):
    names = ["A", "B", "C", "D"]
    st = {k: [] for k in names}
    pool = rng.sample(ITEMS, 9)
    for it in pool:
        st[rng.choice(names)].append(it)
    lines = ["There are four stacks, A, B, C and D. Each is listed from bottom to top:"]
    lines += [f"- {k}: " + (", ".join(v) if v else "(empty)") for k, v in st.items()]
    lines.append("Apply these operations in order:")
    i = 0
    while i < n_ops:
        op = rng.choice(["move", "move", "swap", "reverse", "push", "pop_bottom", "move2"])
        x, y = rng.sample(names, 2)
        if op == "move" and st[x]:
            st[y].append(st[x].pop()); lines.append(f"{i+1}. Move the top item of {x} onto {y}.")
        elif op == "move2" and len(st[x]) >= 2:
            a = st[x].pop(); b = st[x].pop(); st[y] += [b, a]
            lines.append(f"{i+1}. Move the top two items of {x} onto {y} together, keeping their order.")
        elif op == "swap":
            st[x], st[y] = st[y], st[x]; lines.append(f"{i+1}. Swap the entire contents of {x} and {y}.")
        elif op == "reverse" and len(st[x]) >= 2:
            st[x].reverse(); lines.append(f"{i+1}. Reverse the order of stack {x}.")
        elif op == "push":
            new = rng.choice([w for w in ITEMS if w not in sum(st.values(), [])] or ["pebble"])
            st[x].append(new); lines.append(f"{i+1}. Put a {new} on top of {x}.")
        elif op == "pop_bottom" and st[x]:
            gone = st[x].pop(0); lines.append(f"{i+1}. Remove the bottom item of {x} and throw it away.")
        else:
            continue
        i += 1
    if all_stacks:
        lines.append("\nWhat do all four stacks contain at the end, each from bottom to top? End with a final line "
                     '`ANSWER: {"A": [...], "B": [...], "C": [...], "D": [...]}` (JSON on one line, [] for empty stacks).')
        return "\n".join(lines), {k: list(v) for k, v in st.items()}
    target = rng.choice(names)
    lines.append(f"\nWhat does stack {target} contain at the end, from bottom to top? "
                 'End with a final line `ANSWER: ["item1", "item2", ...]` (use [] if empty).')
    return "\n".join(lines), st[target]


def gen_registers(rng, n_ops):
    regs = {r: rng.randint(-9, 20) for r in ["p", "q", "r", "s"]}
    lines = ["Registers start as: " + ", ".join(f"{k}={v}" for k, v in regs.items()) + ".",
             "Execute these instructions in order (integer arithmetic; // is floor division):"]
    for i in range(n_ops):
        x, y = rng.sample(list(regs), 2)
        op = rng.choice(["add", "sub", "mul", "cond", "swap", "floordiv", "mod_cond"])
        k = rng.randint(2, 9)
        if op == "add":
            regs[x] += regs[y]; lines.append(f"{i+1}. {x} = {x} + {y}")
        elif op == "sub":
            regs[x] -= k; lines.append(f"{i+1}. {x} = {x} - {k}")
        elif op == "mul":
            regs[x] *= -2 if k % 2 else 2; lines.append(f"{i+1}. {x} = {x} * {-2 if k % 2 else 2}")
        elif op == "cond":
            if regs[x] > regs[y]:
                regs[x] -= regs[y]
            else:
                regs[y] += k
            lines.append(f"{i+1}. if {x} > {y}: {x} = {x} - {y}, otherwise: {y} = {y} + {k}")
        elif op == "swap":
            regs[x], regs[y] = regs[y], regs[x]; lines.append(f"{i+1}. swap {x} and {y}")
        elif op == "floordiv":
            regs[x] //= 3; lines.append(f"{i+1}. {x} = {x} // 3")
        else:
            if regs[x] % 2 == 0:
                regs[y] += 2 * k
            else:
                regs[y] -= 1
            lines.append(f"{i+1}. if {x} is even: {y} = {y} + {2*k}, otherwise: {y} = {y} - 1")
        for kk in regs:                       # keep numbers human-sized
            if abs(regs[kk]) > 5000:
                return None
    t = rng.choice(list(regs))
    lines.append(f"\nWhat is the final value of {t}? End with a final line `ANSWER: <integer>`.")
    return "\n".join(lines), regs[t]


def generate(rng, n, level=2):
    """Stacks and registers alternate; level 5 (hard) has stacks only, as the registers separate no models."""
    items = []
    for i in range(n):
        if level >= 5 or i % 2 == 0:
            prompt, exp = gen_stacks(rng, {1: 12, 2: 22, 3: 32, 4: 40, 5: 40}[level] + 3 * (i % 3), all_stacks=level >= 4)

            def check(resp, exp=exp):
                a = final_answer(resp.text) or ""
                got = extract_json(a)
                cl = lambda v: [str(x).strip().lower() for x in v] if isinstance(v, list) else None
                if isinstance(exp, dict):
                    if not isinstance(got, dict):
                        return Result(0.0, False, f"no JSON object; got {a[:80]!r}")
                    good = [cl(got.get(k)) == v for k, v in exp.items()]
                    return Result(sum(good) / 4, all(good), f"{sum(good)}/4 stacks right; got {got}, want {exp}")
                ok = cl(got) == exp
                return Result(1.0 if ok else 0.0, ok, f"got {got}, want {exp}")
        else:
            while True:
                r = gen_registers(rng, {1: 10, 2: 18, 3: 26, 4: 36}[level] + 3 * (i % 3))
                if r:
                    break
            prompt, exp = r

            def check(resp, exp=exp):
                v = parse_number(final_answer(resp.text))
                ok = v is not None and float(v) == exp
                return Result(1.0 if ok else 0.0, ok, f"got {fmt_num(v)}, want {exp}")
        items.append(Item(f"state-{i:02d}", "state", [{"role": "user", "content": prompt}], check, expected=exp))
    return items
