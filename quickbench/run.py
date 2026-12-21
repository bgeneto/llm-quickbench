"""CLI: python -m quickbench.run --url ... --model ... --name ..."""
import argparse
import asyncio
import json
import os
import platform
import statistics as st
import sys
import time

from . import __version__
from .client import Client
from .report import render_run
from .suite import PROFILES, build


def main():
    ap = argparse.ArgumentParser(description="Quick, contamination-free LLM quality + speed benchmark")
    ap.add_argument("--url", default=os.getenv("QB_URL", "http://localhost:8080/v1"))
    ap.add_argument("--key", default=os.getenv("QB_KEY", ""))
    ap.add_argument("--model", default=os.getenv("QB_MODEL", ""), help="model name sent to the API (auto if empty)")
    ap.add_argument("--name", required=True, help="label for this run, e.g. glimmer15-medium")
    ap.add_argument("--profile", default="quick", choices=list(PROFILES))
    ap.add_argument("--seed", type=int, default=2027, help="task seed; change it to get a fresh, unseen variant")
    ap.add_argument("--categories", default="", help="comma-separated subset")
    ap.add_argument("--no-vision", action="store_true", help="skip the vision category (text-only endpoints)")
    ap.add_argument("--long-tokens", default=None, help="override long-context sizes, e.g. 16000,64000 (or 0 to skip)")
    ap.add_argument("--concurrency", type=int, default=1, help=">1 is faster but timings are then shared-GPU numbers")
    ap.add_argument("--reasoning-effort", default="medium", help="low|medium|high|xhigh|none, or '' to omit")
    ap.add_argument("--effort-mode", default="field", choices=["field", "kwargs", "both"],
                    help="send reasoning_effort as a top-level field, in chat_template_kwargs, or both")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--top-p", type=float, default=None, help="nucleus sampling; omitted by default (server/model default applies)")
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--extra-body", default="", help="JSON merged into every request body")
    ap.add_argument("--no-cache-bust", action="store_true",
                    help="do not prefix prompts with a per-run tag (lets server/proxy prompt caches hit)")
    ap.add_argument("--out", default="results")
    ap.add_argument("--meta", action="append", default=[], metavar="KEY=VALUE",
                    help="extra run details shown in the report (repeatable), e.g. --meta quant=IQ4_XS --meta engine=Strata")
    ap.add_argument("--notes", default="", help="free-text notes shown in the report")
    a = ap.parse_args()

    lt = None
    if a.long_tokens is not None:
        lt = [int(x) for x in a.long_tokens.split(",") if int(x) > 0]
    cats = [c for c in a.categories.split(",") if c] or None
    items = build(a.profile, a.seed, cats, lt, skip=("vision",) if a.no_vision else ())
    asyncio.run(run(a, items))


async def run(a, items):
    cl = Client(a.url, a.key, a.model, a.temperature, a.seed, a.max_tokens, a.reasoning_effort or None,
                a.effort_mode, json.loads(a.extra_body) if a.extra_body else None, cache_bust=not a.no_cache_bust, top_p=a.top_p)
    if not cl.model:
        r = await cl.c.get(f"{cl.url}/models", headers=cl.h)
        cl.model = r.json()["data"][0]["id"]
    print(f"quickbench {__version__} · {a.name} · model={cl.model} · {len(items)} items · profile={a.profile} "
          f"· effort={a.reasoning_effort} · concurrency={a.concurrency}", flush=True)
    server_info = await probe_server(cl)
    # warmup (not scored)
    from .common import Item
    await cl.run(Item("warmup", "warmup", [{"role": "user", "content": "Say OK."}], lambda r: None, max_tokens=64))

    sem = asyncio.Semaphore(a.concurrency)
    records = []
    t_start = time.perf_counter()

    async def one(it):
        async with sem:
            rec = {"id": it.id, "category": it.category, "expected": it.expected, "level": it.extra.get("level"),
                   "prompt": _clip("\n\n".join(f"[{m['role']}] {_text(m['content'])}" for m in it.messages), 6000)}
            img = _image(it.messages)
            if img:
                rec["image"] = img
            try:
                resp, m = await cl.run(it)
                res = it.check(resp)
                if it.extra.get("strict"):
                    res.score = float(res.passed)
                if m["finish_reason"] == "length":
                    res.detail = "TRUNCATED (max_tokens); " + res.detail
                rec.update(score=round(res.score, 4), passed=res.passed, detail=res.detail, metrics=m,
                           answer=_clip(resp.text, 6000), reasoning=_clip(resp.reasoning, 3000),
                           tool_calls=resp.tool_calls)
            except Exception as e:
                rec.update(score=0.0, passed=False, detail=f"ERROR {e!r}"[:400], metrics={})
                if it.category == "vision" and "HTTP 4" in str(e):
                    rec["unsupported"] = True
            records.append(rec)
            mm = rec.get("metrics") or {}
            print(f"  [{len(records):>3}/{len(items)}] {it.id:<18} {'PASS' if rec['passed'] else 'fail'} "
                  f"{rec['score']:.2f}  {mm.get('completion_tokens', '-')!s:>6} tok  {mm.get('total_s', '-')!s:>7}s  "
                  f"{(rec['detail'] or '')[:70]}", flush=True)

    await asyncio.gather(*[one(it) for it in items])
    wall = time.perf_counter() - t_start
    await cl.close()

    order = {it.id: i for i, it in enumerate(items)}
    records.sort(key=lambda r: order[r["id"]])
    run_meta = {"name": a.name, "model": cl.model, "url": a.url, "profile": a.profile, "seed": a.seed,
                "reasoning_effort": a.reasoning_effort, "temperature": a.temperature, "max_tokens": a.max_tokens,
                "concurrency": a.concurrency, "wall_s": round(wall, 1), "version": __version__,
                "date": time.strftime("%Y-%m-%d %H:%M:%S"), "host": platform.node(),
                # sampling values as actually sent: --extra-body is merged last and can override them
                "request_params": {"temperature": cl.extra_body.get("temperature", a.temperature),
                                   "top_p": cl.extra_body.get("top_p", a.top_p),
                                   "seed": cl.extra_body.get("seed", a.seed),
                                   "max_tokens": a.max_tokens, "reasoning_effort": a.reasoning_effort or None,
                                   "effort_mode": a.effort_mode, "cache_bust": not a.no_cache_bust,
                                   "extra_body": json.loads(a.extra_body) if a.extra_body else None},
                "user_meta": dict(kv.split("=", 1) if "=" in kv else (kv, "") for kv in a.meta),
                "notes": a.notes, "server_info": server_info}
    out = {"meta": run_meta, "summary": summarize(records, wall), "items": records}
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"{a.name}.json")
    json.dump(out, open(path, "w"), indent=1, default=str)
    md = render_run(out)
    open(os.path.join(a.out, f"{a.name}.md"), "w").write(md)
    try:
        from .html import render_html
        open(os.path.join(a.out, f"{a.name}.html"), "w").write(render_html([out]))
    except Exception as e:  # never lose a finished run because of the report
        print(f"(html report skipped: {e!r})")
    print("\n" + md)
    print(f"saved {path}")


