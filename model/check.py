"""Checks a plan without the solver: it follows every bus through the day and recomputes everything."""
import json, sys
import data as D
import night

TOL = 1e-3


def chains(plan):
    nxt = {}
    for i, j in plan["x"]:
        if i in nxt:
            raise ValueError(f"trip {i} is followed by two trips")
        nxt[i] = j
    out = []
    for i in plan["first"]:
        c = [i]
        while c[-1] in nxt:
            c.append(nxt[c[-1]])
        out.append(c)
    return out


def check(plan):
    """Returns (list of errors, cost per day in G)."""
    C, bad = plan["case"], []
    T, B = C["trips"], C["block"]
    try:
        buses = chains(plan)
    except ValueError as err:
        return [str(err)], None
    done = sorted(i for c in buses for i in c)
    if done != list(range(len(T))):
        bad.append("some trip is missing or repeated")
    if len(buses) > C["fleet"]:
        bad.append(f"{len(buses)} buses, only {C['fleet']} allowed")
    for k in "SP":
        a, b = sum(T[c[0]]["a"] == k for c in buses), sum(T[c[-1]]["b"] == k for c in buses)
        if a != b:
            bad.append(f"terminal {k} starts with {a} buses and ends with {b}")
    after = {}
    for c in buses:
        for i, j in zip(c, c[1:]):
            w = T[j]["dep"] - T[i]["arr"]
            if T[i]["b"] != T[j]["a"] or w < D.TURN - TOL or w > D.MAX_WAIT + TOL:
                bad.append(f"trip {j} cannot follow {i}")
            after[i] = T[j]["dep"]
    # Chargers: windows, plugs and power
    mode = {(i, t): m for i, t, m in plan["u"]}
    room, plugs, kwh = {}, {}, {}
    for (i, t), m in mode.items():
        if t * B < T[i]["arr"] - TOL or (t + 1) * B > after.get(i, -1) + TOL or (t + 1) * B > T[i]["arr"] + D.CHARGE_WINDOW + TOL:
            bad.append(f"trip {i} charges at {t*B} while the bus is not there")
        plugs[T[i]["b"], t] = plugs.get((T[i]["b"], t), 0) + m
    for (k, t), m in plugs.items():
        if m > C["chargers"][k]:
            bad.append(f"{m} chargers used in {k} at minute {t*B}")
    for i in {i for i, _ in mode}:
        ts = sorted(t for a, t in mode if a == i)
        if ts != list(range(ts[0], ts[-1] + 1)) or len({mode[i, t] for t in ts}) > 1:
            bad.append(f"charge after trip {i} is cut or changes chargers")
    for i, t, v in plan["r"]:
        if v > D.KW.get(mode.get((i, t)), 0) * B / 60 + TOL:
            bad.append(f"trip {i}, block {t}: more power than the charger has")
        band = "peak" if D.PEAK_PRICE[0] <= t * B < D.PEAK_PRICE[1] else "off"
        room[i, band] = room.get((i, band), 0) + v
        q = (T[i]["b"], t * B // 15)
        kwh[q] = kwh.get(q, 0) + v
    for (k, q), v in kwh.items():
        if v / D.EFF * 4 > plan["P"][k] + TOL * 10:
            bad.append(f"{k} at {q*15} min needs {v/D.EFF*4:.1f} kW, contract {plan['P'][k]:.1f}")
    # Battery, scenario by scenario
    price = {"peak": C["price_peak"], "off": C["price_off"]}
    e = {(i, b, s): v for i, b, s, v in plan["e"]}
    cost = 0.0
    for s, rate in enumerate(plan["scen"], 1):
        fill, day = {"S": 0.0, "P": 0.0}, 0.0
        parked = {"S": [], "P": []}             # (arrival, battery) of the buses at the end of the day
        for c in buses:
            soc = D.BATTERY
            for i in c:
                soc -= rate[i] * T[i]["km"]
                if soc < -TOL:
                    bad.append(f"scenario {s}: empty battery in trip {i}")
                if soc < C.get("low", D.LOW) - TOL:
                    if not plan["soft"]:
                        bad.append(f"scenario {s}: {soc:.2f} kWh after trip {i}")
                    day += C["penalty"] * (C.get("low", D.LOW) - soc)
                add = 0.0
                for b in ("peak", "off"):
                    v = e.get((i, b, s), 0.0)
                    if v > room.get((i, b), 0) + TOL:
                        bad.append(f"scenario {s}: trip {i} takes more than reserved")
                    add += v
                    day += price[b] * v / D.EFF
                if add > TOL and soc + add > D.HIGH + TOL:
                    bad.append(f"scenario {s}: above 80 % after trip {i}")
                soc += add
            fill[T[c[-1]]["b"]] += D.BATTERY - soc
            parked[T[c[-1]]["b"]].append((T[c[-1]]["arr"], soc))
        for k in "SP":
            need = night.power(len(parked[k]), sum(D.HIGH - v for _, v in parked[k]), C["chargers"][k])
            if need > plan["P"][k] + 0.05:
                bad.append(f"scenario {s}: the night in {k} needs {need:.1f} kW, contract {plan['P'][k]:.1f}")
            day += price["off"] * fill[k] / D.EFF
        cost += day / len(plan["scen"])
    cost += sum(plan["P"].values()) * C["price_kw"] / D.DAYS
    if not bad:
        for k, (late, _) in night_plan(plan).items():
            if late > 0:
                bad.append(f"night in {k}: a bus is ready {late:.0f} minutes late")
    return bad, cost


def night_plan(plan, s=None):
    """Worst scenario (or scenario s) of each terminal: buses charged one after the other. {terminal: (minutes late, plan)}"""
    C, T, out = plan["case"], plan["case"]["trips"], {}
    kwh = {}
    for i, b, q, v in plan["e"]:
        kwh[i, q] = kwh.get((i, q), 0) + v
    for q, rate in enumerate(plan["scen"], 1):
        if s and q != s:
            continue
        parked = {"S": [], "P": []}
        for c in chains(plan):
            parked[T[c[-1]]["b"]].append((T[c[-1]]["arr"], D.BATTERY - sum(rate[i] * T[i]["km"] - kwh.get((i, q), 0) for i in c)))
        for k in "SP":
            leave = [T[c[0]]["dep"] for c in chains(plan) if T[c[0]]["a"] == k]
            late, log = night.schedule(parked[k], leave, C["chargers"][k], plan["P"][k])
            if k not in out or late > out[k][0]:
                out[k] = (late, log)
    return out


if __name__ == "__main__":
    for f in sys.argv[1:]:
        p = json.load(open(f))
        bad, cost = check(p)
        print(p["name"], "OK" if not bad else bad[:5], "buses", len(p["first"]), "cost", cost, "solver", p["obj"],
              "| night, minutes to spare", {k: -round(v[0]) for k, v in night_plan(p).items()})
