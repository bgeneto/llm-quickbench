"""Vision: images rendered on the fly (OCR of invented codes, bar chart reading, shape counting, table lookup)."""
import base64
import io

from ..common import Item, Result, extract_json, fake_name, final_answer, norm, parse_number

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # vision items are skipped when Pillow is missing
    Image = None


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                       # Pillow < 10.1
        return ImageFont.load_default()


def _uri(img):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _msg(img, text):
    return [{"role": "user", "content": [{"type": "text", "text": text},
                                         {"type": "image_url", "image_url": {"url": _uri(img)}}]}]


def _code(rng):
    al = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(rng.choice(al) for _ in range(3)) + "-" + "".join(rng.choice(al) for _ in range(4))


def ocr_label(rng, level):
    img = Image.new("RGB", (760, 420), (250, 248, 240))
    d = ImageDraw.Draw(img)
    d.rectangle([12, 12, 748, 408], outline=(40, 40, 40), width=3)
    prod = f"{fake_name(rng)} {fake_name(rng)}"
    lot, exp = _code(rng), f"20{rng.randint(27, 31)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    w = f"{rng.randint(1, 40)}.{rng.randint(0, 99):02d}"
    d.text((32, 28), prod.upper(), font=_font(40), fill=(20, 20, 60))
    d.text((32, 100), f"LOT  {lot}", font=_font(34), fill=(0, 0, 0))
    d.text((32, 160), f"EXP  {exp}", font=_font(34), fill=(0, 0, 0))
    d.text((32, 220), f"NET WT  {w} kg", font=_font(34), fill=(0, 0, 0))
    old = _code(rng)
    d.text((32, 300), f"replaces lot {old} (recalled)", font=_font(22 if level < 3 else 16), fill=(120, 120, 120))
    if level >= 4:                      # small rotation + noise make OCR harder
        img = img.rotate(rng.choice([-4, -3, 3, 4]), expand=True, fillcolor=(255, 255, 255))
    want = {"product": prod, "lot": lot, "expiry": exp, "net_weight_kg": float(w)}
    q = ("Read this product label. Return JSON with keys product (string), lot (the CURRENT lot code), "
         "expiry (YYYY-MM-DD) and net_weight_kg (number). Output only the JSON.")

    def check(resp):
        g = extract_json(resp.text)
        if not isinstance(g, dict):
            return Result(0.0, False, "no JSON")
        ok = {"product": norm(g.get("product")) == norm(prod), "lot": norm(g.get("lot")).upper() == lot.upper(),
              "expiry": norm(g.get("expiry")) == exp,
              "net_weight_kg": parse_number(str(g.get("net_weight_kg"))) == float(w)}
        bad = [k for k, v in ok.items() if not v]
        return Result(sum(ok.values()) / 4, not bad, ("wrong: " + ",".join(bad) if bad else "all ok") + f"; got {g}")
    return img, q, want, check


def bar_chart(rng, level):
    n = {2: 5, 3: 6}.get(level, 8)
    labels = [fake_name(rng) for _ in range(n)]
    while True:                       # tallest/shortest bars must be clearly distinguishable
        vals = rng.sample(range(12, 96), n)
        sv = sorted(vals)
        if sv[1] - sv[0] >= 8 and sv[-1] - sv[-2] >= 8:
            break
    W, H, L, B = 820, 520, 80, 440
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    for t in range(0, 101, 10):
        y = B - t * 3.8
        d.line([L, y, W - 20, y], fill=(225, 225, 225))
        d.text((30, y - 9), str(t), font=_font(16), fill=(80, 80, 80))
    bw = (W - L - 40) // n
    for i, (lab, v) in enumerate(zip(labels, vals)):
        x0 = L + 10 + i * bw
        d.rectangle([x0, B - v * 3.8, x0 + bw - 24, B], fill=(70, 110, 200))
        d.text((x0, B + 10), lab, font=_font(16), fill=(0, 0, 0))
    d.line([L, B, W - 20, B], fill=(0, 0, 0), width=2)
    tgt = rng.choice(labels)
    want = {"largest": labels[vals.index(max(vals))], "value": vals[labels.index(tgt)],
            "smallest": labels[vals.index(min(vals))]}
    q = (f"This bar chart has no value labels; estimate from the gridlines (every 10 units). Return JSON with keys "
         f"largest (label of the tallest bar), smallest (label of the shortest bar) and value (the value of the "
         f"'{tgt}' bar, as an integer). Output only the JSON.")

    def check(resp):
        g = extract_json(resp.text)
        if not isinstance(g, dict):
            return Result(0.0, False, "no JSON")
        v = parse_number(str(g.get("value")))
        ok = {"largest": norm(g.get("largest")) == norm(want["largest"]),
              "smallest": norm(g.get("smallest")) == norm(want["smallest"]),
              "value": v is not None and abs(v - want["value"]) <= (3 if level < 4 else 2)}
        bad = [k for k, x in ok.items() if not x]
        return Result(sum(ok.values()) / 3, not bad, ("wrong: " + ",".join(bad) if bad else "all ok") + f"; got {g}")
    return img, q, want, check


