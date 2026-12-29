"""Tests. Run: python tests.py            (or one of them: python tests.py night)"""
import copy, itertools, json, sys
import numpy as np
from scipy.optimize import linprog
import data as D, night, solve as S
from check import check, night_plan


def small(block=15):
    """Six trips, two or three buses, crossing the 18:00 price change. Long trips, so the bus needs to charge."""
    T = [dict(line="t", dep=d, arr=d + 60, a=a, b=b, km=k) for d, a, b, k in
         [(960, "S", "P", 38), (960, "P", "S", 36), (1065, "P", "S", 37), (1065, "S", "P", 35), (1170, "S", "P", 30), (1170, "P", "S", 34)]]
    return S.make_case(trips=T, block=block, fleet=2, chargers={"S": 1, "P": 1})


def short_first(block=15):
    """The first trips are very short: the bus arrives above 80 %, cannot charge there and must not lose energy (risk 1)."""
    T = [dict(line="t", dep=d, arr=d + 30, a=a, b=b, km=k) for d, a, b, k in
         [(960, "S", "P", 6), (960, "P", "S", 7), (1035, "P", "S", 40), (1035, "S", "P", 41), (1140, "S", "P", 30), (1140, "P", "S", 32)]]
    return S.make_case(trips=T, block=block, fleet=2, chargers={"S": 1, "P": 1})


