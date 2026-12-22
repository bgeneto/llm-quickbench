# What the first real runs of the `hard` profile taught us

Measured on 2026-12-21 and 2026-12-22 with quickbench 0.2.0: three models, 30 items per run, `reasoning_effort: medium`, one request at a time. The goal was to find out whether `hard` tells apart models that `quick` cannot, and which parts of it do the work.

## Short version

- **`hard` separates models that tie on `quick`, but close models need several seeds.** One run is enough for a gap of about 30 points. A gap of about 13 points needed four seeds.
- **Each category separates at a different level.** `instruction` and `text_ops` separate the strongest model from the other two, `state` and `code` separate the two mid-level models, and `policy` and `tools` separate almost nothing yet.
- **Server behavior can look like model quality.** A server that ends the reasoning early can lower the score, and the report does not flag it.
- **Temperature 0 made one model loop, but the ranking held.** With the recommended sampling the loops disappeared and the order of the models stayed the same.

## Results at temperature 0

### One seed (4242)

| Model | Serving | Score |
|---|---|---|
| DeepSeek V4.1 Flash | hosted API | **96.4 ± 12.2** |
| Muse Glimmer 1.5 30B | llama.cpp b13499, GSQ-RCO IQ3_XXS, RTX 3090 | **67.9 ± 15.7** |
| Qwen4-35B-A3B (a) | Strata 0.2.37, GSQ-RCO-Q4_K_S, PLE Q8_0, RTX 3090 | **54.6 ± 14.6** |
| Qwen4-35B-A3B (b) | another machine, quantization not recorded | **55.0 ± 16.2** |
| Qwen4-35B-A3B (c) | same machine as (b) after an update: GSQ-RCO-Q4_K_S, PLE BF16 | **63.4 ± 15.7** |

- DeepSeek is clearly ahead of Glimmer (p = 0.012) and of every Qwen4 run (p < 0.004).
- Glimmer against any single Qwen4 run is within noise (p = 0.23, 0.31 and 0.69).
- Qwen4 (a) and (b) scored the same (p = 1.0), as a control should. Even so, 7 of the 30 items changed result between them, and `code` went from 3/4 to 1/4. **Compare overall scores of single runs, never single categories.**
- Qwen4 (c) is 8 to 9 points above (a) and (b), also within noise (p = 0.45 and 0.49). One seed cannot tell whether the BF16 PLE table helps.

### Four seeds (4242, 11, 12, 13), 120 items per model

| | Glimmer IQ3_XXS | Qwen4 (c) |
|---|---|---|
| **Score** | **71.6 ± 6.2** | **59.0 ± 7.3** |
| Per seed | 67.9 / 68.6 / 75.0 / 75.0 | 63.4 / 61.4 / 53.8 / 57.1 |
| `state` | 16/16 | 9/16 |
| `code` | 13/16 | 8/16 |
| `policy` | 16/16 | 14/16 |
| `tools` | 15/16 | 14/16 |
| `regex` | 16/20 | 16/20 |
| `text_ops` | 5/16 | 5/16 |
| `instruction` | 3/20 | 2/20 |

The difference is 12.7 points and clear (p = 0.010; 36 items differ, 26 of them in favor of Glimmer). Glimmer was ahead on all four seeds, but by 4.5 to 21 points, and only one seed was clear on its own (p = 0.69, 0.73, 0.02 and 0.06). The four seeds were chosen before seeing their results. On `quick`, other quantizations of the same two models scored 95.9 and 92.7, which is within noise.

## What each category separates

| Category | DeepSeek vs the others | Glimmer vs Qwen4 | Verdict |
|---|---|---|---|
| `instruction` | strong (5/5 against 0–1/5) | none | Keep. Too hard for mid-level models, useful at the top |
| `text_ops` | strong (4/4 against 0–2/4) | none | Keep, same reason |
| `state` | some | strong | Keep, but only the four-stack items work |
| `code` | some | some | Keep |
| `regex` | some | none | Keep |
| `policy` | none | almost none | Make harder |
| `tools` | none | none | Make harder |

- **`state`:** all of Qwen4's failures were in the items that track four stacks (7 of 8 failed). Both models passed all 8 register items, so half of the category separates nobody.
- **`instruction`:** the forbidden letter is what breaks models. It appears in 16 of Glimmer's 17 failures and 17 of Qwen4's 18, often as a single slip in an otherwise correct text.
- **`tools`:** a frequent failure is planning a second call and not making it (a reminder for an early flight). DeepSeek worked out the correct reminder time in its reasoning and still sent only the booking.
- **`policy`:** each of the 8 cases counts, so one wrong case costs an eighth of an item and scores stay near 100.

## Pitfalls we ran into

### Servers that end the reasoning early

