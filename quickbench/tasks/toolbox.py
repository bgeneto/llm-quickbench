"""Tool calling, hardest level: ~20 look-alike tools, and requests whose correct calls follow from a policy and
data given in the system message. Every request needs several calls (3 to 8), among them conditional follow-up calls
that only the policy reveals (reminders, approvals, quotes, holds): three scheduling requests with time-zone moves
and a facilitator rule, a bill split with netting between payees, a limit and two reminders, outbound and return
flights for two passengers, and stock replenishment with supplier totals. The expected set of calls is unique and
derivable from the text; an item counts only when every call is right and there are no extra calls."""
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
    fn("book_flight", "Buy a ticket on one specific flight now, for the given passenger. Not for flights that are "
       "only to be held.",
       {"flight_id": _s(), "passenger_name": _s(), "seat_class": {"type": "string",
                                                                  "enum": ["economy", "premium_economy", "business"]},
        "frequent_flyer_number": _s()},
       ["flight_id", "passenger_name", "seat_class", "frequent_flyer_number"]),
    fn("hold_flight", "Reserve a flight for 24 hours WITHOUT paying. Only when the user or a policy says to hold it.",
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
        "book_flight": "hold_flight", "hold_flight": "book_flight", "set_reminder_at": "set_reminder_in",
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

_TOPICS = ["budget review", "kickoff", "sync", "planning", "retro", "workshop", "demo", "handover"]
_OFFS = [-480, -300, -240, -180, 0, 60, 120, 330, 480, 540]


def _join(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _slot(rng, monday, roff, loff, late):
    """A meeting time stated with offset roff; its local start is after 17:00 (late) or from 07:00 to before 17:00."""
    for _ in range(300):
        wd, k = rng.randrange(5), rng.choice([1, 2])
        h, mi = rng.randint(6, 23), rng.choice([0, 15, 30, 45])
        rdate = monday + dt.timedelta(days=7 * k + wd)
        ldt = dt.datetime.combine(rdate, dt.time(h, mi)) + dt.timedelta(minutes=loff - roff)
        tm = ldt.hour * 60 + ldt.minute
        if ldt.weekday() >= 5 or tm < 7 * 60 or tm == 17 * 60 or (tm > 17 * 60) != late:
            continue
        fin = ldt
        if late:
            d = ldt.date() + dt.timedelta(days=1)
            while d.weekday() >= 5:
                d += dt.timedelta(days=1)
            fin = dt.datetime.combine(d, dt.time(9, 0))
        return dict(wd=wd, k=k, h=h, mi=mi, roff=roff, fin=fin)
    return None


def _k0(rng, today):
    monday = today - dt.timedelta(days=today.weekday())
    for _ in range(500):
        firsts = rng.sample(_FIRST, 8)
        sn = _uniq_names(rng, 8)
        D, E = rng.sample(DEPTS, 2)
        rest = [d for d in DEPTS if d != D]

        def other():
            return D if rng.random() < 0.12 else rng.choice(rest)

        dA, dB = other(), other()
        if dA == dB:
            continue
        domain = fake_name(rng).lower() + ".example"
        people = [(firsts[0], sn[0], D), (firsts[0], sn[1], E), (firsts[1], sn[2], dA), (firsts[2], sn[2], dB)]
        people += [(firsts[i], sn[i], other()) for i in range(3, 7)]
        fac = (firsts[7], sn[7], D if rng.random() < 0.5 else rng.choice(rest))
        loff = rng.choice([-180, -180, -240, 0, 60])
        dur = [rng.choice([30, 45, 60, 60, 90, 120]) for _ in range(3)]
        if not (any(x > 60 for x in dur) and any(x <= 60 for x in dur)):
            continue
        mv = rng.sample(range(3), rng.choice([1, 2]))
        roffs = rng.sample([o for o in _OFFS if o != loff], 3)
        slots = [_slot(rng, monday, roffs[i], loff, i in mv) for i in range(3)]
        titles = [f"{fake_name(rng)} {rng.choice(_TOPICS)}" for _ in range(3)]
        if None in slots or len(set(titles)) < 3:
            continue
        inv = []
        for i in range(3):
            g = rng.sample(people, rng.choice([2, 3]))
            if dur[i] > 60 and rng.random() < 0.3:
                g[-1] = fac
            inv.append(g)
        att = [g + ([fac] if dur[i] > 60 and fac not in g else []) for i, g in enumerate(inv)]
        prop = [any(p[2] == D for p in a) for a in att]
        if all(prop) or not any(prop):
            continue
        iv = sorted((slots[i]["fin"], slots[i]["fin"] + dt.timedelta(minutes=dur[i])) for i in range(3))
        if any(iv[i][1] > iv[i + 1][0] for i in range(2)):
            continue
        break
    else:
        raise RuntimeError("scheduling generation failed")

    def mail(p):
        return f"{p[0].lower()}.{p[1].lower()}@{domain}"

    directory = people + [fac]
    rng.shuffle(directory)
    rows = "\n".join(f"- {p[0]} {p[1]} | {p[2]} | {mail(p)}" for p in directory)
    sysm = (f"You are the assistant of a user at {domain.split('.')[0].capitalize()} Corp. {{today}}\n"
            f"The user's local time zone is {_uoff(loff)}; the calendar tools take local dates and times.\n"
            f"Weeks run Monday to Sunday: 'next week' is the week after the one that contains today, 'the week after "
            f"next' the one after that. A weekday name in a request refers to the calendar date in the time zone "
            f"stated for that meeting time.\n\n"
            f"Company directory (name | department | e-mail):\n{rows}\n\n"
            f"Policy:\n"
            f"1. A meeting whose final attendees list (policy 3 included) contains anyone from the {D} department must "
            f"be proposed with propose_event; every other meeting is created with create_event.\n"
            f"2. If the start time of a meeting, converted to the user's local time zone ({_uoff(loff)}), is after "
            f"17:00 local time, the meeting is moved to 09:00 local time on the next working day (Monday to Friday) "
            f"after its local date, with the same duration. Use the moved date and time in the call.\n"
            f"3. The attendees list contains the e-mail addresses of the invited colleagues only (not the user). A "
            f"meeting longer than 60 minutes must also include {fac[0]} {fac[1]} (list them once if already invited).\n"
            f"4. For every meeting moved under policy 2, also set one reminder with set_reminder_at for 08:30 local "
            f"time on the date it was moved to, with the text \"Moved: <meeting title>\". Set no reminder for the other "
            f"meetings.")
    fi = rng.randrange(3)
    fj = rng.randrange(len(inv[fi]))
    lines, want = [], []
    for i in range(3):
        refs = [f"{p[0]} from {p[2]}" if (rng.random() < 0.3 or (i, j) == (fi, fj)) else f"{p[0]} {p[1]}"
                for j, p in enumerate(inv[i])]
        sl = slots[i]
        lines.append(f"{i + 1}. '{titles[i]}' with {_join(refs)} on the {WEEKDAYS[sl['wd']]} of "
                     f"{'next week' if sl['k'] == 1 else 'the week after next'} at {sl['h']:02d}:{sl['mi']:02d} "
                     f"{_uoff(sl['roff'])}, lasting {dur[i]} minutes.")
        fin = sl["fin"]
        want.append(("propose_event" if prop[i] else "create_event",
                     {"title": titles[i], "date": fin.date().isoformat(), "start_time": fin.strftime("%H:%M"),
                      "duration_minutes": dur[i], "attendees": [mail(p) for p in att[i]]}))
        if i in mv:
            want.append(("set_reminder_at", {"text": f"Moved: {titles[i]}", "date": fin.date().isoformat(),
                                             "time": "08:30"}))
    return sysm, "Please set up these three meetings:\n" + "\n".join(lines), want


# ---------------------------------------------------------------- kind 1: bill split

_WHAT = ["Dinner at the harbour", "Cabin rental", "Fuel", "Boat tour", "Museum tickets", "Groceries",
         "Taxi to the airport", "Car rental"]


def _k1(rng, today):
    tom = (today + dt.timedelta(days=1)).isoformat()

    def mk(payer, me, with_p, pool, k, forced=()):
        sp = (["me"] if me else []) + ([payer] if with_p else []) + list(forced)
        sp += rng.sample([x for x in pool if x not in sp and x != payer], k)
        rng.shuffle(sp)
        return sp

    def ex(pool, payer, split, mine=False, settled=False):
        tip, total = rng.choice([0, 10, 12, 15, 18, 20]), rng.randint(4000, 60000)
        grand = total + (total * tip + 50) // 100
        skipped = [x for x in pool if x not in split and x != payer and rng.random() < 0.5][:1]
        return dict(payer=payer, mine=mine, settled=settled, tip=tip, total=total, split=split, skipped=skipped,
                    share=-(-grand // len(split)))

    wantA, wantB, trig = rng.random() < 0.5, rng.random() < 0.25, rng.random() < 0.5
    for _ in range(20000):
        A, B, C, N, *extras = [f"{f} {sn}" for f, sn in zip(rng.sample(_FIRST, 9), _uniq_names(rng, 9))]
        pool = extras + [N]
        own_acct = rng.choice(["savings", "trip-fund", "emergency"])
        own5 = rng.random() < 0.5
        p5 = own_acct if own5 else C
        e1 = ex(pool, A, mk(A, True, rng.random() < 0.8, pool, rng.randint(1, 2)))
        e2 = ex(pool, A, mk(A, True, rng.random() < 0.8, pool, rng.randint(1, 2)))
        e3 = ex(pool, B, mk(B, True, rng.random() < 0.8, pool, rng.randint(1, 2)))
        e4 = ex(pool, "me", mk("me", True, False, pool, rng.randint(0, 2), [B] + ([A] if rng.random() < 0.25 else [])),
                mine=True)
        e5 = ex(pool, p5, mk(p5, True, not own5 and rng.random() < 0.8, pool, rng.randint(1, 2)))
        p6, settled = rng.choice([N, A, B]), rng.random() < 0.5
        e6 = ex(pool, p6, mk(p6, settled, rng.random() < 0.5, pool, rng.randint(1, 3)), settled=settled)
        exps = [e1, e2, e3, e4, e5, e6]
        owed, cred = {}, {}
        for e in exps:
            if e["mine"]:
                for p in e["split"]:
                    if p != "me":
                        cred[p] = cred.get(p, 0) + e["share"]
            elif "me" in e["split"] and not e["settled"]:
                owed[e["payer"]] = owed.get(e["payer"], 0) + e["share"]
        nets = [(p, owed[p] - cred.get(p, 0)) for p in owed] + [(p, -c) for p, c in cred.items() if p not in owed]
        pays = [(p, n) for p, n in nets if n > 0]
        nB = owed[B] - cred.get(B, 0)
        if len(pays) < 2 or any(abs(n) < 100 for _, n in nets) or (nB <= 0) != wantB:
            continue
        nA = owed[A] - cred.get(A, 0)
        cands = [c for c in range(500, 60001, 500)
                 if all(abs(n - c) >= 100 for _, n in pays) and any(n < c for _, n in pays) and any(n > c for _, n in pays)
                 and (max(e1["share"], e2["share"]) <= c - 100 and nA >= c + 100) == wantA]
        if not cands:
            continue
        limit = rng.choice(cands)
        T = sum(n for _, n in pays if n < limit)
        xs = (range(max(500, T // 3 // 500 * 500), T - 499, 500) if trig
              else range(-(-(T + 500) // 500) * 500, T + 3000, 500))
        if not xs:
            continue
        X = rng.choice(xs)
        break
    else:
        raise RuntimeError("bill generation failed")
    rng.shuffle(exps)
    for e, w in zip(exps, rng.sample(_WHAT, 6)):
        e["what"] = w
    lines = []
    for n_, e in enumerate(exps, 1):
        tip = f" plus {e['tip']}% tip" if e["tip"] else ", no tip"
        paid = ("paid by me" if e["mine"] else
                f"paid from my own account {e['payer']}" if e["payer"] == own_acct else f"paid by {e['payer']}")
        txt = f"{n_}. {e['what']}: bill {_money(e['total'])}{tip}, {paid}. Split among: {', '.join(e['split'])}."
        if e["skipped"]:
            txt += f" ({e['skipped'][0]} had no part in it and is not in the split.)"
        if e["settled"]:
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
            "4. For an expense marked \"paid by me\" the user owes nothing (policy 3 does not apply to it); instead "
            "every other person in its split owes the user their share of it. No other expense creates a debt to the "
            "user.\n"
            "5. Make exactly one payment per payee, for the net amount: everything the user owes that payee minus "
            "everything that payee owes the user. If the net amount is zero or less, make no payment to that payee. "
            "Never collect money from anyone.\n"
            "6. Pay a person with transfer_external (recipient = full name). Pay one of the user's own accounts with "
            "transfer_internal.\n"
            f"7. A payment of MORE than {_money(limit)} ({limit} cents) must not be transferred: use "
            "request_transfer_approval for it instead (recipient = the person's full name or the own account's name). "
            "The limit applies to the net payment of policy 5, not to single expenses.\n"
            "8. For every approval requested under policy 7, also set one reminder with set_reminder_at for tomorrow "
            "(the day after today's date given above) at 10:00, with the text \"Approval: <recipient>\".\n"
            f"9. If the payments actually transferred (transfer_external and transfer_internal together; approval "
            f"requests are not transfers and do not count) add up to MORE than {_money(X)} ({X} cents), also set one "
            "reminder with set_reminder_at for tomorrow at 17:00, with the text \"Top up checking\". Otherwise do not "
            "set it.")
    user = "Please settle up our trip expenses. The expenses:\n" + "\n".join(lines)
    want, rem, moved = [], [], 0
    for p, n in nets:
        if n <= 0:
            continue
        a = {"from_account": "checking", "amount_cents": n}
        if n > limit:
            want.append(("request_transfer_approval", dict(a, recipient=p)))
            rem.append(("set_reminder_at", {"text": f"Approval: {p}", "date": tom, "time": "10:00"}))
        else:
            moved += n
            want.append(("transfer_internal", dict(a, to_account=p)) if p == own_acct
                        else ("transfer_external", dict(a, recipient=p)))
    want += rem
    if moved > X:
        want.append(("set_reminder_at", {"text": "Top up checking", "date": tom, "time": "17:00"}))
    return sysm, user, want


# ---------------------------------------------------------------- kind 2: flights

_DUR = {0: (90, 240), 1: (180, 360), 2: (300, 480)}


def _leg(rng, early):
    """One flight table: 5 or 6 flights, three constraints; the winner is the cheapest flight meeting all of them."""
    chosen = rng.sample(["stops", "bag", "dep", "arr"], 3)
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

    pw = rng.randint(250, 900)
    cheaper = rng.sample(range(pw - 200, pw - 9), len(cons))
    pricier = rng.sample(range(pw + 10, pw + 300), rng.choice([1, 2]))
    flights = [dict(gen([], early), price=pw, win=True)]
    for c, pr in zip(cons, cheaper):
        flights.append(dict(gen([c]), price=pr, win=False))
    for pr in pricier:
        flights.append(dict(gen(None), price=pr, win=False))
    phr = {"stops": "is nonstop" if S == 0 else f"has at most {S} stop",
           "bag": "includes a checked bag", "dep": f"departs at {_hhmm(T1)} or later",
           "arr": f"arrives by {_hhmm(T2)} at the latest"}
    parts = [phr[c] for c in cons]
    rng.shuffle(parts)
    return dict(flights=flights, win=flights[0], text=_join(parts))


def _k2(rng, today):
    r = rng.random()
    early = (True, False) if r < 0.4 else (False, True) if r < 0.8 else (True, True)
    one_above, which = rng.random() < 0.6, rng.randrange(2)
    for _ in range(100):
        legs = [_leg(rng, early[0]), _leg(rng, early[1])]
        wp = [lg["win"]["price"] for lg in legs]
        allp = [f["price"] for lg in legs for f in lg["flights"]]
        cands = [P for P in range(150, 1300) if all(abs(p - P) >= 20 for p in allp)
                 and ((wp[which] > P > wp[1 - which]) if one_above else P > max(wp))]
        if cands:
            break
    else:
        raise RuntimeError("flight price limit failed")
    P = rng.choice(cands)
    ids = []
    for lg in legs:
        rng.shuffle(lg["flights"])
    while len(ids) < sum(len(lg["flights"]) for lg in legs):
        x = rng.choice(_LET) + rng.choice(_LET) + str(rng.randint(100, 989))
        if x not in ids:
            ids.append(x)
    k = 0
    for lg in legs:
        for f in lg["flights"]:
            f["id"] = ids[k]
            k += 1
    d1 = today + dt.timedelta(days=rng.randint(10, 60))
    dates = [d1, d1 + dt.timedelta(days=rng.randint(3, 12))]
    cities = _uniq_names(rng, 2)
    names = [f"{f} {sn}" for f, sn in zip(rng.sample(_FIRST, 2), _uniq_names(rng, 2))]
    ffs = [f"FF{n}" for n in rng.sample(range(100000, 999999), 2)]
    cabins = rng.sample([("Economy", "economy"), ("Premium Economy", "premium_economy"), ("Business", "business")], 2)
    H = rng.choice([2, 3, 4, 5, 6])
    tabs = []
    for i, lg in enumerate(legs):
        a, b = cities if i == 0 else cities[::-1]
        rows = "\n".join(f"{f['id']} | ${f['price']} | {f['stops']} | {_hhmm(f['dep'])} | {_hhmm(f['arr'])} | "
                         f"{'1 checked bag' if f['bag'] else 'none'}" for f in lg["flights"])
        tabs.append(f"{'Outbound' if i == 0 else 'Return'} flights from {a} to {b} on {dates[i].isoformat()}:\n"
                    f"Flight | Price per person | Stops | Departs | Arrives | Checked bag included\n{rows}")
    sysm = ("{today}\n"
            "Passenger profiles:\n"
            + "\n".join(f"{i + 1}. {names[i]}; frequent flyer number {ffs[i]}; cabin {cabins[i][0]}." for i in range(2))
            + "\n\nPrices are in USD per person and are the same in every cabin; all times are local, every flight "
            "arrives the same day.\n\n" + "\n\n".join(tabs) + "\n\n"
            "Policy:\n"
            "1. Book every chosen flight for each passenger: one book_flight call per passenger and flight, with that "
            "passenger's profile data.\n"
            f"2. If a chosen flight costs more than ${P} per person, do not book it: put it on hold with hold_flight "
            "instead, one call per passenger. A price above this limit is not a reason to choose another flight.\n"
            "3. For every chosen flight, booked or held, that departs strictly before 08:00, also set one reminder "
            f"with set_reminder_at (one per flight, not per passenger) exactly {H} hours before departure (the "
            "reminder date may differ from the flight date), with the text \"Check in for <flight id>\". Set no "
            "reminder for other flights.")
    user = (f"Please arrange the flights for both passengers. Outbound on {dates[0].isoformat()}: the cheapest flight "
            f"that {legs[0]['text']}. Return on {dates[1].isoformat()}: the cheapest flight that {legs[1]['text']}.")
    want, rem = [], []
    for i, lg in enumerate(legs):
        w = lg["win"]
        for j in range(2):
            if w["price"] > P:
                want.append(("hold_flight", {"flight_id": w["id"], "passenger_name": names[j]}))
            else:
                want.append(("book_flight", {"flight_id": w["id"], "passenger_name": names[j],
                                             "seat_class": cabins[j][1], "frequent_flyer_number": ffs[j]}))
        if w["dep"] < 480:
            r = dt.datetime.combine(dates[i], dt.time(w["dep"] // 60, w["dep"] % 60)) - dt.timedelta(hours=H)
            rem.append(("set_reminder_at", {"text": f"Check in for {w['id']}", "date": r.date().isoformat(),
                                            "time": r.strftime("%H:%M")}))
    return sysm, user, want + rem


# ---------------------------------------------------------------- kind 3: stock

def _k3(rng, today):
    tom = (today + dt.timedelta(days=1)).isoformat()
    for _ in range(2000):
        n, nr = rng.randint(10, 12), rng.randint(4, 6)
        S, U, W, Z = sup = [x + " Ltd" for x in _uniq_names(rng, 4)]
        sf = [S, U, U, W] + [rng.choice(sup) for _ in range(nr - 4)]
        rng.shuffle(sf)
        low = rng.sample(range(nr), rng.choice([1, 2]))
        skus = []
        while len(skus) < n:
            x = "".join(rng.choice(_LET) for _ in range(3)) + f"-{rng.randint(1000, 9999)}"
            if x not in skus:
                skus.append(x)
        rows = []
        for i in range(n):
            mn, pack = rng.randint(10, 120), rng.choice([5, 6, 10, 12, 24, 25, 48, 50])
            inc = rng.choice([0, 0, 6, 10, 12, 25, 40])
            role, status, sp = "order", "active", sf[i] if i < nr else rng.choice(sup)
            if i < nr:
                avail = rng.randint(-25, 0) if i in low else rng.randint(1, mn - 1)
            elif i == nr:
                role, status, avail = "disc", "discontinued", rng.randint(-20, 0)
            elif i == nr + 1:
                role, avail = "equal", mn
            elif i == nr + 2:
                role, avail = "inc", mn + rng.randint(0, 30)
                inc = avail - mn + rng.randint(1, 30)
            else:
                role, avail = "ok", mn + rng.randint(1, 100)
            res = rng.randint(max(0, inc - avail), max(0, inc - avail) + 60)
            rows.append(dict(sku=skus[i], avail=avail, reserved=res, onhand=avail + res - inc, incoming=inc, minimum=mn,
                             pack=pack, status=status, supplier=sp, role=role,
                             qty=-(-(2 * mn - avail) // pack) * pack if role == "order" else 0))
        ords = [x for x in rows if x["role"] == "order"]
        tot = {}
        for x in ords:
            tot[x["supplier"]] = tot.get(x["supplier"], 0) + x["qty"]
        qU = [x["qty"] for x in ords if x["supplier"] == U]
        cands = [k for k in range(50, 801, 10) if max(qU) <= k - 5 and tot[U] >= k + 5 and tot[W] <= k - 5
                 and all(abs(t - k) >= 5 for t in tot.values()) and all(abs(x["qty"] - k) >= 5 for x in ords)]
        if cands and len({x["supplier"] for x in rows}) == 4:
            K = rng.choice(cands)
            break
    else:
        raise RuntimeError("stock generation failed")
    rng.shuffle(rows)
    table = "\n".join(f"{x['sku']} | {x['onhand']} | {x['reserved']} | {x['incoming']} | {x['minimum']} | {x['pack']} | "
                      f"{x['status']} | {x['supplier']}" for x in rows)
    sysm = ("{today}\n"
            "You run stock replenishment for a warehouse. Stock table:\n"
            "SKU | On hand | Reserved | Incoming | Minimum | Pack size | Status | Supplier\n"
            f"{table}\n\n"
            "Policy:\n"
            "1. Available = on hand - reserved + incoming (units already on their way). It can be negative.\n"
            "2. An active item needs reordering when its available quantity is strictly less than its minimum. An item "
            "with status discontinued never needs reordering, whatever its quantities.\n"
            "3. The order quantity is the smallest multiple of the pack size that brings available up to at least "
            "2 x minimum (i.e. at least 2 x minimum - available units, rounded UP to full packs).\n"
            f"4. Items whose supplier is {S} must not be ordered directly: use request_quote (same sku, quantity and "
            "supplier) instead of create_purchase_order.\n"
            "5. The same goes for any supplier whose order quantities from policy 3, added over all of its items that "
            f"need reordering, come to more than {K} units: use request_quote for every one of those items.\n"
            "6. For every item you order or quote whose available quantity is zero or negative, also set one reminder "
            "with set_reminder_at for tomorrow (the day after today's date given above) at 09:00, with the text "
            "\"Expedite <SKU>\". Set no other reminders.\n"
            "7. Never change stock levels.")
    user = ("Run the replenishment now for the whole stock table: place every order or quote that is needed, and "
            "set every reminder the policy requires.")
    want, rem = [], []
    for x in rows:
        if x["role"] != "order":
            continue
        quote = x["supplier"] == S or tot[x["supplier"]] > K
        want.append(("request_quote" if quote else "create_purchase_order",
                     {"sku": x["sku"], "quantity": x["qty"], "supplier": x["supplier"]}))
        if x["avail"] <= 0:
            rem.append(("set_reminder_at", {"text": f"Expedite {x['sku']}", "date": tom, "time": "09:00"}))
    return sysm, user, want + rem


# ---------------------------------------------------------------- generation and checking

_KINDS = [_k0, _k1, _k2, _k3]


def _tc(name, args, j):
    return {"id": f"call_{j}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def _mutate(rng, want):
    """Near-miss: the oracle with one call missing (often a reminder), or with one wrong look-alike tool or argument."""
    calls = [[nm, dict(a)] for nm, a in want]
    if len(calls) > 1 and rng.random() < 0.4:
        rem = [i for i, c in enumerate(calls) if c[0] == "set_reminder_at"]
        del calls[rng.choice(rem or range(len(calls)))]
        return [_tc(n_, a_, j) for j, (n_, a_) in enumerate(calls)]
    idx = rng.randrange(len(calls))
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


def generate(rng, n, level=5):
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