def brute(C, rates):
    """Tries every way of joining the trips and every charging window. The rest is an LP: energy reserved, energy taken in each
    scenario, night and contract. rates = kWh/km of each scenario (the same for all the trips)."""
    T, B, best = C["trips"], C["block"], 1e18
    n = len(T)
    prev = [[None] + [i for i, k in C["arcs"] if k == j] for j in range(n)]
    slots = {}
    for i, t in C["slots"]:
        slots.setdefault(i, []).append(t)
    for choice in itertools.product(*prev):
        used = [i for i in choice if i is not None]
        if len(set(used)) < len(used) or sum(c is None for c in choice) > C["fleet"]:
            continue
        nxt = {i: j for j, i in enumerate(choice) if i is not None}
        buses = []
        for j in range(n):
            if choice[j] is None:
                c = [j]
                while c[-1] in nxt:
                    c.append(nxt[c[-1]])
                buses.append(c)
        if any(sum(T[c[0]]["a"] == k for c in buses) != sum(T[c[-1]]["b"] == k for c in buses) for k in "SP"):
            continue
        opts = []
        for i in nxt:
            ts = [t for t in slots.get(i, []) if (t + 1) * B <= T[nxt[i]]["dep"]]
            opts.append([(i, 0, ())] + [(i, m, tuple(ts[a:b])) for m in (1, 2) if m <= C["chargers"][T[i]["b"]]
                                        for a in range(len(ts)) for b in range(a + 1, len(ts) + 1)])
        for win in itertools.product(*opts):
            plugs = {}
            for i, m, ts in win:
                for t in ts:
                    plugs[T[i]["b"], t] = plugs.get((T[i]["b"], t), 0) + m
            if any(v > C["chargers"][k[0]] for k, v in plugs.items()):
                continue
            var = [(i, t, m) for i, m, ts in win for t in ts]
            nr, ns, nn = len(var), len(rates), D.NIGHT_N
            band = lambda t: D.PEAK_PRICE[0] <= t * B < D.PEAK_PRICE[1]
            take = sorted({(i, band(t)) for i, t, _ in var})                 # what the bus takes, by price
            E = lambda s, z: nr + s * (len(take) + 2 * nn) + z               # columns: r, then (e, night S, night P) per scenario, then P
            Q = lambda s, k, t: E(s, len(take)) + (k == "P") * nn + t
            size = E(ns, 0) + 2
            price = lambda b: C["price_peak"] if b else C["price_off"]
            cost = np.zeros(size); cost[-2:] = C["price_kw"] / D.DAYS
            A, b, up = [], [], [None] * size
            for z, (_, _, m) in enumerate(var):
                up[z] = D.KW[m] * B / 60
            fixed = 0.0
            for s, rate in enumerate(rates):
                fixed += sum(rate * t["km"] for t in T) * C["price_off"] / D.EFF / ns
                for z, (i, h) in enumerate(take):
                    cost[E(s, z)] = (price(h) - C["price_off"]) / D.EFF / ns
                    row = np.zeros(size); row[E(s, z)] = 1
                    row[[y for y, v in enumerate(var) if v[0] == i and band(v[1]) == h]] = -1
                    A.append(row); b.append(0)                               # not more than reserved
                need = {"S": np.zeros(size), "P": np.zeros(size)}; have = {"S": 0.0, "P": 0.0}; many = {"S": 0, "P": 0}
                for c in buses:
                    soc, row = D.BATTERY, np.zeros(size)
                    for i in c:
                        soc -= rate * T[i]["km"]
                        A.append(-row.copy()); b.append(soc - D.LOW)         # at least 20 % on arrival
                        mine = [E(s, z) for z, v in enumerate(take) if v[0] == i]
                        if mine:
                            row[mine] = 1
                            A.append(row.copy()); b.append(max(D.HIGH, soc if i == c[0] else 0) - soc)
                    k = T[c[-1]]["b"]
                    need[k] -= row; have[k] += D.HIGH - soc; many[k] += 1
                for y, k in enumerate("SP"):
                    top = night.topping(many[k], C["chargers"][k])
                    row = need[k].copy()
                    for t in range(nn):
                        row[Q(s, k, t)] = -1
                        up[Q(s, k, t)] = (C["chargers"][k] - top[t]) * D.KW[1] * D.NIGHT_BLOCK / 60
                        p = np.zeros(size); p[Q(s, k, t)] = 60 / D.NIGHT_BLOCK / D.EFF; p[size - 2 + y] = -1
                        A.append(p); b.append(-top[t] * D.TOP_KW / D.EFF)
                    A.append(row); b.append(-have[k])
            for y, k in enumerate("SP"):
                for h in {t * B // 15 for i, t, _ in var if T[i]["b"] == k}:
                    row = np.zeros(size); row[size - 2 + y] = -1
                    for z, (i, t, _) in enumerate(var):
                        if T[i]["b"] == k and t * B // 15 == h:
                            row[z] = 4 / D.EFF
                    A.append(row); b.append(0)
            res = linprog(cost, np.array(A), np.array(b), bounds=[(0, u) for u in up])
            if res.success:
                best = min(best, res.fun + fixed)
    return best


def test_small():
    """The solver, the checker and trying everything have to give the same cost."""
    for name, C, rates in (("small", small(), [1.35]), ("small", small(), [1.59]), ("two scenarios", small(), [1.25, 1.55]), ("above 80 %", short_first(), [1.35])):
        p = S.solve(C, [[r] * 6 for r in rates], "test_small", gap=0, seconds=60)
        bad, cost = check(p)
        bad = [x for x in bad if "late" not in x]                            # one charger per terminal: the exact hour is not tested here
        b = brute(C, rates)
        print(f"{name} {rates}: solver {p['obj']:.2f}, checker {cost:.2f}, everything tried {b:.2f}, buses {len(p['first'])}")
        assert not bad and abs(p["obj"] - b) < 1 and abs(cost - b) < 1


def test_price():
    """A charge that crosses 18:00 pays two prices (risk 3): moving 1 kWh across the hour changes the cost by the difference."""
    for n in ("average", "margin_1.59", "margin_1.62", "test_small"):
        p = json.load(open(f"{S.WORK}/{n}.json"))
        both = {i for i, b, s, v in p["e"] if b == "peak" and v > 1} & {i for i, b, s, v in p["e"] if b == "off" and v > 1}
        if both and len(p["scen"]) == 1:
            break
    q, i = copy.deepcopy(p), sorted(both)[0]
    for row in q["e"]:
        if row[0] == i:
            row[3] += 1 if row[1] == "peak" else -1
    q["r"] = [[a, t, v + 1] if a == i else [a, t, v] for a, t, v in q["r"]]
    a, b = check(p)[1], check(q)[1]
    print(f"charge after trip {i} crosses 18:00: +{b - a:.2f} G, expected {(D.PRICE['peak'] - D.PRICE['off']) / D.EFF:.2f}")
    assert abs(b - a - (D.PRICE["peak"] - D.PRICE["off"]) / D.EFF) < 0.01


def test_night():
    """The night can fix the contract (risk 4). The formula is enough in practice: buses plugged one after the other are ready."""
    for n in ("average", "margin_1.59", "scenario_5"):
        p = json.load(open(f"{S.WORK}/{n}.json"))
        late = {k: round(v[0]) for k, v in night_plan(p).items()}
        q = copy.deepcopy(p); q["P"]["P"] *= 0.97
        print(f"{n}: contract {p['P']}, minutes to spare {({k: -v for k, v in late.items()})}, 3 % less power is", "rejected" if check(q)[0] else "ACCEPTED")
        assert max(late.values()) <= 0 and check(q)[0]


def test_empty():
    """A bus without battery has to be seen, not hidden in the cost (risk 5)."""
    from simulate import run
    p = json.load(open(S.WORK + "/average.json"))
    r = run(p, [[1.7] * len(p["case"]["trips"])])
    q = copy.deepcopy(p); q["scen"] = [[1.7] * len(p["case"]["trips"])]
    print("day of 1.7 kWh/km with the average plan:", r["dead"], "trips without battery;", sum("empty" in x for x in check(q)[0]), "seen by the checker")
    assert r["dead"] > 0 and any("empty" in x for x in check(q)[0])


def test_excess():
    """Up to 10 % over the contract at the normal price, more than that all of it at the price of excess (ANDE 4.3.1)."""
    from simulate import bill
    day = lambda kw: [dict(energy=0, low=0, dead=0, short=0, top={"S": kw, "P": 0})] * 30
    C = dict(price_kw=D.PRICE_KW)
    a, b = (bill(day(kw), {"S": 100.0, "P": 100.0}, C)["excess"] * D.DAYS for kw in (109, 120))
    print(f"9 kW over 100: {a:.0f} G a month; 20 kW over: {b:.0f}")
    assert abs(a - 9 * D.PRICE_KW) < 1 and abs(b - 20 * D.PRICE_EXCESS) < 1


def test_broken():
    """A plan broken on purpose has to fail."""
    p = json.load(open(S.WORK + "/average.json"))
    assert check(p)[0] == []
    def broken(f):
        q = copy.deepcopy(p); f(q); return check(q)[0]
    assert broken(lambda q: q["x"].pop())
    assert broken(lambda q: q["first"].pop())
    assert broken(lambda q: q["e"].pop(max(range(len(q["e"])), key=lambda k: q["e"][k][3])))
    assert broken(lambda q: q["case"].update(chargers={"S": 0, "P": 2}))
    assert broken(lambda q: q["P"].update(S=q["P"]["S"] * 0.9))
    def share(q):                                                            # two buses in the same block with one charger (risk 2)
        q["case"]["chargers"] = {"S": 1, "P": 1}
    assert any("chargers used" in x for x in broken(share))
    print("broken plans: all caught")


if __name__ == "__main__":
    for t in sys.argv[1:] or ("small", "price", "night", "empty", "excess", "broken"):
        globals()["test_" + t]()
