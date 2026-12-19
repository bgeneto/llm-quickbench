"""Tool calling: choose the right tools and fill arguments that need light reasoning (dates, units)."""
import datetime as dt
import json

from ..common import Item, Result, fake_name, norm

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def fn(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props, "required": req}}}


TOOLS = [
    fn("create_event", "Create a calendar event.",
       {"title": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD"},
        "start_time": {"type": "string", "description": "HH:MM, 24h"}, "duration_minutes": {"type": "integer"}},
       ["title", "date", "start_time", "duration_minutes"]),
    fn("convert_currency", "Convert an amount between ISO 4217 currencies.",
       {"amount": {"type": "number"}, "from_currency": {"type": "string"}, "to_currency": {"type": "string"}},
       ["amount", "from_currency", "to_currency"]),
    fn("set_reminder", "Set a reminder some minutes from now.",
       {"text": {"type": "string"}, "minutes_from_now": {"type": "integer"}}, ["text", "minutes_from_now"]),
    fn("get_weather", "Current weather for a city.",
       {"city": {"type": "string"}, "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}}, ["city", "unit"]),
    fn("transfer_funds", "Move money between the user's own accounts.",
       {"from_account": {"type": "string"}, "to_account": {"type": "string"}, "amount_cents": {"type": "integer"}},
       ["from_account", "to_account", "amount_cents"]),
    fn("lookup_order", "Look up an order by its id.", {"order_id": {"type": "string"}}, ["order_id"]),
    fn("convert_units", "Convert a physical quantity between units (length, mass, temperature).",
       {"value": {"type": "number"}, "from_unit": {"type": "string"}, "to_unit": {"type": "string"}},
       ["value", "from_unit", "to_unit"]),
]


def generate(rng, n, level=2):
    items = []
    kinds = ["event", "multi", "reminder", "transfer", "none", "weather_unit", "event", "multi"]
    if level >= 3:
        kinds = ["tz_event", "last_weekday", "triple", "units_vs_currency"]
    for i in range(n):
        today = dt.date(2027, 3, 1) + dt.timedelta(days=rng.randint(0, 200))
        sys_msg = f"Today is {WEEKDAYS[today.weekday()]}, {today.isoformat()}. The current time is 09:00."
        kind = kinds[i % len(kinds)]
        city = fake_name(rng) + " City"
        if kind == "event":
            wd = rng.randrange(7)
            k = rng.choice([1, 2])
            delta = ((wd - today.weekday()) % 7 or 7) + 7 * (k - 1)
            date = today + dt.timedelta(days=delta)
            h, mnt = rng.choice([(14, 30), (16, 0), (10, 15), (8, 45), (13, 5)])
            dur = rng.choice([45, 90, 105, 150])
            title = f"{fake_name(rng)} review"
            hh12 = f"{(h - 1) % 12 + 1}:{mnt:02d} {'pm' if h >= 12 else 'am'}"
            when = f"the {'first' if k == 1 else 'second'} {WEEKDAYS[wd]} after today"
            user = f"Put '{title}' on my calendar for {when} at {hh12}, lasting {dur // 60}h{dur % 60:02d}."
            want = [("create_event", {"title": title, "date": date.isoformat(), "start_time": f"{h:02d}:{mnt:02d}",
                                      "duration_minutes": dur})]
        elif kind == "multi":
            amt = rng.choice([250, 1200, 75.5, 980])
            cur = rng.choice([("euros", "EUR"), ("US dollars", "USD"), ("pounds sterling", "GBP")])
            mins = rng.choice([90, 120, 150, 45])
            user = (f"Two things: convert {amt} {cur[0]} to Brazilian reais, and remind me in "
                    f"{mins // 60} hour{'s' if mins >= 120 else ''}{' and ' + str(mins % 60) + ' minutes' if mins % 60 else ''} "
                    f"to 'pay the {fake_name(rng)} invoice'.") if mins >= 60 else \
                   (f"Two things: convert {amt} {cur[0]} to Brazilian reais, and remind me in {mins} minutes to 'call {fake_name(rng)}'.")
            reminder_text = user.split("to '")[-1].split("'")[0]
            want = [("convert_currency", {"amount": amt, "from_currency": cur[1], "to_currency": "BRL"}),
                    ("set_reminder", {"text": reminder_text, "minutes_from_now": mins})]
        elif kind == "reminder":
            hh = rng.choice([11, 13, 15, 17])
            mm = rng.choice([0, 20, 45])
            user = f"Remind me at {hh}:{mm:02d} today to 'water the {fake_name(rng)} plants'."
            want = [("set_reminder", {"text": user.split("to '")[1].split("'")[0], "minutes_from_now": (hh - 9) * 60 + mm})]
        elif kind == "transfer":
            a1, a2 = rng.sample(["checking", "savings", "travel", "emergency"], 2)
            reais, cents = rng.randint(10, 900), rng.choice([0, 50, 99, 5])
            user = f"Move R$ {reais},{cents:02d} from my {a1} account to {a2}."
            want = [("transfer_funds", {"from_account": a1, "to_account": a2, "amount_cents": reais * 100 + cents})]
        elif kind == "tz_event":
            h = rng.choice([8, 9, 10, 18, 21, 22])
            date_local = today + dt.timedelta(days=rng.randint(2, 9))
            # Tokyo is UTC+9, the user's calendar is UTC-3: subtract 12 hours
            start = dt.datetime.combine(date_local, dt.time(h, 0)) - dt.timedelta(hours=12)
            title = f"{fake_name(rng)} sync"
            user = (f"Add '{title}' to my calendar: it is at {h:02d}:00 Tokyo time (UTC+9) on {date_local.isoformat()}, "
                    f"for 30 minutes. My calendar is in São Paulo time (UTC-3), so convert date and time.")
            want = [("create_event", {"title": title, "date": start.date().isoformat(),
                                      "start_time": start.strftime("%H:%M"), "duration_minutes": 30})]
        elif kind == "last_weekday":
            wd = rng.choice([0, 2, 4])
            y, m = (today.year + (today.month == 12), today.month % 12 + 1)
            last = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
            while last.weekday() != wd:
                last -= dt.timedelta(days=1)
            title = f"{fake_name(rng)} retro"
            user = f"Schedule '{title}' on the last {WEEKDAYS[wd]} of next month at 17:30, for 1 hour."
            want = [("create_event", {"title": title, "date": last.isoformat(), "start_time": "17:30", "duration_minutes": 60})]
        elif kind == "triple":
            c1, c2 = fake_name(rng) + " Bay", fake_name(rng) + " Falls"
            oid = f"ORD-{rng.randint(10000, 99999)}"
            user = (f"Please: check the weather in {c1} in celsius and in {c2} in fahrenheit, "
                    f"and look up order {oid.lower().replace('ord-', 'number ')}. (Order ids look like ORD-12345.)")
            want = [("get_weather", {"city": c1, "unit": "celsius"}), ("get_weather", {"city": c2, "unit": "fahrenheit"}),
                    ("lookup_order", {"order_id": oid})]
        elif kind == "units_vs_currency":
            mi = rng.choice([3, 12, 26.2, 42])
            usd = rng.choice([15, 40, 99.9])
            user = f"How far is {mi} miles in kilometers, and how much is {usd} US dollars in euros? Use the tools."
            want = [("convert_units", {"value": mi, "from_unit": "mi", "to_unit": "km"}),
                    ("convert_currency", {"amount": usd, "from_currency": "USD", "to_currency": "EUR"})]
        elif kind == "weather_unit":
            user = f"Is it hot in {city} right now? I only understand Fahrenheit."
            want = [("get_weather", {"city": city, "unit": "fahrenheit"})]
        else:
            a, b = rng.randint(12, 99), rng.randint(12, 99)
            user = f"Quick one, no tools needed: what is {a} times {b}?"
            want = []
            ans = a * b
        msgs = [{"role": "system", "content": sys_msg}, {"role": "user", "content": user}]

        def check(resp, want=want, kind=kind, ans=(ans if kind == "none" else None)):
            calls = []
            for c in resp.tool_calls or []:
                f = c.get("function", {})
                try:
                    args = json.loads(f.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = None
                calls.append((f.get("name"), args))
            if not want:
                ok = not calls and str(ans) in resp.text.replace(",", "").replace(".", "")
                return Result(1.0 if ok else 0.0, ok, f"calls={[c[0] for c in calls]}, wanted none + {ans}")
            hits = 0
            for name, args in want:
                for cn, ca in calls:
                    if cn == name and isinstance(ca, dict) and all(_eq(ca.get(k), v) for k, v in args.items()):
                        hits += 1
                        break
            extra = max(0, len(calls) - len(want))
            score = max(0.0, (hits - 0.5 * extra) / len(want))
            ok = hits == len(want) and extra == 0
            return Result(score, ok, f"matched {hits}/{len(want)}, extra {extra}; got {calls}")

        items.append(Item(f"tools-{i:02d}", "tools", msgs, check, expected=want, extra={"tools": TOOLS}))
    return items


UNIT_SYN = {"mi": {"mi", "mile", "miles"}, "km": {"km", "kilometer", "kilometers", "kilometre", "kilometres"}}


def _eq(g, w):
    if isinstance(w, str) and w in UNIT_SYN:
        return norm(g) in UNIT_SYN[w]
    if isinstance(w, (int, float)) and not isinstance(w, bool):
        try:
            return abs(float(g) - float(w)) < 1e-6
        except (TypeError, ValueError):
            return False
    return norm(g).strip(" .'\"") == norm(w).strip(" .'\"")
