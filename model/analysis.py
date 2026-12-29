"""How much depends on luck, and what information is worth.
draw s   : the scenario plan made again with other 40 random days (seed s), tested on the same 1,000 days
months   : difference between methods month by month (33 months of 30 test days), with its 95 % interval
value k n: RP (two-stage), WS (each day planned knowing its consumption) and EEV (the average and margin plans kept as they are) on the
           40 planning days, same trips, no extra reserve. part k of n solves its share of the days
solvers p: the same problem in Gurobi and CPLEX (p = average, margin or scenario)
Usage: python analysis.py draw 1 | months | value rp | value ws k n | value join | solvers average"""
import json, statistics as st, sys
import data as D, solve as S
from check import chains, check
from plans import R, W, evaluate, scenario_plan
from simulate import HEAD, bill, blocks_of, day_plan, day_rule, line_blocks

save = lambda x, n: json.dump(x, open(f"{S.OUT}/{n}.json", "w"), indent=1)
kind = sys.argv[1]
margin, scen = W(R("plan_margin")["plan"]), W(R("plan_scenario")["plan"])

if kind == "draw":
    s = int(sys.argv[2]); print(HEAD)
    C = S.make_case(reserve=R("plan_scenario")["reserve"])
    r = evaluate(scenario_plan(C, margin, f"draw_{s}", seed=s, seconds=60), f"draw {s}", extra=dict(seed=s))
    save(r, f"draw_{s}")
elif kind == "months":
    T = scen["case"]["trips"]; days = D.scenarios(T, 990, D.SEED["test"])
    cost, months = {}, range(0, 990, 30)
    for n, p in (("margin", margin), ("scenario", scen)):
        z, keep = R("plan_" + n)["set"]; b, w = chains(p), blocks_of(p)
        res = [day_plan(p, b, r, w, z, keep) for r in days]
        cost[n] = [bill(res[a:a + 30], p["P"], p["case"])["cost"] for a in months]
    rule = R("rule_cap"); C = scen["case"]; b = line_blocks(T); s, q, l = rule["set"]
    res = [day_rule(C, b, r, cap={"S": s, "P": q}, limit=l) for r in days]
    cost["rule"] = [bill(res[a:a + 30], {"S": s, "P": q}, C)["cost"] for a in months]
    out = {}
    for a, b in (("rule", "scenario"), ("rule", "margin"), ("scenario", "margin")):
        d = [x - y for x, y in zip(cost[a], cost[b])]
        out[f"{a} - {b}"] = dict(mean=st.mean(d), half=2.037 * st.stdev(d) / len(d) ** 0.5, positive=sum(v > 0 for v in d), months=len(d))
        print(a, "-", b, out[f"{a} - {b}"])
    save(out, "months")
elif kind == "value" and sys.argv[2] != "join":
    C = S.make_case(); days = D.scenarios(C["trips"], D.SCENARIOS, D.SEED["plan"]); out = {}
    if sys.argv[2] == "rp":
        rp = S.solve(C, days, "value_rp", soft=True, fix=margin, start=margin, seconds=60, threads=3)
        out = dict(RP=rp["obj"], RP_bound=rp["bound"])
        for n, p in (("average", W("average")), ("margin", margin)):
            for free in (False, True):
                try:
                    out[f"EEV_{n}" + "_free" * free] = S.solve(C, days, "value_eev", soft=True, freeze=p, free_contract=free, seconds=30, threads=3)["obj"]
                except RuntimeError:
                    out[f"EEV_{n}" + "_free" * free] = None          # the plan cannot be followed on some of the days
        json.dump(out, open(S.WORK + "/value_rp_part.json", "w"))
    else:
        k, n = map(int, sys.argv[3:5])
        out = {i: S.solve(C, [days[i]], f"value_ws{k}", soft=True, fix=margin, start=margin, seconds=15, threads=2)["obj"] for i in range(k, len(days), n)}
        json.dump(out, open(f"{S.WORK}/value_ws_part{k}.json", "w"))
    print(out)
elif kind == "value":
    import glob
    out = json.load(open(S.WORK + "/value_rp_part.json")); ws = {}
    for f in glob.glob(S.WORK + "/value_ws_part*.json"):
        ws.update(json.load(open(f)))
    assert len(ws) == D.SCENARIOS
    out["WS"] = sum(ws.values()) / len(ws); out["EVPI"] = out["RP"] - out["WS"]
    save(out, "value"); print(out)
else:
    n = sys.argv[2]; old = scen if n == "scenario" else W("average" if n == "average" else R("plan_margin")["plan"]); rows = []
    start = margin if n == "scenario" else W(old["name"] + "_start")
    for solver in ("gurobi", "cplex"):
        p = S.solve(old["case"], old["scen"], f"solver_{n}_{solver}", soft=old["soft"], fix=start if n == "scenario" else None, start=start, seconds=40, threads=4, solver=solver)
        rows.append(dict(problem=n, solver=solver, status=p["status"], cost=p["obj"], bound=p["bound"], seconds=p["seconds"], check=not check(p)[0])); print(rows[-1], flush=True)
    save(rows, "solvers_" + n)
