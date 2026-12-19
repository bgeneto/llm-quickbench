"""Information extraction from messy synthetic documents (with distractors) into JSON."""
import datetime as dt

from ..common import Item, Result, extract_json, fake_name, norm

MONTHS_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
             "novembro", "dezembro"]
PRODUCTS = ["parafuso sextavado", "cabo de rede cat6", "luva nitrílica", "toner preto", "papel A4", "fita isolante",
            "chave de fenda", "lâmpada LED 9W", "tomada 20A", "disjuntor 32A"]


def brl(v):
    s = f"{v:,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def generate(rng, n, level=2):
    items = []
    for i in range(n):
        cust = f"{fake_name(rng)} {rng.choice(['Engenharia', 'Comércio', 'Logística', 'Serviços'])} Ltda."
        supplier = f"{fake_name(rng)} Distribuidora S.A."
        num = f"{rng.randint(10, 99)}-{rng.randint(10000, 99999)}"
        old_num = f"{rng.randint(10, 99)}-{rng.randint(10000, 99999)}"
        d = dt.date(2027, 1, 1) + dt.timedelta(days=rng.randint(0, 360))
        due = d + dt.timedelta(days=rng.choice([15, 28, 30, 45]))
        lines, total = [], 0.0
        prods = rng.sample(PRODUCTS, rng.randint(3, 5))
        cancel_idx = rng.randrange(len(prods)) if level >= 3 else -1
        for j, p in enumerate(prods):
            q = rng.randint(1, 40)
            u = round(rng.uniform(2, 180), 2)
            if j == cancel_idx:
                lines.append(f"  {p:<22} {q:>3} un  x {brl(u):>12}  = {brl(q*u)}   <- ITEM CANCELADO, não cobrar")
                continue
            lines.append(f"  {p:<22} {q:>3} un  x {brl(u):>12}  = {brl(q*u)}")
            total += round(q * u, 2)
        disc_pct = rng.choice([0, 5, 10])
        freight = rng.choice([0, 35.9, 49.5, 80.0])
        credit = round(rng.uniform(20, 150), 2) if level >= 4 else 0.0
        final = round(total * (1 - disc_pct / 100) + freight - credit, 2)
        credit_line = f"\nCrédito de devolução anterior a abater do total: {brl(credit)}" if credit else ""
        doc = f"""De: faturamento@{fake_name(rng).lower()}.com.br
Assunto: RE: RE: Pedido pendente / NF {old_num} (cancelada) -> nova NF

Bom dia! Conforme conversamos, a nota anterior ({old_num}, de {brl(final * 1.13)}) foi cancelada.
Segue abaixo a nova nota fiscal. Favor desconsiderar o valor antigo.

--- NOTA FISCAL Nº {num} ---
Emitente: {supplier}
Destinatário: {cust}
Emissão: {d.day} de {MONTHS_PT[d.month-1]} de {d.year}
Vencimento: {due.strftime('%d/%m/%Y')}
Itens:
""" + "\n".join(lines) + f"""
Subtotal: {brl(total) if level < 3 else '(ver itens; desconsiderar itens cancelados)'}
Desconto comercial: {disc_pct}% sobre o subtotal
Frete: {brl(freight) if freight else 'grátis'}{credit_line}
(O total a pagar não está impresso nesta via; calcule-o a partir dos dados acima.)

Att., {rng.choice(['Equipe Financeira', 'Setor de Cobrança'])}"""
        want = {"invoice_number": num, "customer": cust, "issue_date": d.isoformat(), "due_date": due.isoformat(),
                "item_lines": len(prods) - (1 if cancel_idx >= 0 else 0), "total_to_pay": final}
        prompt = (doc + "\n\nExtract the data of the CURRENT invoice as JSON with exactly these keys: "
                  "invoice_number (string), customer (string, the recipient company), issue_date (YYYY-MM-DD), "
                  "due_date (YYYY-MM-DD), item_lines (integer, number of product lines actually charged), "
                  "total_to_pay (number: charged items minus the discount, plus freight, minus any credit to deduct; rounded to 2 decimals). "
                  "Output only the JSON.")

        def check(resp, want=want):
            got = extract_json(resp.text)
            if not isinstance(got, dict):
                return Result(0.0, False, "no JSON object")
            ok = {}
            for k, v in want.items():
                g = got.get(k)
                if isinstance(v, float):
                    try:
                        ok[k] = abs(float(str(g).replace(",", ".")) - v) <= 0.011
                    except (TypeError, ValueError):
                        ok[k] = False
                else:
                    ok[k] = norm(g).rstrip(".") == norm(v).rstrip(".")
            bad = [k for k, o in ok.items() if not o]
            return Result(sum(ok.values()) / len(ok), not bad, "wrong: " + ",".join(bad) if bad else "all ok")

        items.append(Item(f"extract-{i:02d}", "extraction", [{"role": "user", "content": prompt}], check, expected=want))
    return items
