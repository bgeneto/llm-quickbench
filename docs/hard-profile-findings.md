# What the first real runs of the `hard` profile taught us

Measured on 2026-12-21 and 2026-12-22, 30 items per run. The first part covers version 0.2.0: three models at `reasoning_effort: medium`, one request at a time. The last part covers [version 0.3.0](#what-changed-in-030), with five models at the highest effort. The goal was to find out whether `hard` tells apart models that `quick` cannot, and which parts of it do the work.

> **Do not compare scores across versions.** Version 0.3.0 replaced the items of `policy`, `tools` and `state`, so `hard` scores from 0.2.0 must not be compared with newer ones.

## Short version

- **Run `hard` at the highest effort the model accepts, with `--max-tokens 65536`.** That is where it ranked local-class models best: two seeds were enough to put Glimmer clearly ahead of Qwen4. The strongest models reach the ceiling.
- **`hard` separates models that tie on `quick`, but close models need several seeds.** One run is enough for a gap of about 30 points. A gap of about 13 points needed four seeds.
- **Each category separates at a different level.** `instruction` and `text_ops` separate the strongest model from the other two, `state` and `code` separate the two mid-level models, and `policy` and `tools` separate almost nothing, even after 0.3.0 made them harder.
- **Server behavior can look like model quality.** A server that ends the reasoning early can lower the score. The report now flags the likely cases. A proxy can also make a model fail items that it solves through another route.
- **Temperature 0 made one model loop, but the ranking held.** With the recommended sampling the loops disappeared and the order of the models stayed the same.

## Results of 0.2.0 at temperature 0 and medium effort

### One seed (4242)

| Model | Serving | Score |
|---|---|---|
| DeepSeek V4.1 Flash | hosted API | **96.4 ± 12.2** |
| Muse Glimmer 1.5 30B | llama.cpp b13499, GSQ-RCO IQ3_XXS, RTX 3090 | **67.9 ± 15.7** |
| Qwen4-35B-A3B (a) | Strata 0.2.37, GSQ-RCO-Q4_K_S, PLE Q8_0, RTX 3090 | **54.6 ± 14.6** |
| Qwen4-35B-A3B (b) | another machine, quantization not recorded | **55.0 ± 16.2** |
| Qwen4-35B-A3B (c) | same machine as (b) after an update: GSQ-RCO-Q4_K_S, PLE BF16 | **63.4 ± 15.7** |

- The DeepSeek score may be too low: its only failed item was a `tools` one, and the route used here turned out to be [unreliable for tool calls](#proxies-that-change-the-answers).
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

## What each category separated in 0.2.0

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
- **`tools`:** a frequent failure is planning a second call and not making it (a reminder for an early flight). We first counted DeepSeek among the models that do this, but its missing calls were probably [caused by the route](#proxies-that-change-the-answers).
- **`policy`:** each of the 8 cases counts, so one wrong case costs an eighth of an item and scores stay near 100.

## Pitfalls we ran into

### Servers that end the reasoning early

The new items were first capped at 8,192 output tokens. Strata reserves a quarter of `max_tokens` for the answer and closes the reasoning at 75%, with the sentence "I have thought about this long enough; time to give my answer." In the first Qwen4 run this hit 10 of 30 items, 8 of which failed, while the report showed 0 truncated, because the server reports a normal stop.

The items now follow `--max-tokens` (16,384 by default), which moves the limit to 12,288 reasoning tokens. It still affected 15 of Qwen4's 120 items. All of them stopped at exactly the same number of reasoning tokens, and that is how the report now finds them: see *Reasoning probably ended by the server*, below *Truncated*. The [README](../README.md#the-hard-profile) explains what it can miss.

### Proxies that change the answers

Through a proxy, DeepSeek V4.1 Flash failed all 4 `tools` items of seed 4242 at effort `max`. Its reasoning listed every required call with the right values, but the answer lacked some of them, and one call had a time that its reasoning had already corrected. The same model version through OpenRouter passed all 16 `tools` items over four seeds, and used about twice as many tokens on `policy`.

So the route was the problem, not the model. We did not find out whether it lost calls or ignored the requested effort. **If a strong model fails `tools`, compare its reasoning with the calls it sent, and try another route before blaming the model.**

### Provider errors count as wrong answers

A hosted provider can break off an answer halfway (`finish_reason: error`). quickbench grades what arrived, so the item fails. This hit 4 of Qwen4's 60 items and 1 of Mistral 5 Nano's 120. For now, look for this value in the result file before trusting a score.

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
2. Use the highest `--reasoning-effort` each model accepts and the same `--max-tokens` (65536), and record engine and quantization with `--meta`.
3. Run each seed: `./run.sh --profile hard --seed 11 --name my-model-s11 …`
4. Pool the seeds:

```bash
./compare.sh --pool Model-A results/model-a-s{4242,11,12,13}.json \
             --pool Model-B results/model-b-s{4242,11,12,13}.json
```

The report shows each pooled score with its margin, the score per seed, and the paired comparison over the seeds both models have.

At medium effort, four seeds took 40 to 70 minutes per model. They bring the margin down from about ±15 to about ±7 points.

## What changed in 0.3.0

Three categories got new items: `policy` and `tools`, which separated almost nothing, and `state`, where only half of the items did. `instruction`, `text_ops`, `code` and `regex` are the same as in 0.2.0.

| Category | 0.2.0 | 0.3.0 |
|---|---|---|
| `policy` | 11–12 rules, 8 independent cases, each case counts | 16 rules, 8 linked cases, all 8 must be right |
| `tools` | 1–5 calls per request | 3–8 calls per request, with conditional follow-up calls in every kind of request |
| `state` | two register items and two four-stack items | four four-stack items of the same length as before |

- **`policy`:** the new rules are mostly of the kind that broke models: a rule that suspends or changes another one. In the seven Qwen4 runs, 3 of the 20 cases decided by a weekday suspension were wrong, against 1 of the other 204. (Several runs share a seed, so these cases are not independent.) An item now holds about 3.4 such decisions on average, up from 0.7. Every item also has a few cases that need two or more of these rules at once.
- **Linked cases:** each refusal adds a violation to the customer's record, which can change that customer's later cases. One early error can therefore spoil several answers, so partial credit would count the same error more than once. This is why all 8 outcomes must be right.
- **`tools`:** each request now has follow-up calls that only the policy and the data reveal: reminders for moved meetings, for approvals, for early flights and for items out of stock. The scheduling policy also says explicitly that 17:00 is in the user's time zone, because Glimmer had read it as the time zone of the request.
- **Item ids:** the three categories moved up one level (`policy-L6`, `tools-L5`, `state-L5`), so old and new items are never paired by mistake. The report also refuses to compare or pool `hard` runs from before 0.3.0 with newer ones.

`text_ops` items also follow `--max-tokens` now, instead of stopping at 8,192 tokens. At the highest effort, 2 of 72 answers were longer than that.

The wording was checked before any model ran: separate programs, written from the prompts alone without access to the generator, reached the reference answer in all 400 regulations and all 800 tool requests they were given. Writing them also exposed one sentence with two readings (whether a discontinued item counts towards a supplier's total), which was fixed.

## Results of 0.3.0 at the highest effort

All models ran through OpenRouter with `--max-tokens 65536`, on seeds 4242, 11, 12 and 13. The Mistral models do not list `temperature` as a supported parameter, so they may have ignored temperature 0. Qwen4 was pinned to one provider that serves it in BF16. Its last two seeds were cancelled, so its row covers seeds 4242 and 11 only.

| | DeepSeek V4.1 Flash | Mistral 5 Flash | Mistral 5 Nano | Muse Glimmer 1.5 30B | Qwen4-35B-A3B |
|---|---|---|---|---|---|
| Effort | `max` | `max` | `max` | `xhigh` | `xhigh` |
| **Score** | **100.0 ± 3.8** | **97.5 ± 4.3** | **92.5 ± 5.2** | **86.6 ± 5.8** | **61.8 ± 11.9** |
| `policy` | 16/16 | 16/16 | 15/16 | 15/16 | 7/8 |
| `tools` | 16/16 | 16/16 | 16/16 | 16/16 | 7/8 |
| `state` | 16/16 | 16/16 | 16/16 | 16/16 | 4/8 |
| `regex` | 20/20 | 20/20 | 20/20 | 19/20 | 6/10 |
| `code` | 16/16 | 16/16 | 12/16 | 15/16 | 5/8 |
| `instruction` | 20/20 | 19/20 | 17/20 | 11/20 | 6/10 |
| `text_ops` | 16/16 | 14/16 | 15/16 | 11/16 | 2/8 |
| Cut off at 65,536 tokens | 0 | 0 | 5 | 0 | 2 |

- **Local-class models separate well.** On the two seeds both ran, Glimmer is 28.9 points ahead of Qwen4 (p < 0.001). Counting Qwen4's 4 provider errors as passes still leaves 22.9 points (p = 0.001).
- **Strong models reach the ceiling.** DeepSeek against Mistral 5 Flash is within noise (p = 0.25), and so are the two Mistral models (p = 0.11).
- **The new `policy` and `tools` items did not help.** The five models failed 4 of 144 of them. Glimmer passed 47 of the 48 new `policy`, `tools` and `state` items, and all 48 of the old ones at the same effort, so for this model they are no harder.
- **`state` separates only the weakest model.** Qwen4 failed 4 of 8, the others none.
- **Mistral 5 Nano loses mostly to length.** 5 of its 9 failed items were cut off and 1 was a provider error.
- **Not comparable with the 0.2.0 results above.** Items, effort, token limit and serving all changed, and the local runs used other quantizations.

## Open points

- `policy` and `tools` could be replaced or dropped: they cost tokens and separate almost nothing.
- Two excellent models need harder items than these. `code` is already the longest category (a median of 50,000 tokens for Mistral 5 Nano), so new difficulty should not come from longer reasoning.
- Requests that end with a provider error should be repeated instead of graded.
