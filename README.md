# llm-quickbench

A fast benchmark for comparing local (open-weights) LLMs served behind an OpenAI-compatible API. It measures **answer quality and speed together**, runs in about **5–20 minutes per model**, and is built so that the tasks **cannot have been memorized**.

- **Procedurally generated tasks.** Every item is created by code from a seed: invented names, random numbers, random puzzle layouts, random function specs. No question comes from a public benchmark, so a model cannot have seen it in training. Change `--seed` to get a completely fresh variant of the same suite.
- **Deterministic, code-based grading.** No LLM judge. Answers are checked by exact parsing, numeric tolerance, JSON Schema validation, or by **running hidden unit tests** on generated code. Requests use temperature 0 and a fixed seed.
- **Built to separate models.** Each category has difficulty levels (more steps, bigger puzzles, longer operation chains, more constraints). The `quick` profile leans on the hard end, and the `hard` profile goes further, for models that already score above 90 on `quick`.
- **Objective speed metrics per request:** time to first token, time to first visible answer token, total response time, prompt/output/reasoning tokens, decode tok/s, prefill tok/s on long prompts, truncations and errors.
- **One HTML report** (single file, no internet needed) to compare runs: overview cards, per-category bars, speed table, and a filterable list of every item with prompt, expected answer, each model's answer, reasoning and the grader's verdict.

## Categories

| Category | What a model has to do | How it is graded |
|---|---|---|
| `instruction` | Write text under 3–6 simultaneous format rules (bullet count, word range, forbidden words, exact word counts, lowercase, paragraphs separated by `***`, Portuguese, …); in `hard`, a 4–6 line text with exact words per line, an acrostic and a forbidden letter | Each rule checked by code; partial credit per rule |
| `math` | Multi-step word problem: two depots exchanging stock over 4–15 days (percentages, fractions, transfers, conditional events) | Exact integer |
| `logic` | Zebra-style deduction, 4–6 houses × 2–4 attributes, generated with a provably unique solution; the hardest level asks a chained question ("what does the cat owner drink?") | Exact word |
| `policy` | Apply an invented regulation of 16 interacting rules (exceptions, rules that suspend or change other rules, a fixed computation order) to 8 linked cases, where a refusal changes the customer's record for later cases · `hard` only | Exact value per case; all 8 must be right |
| `state` | Track 10–46 operations on four stacks (hardest levels: report all four stacks), or on registers with conditionals; in `hard`, stacks only | Exact final lists / integer |
| `code` | Write `solve(xs)` implementing a random 2–5 step list pipeline; in `hard`, an interpreter for an invented mini-language with unusual rules | 25–40 hidden tests run in a subprocess |
| `regex` | Write one regular expression, without lookaround or backreferences, for a language defined by two conditions · `hard` only | Checked against every string up to 11 letters (7 for three-letter alphabets) |
| `extraction` | Pull fields out of a messy e-mail + invoice (pt-BR) with a cancelled old invoice, a cancelled line item, a credit to deduct, and a total that must be computed | Field-by-field exact match |
| `tools` | Pick tools and fill arguments that need date math (time zones, "last Friday of next month"), unit conversion, two or three parallel calls, a look-alike decoy tool; also knowing when *not* to call a tool; in `hard`, ~20 look-alike tools and requests that need 3–8 calls, some of them conditional follow-ups that only the policy and the data reveal | Tool names + argument values |
| `science` | Physics with random values (projectile from a cliff, circuits, RC charging, gas law, partial melting, incline with friction, orbits, decay) | Numeric, 1% tolerance |
| `structured` | Answer through `response_format: json_schema` (strict) | Schema validation + content |
| `text_ops` | Apply 1–4 character-level transformations (Caesar shift, reverse letters/words, swap letters, uppercase vowels, …) to invented words | Exact text; partial credit per word |
| `vision` | Images drawn on the fly: OCR of an invented product label (current vs. recalled lot), reading an unlabeled bar chart, counting shapes, table lookup + column sum | Field-by-field JSON |
| `long_context` | 32K–96K-token documents: follow a 5–10 hop variable chain among decoys that branch off the real chain, or list valid codes after a revocation | Exact value / set |

The overall score is the **average of the category scores** (each category weighs the same). Each category score is the mean partial credit; the *strict pass* rate counts only fully correct items. In the `hard` profile there is no partial credit: an item counts only when it is fully correct.

## Quick start

Requirements: Docker, plus Python 3 on the host for the report scripts (standard library only).

