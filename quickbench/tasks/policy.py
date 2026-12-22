"""Policy: apply an invented freight regulation of 16 interacting rules to 8 linked shipments (exact, deterministic).

The regulation always has 16 rules: 11 core ones (two weekday suspensions and a running record of violations among them),
3 modifiers out of 5 (tier status, second surcharge limit, billed weight, zone definition, exception to a suspension) and
2 other rules. Rules that change another rule "at a distance" act together, and the 8 cases (4 customers, handled in the
listed order) are linked through the customers' violation records. Cases come from a seeded hill climb that stops only when
every acceptance condition (see _deficit) holds; the answer is always the one computed by `evaluate`.
"""
import json
import re

from ..common import Item, Result, extract_json, fake_name, final_answer

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKEND = ("Saturday", "Sunday")
TIERS = ["none", "bronze", "silver", "gold"]
GOODS = ["glassware", "textiles", "machinery", "produce", "chemicals", "ceramics", "timber", "electronics", "furniture", "paper"]
CORE = ["BASE", "ORDER", "ROUND", "SURCH", "SILVER", "GOLDDISC", "MAXW", "VIOL", "WDA", "WDB", "RECORD"]
MODS = ["STATUS", "THRESH", "BILLKG", "DEF", "WDEXC"]
OTHERS = ["GOODSDBL", "WKND", "CAP", "MINFEE", "HIVAL", "REPEAT"]
ALL = CORE + MODS + OTHERS
WD_TARGETS = ["SURCH", "SILVER", "GOLDDISC", "GOODSDBL", "WKND", "CAP", "HIVAL", "MAXW", "VIOL", "MINFEE", "REPEAT"]
CROSS = frozenset(["WDA", "WDB", "RECORD"] + MODS)      # rules that act on other rules (the ones this item is about)
N_CUST = 4
N_CASES = 8


def _disc(x, pct, d):
    """x reduced by pct percent, the result rounded down or up to a whole number."""
    return x * (100 - pct) // 100 if d == "down" else -(-x * (100 - pct) // 100)


