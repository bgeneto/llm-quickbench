"""Structured output via response_format json_schema (strict), checked for schema AND content."""
import json
import re

from jsonschema import ValidationError, validate

from ..common import Item, Result, extract_json, fake_name

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["team", "members", "budget_total"],
    "properties": {
        "team": {"type": "string"},
        "members": {"type": "array", "minItems": 1, "items": {
            "type": "object", "additionalProperties": False, "required": ["name", "role", "hours"],
            "properties": {"name": {"type": "string"}, "role": {"type": "string", "enum": ["lead", "dev", "qa", "ops"]},
                           "hours": {"type": "integer", "minimum": 0}}}},
        "budget_total": {"type": "number"},
    },
}
ROLE_WORDS = {"lead": "leads the team", "dev": "writes the code", "qa": "does the testing", "ops": "runs the servers"}


def generate(rng, n, level=2):
    items = []
    for i in range(n):
        team = f"Project {fake_name(rng)}"
        k = rng.randint(3, 5)
        names = [fake_name(rng) for _ in range(k)]
        roles = ["lead"] + [rng.choice(["dev", "qa", "ops"]) for _ in range(k - 1)]
        rng.shuffle(roles)
        hours = [rng.randint(5, 40) for _ in range(k)]
        rate = rng.choice([80, 95, 120])
        sentences = [f"{nm} {ROLE_WORDS[r]} and booked {h} hours this sprint." for nm, r, h in zip(names, roles, hours)]
        rng.shuffle(sentences)
        text = (f"Sprint notes for {team}. " + " ".join(sentences) +
                f" Every hour is billed at {rate} reais. An extra one-off license fee of 350 reais is also charged.")
        want_total = sum(hours) * rate + 350
        prompt = (text + "\n\nReturn the team, every member with their role (lead, dev, qa or ops) and hours, "
                  "and budget_total = total billed hours times the hourly rate plus the license fee.")
        rf = {"type": "json_schema", "json_schema": {"name": "sprint", "strict": True, "schema": SCHEMA}}
        want = {"members": {nm: (r, h) for nm, r, h in zip(names, roles, hours)}, "total": want_total, "team": team}

        def check(resp, want=want):
            got = extract_json(resp.text)
            try:
                validate(got, SCHEMA)
            except (ValidationError, Exception) as e:
                return Result(0.0, False, f"schema invalid: {str(e)[:120]}")
            m = {x["name"]: (x["role"], x["hours"]) for x in got["members"]}
            parts = [m == want["members"], abs(got["budget_total"] - want["total"]) < 0.01,
                     re.sub(r"^project\s+", "", got["team"].strip().lower()) == re.sub(r"^project\s+", "", want["team"].lower())]
            names_ok = ["members", "budget", "team"]
            bad = [n for n, p in zip(names_ok, parts) if not p]
            return Result(0.4 + 0.6 * sum(parts) / 3, all(parts), "schema ok; wrong: " + ",".join(bad) if bad else "all ok")

        items.append(Item(f"structured-{i:02d}", "structured", [{"role": "user", "content": prompt}], check,
                          expected=want, extra={"response_format": rf}))
    return items
