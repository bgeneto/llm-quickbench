"""Markdown reports for one run and side-by-side comparisons (python -m quickbench.report a.json b.json ...)."""
import argparse

from . import pool
from .stats import all_pairs, fmt_p, margin, reasoning_ended, seeds_note, task_set, verdict

CAT_ORDER = ["instruction", "math", "logic", "policy", "state", "code", "regex", "extraction", "tools", "science", "structured", "text_ops", "vision", "long_context"]


def _f(v, suf=""):
    return "–" if v is None else f"{v}{suf}"


def _pm(r):
    mg = margin(r)
    return "" if mg is None else f" ± {mg:.1f}"


def _seed_scores(r):
    """[(seed, "67.9 ± 15.7"), ...]: one entry per pooled run, else the run itself."""
    def fmt(score, mg):
        return "–" if score is None else f"{score}" + ("" if mg is None else f" ± {mg:.1f}")
    if r["meta"].get("pool"):
        return [(p["seed"], fmt(p.get("score"), p.get("margin"))) for p in r["meta"]["pool"]]
    return [(r["meta"].get("seed"), fmt(r["summary"]["overall_score"], margin(r)))]


def render_run(r):
    m, s = r["meta"], r["summary"]
    many = len(m.get("pool") or []) > 1
    out = [f"## {m['name']} — {m['model']}",
           f"profile `{m['profile']}` · {'seeds' if many else 'seed'} {m['seed']} · effort `{m['reasoning_effort']}` · T={m['temperature']} · "
           f"concurrency {m['concurrency']} · {m['date']}", ""] + (
           ["Details: " + " · ".join(f"{k}: {v}" for k, v in m.get("user_meta", {}).items()), ""] if m.get("user_meta") else []) + (
           [f"Notes: {m['notes']}", ""] if m.get("notes") else []) + [
           f"**Score {s['overall_score']}{_pm(r)}** (macro avg) · strict pass {s['overall_pass_rate']}% · "
           f"wall {s['wall_s']} s · {s['completion_tokens_total']} output tokens", "",
           "| Category | Score | Pass | n |", "|---|---|---|---|"]
    for c in CAT_ORDER:
        if c in s["categories"]:
            v = s["categories"][c]
            if v.get("unsupported"):
                out.append(f"| {c} | n/a (not supported by the endpoint) | – | {v['n']} |")
            else:
                out.append(f"| {c} | {v['score']} | {v['pass_rate']}% | {v['n']} |")
    if many:
        out += ["", "| Seed | Score |", "|---|---|"] + [f"| {sd} | {sc} |" for sd, sc in _seed_scores(r)]
    out += ["", "| Metric | Value |", "|---|---|"]
    for k, lab in [("ttft_s_median", "TTFT median (s)"), ("ttfa_s_median", "Time to first answer token, median (s)"),
                   ("total_s_median", "Response time median (s)"), ("decode_tps_median", "Decode tok/s median"),
                   ("decode_tps_mean_weighted", "Decode tok/s (token-weighted)"),
                   ("tokens_per_item_median", "Output tokens per item, median"),
                   ("tokens_per_passed_item", "Output tokens per passed item"),
                   ("reasoning_tokens_total", "Reasoning tokens total"),
                   ("prefill_tps_long", "Prefill tok/s (long-context items)"), ("ttft_s_long", "TTFT long-context (s)"),
                   ("truncated", "Truncated (hit max_tokens)"), ("ended", "Reasoning probably ended by the server"),
                   ("errors", "Errors")]:
        if k == "ended":
            n = len(reasoning_ended(r) or [])
            if n:
                out.append(f"| {lab} | {n} |")
            continue
        out.append(f"| {lab} | {_f(s.get(k))} |")
    return "\n".join(out) + "\n"