def shapes(rng, level):
    img = Image.new("RGB", (800, 560), "white")
    d = ImageDraw.Draw(img)
    hi = 7 if level < 4 else 12
    counts = {"red circles": rng.randint(2, hi), "blue squares": rng.randint(2, hi), "green triangles": rng.randint(1, hi - 1)}
    if level >= 3:
        counts["red squares"] = rng.randint(1, 4)
    boxes = []

    def free(x, y, r):
        return all(abs(x - a) > r + c + 6 or abs(y - b) > r + c + 6 for a, b, c in boxes)

    for kind, k in counts.items():
        for _ in range(k):
            for _try in range(500):
                r = rng.randint(18, 34) if level < 4 else rng.randint(11, 22)
                x, y = rng.randint(r + 5, 795 - r), rng.randint(r + 5, 555 - r)
                if free(x, y, r):
                    break
            boxes.append((x, y, r))
            col = {"red": (210, 40, 40), "blue": (40, 80, 210), "green": (40, 160, 70)}[kind.split()[0]]
            if "circle" in kind:
                d.ellipse([x - r, y - r, x + r, y + r], fill=col)
            elif "square" in kind:
                d.rectangle([x - r, y - r, x + r, y + r], fill=col)
            else:
                d.polygon([(x, y - r), (x - r, y + r), (x + r, y + r)], fill=col)
    keys = list(counts)
    q = "Count the shapes in the image. Return JSON with integer values for these keys: " + ", ".join(
        f'"{k}"' for k in keys) + ". Output only the JSON."

    def check(resp):
        g = extract_json(resp.text)
        if not isinstance(g, dict):
            return Result(0.0, False, "no JSON")
        ok = {k: parse_number(str(g.get(k))) == v for k, v in counts.items()}
        bad = [k for k, x in ok.items() if not x]
        return Result(sum(ok.values()) / len(ok), not bad, ("wrong: " + ",".join(bad) if bad else "all ok") + f"; got {g}")
    return img, q, counts, check


def table(rng, level):
    rows = [fake_name(rng) for _ in range(5)]
    cols = ["Q1", "Q2", "Q3", "Q4"]
    data = [[rng.randint(10, 999) for _ in cols] for _ in rows]
    img = Image.new("RGB", (700, 360), "white")
    d = ImageDraw.Draw(img)
    cw, rh, x0, y0 = 130, 52, 20, 20
    for j, c in enumerate(["Region"] + cols):
        d.text((x0 + j * cw + 10, y0 + 14), c, font=_font(22), fill=(0, 0, 0))
    for i, r in enumerate(rows):
        y = y0 + (i + 1) * rh
        if i % 2 == 0:
            d.rectangle([x0, y, x0 + 5 * cw, y + rh], fill=(242, 244, 248))
        d.text((x0 + 10, y + 14), r, font=_font(22), fill=(0, 0, 0))
        for j, v in enumerate(data[i]):
            d.text((x0 + (j + 1) * cw + 10, y + 14), str(v), font=_font(22), fill=(0, 0, 0))
    for i in range(7):
        d.line([x0, y0 + i * rh, x0 + 5 * cw, y0 + i * rh], fill=(180, 180, 180))
    ri, cj = rng.randrange(5), rng.randrange(4)
    cs = rng.randrange(4)
    want = {"cell": data[ri][cj], "column_sum": sum(r[cs] for r in data)}
    q = (f"From the table, give the {cols[cj]} value for {rows[ri]}, and the sum of the {cols[cs]} column. "
         "Return JSON with integer keys cell and column_sum. Output only the JSON.")

    def check(resp):
        g = extract_json(resp.text)
        if not isinstance(g, dict):
            return Result(0.0, False, "no JSON")
        ok = {k: parse_number(str(g.get(k))) == v for k, v in want.items()}
        bad = [k for k, x in ok.items() if not x]
        return Result(sum(ok.values()) / 2, not bad, ("wrong: " + ",".join(bad) if bad else "all ok") + f"; got {g}")
    return img, q, want, check


KINDS = [ocr_label, bar_chart, shapes, table]


def generate(rng, n, level=3):
    if Image is None:
        return []
    items = []
    for i in range(n):
        img, q, want, check = KINDS[i % len(KINDS)](rng, level)
        items.append(Item(f"vision-{i:02d}", "vision", _msg(img, q), check, expected=want))
    return items
