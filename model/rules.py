"""Simple rules without a model (A25), with the same care as our plans: caps and limits are chosen on the 200 tuning days.
The bus that has waited longest takes the next trip.
nocap : first in line, every charger at full power; it contracts the highest power of the planning days
cap   : power cap per terminal, lowest battery first. Limit in the expensive hours: 60, 70, 80 % or only what the bus needs
fleet : few = as few buses as the rule needs; a number = 27 buses, that many start in San Lorenzo
Usage: python rules.py nocap | cap fleet limit | choose"""
import json, sys
import data as D, solve as S
from simulate import HEAD, day_rule, good, line_blocks, run_rule, show

FLEETS, LIMITS = ("few", "13", "14"), ("0.6", "0.7", "0.8", "need")


def fleet27(T, ns, n=D.FLEET):
    out, pos, arr = [[] for _ in range(n)], ["S"] * ns + ["P"] * (n - ns), [-1e6 + b for b in range(n)]
    for i in sorted(range(len(T)), key=lambda i: T[i]["dep"]):
        ok = [b for b in range(n) if pos[b] == T[i]["a"] and arr[b] + D.TURN <= T[i]["dep"] + 1e-9]
        if not ok:
            return None
        b = min(ok, key=lambda b: arr[b])
        out[b].append(i); pos[b] = T[i]["b"]; arr[b] = T[i]["arr"]
    return [c for c in out if c]


def tune_cap(C, buses, days, limits):
    test = lambda n, s, p, lim: run_rule(C, buses, days[:n], cap={"S": s, "P": p}, limit=lim)
    key = lambda r: (not good(r), r["cost"] if good(r) else r["days_low"])
    best = None
    for n, grid in ((12, [(s, p, l) for s in range(120, 281, 20) for p in range(80, 281, 20) for l in limits]), (100, None)):
        if grid is None:
            s, p, l = best
            grid = [(s + a, p + b, l) for a in (-10, 0, 10, 20) for b in (-10, 0, 10, 20)]
        best = min(grid, key=lambda g: key(test(n, *g)))
    return best


def cap_rule(C, buses, limits=("need",), rate=(D.MEAN, D.DAY_VAR, D.TRIP_VAR)):
    T = C["trips"]
    days = D.scenarios(T, 200, D.SEED["tune"], *rate)
    s, p, l = tune_cap(C, buses, days, limits)
    kw = dict(cap={"S": s, "P": p}, limit=l)
    t = run_rule(C, buses, days, **kw)
    return dict(run_rule(C, buses, D.scenarios(T, 1000, D.SEED["test"], *rate), **kw), set=[s, p, l], buses=len(buses), P=kw["cap"],
                safe=good(t), tuning_cost=t["cost"], tuning_low=t["days_low"])


def no_cap(C, buses, rate=(D.MEAN, D.DAY_VAR, D.TRIP_VAR)):
    T = C["trips"]
    res = [day_rule(C, buses, r, "fifo") for r in D.scenarios(T, D.SCENARIOS, D.SEED["plan"], *rate)]
    P = {k: max(d["top"][k] for d in res) for k in "SP"}
    return dict(run_rule(C, buses, D.scenarios(T, 1000, D.SEED["test"], *rate), P, rule="fifo"), P=P, buses=len(buses))


if __name__ == "__main__":
    C = S.make_case(); T = C["trips"]
    print(HEAD)
    if sys.argv[1] == "nocap":
        r = no_cap(C, line_blocks(T))
        show("no cap", r); json.dump(r, open(S.OUT + "/rule_nocap.json", "w"), indent=1)
    elif sys.argv[1] == "cap":
        fleet, limit = sys.argv[2:4]
        buses = line_blocks(T) if fleet == "few" else fleet27(T, int(fleet))
        if buses is None:
            print(fleet, "the rule cannot cover every trip"); sys.exit()
        r = dict(cap_rule(C, buses, [limit if limit == "need" else float(limit)]), fleet=fleet)
        show(f"cap {fleet} {limit} buses {r['buses']} safe {r['safe']}", r)
        json.dump(r, open(f"{S.WORK}/rule_{fleet}_{limit}.json", "w"), indent=1)
    else:
        import os
        rows = [json.load(open(f)) for f in (f"{S.WORK}/rule_{a}_{b}.json" for a in FLEETS for b in LIMITS) if os.path.exists(f)]
        r = min(rows, key=lambda r: (not r["safe"], r["tuning_cost"] if r["safe"] else r["tuning_low"]))
        show(f"best of {len(rows)}: buses {r['buses']}", r); json.dump(r, open(S.OUT + "/rule_cap.json", "w"), indent=1)
