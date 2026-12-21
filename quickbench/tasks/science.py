"""Quantitative physics/chemistry problems with randomized values (1% tolerance)."""
import math

from ..common import Item, Result, final_answer, parse_number, fmt_num

G = 9.81


def p_projectile(r):
    v, ang, h = r.randint(12, 40), r.choice([25, 30, 40, 50, 60]), r.randint(5, 30)
    a = math.radians(ang)
    vy, vx = v * math.sin(a), v * math.cos(a)
    t = (vy + math.sqrt(vy ** 2 + 2 * G * h)) / G
    return (f"A stone is thrown from the top of a {h} m cliff with speed {v} m/s at {ang} degrees above the horizontal. "
            f"Ignoring air resistance and using g = 9.81 m/s^2, how far from the base of the cliff does it land, in meters?",
            vx * t, "m")


def p_circuit(r):
    r1, r2, r3, v = r.choice([10, 22, 47, 68]), r.choice([100, 150, 220]), r.choice([33, 56, 82]), r.choice([9, 12, 24])
    rp = r2 * r3 / (r2 + r3)
    i = v / (r1 + rp)
    i3 = i * r2 / (r2 + r3)
    return (f"A {v} V ideal battery drives R1 = {r1} ohm in series with a parallel pair R2 = {r2} ohm and R3 = {r3} ohm. "
            f"What current flows through R3, in milliamperes?", i3 * 1000, "mA")


def p_gas(r):
    n, t1, t2, p1 = r.choice([0.5, 1.2, 2.0]), r.randint(280, 320), r.randint(350, 600), r.choice([100, 150, 200])
    v1 = n * 8.314 * t1 / (p1 * 1000)
    p2 = p1 * 1.5
    v2 = n * 8.314 * t2 / (p2 * 1000)
    return (f"{n} mol of an ideal gas at {t1} K and {p1} kPa is heated to {t2} K while its pressure rises by 50%. "
            f"Using R = 8.314 J/(mol K), by how many liters does its volume change (final minus initial)?",
            (v2 - v1) * 1000, "L")


def p_heat(r):
    m_ice, m_w, tw = r.choice([0.05, 0.1, 0.2]), r.choice([0.5, 0.8, 1.0]), r.randint(40, 80)
    # ice at 0 C melts fully; find final temperature (assume it stays above 0)
    c, L = 4186, 334000
    tf = (m_w * c * tw - m_ice * L) / ((m_w + m_ice) * c)
    if tf <= 0:
        return None
    return (f"{m_ice} kg of ice at 0 °C is dropped into {m_w} kg of water at {tw} °C in an insulated container. "
            f"Using c_water = 4186 J/(kg K) and L_fusion = 334 kJ/kg, what is the final equilibrium temperature in °C?",
            tf, "°C")


def p_orbit(r):
    alt = r.choice([400, 800, 1200, 2000]) * 1000
    M, Rr, Gc = 5.972e24, 6.371e6, 6.674e-11
    T = 2 * math.pi * math.sqrt((Rr + alt) ** 3 / (Gc * M))
    return (f"A satellite is in a circular orbit {alt // 1000} km above Earth's surface. Using G = 6.674e-11 N m^2/kg^2, "
            f"Earth mass 5.972e24 kg and Earth radius 6371 km, what is its orbital period in minutes?", T / 60, "min")


def p_decay(r):
    hl, t, m0 = r.choice([5.3, 8.0, 12.3, 30.1]), r.choice([10, 20, 25, 40]), r.choice([50, 80, 120])
    return (f"A sample contains {m0} mg of an isotope with half-life {hl} years. How many mg of it remain after {t} years?",
            m0 * 0.5 ** (t / hl), "mg")


def p_ice_partial(r):
    m_ice, m_w, tw = r.choice([0.4, 0.5, 0.6]), r.choice([0.3, 0.5]), r.randint(10, 30)
    c, L = 4186, 334000
    melted = m_w * c * tw / L
    if melted >= m_ice:
        return None
    return (f"{m_ice} kg of ice at 0 °C is put into {m_w} kg of water at {tw} °C in an insulated container. "
            f"Using c_water = 4186 J/(kg K) and L_fusion = 334 kJ/kg, how many grams of ice are left at equilibrium?",
            (m_ice - melted) * 1000, "g")


def p_rc(r):
    R, C, frac = r.choice([4.7, 10, 22, 47]), r.choice([10, 47, 100, 220]), r.choice([0.5, 0.8, 0.9, 0.95])
    t = -R * 1e3 * C * 1e-6 * math.log(1 - frac)
    return (f"A {C} µF capacitor, initially uncharged, charges through a {R} kΩ resistor from an ideal DC source. "
            f"How long, in milliseconds, until it reaches {int(frac*100)}% of the source voltage?", t * 1000, "ms")


def p_incline(r):
    ang, mu, d = r.choice([25, 30, 35, 40]), r.choice([0.1, 0.2, 0.25, 0.3]), r.choice([2, 3, 5, 8])
    a = G * (math.sin(math.radians(ang)) - mu * math.cos(math.radians(ang)))
    if a <= 0:
        return None
    v = math.sqrt(2 * a * d)
    return (f"A block starts from rest and slides {d} m down a {ang}° incline with kinetic friction coefficient {mu}. "
            f"Using g = 9.81 m/s^2, what is its speed at the bottom, in m/s?", v, "m/s")


PROBS = [p_projectile, p_circuit, p_gas, p_heat, p_orbit, p_decay]
HARD = [p_ice_partial, p_rc, p_incline, p_projectile, p_orbit, p_gas]


def generate(rng, n, level=2):
    items = []
    pool = HARD if level >= 3 else PROBS
    order = rng.sample(pool, len(pool))
    for i in range(n):
        while True:
            r = order[i % len(order)](rng)
            if r:
                break
        q, ans, unit = r
        prompt = q + f"\n\nShow your work briefly. End with a final line `ANSWER: <number>` (in {unit}, no unit symbol)."

        def check(resp, ans=ans):
            v = parse_number(final_answer(resp.text))
            ok = v is not None and abs(float(v) - ans) <= 0.01 * abs(ans) + 1e-9
            return Result(1.0 if ok else 0.0, ok, f"got {fmt_num(v)}, want {ans:.4g}")

        items.append(Item(f"science-{i:02d}", "science", [{"role": "user", "content": prompt}], check,
                          expected=round(ans, 4)))
    return items
