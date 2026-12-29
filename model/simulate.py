"""Simulates random days. Decisions during the day only use what has already happened (A22). Every method sees the same days.
Plans keep their trips, charging windows and contract. The driver decides how much of the reserved energy to take (A26).
Simple rules decide everything about charging on the spot (A25).
Used by plans.py, rules.py and experiments.py."""
import itertools, json, math, os, sys
import data as D, night, solve as S
from check import chains

TOL = 0.01      # kWh; the plan files are rounded
EXPENSIVE = lambda t, B: D.PEAK_PRICE[0] <= t * B < D.PEAK_PRICE[1]


def finish(T, C, buses, soc, kwh15):
    """Night energy and highest power of the day in each terminal."""
    kwh, low, n = {"S": 0.0, "P": 0.0}, {"S": 0.0, "P": 0.0}, {"S": 0, "P": 0}
    for c, v in zip(buses, soc):
        k = T[c[-1]]["b"]
        n[k] += 1; kwh[k] += D.BATTERY - v; low[k] += max(0.0, D.HIGH - v)
    top = {k: night.power(n[k], low[k], C["chargers"][k]) for k in "SP"}
    late = any(v == float("inf") for v in top.values())     # the chargers cannot fill every bus before 5:00, with any power
    top = {k: v if v < float("inf") else C["chargers"][k] * D.KW[1] / D.EFF for k, v in top.items()}
    for (k, q), v in kwh15.items():
        top[k] = max(top[k], v / D.EFF * 4)
    return sum(kwh.values()), top, late