```bash
git clone https://github.com/bgeneto/llm-quickbench.git
cd llm-quickbench

# Benchmark a server
./run.sh --url http://localhost:8080/v1 --key YOUR_KEY --model my-model --name my-model-medium

# Add details about a run, now or later (also editable inside the HTML report)
python3 -m quickbench.annotate results/my-model-medium.json --meta quant=IQ4_XS --meta gpu="RTX 3090" --notes "..."

# Compare runs → results/compare.html (and a markdown table on stdout)
./compare.sh results/my-model-medium.json results/other-model-medium.json
```

`run.sh` runs the benchmark in a throwaway `python:3.12-slim` container, because the `code` category **executes code written by the model**. It writes `results/<name>.json`, `.md` and `.html`.

Instead of flags you can export `QB_URL`, `QB_KEY` and `QB_MODEL`.

## Options

| Flag | Default | Notes |
|---|---|---|
| `--profile` | `quick` | `smoke` (17 easy items, ~2 min) · `quick` (67 items, weighted to the hard levels) · `standard` (134 items, adds a 96K-token test) · `hard` (30 items, seven categories, strict grading; see below) |
| `--reasoning-effort` | `medium` | `low` / `medium` / `high` / `xhigh` / `max` / `none`, or `''` to send nothing. Compare models at the same effort; for `hard`, use the highest one each model accepts. |
| `--effort-mode` | `field` | Send it as top-level `reasoning_effort`, in `chat_template_kwargs`, or `both` (llama.cpp accepts both; some proxies reject `both`) |
| `--seed` | `2027` | Same seed = same tasks for every model. New seed = fresh, never-seen tasks. |
| `--concurrency` | `1` | Higher is faster, but per-request timings then reflect a shared GPU |
| `--categories` | all | e.g. `--categories code,logic,tools` |
| `--long-tokens` | profile | e.g. `--long-tokens 16000,64000`, or `0` to skip long context |
| `--max-tokens` | `16384` | Answers cut off by this limit count as wrong and are flagged as truncated |
| `--temperature` | `0` | Some reasoning models loop at 0. If answers are truncated, open them: repeated text means a loop, and a second run at the recommended temperature is worth it |
| `--top-p` | – | Omitted unless given, so the server's (or model's) default applies |
| `--extra-body` | – | JSON merged into every request, e.g. `'{"top_k":1}'` |
| `--no-vision` | off | Skip the vision category for text-only endpoints (if images are rejected the category shows n/a and is left out of the overall score) |
| `--meta KEY=VALUE` | – | Run details shown in the report (repeatable): engine, quant, GPU, server-side sampling… |
| `--notes` | – | Free-text notes shown in the report |

## The `hard` profile

On `quick`, strong models get most items right and their scores bunch together. `hard` keeps only categories meant to tell them apart (`policy`, `regex`, `code`, `instruction`, `tools`, `state`, `text_ops`) at their highest level:

```bash
./run.sh --profile hard --url http://localhost:8080/v1 --key YOUR_KEY --model my-model --name my-model-hard \
         --reasoning-effort xhigh --max-tokens 65536
```

- **Use the highest reasoning effort the model accepts** (`high`, `xhigh` or `max`), and raise `--max-tokens` with it. At the highest effort, some models need more than the default 16,384 tokens for over a quarter of the answers, which would be cut off.
- Grading is stricter than on `quick`, so the two scores must not be compared: compare `hard` runs with `hard` runs, at the same seed.
- **Runs made before version 0.3.0 are not comparable with newer ones.** `policy`, `tools` and `state` were replaced by harder items, and `policy` lost its partial credit. The report refuses to compare or pool the two.
- The profile is short, so its margin of error is wide (roughly ±11 to ±17 points on version 0.2.0). One run is enough for large gaps; for close models, run the same four seeds on both and pool them. [What the first real runs taught us](docs/hard-profile-findings.md) shows how, along with what each category separates and the pitfalls to avoid.
- Items may use up to `--max-tokens` output tokens (16,384 by default, reasoning included). Use the same value for every model. Check the *Truncated* row: if a model is cut off often, its score measures verbosity too.
- Some servers end the reasoning early to leave room for the answer, and such items do not count as truncated. Strata, for example, stops it at 75% of `max_tokens` (12,288 by default). When this probably happened, the report shows how many items it hit, right below *Truncated*, and marks them in the HTML. The sign is two or more items of a run that stopped normally with exactly the same, highest number of reasoning tokens, so a single one goes unnoticed. A dash means the server does not report reasoning tokens (llama.cpp, for example).