async def probe_server(cl):
    """Best-effort: llama.cpp /props and the /models entry. Never fails the run."""
    info = {}
    try:
        r = await cl.c.get(f"{cl.url}/models", headers=cl.h, timeout=10)
        info["models_entry"] = next((m for m in r.json().get("data", []) if m.get("id") == cl.model), None)
    except Exception:
        pass
    try:
        r = await cl.c.get(cl.url.rsplit("/v1", 1)[0] + "/props", headers=cl.h, timeout=10)
        if r.status_code == 200:
            p = r.json()
            gs = p.get("default_generation_settings", {})
            info["llama_cpp"] = {"build_info": p.get("build_info"), "total_slots": p.get("total_slots"),
                                 "n_ctx": gs.get("n_ctx"), "model_path": p.get("model_path"),
                                 "speculative": (gs.get("params") or {}).get("speculative.n_max")}
    except Exception:
        pass
    return info


def _text(content):
    if isinstance(content, list):
        return " ".join(p.get("text", "[image]") if p.get("type") == "text" else "[image]" for p in content)
    return content


def _image(messages):
    for m in messages:
        if isinstance(m["content"], list):
            for p in m["content"]:
                if p.get("type") == "image_url":
                    return p["image_url"]["url"]
    return None


def _clip(t, n):
    t = t or ""
    return t if len(t) <= n else t[: n // 2] + f"\n\n[... {len(t) - n} characters omitted ...]\n\n" + t[-n // 2:]


def _med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 2) if xs else None


def summarize(records, wall):
    cats = {}
    for r in records:
        cats.setdefault(r["category"], []).append(r)
    per_cat = {}
    for c, rs in cats.items():
        if all(x.get("unsupported") for x in rs):
            per_cat[c] = {"score": None, "pass_rate": None, "n": len(rs), "unsupported": True}
        else:
            per_cat[c] = {"score": round(100 * st.mean(x["score"] for x in rs), 1),
                          "pass_rate": round(100 * st.mean(1.0 if x["passed"] else 0.0 for x in rs), 1),
                          "n": len(rs)}
    scored = [v["score"] for v in per_cat.values() if v["score"] is not None]
    records = [r for r in records if not r.get("unsupported")]
    ms = [r["metrics"] for r in records if r.get("metrics")]
    short = [r["metrics"] for r in records if r.get("metrics") and r["category"] != "long_context"]
    longs = [r["metrics"] for r in records if r.get("metrics") and r["category"] == "long_context"]
    comp = sum(m.get("completion_tokens") or 0 for m in ms)
    n_pass = sum(1 for r in records if r["passed"])
    return {
        "overall_score": round(st.mean(scored), 1),   # macro average over (supported) categories
        "overall_pass_rate": round(100 * n_pass / len(records), 1),
        "categories": per_cat,
        "wall_s": round(wall, 1),
        "items": len(records),
        "errors": sum(1 for r in records if str(r.get("detail", "")).startswith("ERROR")),
        "truncated": sum(1 for m in ms if m.get("finish_reason") == "length"),
        "completion_tokens_total": comp,
        "reasoning_tokens_total": sum(m.get("reasoning_tokens") or 0 for m in ms),
        "tokens_per_item_median": _med([m.get("completion_tokens") for m in ms]),
        "tokens_per_passed_item": round(comp / n_pass) if n_pass else None,
        "ttft_s_median": _med([m.get("ttft_s") for m in short]),
        "ttfa_s_median": _med([m.get("ttfa_s") for m in short]),
        "total_s_median": _med([m.get("total_s") for m in short]),
        "decode_tps_median": _med([m.get("decode_tps") for m in short]),
        "decode_tps_mean_weighted": round(sum(m["completion_tokens"] for m in short if m.get("decode_tps"))
                                          / max(1e-9, sum(m["completion_tokens"] / m["decode_tps"] for m in short if m.get("decode_tps"))), 1),
        "prefill_tps_long": _med([m.get("prefill_tps") for m in longs]),
        "ttft_s_long": _med([m.get("ttft_s") for m in longs]),

    }


if __name__ == "__main__":
    sys.exit(main())