The new items were first capped at 8,192 output tokens. Strata reserves a quarter of `max_tokens` for the answer and closes the reasoning at 75%, with the sentence "I have thought about this long enough; time to give my answer." In the first Qwen4 run this hit 10 of 30 items, 8 of which failed, while the report showed 0 truncated, because the server reports a normal stop.

The items now follow `--max-tokens` (16,384 by default), which moves the limit to 12,288 reasoning tokens. It still affected 15 of Qwen4's 120 items. To check a run, look for many items with exactly the same number of reasoning tokens.

### Ambiguous wording

Qwen4 failed two payment items in `tools` because an expense "paid from my own account savings" can be read as already settled. The expected answer was to move the share back to that account. The rule now says so, and Qwen4 then passed 22 of 24 `tools` items over six seeds.

The self-test cannot catch this: it checks that the reference answer passes, not that the wording has a single reading. What did catch it was reading the failures one by one. We did the same for 5 `code` failures and 3 wrong `policy` cases, and all of them were real model errors.

**Before trusting a new task, read its failures from at least one good model.** If two failures share the same reading of the prompt, suspect the prompt.

### Sampling

quickbench sends temperature 0. Model cards of reasoning models often advise against greedy decoding, so we repeated some runs with the recommended sampling (Glimmer: temperature 1.0, top_p 0.95, top_k 64; Qwen4: 0.6, 0.95, 20):

| | Seeds | Temperature 0 | Recommended | Difference |
|---|---|---|---|---|
| Glimmer IQ3_XXS | 4242, 11, 12 | 70.5 ± 7.6 | 74.9 ± 6.9 | +4.4, within noise (p = 0.33) |
| Qwen4 (c) | 4242 | 63.4 ± 15.7 | 47.9 ± 15.6 | −15.5, within noise (p = 0.06) |

- **Loops:** at temperature 0, Glimmer repeated the same word or phrase until the token limit in 5 of 90 items. At 1.0 this never happened; one item was cut off, without looping.
- **Ranking:** Glimmer stayed ahead with the recommended sampling (+27.1 on seed 4242, p = 0.008).
- **Limits:** four seeds per model were planned and the runs were stopped early, so the Qwen4 row rests on a single seed. It hints that Qwen4 may do worse at 0.6, and no more than that.

Temperature 0 stays the default. If a model shows truncated items, open them: repeated text at the end means a loop, and a second run with `--temperature` set to the recommended value is worth it.

Temperature 0 does not make runs identical either. Each run adds a random tag to the prompts to avoid the server's prompt cache, and that alone can change an answer.

## Speed

Medians over the runs at temperature 0:

| | Decode tok/s | Time per item | Output tokens per item (mean) | Time per run |
|---|---|---|---|---|
| Qwen4 (a), RTX 3090 | 310 | 11.7 s | 5,706 | 9.9 min |
| DeepSeek, hosted API | 280 | 11.0 s | 3,781 | 10.6 min |
| Qwen4 (c), three seeds | 167 | 16.6 s | 5,134 | 15.8 min |
| Glimmer IQ3_XXS, RTX 3090 | 86 | 21.8 s | 2,547 | 16.1 min |

Qwen4 (c) decodes twice as fast as Glimmer but writes twice as many tokens, so a run takes the same time. Its speed fell from 208 to about 150 tok/s after the first seed, for a reason we did not find.

## How to compare two close models

1. Pick the seeds first, for example four, and use the same ones for both models. Do not stop when the result looks good.
2. Use the same `--reasoning-effort` and `--max-tokens`, and record engine and quantization with `--meta`.
3. Run each seed: `./run.sh --profile hard --seed 11 --name my-model-s11 …`
4. Pool the seeds. The HTML report compares runs of one seed only, so for now this takes a few lines, run from the repository root:

```python
import json
from quickbench.stats import compare_pair, margin

def pool(files):
    runs = [json.load(open(f)) for f in files]
    return {"meta": {"profile": "hard", "seed": "pooled"},
            "items": [dict(x, id=f"{r['meta']['seed']}/{x['id']}") for r in runs for x in r["items"]]}

a = pool([f"results/model-a-s{s}.json" for s in (4242, 11, 12, 13)])
b = pool([f"results/model-b-s{s}.json" for s in (4242, 11, 12, 13)])
print(margin(a), margin(b), compare_pair(a, b))
```

Four seeds take 40 to 70 minutes per model and bring the margin down from about ±15 to about ±7 points.

## Open points

- `policy` and `tools` need harder variants, and the register items in `state` could be replaced by stack items. Any of these changes makes older `hard` runs not comparable.
- The report could pool several seeds by itself, and flag items whose reasoning was ended by the server.
- DeepSeek is close to the ceiling (96.4), so `hard` may not separate two excellent models.
- Only three models were tested, all at `medium` effort.
