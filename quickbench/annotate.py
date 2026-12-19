"""Add or change run details after the fact.

python -m quickbench.annotate results/x.json --meta quant=IQ4_XS --meta engine="Strata 0.2.30" --notes "..."
(--meta key= with an empty value removes the key; the .md and .html next to the JSON are regenerated)
"""
import argparse
import json
import os

from .html import render_html
from .report import render_run


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--meta", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--notes", default=None)
    ap.add_argument("--rename", default=None, help="change the run label")
    a = ap.parse_args()
    r = json.load(open(a.run))
    um = r["meta"].setdefault("user_meta", {})
    for kv in a.meta:
        k, _, v = kv.partition("=")
        if v:
            um[k.strip()] = v
        else:
            um.pop(k.strip(), None)
    if a.notes is not None:
        r["meta"]["notes"] = a.notes
    if a.rename:
        r["meta"]["name"] = a.rename
    json.dump(r, open(a.run, "w"), indent=1, default=str)
    base = os.path.splitext(a.run)[0]
    open(base + ".md", "w").write(render_run(r))
    open(base + ".html", "w").write(render_html([r]))
    print(f"updated {a.run}: {um}")


if __name__ == "__main__":
    main()