def compare(runs):
    names = [r["meta"]["name"] for r in runs]
    out = ["# Comparison", "", "| | " + " | ".join(names) + " |", "|---|" + "---|" * len(runs)]

    def row(label, fn):
        out.append(f"| {label} | " + " | ".join(_f(fn(r)) for r in runs) + " |")

    row("Model", lambda r: r["meta"]["model"])
    row("Reasoning effort", lambda r: r["meta"]["reasoning_effort"])
    row("**Overall score**", lambda r: f"**{r['summary']['overall_score']}**{_pm(r)}")
    row("Strict pass %", lambda r: r["summary"]["overall_pass_rate"])
    for c in CAT_ORDER:
        if any(c in r["summary"]["categories"] for r in runs):
            row(f"· {c}", lambda r, c=c: r["summary"]["categories"].get(c, {}).get("score"))
    for k, lab in [("wall_s", "Wall time (s)"), ("completion_tokens_total", "Output tokens"),
                   ("tokens_per_passed_item", "Tokens per passed item"),
                   ("ttft_s_median", "TTFT median (s)"), ("ttfa_s_median", "First answer token median (s)"),
                   ("total_s_median", "Response time median (s)"), ("decode_tps_median", "Decode tok/s median"),
                   ("prefill_tps_long", "Prefill tok/s (long ctx)"), ("truncated", "Truncated")]:
        row(lab, lambda r, k=k: r["summary"].get(k))
        if k == "truncated":
            ended = [reasoning_ended(r) for r in runs]
            if any(e for e in ended):
                out.append("| Reasoning probably ended by the server | "
                           + " | ".join("–" if e is None else str(len(e)) for e in ended) + " |")
    pooled = any(r["meta"].get("pool") for r in runs)
    if pooled:
        per = [dict(_seed_scores(r)) for r in runs]
        out += ["", "### Score per seed", "", "| Seed | " + " | ".join(names) + " |", "|---|" + "---|" * len(runs)]
        for sd in dict.fromkeys(sd for p in per for sd in p):
            out.append(f"| {sd} | " + " | ".join(p.get(sd, "–") for p in per) + " |")
        out += ["", "Wall time, token totals, truncated items and errors are sums over the seeds."]
    out += ["", "### Is the difference real?", "", "| A vs B | difference (A − B) | p | verdict |", "|---|---|---|---|"]
    for i, j, res in all_pairs(runs):
        note = seeds_note(runs[i], runs[j], res)
        label = f"{names[i]} vs {names[j]}" + (f" ({note})" if note else "")
        if res["comparable"]:
            out.append(f"| {label} | {res['diff']:+.1f} pts | {fmt_p(res['p'])} | {verdict(res)} |")
        else:
            out.append(f"| {label} | – | – | {verdict(res)} |")
    out += ["", "The ± margin (95%) and the p-value cover which items were drawn, not differences between servers or settings."
            + (" With more than 6 runs, each run is compared only with the first." if len(runs) > 6 else "")]
    # per-item disagreements (item ids are only unique within one task set + seed; pooled runs carry "seed/id")
    if pooled:
        same = len({task_set(r["meta"]) for r in runs}) == 1
        by = [{(x["id"] if r["meta"].get("pool") else f"{r['meta'].get('seed')}/{x['id']}"): x for x in r["items"]}
              for r in runs]
        ids = [i for i in by[0] if all(i in b for b in by)] if same else []
        same = bool(ids)
    else:
        same = len({(task_set(r["meta"]), r["meta"].get("seed")) for r in runs}) == 1
        by = [{x["id"]: x for x in r["items"]} for r in runs]
        ids = [x["id"] for x in runs[0]["items"]]
    if not same:
        out += ["", "Per-item comparison skipped: the runs use different profiles or seeds, so item ids do not match."]
        return "\n".join(out) + "\n"
    diff = [i for i in ids if len({bool(b.get(i, {}).get("passed")) for b in by}) > 1]
    if diff:
        out += ["", "### Items where results differ", "", "| Item | " + " | ".join(names) + " |",
                "|---|" + "---|" * len(runs)]
        for i in diff:
            out.append(f"| {i} | " + " | ".join(
                ("✅" if b.get(i, {}).get("passed") else "❌") + f" {b.get(i, {}).get('score', 0):.2f}" for b in by) + " |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m quickbench.report", description="Markdown report of one run or a comparison.")
    pool.add_run_args(ap)
    runs = pool.load_runs(ap, ap.parse_args())
    print(compare(runs) if len(runs) > 1 else render_run(runs[0]))