To pool seeds, run each seed with `--seed` and its own `--name`, then give each model's files to `--pool`:

```bash
./compare.sh --pool Glimmer results/glimmer-s{4242,11,12,13}.json \
             --pool Qwen4 results/qwen4-s{4242,11,12,13}.json
```

The report shows the pooled score with its margin, the score per seed, and the paired comparison over the seeds both models have. Wall time, token totals and truncated items are sums over the seeds.

- Each `--pool` takes the files of one model with the same settings, one per seed. The same seed twice, or different profiles, is an error.
- The name is optional. A single `--pool` shows one model, and files placed before the first `--pool` appear as runs of one seed.

## Margin of error

Reports show the overall score as `92.7 ± 7.4`. The margin is a 95% interval for the luck of which items were drawn. When two or more runs are compared, a table states whether each difference is **clear** (p < 0.05) or **within noise**, using a paired sign-flip permutation test on the items both runs answered. With few items in dispute nothing can be called clear: it takes at least 6 differing items, and with exactly 6 all must favor the same run. The margin does not cover differences between servers, quantizations or sampling settings.

With `--pool`, the items of all seeds count together, so the margin shrinks and the paired test uses every item of the seeds both models have.

## Metrics

| Metric | Meaning |
|---|---|
| TTFT | Time until the first streamed token of any kind (reasoning included) |
| First answer token | Time until the first *visible* answer token (after the reasoning) |
| Response time | Total time of the request |
| Decode tok/s | Output tokens ÷ (end − first token) |
| Prefill tok/s | Prompt tokens ÷ TTFT, on the long-context items |
| Output / reasoning tokens | From `usage`; reasoning tokens are estimated from the text split when the server does not report them |
| Tokens per passed item | Total output tokens ÷ fully correct items: how much a model "talks" per right answer |

Timings exclude the long-context items unless noted, so a 32K prompt does not dominate the medians.

## Example: Muse Glimmer 1.5 30B vs Qwen4-35B-A3B

`quick` profile, seed 2027, `reasoning_effort: medium`, temperature 0, one request at a time. Full interactive report: [`examples/compare.html`](examples/compare.html) (download it and open it in a browser).

| | Muse Glimmer 1.5 30B | Qwen4-35B-A3B |
|---|---|---|
| Serving | llama.cpp, INT4 QAT Q4_K + DFlash-2, RTX 3090 at 262.5 W | Strata behind LiteLLM, on another machine on the LAN |
| **Overall score** | **95.9** | **92.7** |
| Strict pass | 94.0% | 88.1% |
| state (40-op stacks, registers) | 100 | 83 |
| text_ops (character-level) | 57 | 29 |
| structured (json_schema) | 93 | 100 |
| All other categories | 100 | 100 |
| Wall time (67 items) | 11.0 min | 6.3 min |
| First answer token, median | 6.7 s | 2.6 s |
| Decode tok/s, median | 159 | 193 |
| Prefill tok/s, 32K prompt | 1,118 | 2,672 |
| Output tokens | 76,132 | 72,380 |

Both are strong 30B-class models, so most categories saturate; the differences show up in long state tracking and character-level text manipulation. Across repeated runs one or two borderline items (a logic puzzle, an instruction rule) can flip, so read gaps of about one item per category as noise. The Qwen4 timings include the LAN and the proxy.

## Notes

- **Reasoning models are graded on the visible answer only.** `<think>` blocks and `reasoning_content` are ignored by the graders.
- **Same seed, same tasks.** Item generation is fully deterministic for a given seed and profile. Model outputs at temperature 0 are close to, but not always exactly, repeatable: batching and speculative decoding can flip a borderline item between runs, so treat differences of one or two items as noise. On `hard` (version 0.2.0), 7 of 30 items changed between two servers running the same model, while the overall score moved by only 0.4 points.
- **The HTML report** has an editable *Run details* panel per run (your own fields plus notes). Edits are kept in the browser; **Download edited report** saves a copy with them baked in. Every request parameter the suite sends is recorded automatically, and llama.cpp servers also report their build, slots and context.
- Results from different `--reasoning-effort` values, sampling settings or quantizations are different runs: name them accordingly (e.g. `qwen4-iq4xs-high`).
- `python3 tests/selftest.py` checks that every grader accepts a correct answer and rejects a wrong one.
