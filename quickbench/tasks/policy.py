"""Policy: apply an invented freight regulation of 11-12 interacting rules to 8 shipments (exact, deterministic)."""
import json
import re

from ..common import Item, Result, extract_json, fake_name, final_answer

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKEND = ("Saturday", "Sunday")
TIERS = ["none", "bronze", "silver", "gold"]
GOODS = ["glassware", "textiles", "machinery", "produce", "chemicals", "ceramics", "timber", "electronics", "furniture", "paper"]
ALL = ["BASE", "ORDER", "ROUND", "SURCH", "GOODSDBL", "GOLDDISC", "SILVER", "WKND", "WKND_GOLD", "WKND_EXC", "MAXW", "VIOL",
       "CAP", "MINFEE", "WEEKDAY", "DEF", "HIVAL"]
OPTIONAL = ALL[3:]
DEPS = {"WKND_GOLD": ["WKND"], "WKND_EXC": ["WKND", "WKND_GOLD"], "SILVER": ["SURCH"]}
WD_TARGETS = ["SURCH", "GOODSDBL", "GOLDDISC", "SILVER", "WKND", "CAP", "HIVAL", "MAXW", "VIOL", "MINFEE"]
NAMES = {"BASE": "base fee", "SURCH": "weight surcharge", "GOODSDBL": "doubling", "GOLDDISC": "gold discount",
         "SILVER": "silver discount", "WKND": "weekend fee", "MAXW": "weight limit", "VIOL": "violations", "CAP": "cap",
         "MINFEE": "minimum fee", "DEF": "zone definition", "HIVAL": "high-value fee", "ROUND": "rounding"}


def _disc(x, pct, d):
    """x reduced by pct percent, the result rounded down or up to a whole number."""
    return x * (100 - pct) // 100 if d == "down" else -(-x * (100 - pct) // 100)


