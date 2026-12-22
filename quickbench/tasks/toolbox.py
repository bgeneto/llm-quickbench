"""Tool calling, hardest level: ~20 look-alike tools, and requests whose correct calls follow from a policy and
data given in the system message (time-zone and policy-driven scheduling, bill splitting with a payment limit,
constrained flight choice, stock replenishment). The expected set of calls is unique and derivable."""
import datetime as dt
import json

from ..common import FIRST, Item, Result, fake_name, norm
from .tools import WEEKDAYS, _eq, fn

_FIRST = [f for f in FIRST if f.isascii()]
DEPTS = ["Legal", "Finance", "Engineering", "Marketing", "Operations", "Procurement", "Sales", "Support"]
_LET = "ABCDEFGHJKLMNPQRSTUVWXYZ"


def _s(desc=""):
    d = {"type": "string"}
    if desc:
        d["description"] = desc
    return d


def _i(desc=""):
    d = {"type": "integer"}
    if desc:
        d["description"] = desc
    return d


_EMAILS = {"type": "array", "items": {"type": "string"}, "description": "attendee e-mail addresses"}
_DATE = "YYYY-MM-DD"
_TIME = "HH:MM, 24h"

TOOLS = [
    fn("create_event", "Create a one-off calendar event and send the invitations immediately. Not for repeating "
       "series; not for meetings that must only be proposed.",
       {"title": _s(), "date": _s(_DATE + ", local"), "start_time": _s(_TIME + ", local"),
        "duration_minutes": _i(), "attendees": _EMAILS},
       ["title", "date", "start_time", "duration_minutes", "attendees"]),
    fn("create_recurring_event", "Create a repeating calendar event. Only when the user explicitly asks for a series.",
       {"title": _s(), "first_date": _s(_DATE), "start_time": _s(_TIME),
        "repeat": {"type": "string", "enum": ["daily", "weekly"]}, "occurrences": _i(), "attendees": _EMAILS},
       ["title", "first_date", "start_time", "repeat", "occurrences", "attendees"]),
    fn("update_event", "Change the date and time of an existing event identified by its event_id. Never creates events.",
       {"event_id": _s(), "date": _s(_DATE), "start_time": _s(_TIME)}, ["event_id", "date", "start_time"]),
    fn("propose_event", "Send a tentative meeting proposal; nothing is booked until the attendees accept. Use only "
       "when the meeting must be proposed instead of created.",
       {"title": _s(), "date": _s(_DATE + ", local"), "start_time": _s(_TIME + ", local"),
        "duration_minutes": _i(), "attendees": _EMAILS},
       ["title", "date", "start_time", "duration_minutes", "attendees"]),
    fn("transfer_internal", "Move money between two of the user's OWN accounts. Never for other people.",
       {"from_account": _s(), "to_account": _s("name of the user's own account"), "amount_cents": _i("integer cents")},
       ["from_account", "to_account", "amount_cents"]),
    fn("transfer_external", "Send money immediately from the user's account to ANOTHER person. Not for the user's own "
       "accounts; not when approval is required.",
       {"from_account": _s(), "recipient": _s("the person's full name"), "amount_cents": _i("integer cents")},
       ["from_account", "recipient", "amount_cents"]),
    fn("request_transfer_approval", "Ask a human approver to authorise a payment that exceeds the transfer limit. Moves "
       "no money. Use INSTEAD of a transfer for that payment, never in addition.",
       {"from_account": _s(), "recipient": _s("person's full name or own account name"),
        "amount_cents": _i("integer cents")},
       ["from_account", "recipient", "amount_cents"]),
    fn("book_flight", "Buy a ticket on one specific flight now, for the given passenger. Use when the user wants the "
       "flight booked.",
       {"flight_id": _s(), "passenger_name": _s(), "seat_class": {"type": "string",
                                                                  "enum": ["economy", "premium_economy", "business"]},
        "frequent_flyer_number": _s()},
       ["flight_id", "passenger_name", "seat_class", "frequent_flyer_number"]),
    fn("hold_flight", "Reserve a flight for 24 hours WITHOUT paying. Only when the user explicitly says to hold it.",
       {"flight_id": _s(), "passenger_name": _s()}, ["flight_id", "passenger_name"]),
    fn("search_flights", "Search flights between two cities. Only when no flight list is already available.",
       {"origin": _s(), "destination": _s(), "date": _s(_DATE)}, ["origin", "destination", "date"]),
    fn("set_reminder_at", "Set a reminder for an absolute local date and clock time.",
       {"text": _s(), "date": _s(_DATE), "time": _s(_TIME)}, ["text", "date", "time"]),
    fn("set_reminder_in", "Set a reminder a number of minutes after the current time. Not for fixed clock times.",
       {"text": _s(), "minutes_from_now": _i()}, ["text", "minutes_from_now"]),
    fn("create_purchase_order", "Place a binding purchase order with a supplier for a quantity of a SKU.",
       {"sku": _s(), "quantity": _i("units"), "supplier": _s()}, ["sku", "quantity", "supplier"]),
    fn("request_quote", "Ask a supplier for a non-binding price quote for a quantity of a SKU. Places no order.",
       {"sku": _s(), "quantity": _i("units"), "supplier": _s()}, ["sku", "quantity", "supplier"]),
    fn("update_stock_level", "Correct the recorded on-hand count after a physical count. Never used to order stock.",
       {"sku": _s(), "new_on_hand": _i()}, ["sku", "new_on_hand"]),
    fn("send_email", "Send an e-mail immediately.",
       {"to": _s("e-mail address"), "subject": _s(), "body": _s()}, ["to", "subject", "body"]),
    fn("draft_email", "Save an e-mail as a draft WITHOUT sending it; for when the user wants to review it first.",
       {"to": _s("e-mail address"), "subject": _s(), "body": _s()}, ["to", "subject", "body"]),
    fn("lookup_order", "Look up an existing customer order by id (format ORD-12345).",
       {"order_id": _s()}, ["order_id"]),
    fn("convert_currency", "Convert an amount between ISO 4217 currencies.",
       {"amount": {"type": "number"}, "from_currency": _s(), "to_currency": _s()},
       ["amount", "from_currency", "to_currency"]),
    fn("get_weather", "Current weather for a city.",
       {"city": _s(), "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}}, ["city", "unit"]),
]

FOOTER = ("All the information you need is in this conversation. Make every required tool call at once, in this "
          "single turn, and make no other calls. Do not ask clarifying questions.")

# look-alike swaps used to build near-miss answers
SWAP = {"create_event": "propose_event", "propose_event": "create_event", "transfer_internal": "transfer_external",
        "transfer_external": "request_transfer_approval", "request_transfer_approval": "transfer_external",
        "book_flight": "hold_flight", "set_reminder_at": "set_reminder_in",
        "create_purchase_order": "request_quote", "request_quote": "create_purchase_order"}


def _hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def _money(c):
    return f"${c // 100}.{c % 100:02d}"


def _uniq_names(rng, k, taken=()):
    out = []
    while len(out) < k:
        nm = fake_name(rng)
        if nm not in out and nm not in taken:
            out.append(nm)
    return out


def _uoff(m):
    return f"UTC{'+' if m >= 0 else '-'}{abs(m) // 60:02d}:{abs(m) % 60:02d}"


# ---------------------------------------------------------------- kind 0: scheduling

def _k0(rng, today):
    firsts = rng.sample(_FIRST, 6)
    s = _uniq_names(rng, 6)
    D, E = rng.sample(DEPTS, 2)
    rest = [d for d in DEPTS if d != D]

    def other():
        return D if rng.random() < 0.12 else rng.choice(rest)

    dA = other()
    dB = rng.choice([d for d in DEPTS if d != dA])
    domain = fake_name(rng).lower() + ".example"
    people = [(firsts[0], s[0], D), (firsts[0], s[1], E), (firsts[1], s[2], dA), (firsts[2], s[2], dB),
              (firsts[3], s[3], other()), (firsts[4], s[4], other()), (firsts[5], s[5], other())]

    def mail(p):
        return f"{p[0].lower()}.{p[1].lower()}@{domain}"

    t1 = people[0] if rng.random() < 0.5 else people[1]
    t2 = rng.choice([people[2], people[3]])
    att = [t1, t2] + ([rng.choice(people[4:])] if rng.random() < 0.6 else [])
    propose = any(p[2] == D for p in att)

    want_late = rng.random() < 0.5
    loff = rng.choice([-180, -180, -240, 0, 60])
    for _ in range(5000):
        roff = rng.choice([-480, -300, 0, 60, 120, 330, 480, 540])
        if roff == loff:
            continue
        wd, k = rng.randrange(5), rng.choice([1, 2])
        h, mi = rng.randint(6, 23), rng.choice([0, 15, 30, 45])
        monday = today - dt.timedelta(days=today.weekday())
        rdate = monday + dt.timedelta(days=7 * k + wd)
        ldt = dt.datetime.combine(rdate, dt.time(h, mi)) - dt.timedelta(minutes=roff) + dt.timedelta(minutes=loff)
        tm = ldt.hour * 60 + ldt.minute
        if ldt.weekday() >= 5 or tm < 7 * 60 or tm == 17 * 60 or (tm > 17 * 60) != want_late:
            continue
        break
    if tm > 17 * 60:
        d = ldt.date() + dt.timedelta(days=1)
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        date, start = d, "09:00"
    else:
        date, start = ldt.date(), _hhmm(tm)
    dur = rng.choice([30, 45, 60, 90, 120])
    title = f"{fake_name(rng)} {rng.choice(['budget review', 'kickoff', 'sync', 'planning', 'retro'])}"

    directory = list(people)
    rng.shuffle(directory)
    rows = "\n".join(f"- {p[0]} {p[1]} | {p[2]} | {mail(p)}" for p in directory)
    sysm = (f"You are the assistant of a user at {domain.split('.')[0].capitalize()} Corp. {{today}}\n"
            f"The user's local time zone is {_uoff(loff)}; the calendar tools take local dates and times.\n"
            f"Weeks run Monday to Sunday: 'next week' is the week after the one that contains today, 'the week after "
            f"next' the one after that. A weekday name in a request refers to the calendar date in the time zone "
            f"stated for the meeting time.\n\n"
            f"Company directory (name | department | e-mail):\n{rows}\n\n"
            f"Policy:\n"
            f"1. A meeting with anyone from the {D} department must be proposed with propose_event; every other "
            f"meeting is created with create_event.\n"
            f"2. A meeting whose local start time would be after 17:00 is moved to 09:00 on the next working day "
            f"(Monday to Friday) after its local date, with the same duration. Use the moved date and time in the call.\n"
            f"3. The attendees list contains the e-mail addresses of the invited colleagues only (not the user).")

    def ref(p, first_only):
        return f"{p[0]} from {p[2]}" if first_only else f"{p[0]} {p[1]}"

    refs = [ref(t1, True)] + [ref(p, False) for p in att[1:]]
    who = refs[0] if len(refs) == 1 else ", ".join(refs[:-1]) + " and " + refs[-1]
    user = (f"Please set up '{title}' with {who} on the {WEEKDAYS[wd]} of "
            f"{'next week' if k == 1 else 'the week after next'} at {h:02d}:{mi:02d} {_uoff(roff)}, "
            f"lasting {dur} minutes.")
    want = [("propose_event" if propose else "create_event",
             {"title": title, "date": date.isoformat(), "start_time": start, "duration_minutes": dur,
              "attendees": [mail(p) for p in att]})]
    return sysm, user, want


# ---------------------------------------------------------------- kind 1: bill split

def _k1(rng, today):
    while True:
        ndue = rng.choice([2, 3])
        names = [f"{f} {sn}" for f, sn in zip(rng.sample(_FIRST, 8), _uniq_names(rng, 8))]
        payers, extras = names[:4], names[4:]
        roles = ["due"] * ndue + ([rng.choice(["notin", "settled"])] if ndue == 3 else ["notin", "settled"])
        rng.shuffle(roles)
        due_idx = [i for i, r in enumerate(roles) if r == "due"]
        own_i = rng.choice(due_idx) if rng.random() < 0.7 else -1
        own_acct = rng.choice(["savings", "trip-fund", "emergency"])
        what = rng.sample(["Dinner at the harbour", "Cabin rental", "Fuel", "Boat tour", "Museum tickets",
                           "Groceries", "Taxi to the airport", "Car rental"], 4)
        exps = []
        for i, role in enumerate(roles):
            payer = own_acct if i == own_i else payers[i]
            tip = rng.choice([0, 10, 12, 15, 18, 20])
            total = rng.randint(4000, 60000)
            others = rng.sample(extras, rng.randint(1, 3))
            split = ([] if role == "notin" else ["me"]) + ([payer] if payer != own_acct and rng.random() < 0.8 else []) + others
            rng.shuffle(split)
            skipped = [e for e in extras if e not in split and rng.random() < 0.5][:1]
            grand = total + (total * tip + 50) // 100
            share = -(-grand // len(split))
            exps.append(dict(role=role, payer=payer, tip=tip, total=total, split=split, skipped=skipped,
                             share=share, what=what[i]))
        shares = sorted(e["share"] for e in exps if e["role"] == "due")
        j = rng.randrange(len(shares) - 1)
        lo, hi = shares[j] + 100, shares[j + 1] - 100
        cands = [x for x in range(500, 60001, 500) if lo < x < hi]
        # at least one due share above and one below the limit, all with a 100-cent margin
        if not cands:
            continue
        limit = rng.choice(cands)
        if not any(s_ < limit for s_ in shares) or not any(s_ > limit for s_ in shares):
            continue
        if any(abs(s_ - limit) < 100 for s_ in shares):
            continue
        break
    lines = []
    for n_, e in enumerate(exps, 1):
        tip = f" plus {e['tip']}% tip" if e["tip"] else ", no tip"
        paid = (f"paid from my own account {e['payer']}" if e["payer"] == own_acct else f"paid by {e['payer']}")
        txt = f"{n_}. {e['what']}: bill {_money(e['total'])}{tip}, {paid}. Split among: {', '.join(e['split'])}."
        if e["skipped"]:
            txt += f" ({e['skipped'][0]} had no part in it and is not in the split.)"
        if e["role"] == "settled":
            txt += " I already paid my share of this one in cash."
        lines.append(txt)
    sysm = ("{today}\n"
            "You handle payments for the user. Every payment is made from the user's account \"checking\". "
            f"The user's own accounts are: checking, {own_acct}"
            + ("" if own_acct == "savings" else ", savings") + ".\n\n"
            "Policy:\n"
            "1. Amounts in tool calls are integer cents.\n"
            "2. For each expense the tip is bill x tip% rounded half up to the cent; the bill plus tip is divided "
            "equally among the people in its 'Split among' list ('me' is the user), and each share is rounded UP to "
            "the next cent.\n"
            "3. The user owes the payer of an expense the user's share of it, unless the user is not in the split or "
            "has already paid that share. An expense paid from one of the user's own accounts still has to be settled: "
            "that account is the payer, and the user's share is moved back to it from \"checking\".\n"
            "4. Pay a person with transfer_external (recipient = full name). Pay one of the user's own accounts with "
            "transfer_internal.\n"
            f"5. A single payment of MORE than {_money(limit)} ({limit} cents) must not be transferred: use "
            "request_transfer_approval for it instead (recipient = the person's full name or the own account's name).")
    user = "Please settle what I owe for our trip. The expenses:\n" + "\n".join(lines)
    want = []
    for e in exps:
        if e["role"] != "due":
            continue
        own = e["payer"] == own_acct
        if e["share"] > limit:
            want.append(("request_transfer_approval", {"from_account": "checking", "recipient": e["payer"],
                                                       "amount_cents": e["share"]}))
        elif own:
            want.append(("transfer_internal", {"from_account": "checking", "to_account": e["payer"],
                                               "amount_cents": e["share"]}))
        else:
            want.append(("transfer_external", {"from_account": "checking", "recipient": e["payer"],
                                               "amount_cents": e["share"]}))
    return sysm, user, want


# ---------------------------------------------------------------- kind 2: flight choice

_DUR = {0: (90, 240), 1: (180, 360), 2: (300, 480)}


def _k2(rng, today):
    early = rng.random() < 0.5
    m = rng.choice([3, 4])
    chosen = rng.sample(["stops", "bag", "dep", "arr"], m)
    cons = [c for c in ["stops", "bag", "dep", "arr"] if c in chosen]
    S = rng.choice([0, 1])
    T1 = rng.choice([360, 390] if early else [360, 390, 420, 540, 600])
    T2 = rng.choice([960, 1020, 1080, 1140, 1200])

    def viol(f):
        v = []
        if "stops" in cons and f["stops"] > S:
            v.append("stops")
        if "bag" in cons and not f["bag"]:
            v.append("bag")
        if "dep" in cons and f["dep"] < T1:
            v.append("dep")
        if "arr" in cons and f["arr"] > T2:
            v.append("arr")
        return v

    def margins(f):
        return (abs(f["dep"] - 480) >= 10 and ("dep" not in cons or abs(f["dep"] - T1) >= 15)
                and ("arr" not in cons or abs(f["arr"] - T2) >= 15))

    def gen(target, want_early=None):
        for _ in range(30000):
            st = rng.choice([0, 1, 2])
            dep = 5 * rng.randint(60, 216)
            lo, hi = _DUR[st]
            arr = dep + 5 * rng.randint(lo // 5, hi // 5)
            f = {"stops": st, "dep": dep, "arr": arr, "bag": rng.random() < 0.5}
            if arr > 1380 or not margins(f):
                continue
            if target is not None and viol(f) != target:
                continue
            if want_early is not None and (dep < 480) != want_early:
                continue
            return f
        raise RuntimeError("flight generation failed")

    total = rng.randint(6, 8)
    n_extra = total - 1 - len(cons)
    pw = rng.randint(250, 900)
    cheaper = rng.sample(range(pw - 200, pw - 9), len(cons))
    pricier = rng.sample(range(pw + 10, pw + 300), n_extra)
    flights = [dict(gen([], early), price=pw, win=True)]
    for c, pr in zip(cons, cheaper):
        flights.append(dict(gen([c]), price=pr, win=False))
    for pr in pricier:
        flights.append(dict(gen(None), price=pr, win=False))
    ids = []
    while len(ids) < len(flights):
        x = rng.choice(_LET) + rng.choice(_LET) + str(rng.randint(100, 989))
        if x not in ids:
            ids.append(x)
    for f, x in zip(flights, ids):
        f["id"] = x
    win = flights[0]
    rng.shuffle(flights)

    fdate = today + dt.timedelta(days=rng.randint(10, 60))
    cities = _uniq_names(rng, 2)
    name = f"{rng.choice(_FIRST)} {fake_name(rng)}"
    ff = f"FF{rng.randint(100000, 999999)}"
    cabin = rng.choice([("Economy", "economy"), ("Premium Economy", "premium_economy"), ("Business", "business")])
    H = rng.choice([2, 3, 4, 5, 6])
    rows = "\n".join(f"{f['id']} | ${f['price']} | {f['stops']} | {_hhmm(f['dep'])} | {_hhmm(f['arr'])} | "
                     f"{'1 checked bag' if f['bag'] else 'none'}" for f in flights)
    sysm = ("{today}\n"
            f"User profile: passenger name {name}; frequent flyer number {ff}; cabin {cabin[0]}.\n\n"
            f"Available flights from {cities[0]} to {cities[1]} on {fdate.isoformat()} (prices in USD for the user's "
            f"cabin; all times local, every flight arrives the same day):\n"
            f"Flight | Price | Stops | Departs | Arrives | Checked bag included\n{rows}\n\n"
            "Policy:\n"
            "1. Book with book_flight using the profile data. Use hold_flight only if the user asks to hold.\n"
            f"2. If the booked flight departs strictly before 08:00, also set one reminder with set_reminder_at exactly "
            f"{H} hours before departure (the reminder date may differ from the flight date), with the text "
            "\"Check in for <flight id>\". Otherwise set no reminder.")
    phr = {"stops": "is nonstop" if S == 0 else f"has at most {S} stop",
           "bag": "includes a checked bag", "dep": f"departs at {_hhmm(T1)} or later",
           "arr": f"arrives by {_hhmm(T2)} at the latest"}
    parts = [phr[c] for c in cons]
    rng.shuffle(parts)
    user = (f"Book me the cheapest flight on {fdate.isoformat()} that " + ", ".join(parts[:-1]) + " and " + parts[-1]
            + ".")
    want = [("book_flight", {"flight_id": win["id"], "passenger_name": name, "seat_class": cabin[1],
                             "frequent_flyer_number": ff})]
    if win["dep"] < 480:
        r = dt.datetime.combine(fdate, dt.time(win["dep"] // 60, win["dep"] % 60)) - dt.timedelta(hours=H)
        want.append(("set_reminder_at", {"text": f"Check in for {win['id']}", "date": r.date().isoformat(),
                                         "time": r.strftime("%H:%M")}))
    return sysm, user, want


# ---------------------------------------------------------------- kind 3: stock

def _k3(rng, today):
    n = rng.randint(6, 8)
    r = rng.randint(2, min(5, n - 2))
    sup = [x + " Ltd" for x in _uniq_names(rng, 3)]
    S = rng.choice(sup)
    others = [x for x in sup if x != S]
    sup_for = [S, rng.choice(others)] + [rng.choice(sup) for _ in range(r - 2)]
    rng.shuffle(sup_for)
    skus = []
    while len(skus) < n:
        x = "".join(rng.choice(_LET) for _ in range(3)) + f"-{rng.randint(1000, 9999)}"
        if x not in skus:
            skus.append(x)
    rows = []   # dict(sku, avail, reserved, minimum, pack, status, supplier, order)
    for i in range(n):
        mn = rng.randint(10, 120)
        pack = rng.choice([5, 6, 10, 12, 24, 25, 48, 50])
        if i < r:
            role, avail, status, sp = "order", rng.randint(0, mn - 1), "active", sup_for[i]
        elif i == r:
            role, avail, status, sp = "disc", rng.randint(0, mn - 1), "discontinued", rng.choice(sup)
        elif i == r + 1:
            role, avail, status, sp = "equal", mn, "active", rng.choice(sup)
        else:
            role, avail, status, sp = "ok", mn + rng.randint(1, 100), "active", rng.choice(sup)
        res = rng.randint(0, 80)
        row = dict(sku=skus[i], avail=avail, reserved=res, onhand=avail + res, minimum=mn, pack=pack, status=status,
                   supplier=sp, role=role)
        row["qty"] = -(-(2 * mn - avail) // pack) * pack if role == "order" else 0
        rows.append(row)
    rng.shuffle(rows)
    table = "\n".join(f"{x['sku']} | {x['onhand']} | {x['reserved']} | {x['minimum']} | {x['pack']} | {x['status']} | "
                      f"{x['supplier']}" for x in rows)
    sysm = ("{today}\n"
            "You run stock replenishment for a warehouse. Stock table:\n"
            "SKU | On hand | Reserved | Minimum | Pack size | Status | Supplier\n"
            f"{table}\n\n"
            "Policy:\n"
            "1. Available = on hand - reserved.\n"
            "2. An item needs reordering when its available quantity is strictly less than its minimum. Items with "
            "status discontinued are never ordered.\n"
            "3. The order quantity is the smallest multiple of the pack size that brings available up to at least "
            "2 x minimum (i.e. at least 2 x minimum - available units, rounded UP to full packs).\n"
            f"4. Items whose supplier is {S} must not be ordered directly: use request_quote (same sku, quantity and "
            "supplier) instead of create_purchase_order.\n"
            "5. Never change stock levels.")
    user = "Run the replenishment now for the whole stock table: place every order or quote that is needed."
    want = [("request_quote" if x["supplier"] == S else "create_purchase_order",
             {"sku": x["sku"], "quantity": x["qty"], "supplier": x["supplier"]}) for x in rows if x["role"] == "order"]
    return sysm, user, want


# ---------------------------------------------------------------- generation and checking

_KINDS = [_k0, _k1, _k2, _k3]


def _tc(name, args, j):
    return {"id": f"call_{j}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def _mutate(rng, want):
    """Near-miss: the oracle with one wrong look-alike tool or one wrong argument."""
    idx = rng.randrange(len(want))
    calls = [[nm, dict(a)] for nm, a in want]
    nm, a = calls[idx]
    if nm in SWAP and rng.random() < 0.5:
        calls[idx][0] = SWAP[nm]
    else:
        key = rng.choice(list(a))
        v = a[key]
        if isinstance(v, list):
            a[key] = ["zz.wrong@mail.example"] + v[1:]
        elif isinstance(v, int):
            a[key] = v + 1
        else:
            a[key] = f"{v}x"
    return [_tc(n_, a_, j) for j, (n_, a_) in enumerate(calls)]


def _veq(g, w):
    if isinstance(w, list):
        if not isinstance(g, list):
            return False
        return sorted(norm(x) for x in g) == sorted(norm(x) for x in w)
    return _eq(g, w)


def _parse(resp):
    out = []
    for c in (getattr(resp, "tool_calls", None) or []):
        f = c.get("function") if isinstance(c, dict) else None
        f = f if isinstance(f, dict) else {}
        raw = f.get("arguments")
        if isinstance(raw, dict):
            args = raw
        else:
            try:
                args = json.loads(raw or "{}")
            except (TypeError, ValueError):
                args = None
        out.append((f.get("name"), args if isinstance(args, dict) else None))
    return out


def _match(want, calls):
    """Maximum one-to-one matching (Kuhn); returns the list of wanted indices that got a call."""
    adj = [[j for j, (cn, ca) in enumerate(calls)
            if cn == wn and isinstance(ca, dict) and all(_veq(ca.get(k), v) for k, v in wa.items())]
           for wn, wa in want]
    owner = {}

    def aug(i, seen):
        for j in adj[i]:
            if j in seen:
                continue
            seen.append(j)
            if j not in owner or aug(owner[j], seen):
                owner[j] = i
                return True
        return False

    for i in range(len(want)):
        aug(i, [])
    return sorted(owner.values())


def _make_check(want):
    def check(resp):
        calls = _parse(resp)
        got = _match(want, calls)
        hits = len(got)
        extra = max(0, len(calls) - len(want))
        missing = [want[i][0] for i in range(len(want)) if i not in got]
        score = max(0.0, (hits - 0.5 * extra) / len(want))
        ok = hits == len(want) and extra == 0
        return Result(score, ok, f"matched {hits}/{len(want)}, extra {extra}, missing {missing}; got {calls}")
    return check


def generate(rng, n, level=4):
    items = []
    for i in range(n):
        today = dt.date(2027, 3, 1) + dt.timedelta(days=rng.randint(0, 200))
        now = f"{rng.randint(8, 17):02d}:{rng.choice([0, 5, 15, 30, 45]):02d}"
        head = f"Today is {WEEKDAYS[today.weekday()]}, {today.isoformat()}. The current local time is {now}."
        sysm, user, want = _KINDS[i % 4](rng, today)
        sysm = sysm.replace("{today}", head) + "\n\n" + FOOTER
        msgs = [{"role": "system", "content": sysm}, {"role": "user", "content": user}]
        extra = {"tools": TOOLS, "oracle": [_tc(nm, a, j) for j, (nm, a) in enumerate(want)],
                 "near_miss": _mutate(rng, want)}
        items.append(Item(f"tools-{i:02d}", "tools", msgs, _make_check(want), expected=want, extra=extra))
    return items