def evaluate(cfg, customers, cases, disabled=frozenset()):
    """Reference answers (int fee or "REFUSED" per case, cases handled in order). Rules in `disabled` are treated as absent
    (ROUND flips, ORDER reverses, disabling RECORD freezes the initial violations)."""
    p = cfg["p"]
    act = cfg["has"] - disabled
    rec = [u["viol"] for u in customers]
    seen = [False] * len(customers)
    d = cfg["dir"]
    if "ROUND" in disabled:
        d = "up" if d == "down" else "down"
    order = cfg["order"] if "ORDER" not in disabled else cfg["order"][::-1]
    out = []
    for c in cases:
        goods, kg, ci, day, insured = c["goods"], c["kg"], c["cust"], c["day"], c["insured"]
        sus = [p[w + "_target"] for w in ("WDA", "WDB") if w in act and p[w + "_day"] == day
               and not (w == "WDA" and "WDEXC" in act and goods == p["wdx_goods"])]
        on = lambda k: k in act and k not in sus
        zone, tier, viol = c["zone"], customers[ci]["tier"], rec[ci]
        if on("DEF") and goods == p["def_goods"] and zone == p["def_from"]:
            zone = p["def_to"]
        if on("STATUS") and tier == "gold" and viol == 2:
            tier = "silver"
        if (on("MAXW") and kg > p["M"] and not (goods == p["ex_goods"] and zone == p["ex_zone"])) or (
                on("VIOL") and viol >= 3 and tier != "gold"):
            out.append("REFUSED")
            if "RECORD" in act:
                rec[ci] += 1
            continue
        fee = p["base"][zone]
        if on("GOODSDBL") and goods == p["gd"] and not insured:
            fee *= 2
        if on("REPEAT") and seen[ci]:
            fee -= p["rep"]
        if on("SURCH"):
            w = kg + (p["bk_n"] if on("BILLKG") and goods == p["bk_goods"] else 0)
            lim = p["T2"] if on("THRESH") and (insured if p["th_kind"] == "insured" else zone == p["th_zone"]) else p["T"]
            if w > lim:
                sur = -(-(w - lim) // p["B"]) * (p["rate_hi"] if zone == p["hz"] else p["rate"])
                if on("SILVER") and tier == "silver":
                    sur = _disc(sur, p["q"], d)
                fee += sur
        for st in order:
            if st == "flats":
                if on("WKND") and day in WEEKEND:
                    fee += p["wf"]
                if on("HIVAL") and c["value"] > p["V"] and not insured:
                    fee += p["hf"]
            elif st == "disc":
                if on("GOLDDISC") and tier == "gold":
                    fee = _disc(fee, p["gp"], d)
            elif on("CAP") and goods != p["cap_goods"] and fee > p["C"]:
                fee = p["C"]
        if on("VIOL") and viol >= 3:
            fee += p["pen"]
        if on("MINFEE") and fee < p["Mn"]:
            fee = p["Mn"]
        seen[ci] = True
        out.append(fee)
    return out


# ---------------------------------------------------------------- config

def _pick_rules(rng):
    while True:
        rules = CORE + rng.sample(MODS, 3) + rng.sample(OTHERS, 2)
        if any(k in rules for k in ("WKND", "CAP", "HIVAL")):       # otherwise the order of computation never matters
            return [k for k in ALL if k in rules]


def _make_cfg(rng):
    rules = _pick_rules(rng)
    while True:
        names = [fake_name(rng) for _ in range(5 + N_CUST)]
        if len(set(names)) == len(names):
            break
    office, zones, cnames = names[0], names[1:5], names[5:]
    goods = rng.sample(GOODS, 5)
    nums = list(range(1, len(rules) + 1))
    rng.shuffle(nums)
    T, B = rng.choice([20, 25, 30, 40, 50]), rng.choice([5, 10, 10, 20])
    rate = rng.randint(3, 9)
    p = {"base": dict(zip(zones, rng.sample(range(40, 130, 5), 4))), "T": T, "B": B, "rate": rate,
         "rate_hi": rate + rng.randint(2, 5), "hz": rng.choice(zones), "gd": rng.choice(goods),
         "gp": rng.choice([10, 12, 15, 18, 20, 25]), "q": rng.choice([10, 15, 20, 30, 35, 40]),
         "wf": rng.randrange(10, 41, 5), "M": rng.choice([60, 80, 90, 100, 120]),
         "ex_goods": rng.choice(goods), "ex_zone": rng.choice(zones), "pen": rng.randrange(20, 81, 5),
         "cap_goods": rng.choice(goods), "C": 10 ** 9, "Mn": 0, "V": rng.choice([500, 1000, 1500, 2000, 5000]),
         "hf": rng.randrange(15, 60, 5), "rep": rng.randrange(10, 31, 5), "T2": T + rng.choice([-10, 10, 15, 20]),
         "th_kind": rng.choice(["insured", "zone"]), "th_zone": rng.choice(zones), "bk_goods": rng.choice(goods),
         "bk_n": rng.choice([5, 10, 15, 20]), "wdx_goods": rng.choice(goods)}
    p["WDA_target"], p["WDB_target"] = rng.sample([k for k in WD_TARGETS if k in rules], 2)
    p["WDA_day"] = rng.choice(WEEKEND if p["WDA_target"] == "WKND" else DAYS)
    while True:
        p["WDB_day"] = rng.choice(WEEKEND if p["WDB_target"] == "WKND" else DAYS)
        if p["WDB_day"] != p["WDA_day"]:
            break
    p["def_goods"] = rng.choice(goods)
    p["def_from"], p["def_to"] = rng.sample(zones, 2)
    order = [g for g, ks in (("flats", ("WKND", "HIVAL")), ("disc", ("GOLDDISC",)), ("cap", ("CAP",))) if any(k in rules for k in ks)]
    rng.shuffle(order)
    tiers = ["gold", "silver", "gold" if rng.random() < 0.75 else rng.choice(["none", "bronze", "silver"]),
             rng.choice(["none", "bronze", "silver"])]
    rng.shuffle(tiers)
    customers = [{"name": n, "tier": t, "viol": rng.choice([0, 1, 2, 2, 3, 4])} for n, t in zip(cnames, tiers)]
    return {"rules": rules, "has": frozenset(rules), "num": dict(zip(rules, nums)), "office": office, "zones": zones,
            "goods": goods, "p": p, "order": order, "dir": rng.choice(["down", "down", "up"])}, customers


def _pick(rng, cu, pred):
    ok = [j for j, u in enumerate(cu) if pred(u)]
    return rng.choice(ok) if ok else None


def _override(rng, cfg, cu, cs, i, k):
    """Force attributes of case cs[i] (or of its customer) so that rule k is likely to matter."""
    p, c = cfg["p"], cs[i]

    def cust(pred):
        j = _pick(rng, cu, pred)
        if j is not None:
            c["cust"] = j
    big = lambda: p["T"] + rng.randint(1, 3 * p["B"])
    if k == "GOODSDBL":
        c["goods"], c["insured"] = p["gd"], False
    elif k == "SURCH":
        c["kg"] = max(c["kg"], big())
    elif k == "SILVER":
        cust(lambda u: u["tier"] == "silver")
        c["kg"] = max(c["kg"], big())
    elif k == "GOLDDISC":
        cust(lambda u: u["tier"] == "gold")
    elif k == "WKND":
        c["day"] = rng.choice(WEEKEND)
    elif k == "MAXW":
        c["kg"] = p["M"] + rng.randint(1, 20)
        if rng.random() < 0.4:
            c["goods"], c["zone"] = p["ex_goods"], p["ex_zone"]
    elif k == "VIOL":
        cust(lambda u: u["viol"] >= 3)
        if cu[c["cust"]]["viol"] < 3:
            cu[c["cust"]]["viol"] = rng.choice([3, 3, 4])
    elif k == "STATUS":
        cust(lambda u: u["tier"] == "gold" and u["viol"] == 2)
        cu[c["cust"]]["tier"], cu[c["cust"]]["viol"] = "gold", 2
    elif k == "CAP":
        c["kg"] = max(c["kg"], p["T"] + 3 * p["B"])
        if c["goods"] == p["cap_goods"]:
            c["goods"] = rng.choice(cfg["goods"])
    elif k == "MINFEE":
        c["kg"] = rng.randint(1, p["T"])
        cust(lambda u: u["tier"] in ("gold", "silver"))
    elif k == "DEF":
        c["goods"], c["zone"] = p["def_goods"], p["def_from"]
    elif k == "HIVAL":
        c["value"], c["insured"] = p["V"] + rng.choice([1, 2, 50, 300]), False
    elif k == "THRESH":
        if p["th_kind"] == "insured":
            c["insured"] = True
        else:
            c["zone"] = p["th_zone"]
        lo, hi = sorted((p["T"], p["T2"]))
        c["kg"] = lo + rng.randint(1, hi - lo + p["B"])
    elif k == "BILLKG":
        c["goods"] = p["bk_goods"]
        c["kg"] = max(1, p["T"] - rng.randint(0, p["bk_n"] - 1) + rng.choice([0, 0, p["B"]]))
    elif k == "REPEAT":
        if i:
            c["cust"] = cs[rng.randrange(i)]["cust"]
    elif k in ("WDA", "WDB", "WDEXC"):
        w = "WDB" if k == "WDB" else "WDA"
        _override(rng, cfg, cu, cs, i, p[w + "_target"])
        c["day"] = p[w + "_day"]
        if k == "WDEXC":
            c["goods"] = p["wdx_goods"]
    return c


def _rand_case(rng, cfg):
    p = cfg["p"]
    T, B, M, V = p["T"], p["B"], p["M"], p["V"]
    if rng.random() < 0.5:
        kg = rng.choice([T, T + 1, T + B, T + B + 1, T + 2 * B, T + 2 * B + 1, p["T2"], p["T2"] + 1, M, M + 1, M - 1])
    else:
        kg = rng.randint(1, M + 25)
    value = rng.choice([V, V + 1, V - 1]) if rng.random() < 0.5 else rng.randint(50, 3 * V)
    return {"cust": rng.randrange(N_CUST), "zone": rng.choice(cfg["zones"]), "kg": max(1, kg), "goods": rng.choice(cfg["goods"]),
            "day": rng.choice(DAYS), "insured": rng.random() < 0.5, "value": value}


def _calibrate(rng, cfg, customers):
    """Pick cap / minimum fee so that both bind on a decent share of cases."""
    p = cfg["p"]
    off = frozenset(["CAP", "MINFEE"])
    fees = sorted(f for c in (_rand_case(rng, cfg) for _ in range(150)) if c["goods"] != p["cap_goods"]
                  for f in evaluate(cfg, customers, [c], off) if f != "REFUSED")
    q = lambda x: fees[int(x * (len(fees) - 1))]
    p["Mn"] = max(5, round(q(0.3) / 5) * 5)
    p["C"] = max(round(q(0.72) / 5) * 5, p["Mn"] + 30)


# ---------------------------------------------------------------- selection

def _analyze(cfg, cu, cs):
    """Outcomes and, per case, the set of rules that are decisive in it (outcome changes if the rule is disabled for the list)."""
    out = evaluate(cfg, cu, cs)
    dec = [[] for _ in cs]
    for k in cfg["rules"][1:]:
        alt = evaluate(cfg, cu, cs, frozenset([k]))
        for i, (a, b) in enumerate(zip(out, alt)):
            if a != b:
                dec[i].append(k)
    return out, [frozenset(x) for x in dec]


def _deficit(cfg, out, dec):
    """How far the list is from the acceptance conditions (0 = accepted), and the rules not decisive anywhere."""
    cov = frozenset().union(*dec)
    missing = [k for k in cfg["rules"][1:] if k not in cov]
    d = sum(3 if k in CROSS else 2 for k in missing)
    d += max(0, 3 - sum(len(x & {"WDA", "WDB"}) for x in dec)) * 2
    d += max(0, 3 - sum(len(x & CROSS) >= 2 for x in dec)) * 2
    nref = out.count("REFUSED")
    d += (2 if nref < 1 else nref - 3 if nref > 3 else 0)
    vals = [v for v in out if v != "REFUSED"]
    d += len(vals) - len(set(vals)) + sum(v <= 0 for v in vals)
    d += sum(max(0, 2 - len(x)) for v, x in zip(out, dec) if v != "REFUSED")
    return d, missing


def _valid(cu, cs):
    n = [0] * N_CUST
    for c in cs:
        n[c["cust"]] += 1
    t = [u["tier"] for u in cu]
    return all(1 <= x <= 3 for x in n) and "gold" in t and "silver" in t


ATTRS = ["cust", "zone", "kg", "goods", "day", "insured", "value"]


def _mutate(rng, cfg, cu, cs, missing):
    cu, cs = [dict(u) for u in cu], [dict(c) for c in cs]
    i, r = rng.randrange(N_CASES), rng.random()
    if missing and r < 0.5:
        k = rng.choice(missing)
        if k == "RECORD":
            j = rng.randrange(N_CUST)
            mine = [n for n, c in enumerate(cs) if c["cust"] == j]
            if len(mine) >= 2:
                _override(rng, cfg, cu, cs, mine[0], "MAXW")
                cu[j]["viol"] = 2
        else:
            _override(rng, cfg, cu, cs, i, k)
    elif r < 0.62:
        cs[i] = _rand_case(rng, cfg)
        for k in rng.sample(cfg["rules"], 2):
            _override(rng, cfg, cu, cs, i, k)
    elif r < 0.84:
        a = rng.choice(ATTRS)
        cs[i][a] = _rand_case(rng, cfg)[a]
    elif r < 0.92:
        u = cu[rng.randrange(N_CUST)]
        if rng.random() < 0.6:
            u["viol"] = rng.randint(0, 4)
        else:
            u["tier"] = rng.choice(TIERS)
    else:
        j = rng.randrange(N_CASES)
        cs[i], cs[j] = cs[j], cs[i]
    return cu, cs


def _search(rng, cfg, cu, steps):
    """Hill climb (sideways moves allowed) over the 8 cases and the customers' start state; None if it does not get there."""
    cu, cs = [dict(u) for u in cu], []
    for n in rng.sample([0, 0, 1, 1, 2, 2, 3, 3], N_CASES):
        cs.append({**_rand_case(rng, cfg), "cust": n})
        for k in rng.sample(cfg["rules"], 2):
            _override(rng, cfg, cu, cs, len(cs) - 1, k)
    out, cur = None, (10 ** 6, [])
    if _valid(cu, cs):
        out, dec = _analyze(cfg, cu, cs)
        cur = _deficit(cfg, out, dec)
    for _ in range(steps):
        if cur[0] == 0:
            return cu, cs, out
        cu2, cs2 = _mutate(rng, cfg, cu, cs, cur[1])
        if not _valid(cu2, cs2):
            continue
        o2, d2 = _analyze(cfg, cu2, cs2)
        new = _deficit(cfg, o2, d2)
        if new[0] <= cur[0]:
            cu, cs, out, cur = cu2, cs2, o2, new
    return (cu, cs, out) if cur[0] == 0 else None


def _build(rng):
    for _ in range(300):
        cfg, cu = _make_cfg(rng)
        _calibrate(rng, cfg, cu)
        r = _search(rng, cfg, cu, 250)
        if r:
            return cfg, r[0], r[1], r[2]
    raise RuntimeError("policy: no list of cases meets the acceptance conditions")


# ---------------------------------------------------------------- text

def _rule_texts(cfg):
    p, num, zn = cfg["p"], cfg["num"], cfg["zones"]
    R = lambda k: f"Rule {num[k]}"
    has = lambda k: k in cfg["has"]
    u, ex = p["T"], p["T"] + p["B"]
    t = {}
    t["BASE"] = ("Base fee. A shipment to " + ", ".join(f"zone {z} pays a base fee of {p['base'][z]} credits" for z in zn[:-1])
                 + f", and one to zone {zn[-1]} pays {p['base'][zn[-1]]} credits.")
    t["ROUND"] = (f"Rounding. Whenever a percentage discount ({R('SILVER')} and {R('GOLDDISC')}) "
                  f"is applied, the resulting amount is rounded {'DOWN' if cfg['dir'] == 'down' else 'UP'} to a whole number of "
                  f"credits at once (e.g. 100.{'8 becomes 100' if cfg['dir'] == 'down' else '2 becomes 101'}), before any later step. "
                  "Nothing else is ever rounded; all other amounts are whole credits.")
    t["SURCH"] = (f"Weight surcharge. A shipment of more than {u} kg pays a surcharge for every started {p['B']} kg above {u} kg "
                  f"(so {u + 1} to {ex} kg is one block, {ex + 1} to {ex + p['B']} kg is two blocks, and so on): "
                  f"{p['rate']} credits per block, or {p['rate_hi']} credits per block if the shipment is to zone {p['hz']}. "
                  f"A shipment of {u} kg or less pays no weight surcharge.")
    t["SILVER"] = (f"Silver members receive a {p['q']}% discount on the weight surcharge only (not on the base fee or "
                   "on anything else), applied to the surcharge before it is added to the fee.")
    t["GOLDDISC"] = (f"Gold members receive a {p['gp']}% discount on the running fee, i.e. on the total accumulated "
                     "at the moment this discount is applied (see the order of computation).")
    t["MAXW"] = (f"A shipment of more than {p['M']} kg is refused, except goods of type {p['ex_goods']} shipped to "
                 f"zone {p['ex_zone']}, which are never refused under this rule.")
    t["VIOL"] = ("A customer with 3 or more violations on record is refused. Exception: a gold member is not refused, "
                 f"but pays a flat penalty of {p['pen']} credits.")
    for w in ("WDA", "WDB"):
        t[w] = (f"On {p[w + '_day']}, {R(p[w + '_target'])} does not apply: for shipments made that day it is treated as if it "
                "were not in this regulation (no fee, refusal, discount or exception defined by it takes effect).")
    t["RECORD"] = ("Violations on record. The table of customers shows the violations on record before case 1. The cases are "
                   "handled one after the other in the listed order, whatever their weekday. Each time a case is refused, under "
                   "any rule, 1 is added to that customer's violations on record, counting from the customer's next case; "
                   "nothing else changes the record. Every rule that looks at violations uses the number on record at the "
                   "moment the case is handled.")
    if has("STATUS"):
        t["STATUS"] = ("A gold member with exactly 2 violations on record is treated as a silver member for all purposes of this "
                       "regulation: every rule that mentions gold or silver members treats such a customer as silver.")
    if has("THRESH"):
        who = "for insured shipments" if p["th_kind"] == "insured" else f"for shipments to zone {p['th_zone']}"
        t["THRESH"] = (f"In {R('SURCH')}, {who}, the limit is {p['T2']} kg instead of {u} kg, so only the weight above "
                       f"{p['T2']} kg is charged, in started blocks of {p['B']} kg counted from {p['T2']} kg; "
                       "block size and rates stay the same.")
    if has("BILLKG"):
        t["BILLKG"] = (f"Packaging. For {R('SURCH')} only, goods of type {p['bk_goods']} count as {p['bk_n']} kg heavier than "
                       f"listed: the weight that {R('SURCH')} compares with its limit and counts in blocks is the listed weight "
                       f"plus {p['bk_n']} kg. Every other rule uses the listed weight.")
    if has("DEF"):
        t["DEF"] = (f"Definition. Goods of type {p['def_goods']} shipped to zone {p['def_from']} are treated as shipped to zone "
                    f"{p['def_to']} for all purposes of this regulation: every rule that mentions a zone (fees, rates, "
                    "limits and exceptions) uses zone " + p["def_to"] + " for such a shipment, and the listed zone is ignored.")
    if has("WDEXC"):
        t["WDEXC"] = (f"Exception to {R('WDA')}: for goods of type {p['wdx_goods']}, {R(p['WDA_target'])} does apply on "
                      f"{p['WDA_day']}, as on any other day.")
    if has("GOODSDBL"):
        t["GOODSDBL"] = (f"Goods of type {p['gd']} have their base fee doubled, unless the shipment is insured. Only the base fee "
                         "is doubled, never any other charge.")
    if has("WKND"):
        t["WKND"] = f"A shipment made on a Saturday or a Sunday pays a flat weekend fee of {p['wf']} credits."
    if has("CAP"):
        t["CAP"] = (f"The fee is capped at {p['C']} credits: if, at the moment this cap is applied, the fee is more than "
                    f"{p['C']}, it is lowered to {p['C']}. The cap does not apply to goods of type {p['cap_goods']}.")
    if has("MINFEE"):
        t["MINFEE"] = f"Minimum fee. If the fee ends up below {p['Mn']} credits it is raised to {p['Mn']} credits."
    if has("HIVAL"):
        t["HIVAL"] = (f"A shipment with a declared value of more than {p['V']} credits pays a flat high-value fee of "
                      f"{p['hf']} credits, unless the shipment is insured.")
    if has("REPEAT"):
        t["REPEAT"] = ("Repeat customers. If an earlier case in the list by the same customer was accepted (not refused), the base "
                       "fee of this shipment" + (", after any doubling," if has("GOODSDBL") else "")
                       + f" is reduced by a flat {p['rep']} credits. This is a flat "
                       f"amount, not a percentage discount, so {R('ROUND')} does not concern it.")
    st = []
    info = [f"the violations on record ({R('RECORD')})"]
    if has("STATUS"):
        info.append(f"the tier of the customer ({R('STATUS')})")
    if has("DEF"):
        info.append(f"the zone of the shipment ({R('DEF')})")
    st.append("Determine " + ", ".join(info[:-1]) + (" and " if len(info) > 1 else "") + info[-1]
              + " for this case; they are used in every later step.")
    st.append(f"Check refusals ({R('MAXW')} and {R('VIOL')}, with the exceptions stated there). If the shipment is refused, the "
              f"outcome is REFUSED: stop, no fee is computed, and no other rule can change that ({R('RECORD')} still counts the refusal).")
    st.append(f"Start from the base fee ({R('BASE')})" + (f", doubled if {R('GOODSDBL')} applies" if has("GOODSDBL") else "")
              + (f", reduced by {R('REPEAT')} if it applies" if has("REPEAT") else "") + ".")
    st.append(f"Add the weight surcharge ({R('SURCH')}), after first reducing it by the silver discount ({R('SILVER')}) if that applies.")
    for g in cfg["order"]:
        if g == "flats":
            fl = [f"the weekend fee ({R('WKND')})" if has("WKND") else "",
                  f"the high-value fee ({R('HIVAL')})" if has("HIVAL") else ""]
            fl = [x for x in fl if x]
            st.append("Add " + " and ".join(fl) + (", where they apply." if len(fl) > 1 else ", where it applies."))
        elif g == "disc":
            st.append(f"Apply the gold discount ({R('GOLDDISC')}) to the fee accumulated so far, if it applies.")
        else:
            st.append(f"Apply the cap ({R('CAP')}) to the fee as it stands now, if it applies.")
    st.append(f"Add the flat penalty of {R('VIOL')}, if it applies. It is not discounted or capped.")
    if has("MINFEE"):
        st.append(f"Apply the minimum fee ({R('MINFEE')}). The result is the final fee.")
    else:
        st.append("The result is the final fee.")
    t["ORDER"] = ("Order of computation. For each shipment proceed strictly in this order, and skip a step whose rule does "
                  "not apply to the shipment:\n" + "\n".join(f"     Step {i + 1}: {s}" for i, s in enumerate(st)))
    return t


def _render(cfg, customers, cases):
    t = _rule_texts(cfg)
    by_num = sorted((cfg["num"][k], t[k]) for k in cfg["rules"])
    lines = [f"The {cfg['office']} Freight Office applies the regulation below to every shipment. All amounts are in "
             "credits. Each customer has a membership tier: none, bronze, silver or gold. A rule that names a tier applies "
             "to that tier only (not to higher or lower tiers); bronze and none members get no special treatment from any rule. "
             "Weights are whole kilograms. Some rules suspend or change other rules. They always take effect, even where the "
             "order of computation does not mention them.", "", "REGULATION"]
    lines += [f"Rule {n}. {x}" for n, x in by_num]
    lines += ["", "CUSTOMERS"]
    lines += [f"- {u['name']}: tier {u['tier']}; violations on record: {u['viol']}" for u in customers]
    lines += ["", "CASES (to be handled in this order)"]
    for i, c in enumerate(cases, 1):
        lines.append(f"{i}. {customers[c['cust']]['name']}; zone {c['zone']}; {c['kg']} kg; {c['goods']}; {c['day']}; "
                     f"insured: {'yes' if c['insured'] else 'no'}; declared value {c['value']}.")
    lines += ["", "For each of the 8 cases compute the outcome: the final fee in credits (a whole number) or REFUSED. "
              "Work through each case carefully, rule by rule, in the listed order. End with a final line "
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


def generate(rng, n, level=6):
    items = []
    for i in range(n):
        cfg, cu, cs, exp = _build(rng)
        j = rng.choice([k for k, v in enumerate(exp) if v != "REFUSED"] or [0])
        wrong = list(exp)
        wrong[j] = exp[j] + rng.choice([1, -1, 5, 10]) if exp[j] != "REFUSED" else 0
        items.append(Item(f"policy-{i:02d}", "policy", [{"role": "user", "content": _render(cfg, cu, cs)}],
                          lambda resp, exp=exp: _check(resp, exp), expected=exp,
                          extra={"oracle": f"ANSWER: {json.dumps(exp)}", "near_miss": f"ANSWER: {json.dumps(wrong)}"}))
    return items