def evaluate(cfg, case, disabled=frozenset()):
    """Reference answer: int fee or "REFUSED". Rules in `disabled` are treated as absent (ROUND flips, ORDER reverses)."""
    p, rules = cfg["p"], cfg["rules"]

    def on(k):
        if k not in rules or k in disabled:
            return False
        return not ("WEEKDAY" in rules and "WEEKDAY" not in disabled and p["wd_target"] == k and case["day"] == p["wd_day"])

    zone, goods, tier, kg = case["zone"], case["goods"], case["tier"], case["kg"]
    if on("DEF") and goods == p["def_goods"] and zone == p["def_from"]:
        zone = p["def_to"]
    if on("MAXW") and kg > p["M"] and not (goods == p["ex_goods"] and zone == p["ex_zone"]):
        return "REFUSED"
    if on("VIOL") and case["viol"] >= 3 and tier != "gold":
        return "REFUSED"
    d = cfg["dir"]
    if "ROUND" in disabled:
        d = "up" if d == "down" else "down"
    fee = p["base"][zone]
    if on("GOODSDBL") and goods == p["gd"] and not case["insured"]:
        fee *= 2
    if on("SURCH") and kg > p["T"]:
        sur = -(-(kg - p["T"]) // p["B"]) * (p["rate_hi"] if zone == p["hz"] else p["rate"])
        if on("SILVER") and tier == "silver":
            sur = _disc(sur, p["q"], d)
        fee += sur
    order = cfg["order"] if "ORDER" not in disabled else cfg["order"][::-1]
    for st in order:
        if st == "flats":
            if on("WKND") and case["day"] in WEEKEND:
                waived = on("WKND_GOLD") and tier == "gold" and not (on("WKND_EXC") and goods == p["exc_goods"])
                if not waived:
                    fee += p["wf"]
            if on("HIVAL") and case["value"] > p["V"] and not case["insured"]:
                fee += p["hf"]
        elif st == "disc":
            if on("GOLDDISC") and tier == "gold":
                fee = _disc(fee, p["gp"], d)
        elif st == "cap":
            if on("CAP") and goods != p["cap_goods"] and fee > p["C"]:
                fee = p["C"]
    if on("VIOL") and case["viol"] >= 3:
        fee += p["pen"]
    if on("MINFEE") and fee < p["Mn"]:
        fee = p["Mn"]
    return fee


# ---------------------------------------------------------------- config

def _pick_rules(rng):
    while True:
        total = rng.choice([11, 12])
        rules = ["BASE", "ORDER", "ROUND"]
        pool = OPTIONAL[:]
        rng.shuffle(pool)
        for k in pool:
            need = [x for x in DEPS.get(k, []) + [k] if x not in rules]
            if need and len(rules) + len(need) <= total:
                rules += need
            if len(rules) == total:
                break
        if len(rules) != total:
            continue
        has = lambda *ks: any(k in rules for k in ks)
        groups = has("WKND", "HIVAL") + has("GOLDDISC") + has("CAP")
        if has("GOLDDISC", "SILVER") and has("MAXW", "VIOL") and groups >= 2 and (
                "WEEKDAY" not in rules or has(*WD_TARGETS)):
            return [k for k in ALL if k in rules]


def _make_cfg(rng):
    rules = _pick_rules(rng)
    while True:
        names = [fake_name(rng) for _ in range(5)]
        if len(set(names)) == 5:
            break
    office, zones = names[0], names[1:]
    goods = rng.sample(GOODS, 5)
    nums = list(range(1, len(rules) + 1))
    rng.shuffle(nums)
    T, B = rng.choice([20, 25, 30, 40, 50]), rng.choice([5, 10, 10, 20])
    rate = rng.randint(3, 9)
    p = {"base": dict(zip(zones, rng.sample(range(40, 130, 5), 4))), "T": T, "B": B, "rate": rate,
         "rate_hi": rate + rng.randint(2, 5), "hz": rng.choice(zones), "gd": rng.choice(goods),
         "gp": rng.choice([10, 12, 15, 18, 20, 25]), "q": rng.choice([10, 15, 20, 30, 35, 40]),
         "wf": rng.randrange(10, 41, 5), "exc_goods": rng.choice(goods), "M": rng.choice([60, 80, 90, 100, 120]),
         "ex_goods": rng.choice(goods), "ex_zone": rng.choice(zones), "pen": rng.randrange(20, 81, 5),
         "cap_goods": rng.choice(goods), "C": 10 ** 9, "Mn": 0, "V": rng.choice([500, 1000, 1500, 2000, 5000]),
         "hf": rng.randrange(15, 60, 5), "wd_day": rng.choice(DAYS)}
    cand = [k for k in WD_TARGETS if k in rules]
    p["wd_target"] = rng.choice(cand) if cand else None
    if p["wd_target"] == "WKND":
        p["wd_day"] = rng.choice(WEEKEND)
    p["def_goods"] = rng.choice(goods)
    p["def_from"], p["def_to"] = rng.sample(zones, 2)
    order = [g for g in ("flats", "disc", "cap") if (g == "flats" and ("WKND" in rules or "HIVAL" in rules))
             or (g == "disc" and "GOLDDISC" in rules) or (g == "cap" and "CAP" in rules)]
    rng.shuffle(order)
    return {"rules": rules, "num": dict(zip(rules, nums)), "office": office, "zones": zones, "goods": goods,
            "p": p, "order": order, "dir": rng.choice(["down", "down", "up"])}


def _override(rng, cfg, c, k):
    """Force attributes of case c so that rule k is likely to matter."""
    p = cfg["p"]
    if k == "GOODSDBL":
        c["goods"], c["insured"] = p["gd"], False
    elif k == "SURCH":
        c["kg"] = max(c["kg"], p["T"] + rng.randint(1, 3 * p["B"]))
    elif k == "SILVER":
        c["tier"], c["kg"] = "silver", max(c["kg"], p["T"] + rng.randint(1, 3 * p["B"]))
    elif k == "GOLDDISC":
        c["tier"] = "gold"
    elif k == "WKND":
        c["day"] = rng.choice(WEEKEND)
    elif k == "WKND_GOLD":
        c["tier"], c["day"] = "gold", rng.choice(WEEKEND)
    elif k == "WKND_EXC":
        c["tier"], c["day"], c["goods"] = "gold", rng.choice(WEEKEND), p["exc_goods"]
    elif k == "MAXW":
        c["kg"] = p["M"] + rng.randint(1, 20)
        if rng.random() < 0.4:
            c["goods"], c["zone"] = p["ex_goods"], p["ex_zone"]
    elif k == "VIOL":
        c["viol"] = rng.choice([3, 3, 4])
        if rng.random() < 0.5:
            c["tier"] = "gold"
    elif k == "CAP":
        c["kg"] = max(c["kg"], p["T"] + 3 * p["B"])
        if c["goods"] == p["cap_goods"]:
            c["goods"] = rng.choice(cfg["goods"])
    elif k == "MINFEE":
        c["kg"] = rng.randint(1, p["T"])
        c["tier"] = rng.choice(["gold", "silver"])
    elif k == "WEEKDAY":
        c["day"] = p["wd_day"]
    elif k == "DEF":
        c["goods"], c["zone"] = p["def_goods"], p["def_from"]
    elif k == "HIVAL":
        c["value"], c["insured"] = p["V"] + rng.choice([1, 2, 50, 300]), False
    return c


def _rand_case(rng, cfg):
    p = cfg["p"]
    T, B, M, V = p["T"], p["B"], p["M"], p["V"]
    if rng.random() < 0.5:
        kg = rng.choice([T, T + 1, T + B, T + B + 1, T + 2 * B, T + 2 * B + 1, M, M + 1, M - 1])
    else:
        kg = rng.randint(1, M + 25)
    value = rng.choice([V, V + 1, V - 1]) if rng.random() < 0.5 else rng.randint(50, 3 * V)
    return {"zone": rng.choice(cfg["zones"]), "kg": max(1, kg), "goods": rng.choice(cfg["goods"]),
            "tier": rng.choice(["none", "bronze", "silver", "silver", "gold", "gold"]), "day": rng.choice(DAYS),
            "insured": rng.random() < 0.5, "value": value, "viol": rng.choice([0, 0, 1, 2, 2, 3, 3, 4])}


def _pool(rng, cfg):
    cases = [_rand_case(rng, cfg) for _ in range(260)]
    for k in cfg["rules"]:
        cases += [_override(rng, cfg, _rand_case(rng, cfg), k) for _ in range(14)]
    for _ in range(120):
        c = _rand_case(rng, cfg)
        for k in rng.sample(cfg["rules"], 2):
            _override(rng, cfg, c, k)
        cases.append(c)
    return cases


def _calibrate(cfg, cases):
    """Pick cap / minimum fee so that both bind on a decent share of cases."""
    p = cfg["p"]
    off = frozenset(["CAP", "MINFEE"])
    fees = sorted(f for c in cases if c["goods"] != p["cap_goods"]
                  for f in [evaluate(cfg, c, off)] if f != "REFUSED")
    q = lambda x: fees[int(x * (len(fees) - 1))]
    p["Mn"] = max(5, round(q(0.3) / 5) * 5)
    p["C"] = max(round(q(0.72) / 5) * 5, p["Mn"] + 30)


# ---------------------------------------------------------------- selection

def _decisive(cfg, case, ans):
    return frozenset(k for k in cfg["rules"] if k != "BASE" and evaluate(cfg, case, frozenset([k])) != ans)


def _select(rng, cfg, cases):
    cands = []
    for c in cases:
        a = evaluate(cfg, c)
        dec = _decisive(cfg, c, a)
        if len(dec) >= (1 if a == "REFUSED" else 3):
            cands.append((c, a, dec))
    universe = frozenset().union(*[x[2] for x in cands]) if cands else frozenset()
    best = None
    for r in range(80):
        chosen, cov, nref, seen = [], set(), 0, set()
        while len(chosen) < 8:
            top, topk = None, float("-inf")
            for x in cands:
                a = x[1]
                if x in chosen or a in seen or (a == "REFUSED" and nref >= 2):
                    continue
                key = len(x[2] - cov) * 10 + len(x[2]) * 0.5 + (rng.random() * 6 if r else 0)
                # keep the cases varied: same-profile cases take the same path and fail together
                key -= sum(w * (x[0][f] == y[0][f]) for y in chosen for f, w in (("tier", 3), ("goods", 3), ("zone", 1.5)))
                if key > topk:
                    top, topk = x, key
            if top is None:
                break
            chosen.append(top)
            cov |= top[2]
            seen.add(top[1])
            nref += top[1] == "REFUSED"
        if len(chosen) == 8 and (best is None or len(cov) > len(best[1])):
            best = (chosen, set(cov))
        if best and len(best[1]) == len(universe):
            break
    if best is None:
        return None
    sel = best[0][:]
    rng.shuffle(sel)
    return sel, len(best[1]), len(universe)


def _build(rng):
    best = None
    for _ in range(10):
        cfg = _make_cfg(rng)
        cases = _pool(rng, cfg)
        _calibrate(cfg, cases)
        r = _select(rng, cfg, cases)
        if r is None:
            continue
        sel, ncov, nuni = r
        score = (ncov, ncov - nuni)
        if best is None or score > best[0]:
            best = (score, cfg, sel)
        if ncov == len([k for k in cfg["rules"] if k != "BASE"]):
            break
    _, cfg, sel = best
    return cfg, [x[0] for x in sel], [x[1] for x in sel]


# ---------------------------------------------------------------- text

def _rule_texts(cfg):
    p, num, zn = cfg["p"], cfg["num"], cfg["zones"]
    R = lambda k: f"Rule {num[k]}"
    has = lambda k: k in cfg["rules"]
    u, ex = p["T"], p["T"] + p["B"]
    t = {}
    t["BASE"] = ("Base fee. A shipment to " + ", ".join(f"zone {z} pays a base fee of {p['base'][z]} credits" for z in zn[:-1])
                 + f", and one to zone {zn[-1]} pays {p['base'][zn[-1]]} credits.")
    t["ROUND"] = (f"Rounding. Whenever a percentage discount ({' and '.join(R(k) for k in ('SILVER', 'GOLDDISC') if has(k))}) "
                  f"is applied, the resulting amount is rounded {'DOWN' if cfg['dir'] == 'down' else 'UP'} to a whole number of "
                  f"credits at once (e.g. 100.{'8 becomes 100' if cfg['dir'] == 'down' else '2 becomes 101'}), before any later step. "
                  "Nothing else is ever rounded; all other amounts are whole credits.")
    if has("SURCH"):
        t["SURCH"] = (f"Weight surcharge. A shipment of more than {u} kg pays a surcharge for every started {p['B']} kg above {u} kg "
                      f"(so {u + 1} to {ex} kg is one block, {ex + 1} to {ex + p['B']} kg is two blocks, and so on): "
                      f"{p['rate']} credits per block, or {p['rate_hi']} credits per block if the shipment is to zone {p['hz']}. "
                      f"A shipment of {u} kg or less pays no weight surcharge.")
    if has("GOODSDBL"):
        t["GOODSDBL"] = (f"Goods of type {p['gd']} have their base fee doubled, unless the shipment is insured. Only the base fee "
                         "is doubled, never any other charge.")
    if has("GOLDDISC"):
        t["GOLDDISC"] = (f"Gold members receive a {p['gp']}% discount on the running fee, i.e. on the total accumulated "
                         "at the moment this discount is applied (see the order of computation).")
    if has("SILVER"):
        t["SILVER"] = (f"Silver members receive a {p['q']}% discount on the weight surcharge only (not on the base fee or "
                       "on anything else), applied to the surcharge before it is added to the fee.")
    if has("WKND"):
        t["WKND"] = f"A shipment made on a Saturday or a Sunday pays a flat weekend fee of {p['wf']} credits."
    if has("WKND_GOLD"):
        t["WKND_GOLD"] = f"Gold members do not pay the weekend fee of {R('WKND')}."
    if has("WKND_EXC"):
        t["WKND_EXC"] = (f"Exception to {R('WKND_GOLD')}: a gold member shipping goods of type {p['exc_goods']} "
                         f"does pay the weekend fee of {R('WKND')}.")
    if has("MAXW"):
        t["MAXW"] = (f"A shipment of more than {p['M']} kg is refused, except goods of type {p['ex_goods']} shipped to "
                     f"zone {p['ex_zone']}, which are never refused under this rule.")
    if has("VIOL"):
        t["VIOL"] = ("A customer with 3 or more previous violations is refused. Exception: a gold member is not refused, "
                     f"but pays a flat penalty of {p['pen']} credits.")
    if has("CAP"):
        t["CAP"] = (f"The fee is capped at {p['C']} credits: if, at the moment this cap is applied, the fee is more than "
                    f"{p['C']}, it is lowered to {p['C']}. The cap does not apply to goods of type {p['cap_goods']}.")
    if has("MINFEE"):
        t["MINFEE"] = f"Minimum fee. If the fee ends up below {p['Mn']} credits it is raised to {p['Mn']} credits."
    if has("HIVAL"):
        t["HIVAL"] = (f"A shipment with a declared value of more than {p['V']} credits pays a flat high-value fee of "
                      f"{p['hf']} credits, unless the shipment is insured.")
    if has("WEEKDAY"):
        t["WEEKDAY"] = (f"On {p['wd_day']}, {R(p['wd_target'])} does not apply: for shipments made that day it is treated as if it "
                        "were not in this regulation (no fee, refusal, discount or exception defined by it takes effect).")
    if has("DEF"):
        t["DEF"] = (f"Definition. Goods of type {p['def_goods']} shipped to zone {p['def_from']} are treated as shipped to zone "
                    f"{p['def_to']} for all purposes of this regulation: every rule that mentions a zone (fees, rates, "
                    "limits and exceptions) uses zone " + p["def_to"] + " for such a shipment, and the listed zone is ignored.")
    st = []
    if has("DEF"):
        st.append(f"Determine the zone of the shipment using {R('DEF')}; this zone is used in every later step.")
    ref = [k for k in ("MAXW", "VIOL") if has(k)]
    st.append(f"Check refusals ({' and '.join(R(k) for k in ref)}, with the exceptions stated there). If the shipment is refused, "
              "the outcome is REFUSED: stop, no fee is computed, and no other rule can change that.")
    st.append(f"Start from the base fee ({R('BASE')})" + (f", doubled if {R('GOODSDBL')} applies" if has("GOODSDBL") else "") + ".")
    if has("SURCH"):
        st.append(f"Add the weight surcharge ({R('SURCH')})"
                  + (f", after first reducing it by the silver discount ({R('SILVER')}) if that applies" if has("SILVER") else "") + ".")
    for g in cfg["order"]:
        if g == "flats":
            fl = [f"the weekend fee ({R('WKND')}, with its waivers and exceptions)" if has("WKND") else "",
                  f"the high-value fee ({R('HIVAL')})" if has("HIVAL") else ""]
            st.append("Add " + " and ".join(x for x in fl if x) + ", where they apply.")
        elif g == "disc":
            st.append(f"Apply the gold discount ({R('GOLDDISC')}) to the fee accumulated so far, if it applies.")
        else:
            st.append(f"Apply the cap ({R('CAP')}) to the fee as it stands now, if it applies.")
    if has("VIOL"):
        st.append(f"Add the flat penalty of {R('VIOL')}, if it applies. It is not discounted or capped.")
    if has("MINFEE"):
        st.append(f"Apply the minimum fee ({R('MINFEE')}). The result is the final fee.")
    else:
        st.append("The result is the final fee.")
    t["ORDER"] = ("Order of computation. For each shipment proceed strictly in this order, and skip a step whose rule does "
                  "not apply to the shipment:\n" + "\n".join(f"     Step {i + 1}: {s}" for i, s in enumerate(st)))
    return t


def _render(cfg, cases):
    t = _rule_texts(cfg)
    by_num = sorted((cfg["num"][k], t[k]) for k in cfg["rules"])
    lines = [f"The {cfg['office']} Freight Office applies the regulation below to every shipment. All amounts are in "
             "credits. Each customer has a membership tier: none, bronze, silver or gold. A rule that names a tier applies "
             "to that tier only (not to higher or lower tiers); bronze and none members get no special treatment from any rule. "
             "Weights are whole kilograms.", "", "REGULATION"]
    lines += [f"Rule {n}. {x}" for n, x in by_num]
    lines += ["", "CASES"]
    for i, c in enumerate(cases, 1):
        lines.append(f"{i}. Zone {c['zone']}; {c['kg']} kg; {c['goods']}; tier {c['tier']}; {c['day']}; "
                     f"insured: {'yes' if c['insured'] else 'no'}; declared value {c['value']}; "
                     f"previous violations {c['viol']}.")
    lines += ["", "For each of the 8 cases compute the outcome: the final fee in credits (a whole number) or REFUSED. "
              "Work through each case carefully, rule by rule. End with a final line "
              '`ANSWER: [v1, v2, v3, v4, v5, v6, v7, v8]` (JSON on one line, in case order; each value is an integer or "REFUSED").']
    return "\n".join(lines)


# ---------------------------------------------------------------- check

def _norm(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else None
    if isinstance(v, str):
        s = v.strip().lower()
        if s == "refused":
            return "REFUSED"
        if re.fullmatch(r"-?\d+(\.0+)?", s):
            return int(s.split(".")[0])
    return None


def _check(resp, exp):
    got = extract_json(final_answer(resp.text) or "")
    if not isinstance(got, list):
        return Result(0.0, False, "no JSON list in the final ANSWER line")
    vals = [_norm(v) for v in got[:len(exp)]]
    bad = [f"#{i + 1} got {got[i]!r} want {exp[i]!r}" if i < len(vals) else f"#{i + 1} missing want {exp[i]!r}"
           for i in range(len(exp)) if i >= len(vals) or vals[i] != exp[i]]
    ok = len(exp) - len(bad)
    n = f"; list has {len(got)} entries, want {len(exp)}" if len(got) != len(exp) else ""
    return Result(ok / len(exp), not bad and len(got) == len(exp), (f"{ok}/{len(exp)} right: " + "; ".join(bad) + n) if bad or n else "all right")


def generate(rng, n, level=5):
    items = []
    for i in range(n):
        cfg, cases, exp = _build(rng)
        j = rng.choice([k for k, v in enumerate(exp) if v != "REFUSED"] or [0])
        wrong = list(exp)
        wrong[j] = exp[j] + rng.choice([1, -1, 5, 10]) if exp[j] != "REFUSED" else 0
        items.append(Item(f"policy-{i:02d}", "policy", [{"role": "user", "content": _render(cfg, cases)}],
                          lambda resp, exp=exp: _check(resp, exp), expected=exp,
                          extra={"oracle": f"ANSWER: {json.dumps(exp)}", "near_miss": f"ANSWER: {json.dumps(wrong)}"},
                          max_tokens=8192))
    return items
