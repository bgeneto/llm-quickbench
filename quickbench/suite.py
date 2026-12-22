"""Profiles: how many items of each category to generate."""
import random

from .tasks import (arith, code, extract, ifeval, logic, longctx, minilang, policy, regexgen, science, state, strictformat,
                    structured, textops, toolbox, tools, vision)

GENERATORS = {
    "instruction": ifeval.generate,
    "math": arith.generate,
    "logic": logic.generate,
    "policy": policy.generate,
    "state": state.generate,
    "code": code.generate,
    "regex": regexgen.generate,
    "extraction": extract.generate,
    "tools": tools.generate,
    "science": science.generate,
    "structured": structured.generate,
    "text_ops": textops.generate,
    "vision": vision.generate,
}
# (category, level) handled by a different generator than the category's easier levels
LEVEL_GENERATORS = {("code", 5): minilang.generate, ("instruction", 5): strictformat.generate, ("tools", 5): toolbox.generate}

# category -> {difficulty level: item count}; long_context -> {(tokens, level): count}
PROFILES = {
    # ~60 items, weighted towards the hard levels so strong 30B-class models don't hit the ceiling.
    # Roughly 10-25 min per model at medium reasoning effort on a single consumer GPU.
    "quick": {"instruction": {3: 3, 4: 5}, "math": {3: 2, 4: 4}, "logic": {3: 2, 4: 4}, "state": {3: 2, 4: 4},
              "code": {3: 2, 4: 4}, "extraction": {3: 2, 4: 2}, "tools": {2: 2, 3: 6}, "science": {2: 2, 3: 4},
              "structured": {2: 3}, "text_ops": {3: 3, 4: 3}, "vision": {3: 2, 4: 4},
              "long_context": {(32000, 4): 2}},
    "standard": {"instruction": {2: 4, 3: 6, 4: 6}, "math": {2: 4, 3: 4, 4: 4}, "logic": {2: 4, 3: 4, 4: 4},
                 "state": {2: 4, 3: 4, 4: 4}, "code": {2: 4, 3: 4, 4: 4}, "extraction": {2: 4, 3: 4},
                 "tools": {2: 8, 3: 8}, "science": {2: 6, 3: 6}, "structured": {2: 6}, "text_ops": {2: 4, 3: 4, 4: 4},
                 "vision": {2: 4, 3: 4, 4: 4}, "long_context": {(32000, 4): 2, (96000, 4): 2}},
    "smoke": {"instruction": {1: 2}, "math": {1: 1}, "logic": {1: 1}, "state": {1: 2}, "code": {1: 1},
              "extraction": {1: 1}, "tools": {2: 2}, "science": {2: 1}, "structured": {2: 1}, "text_ops": {1: 1},
              "vision": {2: 2}, "long_context": {(4000, 1): 2}},
    # Meant to separate good from excellent models, for when quick saturates. Graded strictly (see build).
    "hard": {"policy": {6: 4}, "regex": {5: 5}, "code": {5: 4}, "instruction": {5: 5}, "tools": {5: 4},
             "state": {5: 4}, "text_ops": {4: 4}},
}
STRICT_PROFILES = {"hard"}      # items count only when fully correct


def build(profile="quick", seed=2027, categories=None, long_tokens=None, skip=()):
    spec = {k: v for k, v in PROFILES[profile].items() if k not in skip}
    if long_tokens is not None:
        spec["long_context"] = {(t, 4): 2 for t in long_tokens} if long_tokens else {}
    items = []
    for cat, levels in spec.items():
        if categories and cat not in categories:
            continue
        for key, k in levels.items():
            if cat == "long_context":
                tok, lvl = key
                got = longctx.generate(random.Random(f"{seed}-long-{tok}-{lvl}"), k, tokens=tok, level=lvl)
                prefix = f"long{tok // 1000}k"
            else:
                lvl = key
                gen = LEVEL_GENERATORS.get((cat, lvl), GENERATORS[cat])
                got = gen(random.Random(f"{seed}-{cat}-{lvl}"), k, level=lvl)
                prefix = got[0].id.split("-")[0] if got else cat
            for j, it in enumerate(got):
                it.id = f"{prefix}-L{lvl}-{j:02d}"
                it.extra["level"] = lvl
                it.extra["strict"] = profile in STRICT_PROFILES
                if it.extra["strict"]:
                    it.max_tokens = None    # follow --max-tokens: long reasoning needs more than text_ops' own cap
            items += got
    return items
