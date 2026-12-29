"""One assumption changes at a time. For each case: minimum fleet without batteries, margin plan, scenario plan and best simple rule,
all tested on the same 1,000 days. The reserve of the scenario plan goes up until the plan is safe (A23).
retune: the margin plan gets the same chance. Where 1.59 is not safe on the tuning days, the margin goes up by 0.03 and 0.06 kWh/km.
Usage: python experiments.py case case ...   (no case = list of cases) | retune case case ..."""
import json, sys
import data as D, solve as S
from plans import evaluate, one_rate, scenario_plan
from rules import cap_rule
from simulate import HEAD, line_blocks, show

TURN = D.TURN
USE = (D.MEAN, D.DAY_VAR, D.TRIP_VAR)
CASES = {
    "base": ({}, {}, USE),
    "stops_5": (dict(stops=5), {}, USE), "stops_15": (dict(stops=15), {}, USE), "speed_15_20": (dict(speed=(15, 20)), {}, USE),
    "use_120": ({}, {}, (1.20, 0.20, 0.15)), "use_150": ({}, {}, (1.50, 0.20, 0.15)), "use_day": ({}, {}, (1.35, 0.30, 0.05)),
    "turn_10": ({}, dict(turn=10), USE), "together": (dict(shift=0), {}, USE), "e2_less": (dict(e2=(20, 40)), {}, USE),
    "port_3": ({}, dict(chargers={"S": 6, "P": 3}), USE), "sl_5": ({}, dict(chargers={"S": 5, "P": 2}), USE),
    "fleet_25": ({}, dict(fleet=25), USE), "fleet_26": ({}, dict(fleet=26), USE),
    "flat_price": ({}, dict(price_peak=D.PRICE["off"]), USE), "no_power_price": ({}, dict(price_kw=1e-3), USE),
    "tariff_832": ({}, dict(price_kw=21686.0, price_peak=276.61, price_off=193.10), USE),      # government tariff, medium voltage
    "penalty_1000": ({}, dict(penalty=1000.0), USE), "penalty_25000": ({}, dict(penalty=25000.0), USE),
}


def one(name):
    trips, case, use = CASES[name]
    T = D.trips(**trips)
    C = S.make_case(trips=T, **case)
    out = dict(case=name, trips=len(T), km=sum(t["km"] for t in T), fleet_no_battery=S.min_fleet(C, "x_" + name + "_net"))
    if out["fleet_no_battery"] > C["fleet"]:
        print(name, "needs", out["fleet_no_battery"], "buses"); return out
    rate = D.margin(*use)
    b = one_rate(C, rate, "x_" + name + "_margin", seconds=30)
    out["margin"] = evaluate(b, name + " | margin", use)
    for reserve in (5.0, 9.0, 13.0):
        p = scenario_plan(S.make_case(trips=T, reserve=reserve, **case), b, "x_" + name + "_scenario", rate=use, seconds=30)
        out["scenario"] = evaluate(p, name + f" | scenario, reserve {reserve}", use, dict(reserve=reserve))
        if out["scenario"]["safe"]:
            break
    limits = ("need", 0.8) if name == "flat_price" else ("need",)
    if D.TURN == C.get("turn", D.TURN):
        out["rule"] = cap_rule(C, line_blocks(T), limits, use)
        show(name + f" | rule, buses {out['rule']['buses']} safe {out['rule']['safe']}", out["rule"])
    return out


def retune(name):
    trips, case, use = CASES[name]
    C, rows = S.make_case(trips=D.trips(**trips), **case), []
    for more in (0.03, 0.06):
        rate = D.margin(*use) + more
        rows.append(evaluate(one_rate(C, rate, f"x_{name}_margin_{more}", seconds=30), f"{name} | margin {rate:.2f}", use, dict(rate=rate)))
        if rows[-1]["safe"]:
            break
    return rows


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(*CASES); sys.exit()
    print(HEAD)
    again = sys.argv[1] == "retune"
    for n in sys.argv[2 if again else 1:]:
        D.TURN = CASES[n][1].get("turn", TURN)               # the rule and the checker also wait longer
        json.dump(retune(n) if again else one(n), open(f"{S.OUT}/{'margin_again' if again else 'case'}_{n}.json", "w"), indent=1)
