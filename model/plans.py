"""Builds the three plans, adjusts their safety on 200 tuning days and tests them on 1,000 other days.
average  : every trip uses the average consumption
margin r : every trip uses r kWh/km. 1.59 is exceeded by 5 % of the trips (chance constraint); higher values are also tried
scenario : 40 random days at the same time (two stages), with the trips of the margin plan and a reserve of k kWh above 20 %
Usage: python plans.py average | margin 1.59 1.62 1.65 | scenario 0 2.5 5 | choose | full [seconds]"""
import json, sys
import data as D, solve as S
from check import check
from simulate import HEAD, good, run, show, tune

W = lambda n: json.load(open(f"{S.WORK}/{n}.json"))          # a plan
R = lambda n: json.load(open(f"{S.OUT}/{n}.json"))           # a table of results


def one_rate(C, rate, name, seconds=60, threads=3):
    """Trips and charging together, with one consumption value. The start is a plan with as few buses as possible."""
    use = [[rate] * len(C["trips"])]
    a = S.solve(C, use, name + "_start", goal="Buses", gap=0, seconds=seconds, threads=threads)
    return S.solve(C, use, name, start=a, seconds=seconds, threads=threads)


def scenario_plan(C, base, name, n=D.SCENARIOS, seed=D.SEED["plan"], rate=(D.MEAN, D.DAY_VAR, D.TRIP_VAR), seconds=90, threads=3):
    """Two-stage plan. It keeps the trips of the plan `base`; the scenarios decide charging, chargers and contract."""
    return S.solve(C, D.scenarios(C["trips"], n, seed, *rate), name, soft=True, fix=base, start=base, seconds=seconds, threads=threads)


def evaluate(p, label, rate=(D.MEAN, D.DAY_VAR, D.TRIP_VAR), extra=None):
    """Checker, tuning days (choose z and keep) and test days."""
    bad, _ = check(p)
    T = p["case"]["trips"]
    days, test = D.scenarios(T, 200, D.SEED["tune"], *rate), D.scenarios(T, 1000, D.SEED["test"], *rate)
    z, keep = tune(p, days)
    t = run(p, days, z, keep)
    r = dict(run(p, test, z, keep), set=[z, keep], check=bad[:3] or "OK", safe=good(t), tuning_cost=t["cost"], tuning_low=t["days_low"], buses=len(p["first"]),
             P=p["P"], plan_cost=p["obj"], bound=p["bound"], seconds=p["seconds"], status=p["status"], **(extra or {}))
    show(f"{label} buses {r['buses']} check {r['check']} safe {r['safe']}", r)
    return r


def best(rows):
    """Cheapest on the tuning days among the safe ones. The test days are never used to choose."""
    return min(rows, key=lambda r: (not r["safe"], r["tuning_cost"] if r["safe"] else r["tuning_low"]))


if __name__ == "__main__":
    kind, C = sys.argv[1], S.make_case()
    print(HEAD)
    if kind == "average":
        r = evaluate(one_rate(C, D.MEAN, "average"), "average", extra=dict(plan="average"))
        json.dump(r, open(S.OUT + "/plan_average.json", "w"), indent=1)
    elif kind == "margin":
        for v in sys.argv[2:]:
            r = evaluate(one_rate(C, D.margin() if v == "1.59" else float(v), "margin_" + v), "margin " + v, extra=dict(plan="margin_" + v, rate=float(v)))
            json.dump(r, open(f"{S.OUT}/plan_margin_{v}.json", "w"), indent=1)
    elif kind == "scenario":
        base = W(best([R("plan_margin_" + v) for v in ("1.59", "1.62", "1.65")])["plan"])
        for v in sys.argv[2:]:
            p = scenario_plan(S.make_case(reserve=float(v)), base, "scenario_" + v)
            r = evaluate(p, "scenario, reserve " + v, extra=dict(plan="scenario_" + v, reserve=float(v)))
            json.dump(r, open(f"{S.OUT}/plan_scenario_{v}.json", "w"), indent=1)
    elif kind == "choose":
        for k, vs in (("margin", ("1.59", "1.62", "1.65")), ("scenario", ("0", "2.5", "5"))):
            r = best([R(f"plan_{k}_{v}") for v in vs])
            json.dump(r, open(f"{S.OUT}/plan_{k}.json", "w"), indent=1)
            show("chosen: " + r["plan"], r)
    else:                                                    # trips and charging free at the same time, to measure what is lost by fixing the trips
        C, base = S.make_case(reserve=R("plan_scenario")["reserve"]), W(R("plan_margin")["plan"])      # 20 days: with 40 it does not fit in 8 GB
        p0 = scenario_plan(C, base, "full_start", n=20)
        p = S.solve(C, p0["scen"], "full", soft=True, start=p0, seconds=int(sys.argv[2]), gap=1e-4, threads=4, extra="method=2")
        r = evaluate(p, "full", extra=dict(plan="full", start_cost=p0["obj"], start_bound=p0["bound"]))
        json.dump(r, open(S.OUT + "/plan_full.json", "w"), indent=1)