def day_plan(plan, buses, rate, blocks, z=None, keep=1.0):
    """z = None: the bus takes all the reserved energy, up to 80 %.
    z = number: the same before 18:00, but in the expensive hours only what it still needs (A26): to arrive with 20 % at every
    trip left, with a margin of z deviations, and to finish with a battery that the night can fill inside the contract."""
    C, T, B = plan["case"], plan["case"]["trips"], plan["case"]["block"]
    price = {True: C["price_peak"], False: C["price_off"]}
    kwh15, energy, low, dead, short, ends = {}, 0.0, 0, 0, 0.0, []
    if z is not None:                       # kWh that each bus may leave for the night
        n = {k: sum(T[c[-1]]["b"] == k for c in buses) for k in "SP"}
        share = {k: keep * night_room(n[k], plan["P"][k], C["chargers"][k]) / max(1, n[k]) for k in "SP"}
    for c in buses:
        soc, seen = D.BATTERY, 0.0
        for h, i in enumerate(c):
            soc -= rate[i] * T[i]["km"]
            seen += rate[i]
            low += soc < D.LOW - TOL
            dead += soc < -1e-6
            short += max(0.0, D.LOW - soc)
            window = blocks.get(i, [])
            need = D.HIGH
            if z is not None and any(EXPENSIVE(t, B) for t, _ in window):
                mean, need, km, var, later = seen / (h + 1), 0.0, 0.0, 0.0, 0.0
                for j in c[h + 1:]:
                    km += T[j]["km"]
                    var += (T[j]["km"] * D.TRIP_VAR) ** 2 / 3
                    dev = math.sqrt(var + (km * D.TRIP_VAR) ** 2 / 3 / (h + 1))       # trips to come + error of the mean
                    need = max(need, D.LOW + mean * km + z * dev - later)
                    later += sum(v for _, v in blocks.get(j, []))
                need = max(need, D.HIGH - share[T[c[-1]]["b"]] + mean * km - later)
            for t, v in window:
                add = max(0.0, min(v, (need if EXPENSIVE(t, B) and need < D.HIGH else D.HIGH) - soc))
                soc += add
                energy += price[EXPENSIVE(t, B)] * add / D.EFF
                q = (T[i]["b"], t * B // 15)
                kwh15[q] = kwh15.get(q, 0) + add
        ends.append(soc)
    fill, top, late = finish(T, C, buses, ends, kwh15)
    return dict(energy=energy + C["price_off"] * fill / D.EFF, low=low, dead=dead, short=short, top=top, late=late, kwh15=kwh15)


def night_room(n, contract, c):
    """kWh below 80 % that the night can fill in a terminal with this contract."""
    a = night.topping(n, c)
    return sum(min((c - k) * D.KW[1], max(0.0, contract * D.EFF - k * D.TOP_KW)) for k in a) * D.NIGHT_BLOCK / 60


def day_rule(C, buses, rate, rule="low", cap=None, limit=0.80, swap=False):
    """No plan. rule: the free charger goes to the first bus in line (fifo) or to the lowest battery (low).
    cap = kW of each terminal, shared by the plugged buses; None = every charger at full power.
    limit = battery at which charging stops in the expensive hours, or "need": only what the bus needs to finish its own trips with
    20 %, with a margin of 3 deviations, as if it could not charge again. swap = plugs may change every 5 minutes."""
    T, B = C["trips"], C["block"]
    price = {True: C["price_peak"], False: C["price_off"]}
    after = {i: j for c in buses for i, j in zip(c, c[1:])}
    bus = {i: b for b, c in enumerate(buses) for i in c}
    left = {i: [T[j]["km"] for j in c[h + 1:]] for c in buses for h, i in enumerate(c)}
    seen, stops = [[] for _ in buses], {}
    soc = [D.BATTERY] * len(buses)
    order = sorted(range(len(T)), key=lambda i: T[i]["arr"])
    kwh15, energy, low, dead, short, p, full = {}, 0.0, 0, 0, 0.0, 0, D.KW[1] * B / 60
    waiting, active = {"S": [], "P": []}, {"S": [], "P": []}
    for t in range(D.DAY[0] // B, 1500 // B):
        while p < len(T) and T[order[p]]["arr"] <= t * B + 1e-9:      # buses that have arrived
            i = order[p]; p += 1
            b = bus[i]
            soc[b] -= rate[i] * T[i]["km"]
            seen[b].append(rate[i])
            if limit == "need":
                dev = math.sqrt(sum((km * D.TRIP_VAR) ** 2 / 3 for km in left[i]) + (sum(left[i]) * D.TRIP_VAR) ** 2 / 3 / len(seen[b]))
                stops[i] = min(D.HIGH, D.LOW + sum(left[i]) * sum(seen[b]) / len(seen[b]) + 3 * dev)
            low += soc[b] < D.LOW - TOL
            dead += soc[b] < -1e-6
            short += max(0.0, D.LOW - soc[b])
            if i in after:
                waiting[T[i]["b"]].append(i)
        stop = lambda i: D.HIGH if not EXPENSIVE(t, B) else stops[i] if limit == "need" else limit * D.BATTERY
        for k in "SP":
            here = lambda i: (t + 1) * B <= T[after[i]]["dep"] + 1e-9
            charge = lambda i: here(i) and soc[bus[i]] < stop(i) - 1e-6
            waiting[k] = [i for i in waiting[k] + active[k] * swap if here(i)]
            active[k] = [] if swap else [i for i in active[k] if charge(i)]
            line = [i for i in waiting[k] if charge(i)]
            if rule == "low":
                line.sort(key=lambda i: soc[bus[i]])
            new = line[:C["chargers"][k] - len(active[k])]
            active[k] += new
            waiting[k] = [i for i in waiting[k] if i not in new]
            room = cap[k] * D.EFF * B / 60 if cap else 1e9
            for i in sorted(active[k], key=lambda i: soc[bus[i]]):
                add = max(0.0, min(full, stop(i) - soc[bus[i]], room))
                room -= add
                soc[bus[i]] += add
                energy += price[EXPENSIVE(t, B)] * add / D.EFF
                kwh15[k, t * B // 15] = kwh15.get((k, t * B // 15), 0) + add
    fill, top, late = finish(T, C, buses, soc, kwh15)
    return dict(energy=energy + C["price_off"] * fill / D.EFF, low=low, dead=dead, short=short, top=top, late=late, kwh15=kwh15)


def line_blocks(T):
    """Trips of each bus without a model: the bus that has waited longest takes the next trip (A25)."""
    free, out = [], []
    for i in sorted(range(len(T)), key=lambda i: T[i]["dep"]):
        ready = [b for b in range(len(out)) if T[out[b][-1]]["b"] == T[i]["a"] and T[out[b][-1]]["arr"] + D.TURN <= T[i]["dep"] + 1e-9]
        if ready:
            out[min(ready, key=lambda b: T[out[b][-1]]["arr"])].append(i)
        else:
            out.append([i])
    return out


def blocks_of(plan):
    out = {}
    for i, t, v in sorted(plan["r"]):
        out.setdefault(i, []).append((t, v))
    return out


def bill(res, P, C):
    """Average over the days. The power bill is monthly (30 days): contract + excess of the worst day. Up to 10 % above the
    contract the excess is paid at the normal price; if it is more, all of it at the price of excess (ANDE tariff 21, 4.3.1)."""
    months = [res[a:a + 30] for a in range(0, max(1, len(res) - 29), 30)]
    excess = 0.0
    for m in months:
        for k in "SP":
            over = max(0.0, max(d["top"][k] for d in m) - P[k])
            excess += over * (C["price_kw"] if over <= D.EXCESS_FREE * P[k] + 1e-9 else D.PRICE_EXCESS) / D.DAYS / len(months)
    n = len(res)
    power, en = sum(P.values()) * C["price_kw"] / D.DAYS, sum(d["energy"] for d in res) / n
    return dict(energy=en, power=power, excess=excess, cost=en + power + excess, days_low=sum(d["low"] > 0 for d in res) / n * 100,
                low=sum(d["low"] for d in res) / n, dead=sum(d["dead"] for d in res), short=sum(d["short"] for d in res) / n,
                nights=sum(d.get("late", False) for d in res), top=max(sum(d["top"].values()) for d in res), kw=sum(P.values()))


def run(plan, days, z=None, keep=1.0):
    buses, blocks = chains(plan), blocks_of(plan)
    return bill([day_plan(plan, buses, r, blocks, z, keep) for r in days], plan["P"], plan["case"])


def run_rule(C, buses, days, P=None, **kw):
    """P = contract. With a cap, the cap is the contract."""
    return bill([day_rule(C, buses, r, **kw) for r in days], P or kw["cap"], C)


def good(r):
    """Same safety for everybody: no empty battery and at most 5 % of the days with a trip below 20 % (A23)."""
    return r["dead"] == 0 and r["nights"] == 0 and r["days_low"] <= 5


def tune(plan, days):
    """z and keep with the lowest cost on the tuning days, among those that are safe enough. Never on the test days.
    If none is safe enough, the cheapest among the safest ones (at most 1 % of the days more than the best)."""
    rows = [(run(plan, days, z, keep), z, keep) for z, keep in itertools.product((1, 2, 3), (0.8, 0.9, 1.0))]
    ok = [v for v in rows if good(v[0])]
    if not ok:
        worst = lambda r: (r["dead"], r["nights"], r["days_low"])
        a = min(worst(v[0]) for v in rows)
        ok = [v for v in rows if worst(v[0])[:2] == a[:2] and v[0]["days_low"] <= a[2] + 1]
    return min(ok, key=lambda v: v[0]["cost"])[1:]


def show(n, r):
    print(f"{n:40}{r['cost']:10.0f}{r['energy']:9.0f}{r['power']:9.0f}{r['excess']:8.0f}{r['kw']:6.0f}{r['days_low']:8.1f}%{r['dead']:6d}{r['nights']:7d}  {r.get('set', '')}", flush=True)


HEAD = f"{'':40}{'cost/day':>10}{'energy':>9}{'power':>9}{'excess':>8}{'kW':>6}{'days<20%':>9}{'empty':>6}{'nights':>7}"
