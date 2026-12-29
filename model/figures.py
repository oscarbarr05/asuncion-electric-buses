"""Figures of the report, data for the charts of the slides, and the three timetables for the operator. Everything comes from ../results.
Usage: python figures.py"""
import csv, json, os
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import data as D, solve as S
from check import chains, night_plan
from plans import R, W
from simulate import blocks_of, day_plan, day_rule, line_blocks

E1, E2, CHARGE, GREY, INK, SOFT, GRID = "#00734F", "#EC5FA0", "#D98E04", "#9AA5A0", "#16231E", "#55635D", "#DDE3E0"
NAME = {"S": "San Lorenzo", "P": "Port of Asunción"}
plt.rcParams.update({"font.family": "Calibri", "font.size": 11, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT,
                     "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False, "axes.titlelocation": "left", "axes.titlesize": 12,
                     "axes.titleweight": "bold", "figure.dpi": 220, "savefig.bbox": "tight", "axes.axisbelow": True})
FIG = os.path.join(os.path.dirname(S.OUT), "figures"); os.makedirs(FIG, exist_ok=True)
hour = lambda t: f"{int(t // 60 % 24)}:{int(t % 60):02d}"
SLIDES = {}


def save(fig, name):
    for ext in ("png", "svg"):
        fig.savefig(f"{FIG}/{name}.{ext}")
    plt.close(fig)


def hours(ax, a, b, step=120):
    ax.set_xticks(range(a, b + 1, step)); ax.set_xticklabels([hour(t) for t in range(a, b + 1, step)]); ax.set_xlim(a, b)


def ordered(plan):
    """Buses numbered by terminal and first departure: the same number in every figure and table."""
    T = plan["case"]["trips"]
    return sorted(chains(plan), key=lambda c: (T[c[0]]["a"], T[c[0]]["dep"]))


def power_day(plan):
    """Average power of every 15 minutes on one average day (1.35 kWh/km in every trip)."""
    C = plan["case"]; T = C["trips"]; rate = [D.MEAN] * len(T)
    ours = day_plan(plan, chains(plan), rate, blocks_of(plan), *R("plan_scenario")["set"])["kwh15"]
    free = day_rule(C, line_blocks(T), rate, "fifo")["kwh15"]
    x = list(range(300, 1380, 15))
    kw = lambda k15, k: [round(k15.get((k, t // 15), 0) / D.EFF * 4, 1) for t in x]
    SLIDES["power"] = dict(hour=[hour(t) for t in x], **{f"{n}_{k}": kw(v, k) for n, v in (("ours", ours), ("free", free)) for k in "SP"}, P=plan["P"])
    fig, axes = plt.subplots(2, 1, figsize=(7, 4.9), sharex=True, sharey=True)
    for ax, k in zip(axes, "SP"):
        ax.axvspan(*D.PEAK_PRICE, color=GRID, alpha=0.6, zorder=0, lw=0)
        ax.step(x, kw(free, k), where="post", color=GREY, lw=2, label="Uncontrolled charging")
        ax.step(x, kw(ours, k), where="post", color=E1, lw=2, label="Scenario plan")
        ax.axhline(plan["P"][k], color=INK, lw=1, ls=(0, (6, 4)))
        ax.text(1388, plan["P"][k], f"contract\n{plan['P'][k]:.0f} kW", va="center", fontsize=9.5, color=INK)
        ax.set_title(NAME[k]); ax.set_ylabel("kW from the grid"); ax.grid(axis="y", color=GRID, lw=0.8); ax.set_ylim(0); hours(ax, 300, 1380)
    axes[0].text(1086, ax.get_ylim()[1] * 0.93, "expensive hours", fontsize=9.5, color=SOFT)
    axes[0].legend(frameon=False, loc="upper right", ncol=2, bbox_to_anchor=(1, 1.24), fontsize=10)
    fig.tight_layout(); save(fig, "power_by_hour")


def gantt(plan, name="one_day_27_buses", size=(7, 5.6), font=None):
    T, B, buses, use = plan["case"]["trips"], plan["case"]["block"], ordered(plan), {}
    for i, t, v in plan["r"]:
        if v > 0.05: use.setdefault(i, []).append(t)
    with plt.rc_context({"font.family": font or "Calibri", "svg.fonttype": "path"}):
        fig, ax = plt.subplots(figsize=size)
        for b, c in enumerate(buses):
            for i in c:
                ax.barh(b, T[i]["arr"] - T[i]["dep"] - 2, left=T[i]["dep"], height=0.64, color=E1 if T[i]["line"] == "E1" else E2)
                if i in use:
                    ax.barh(b, (max(use[i]) + 1 - min(use[i])) * B, left=min(use[i]) * B, height=0.64, color=CHARGE)
        ax.axvspan(*D.PEAK_PRICE, color=GRID, alpha=0.7, zorder=0, lw=0); ax.text(D.PEAK_PRICE[0] + 6, -1.1, "expensive hours", fontsize=9.5, color=SOFT, va="center")
        ax.set_yticks(range(len(buses))); ax.set_yticklabels(range(1, len(buses) + 1), fontsize=8); ax.set_ylim(len(buses) - 0.4, -1.8); ax.set_ylabel("Bus")
        hours(ax, 300, 1410); ax.tick_params(length=0)
        ax.legend(handles=[Patch(color=E1, label="Trip on E1"), Patch(color=E2, label="Trip on E2"), Patch(color=CHARGE, label="Charging window")],
                  frameon=False, ncol=3, loc="upper left", bbox_to_anchor=(0, 1.08), fontsize=10)
        save(fig, name)


def costs():
    rows = [("Uncontrolled charging", R("rule_nocap")), ("Average plan (fails)", R("plan_average")), ("Best simple rule with cap", R("rule_cap")),
            ("Margin plan", R("plan_margin")), ("Scenario plan", R("plan_scenario"))]
    fig, ax = plt.subplots(figsize=(7, 2.9))
    for y, (n, r) in enumerate(rows):
        a, b, c = r["energy"] / 1e6, r["power"] / 1e6, r["excess"] / 1e6
        ax.barh(y, a, height=0.56, color=E1, ec="white"); ax.barh(y, b, left=a, height=0.56, color=CHARGE, ec="white"); ax.barh(y, c, left=a + b, height=0.56, color=E2, ec="white")
        ax.text(a + b + c + 0.02, y, f"{a + b + c:.3f}", va="center", fontsize=11)
    ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in rows], color=INK); ax.invert_yaxis(); ax.tick_params(length=0)
    ax.set_xlabel("Million guaraníes per day, average of 1,000 test days"); ax.set_xlim(0, 2.12); ax.grid(axis="x", color=GRID, lw=0.8); ax.spines["left"].set_visible(False)
    ax.legend(handles=[Patch(color=E1, label="Energy"), Patch(color=CHARGE, label="Contracted power"), Patch(color=E2, label="Excess over the contract")],
              frameon=False, ncol=3, loc="upper left", bbox_to_anchor=(-0.02, 1.2), fontsize=10)
    save(fig, "cost_per_day")


LABEL = {"base": "Base case", "stops_5": "Stops add 5 min, not 10", "stops_15": "Stops add 15 min", "speed_15_20": "15 and 20 km/h, no Maps", "use_120": "Average use 1.20 kWh/km",
         "use_150": "Average use 1.50 kWh/km", "use_day": "Use varies more by day", "turn_10": "10 min between trips", "together": "E1 and E2 leave together", "e2_less": "E2 every 20 and 40 min",
         "port_3": "3 chargers at the Port", "sl_5": "5 chargers at San Lorenzo", "fleet_25": "25 buses", "fleet_26": "26 buses", "flat_price": "Same price all day", "no_power_price": "No charge for power",
         "tariff_832": "Government tariff (832)", "penalty_1000": "Penalty 1,000", "penalty_25000": "Penalty 25,000"}


def cases():
    out = {n: json.load(open(f"{S.OUT}/case_{n}.json")) for n in LABEL if n != "base" and os.path.exists(f"{S.OUT}/case_{n}.json")}
    out["base"] = dict(margin=R("plan_margin"), scenario=R("plan_scenario"), rule=R("rule_cap"), trips=184, km=3399.4, fleet_no_battery=25)
    for n, c in out.items():                                 # margin after giving it a second chance (experiments.py retune)
        f = f"{S.OUT}/margin_again_{n}.json"
        c["again"] = json.load(open(f))[-1] if os.path.exists(f) else c["margin"]
    return out


def safety():
    rows = [(LABEL[n], c["margin"]["days_low"], c["scenario"]["days_low"], c["again"]["days_low"]) for n, c in cases().items() if not n.startswith("penalty")]
    rows.sort(key=lambda r: r[1])
    SLIDES["safety"] = rows
    fig, ax = plt.subplots(figsize=(7, 4.7))
    for y, (n, m, s, a) in enumerate(rows):
        if a != m:
            ax.scatter(a, y, s=46, color="white", ec=E2, lw=1.6, zorder=4, marker="D")
        ax.plot([m, s], [y, y], color=GRID, lw=2.5, zorder=1)
        ax.scatter(m, y, s=62, color=E2, ec="white", zorder=3, marker="D"); ax.scatter(s, y, s=74, color=E1, ec="white", zorder=3)
    ax.axvline(5, color=INK, lw=1, ls=(0, (6, 4))); ax.text(5.08, -1.05, "limit: 5%", fontsize=10)
    ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in rows], color=INK); ax.set_ylim(-1.5, len(rows) - 0.4); ax.set_xlim(-0.2, 11.2); ax.tick_params(length=0)
    ax.set_xlabel("Test days with at least one trip that arrives below 20 % battery (%)"); ax.grid(axis="x", color=GRID, lw=0.8); ax.spines["left"].set_visible(False)
    ax.scatter([], [], s=62, color=E2, marker="D", label="Margin plan"); ax.scatter([], [], s=46, color="white", ec=E2, lw=1.6, marker="D", label="Margin raised for the case"); ax.scatter([], [], s=74, color=E1, label="Scenario plan")
    ax.legend(frameon=False, ncol=3, loc="upper left", bbox_to_anchor=(-0.02, 1.1), fontsize=10); save(fig, "safety_by_case")


def battery(plan):
    """Battery of the bus with most kilometres, in 200 test days."""
    T, B = plan["case"]["trips"], plan["case"]["block"]
    c = max(chains(plan), key=lambda c: sum(T[i]["km"] for i in c))
    blocks = blocks_of(plan); lines = []
    for rate in D.scenarios(T, 200, D.SEED["test"]):
        soc, x, y = D.BATTERY, [T[c[0]]["dep"]], [100.0]
        for i in c:
            x.append(T[i]["dep"]); y.append(100 * soc / D.BATTERY)
            soc -= rate[i] * T[i]["km"]; x.append(T[i]["arr"]); y.append(100 * soc / D.BATTERY)
            for t, v in blocks.get(i, []):
                soc += max(0.0, min(v, D.HIGH - soc)); x.append((t + 1) * B); y.append(100 * soc / D.BATTERY)
        lines.append((x, y))
    x = lines[0][0]
    ys = [sorted(l[1][k] for l in lines) for k in range(len(x))]
    SLIDES["battery"] = dict(x=x, low=[v[0] for v in ys], mid=[v[100] for v in ys], high=[v[-1] for v in ys], km=sum(T[i]["km"] for i in c), trips=len(c),
                             moves=[(T[i]["dep"], T[i]["arr"], T[i]["line"]) for i in c])
    fig, ax = plt.subplots(figsize=(7, 3))
    ax.fill_between(x, [v[0] for v in ys], [v[-1] for v in ys], color=E1, alpha=0.2, lw=0, label="Lowest to highest of 200 days")
    ax.plot(x, [v[100] for v in ys], color=E1, lw=2, label="Median day")
    ax.axhline(20, color=INK, lw=1, ls=(0, (6, 4))); ax.text(max(x) + 12, 20, "20% limit", va="center", fontsize=9.5)
    ax.set_ylim(0, 105); ax.set_ylabel("Battery (%)"); hours(ax, 300, 1380); ax.set_xlim(300, max(x) + 5); ax.grid(axis="y", color=GRID, lw=0.8)
    ax.legend(frameon=False, ncol=2, loc="upper left", bbox_to_anchor=(0, 1.2), fontsize=10); save(fig, "battery_of_one_bus")


def timetable(plan):
    """One row per charge: what the driver and the person in the terminal have to do."""
    T, B, buses, got = plan["case"]["trips"], plan["case"]["block"], ordered(plan), {}
    of = {i: (n, c) for n, c in enumerate(buses, 1) for i in c}
    mode = {(i, t): m for i, t, m in plan["u"]}
    for i, t, v in plan["r"]:
        if v > 0.05: got.setdefault(i, []).append((t, v))
    rows = []
    for i, w in got.items():
        n, c = of[i]; j = c[c.index(i) + 1]
        rows.append([NAME[T[i]["b"]], hour(min(w)[0] * B), hour((max(w)[0] + 1) * B), n, mode[i, w[0][0]], round(max(v for _, v in w) * 60 / B / D.EFF),
                     round(sum(v for _, v in w), 1), hour(T[j]["dep"]), T[j]["line"], min(w)[0]])
    rows.sort(key=lambda r: (r[0], r[-1]))
    number = {c[0]: n for n, c in enumerate(buses, 1)}
    night, spare = [], {}
    for k, (late, log) in night_plan(plan).items():
        who = [number[c[0]] for c in chains(plan) if T[c[-1]]["b"] == k]; spare[k] = -late
        night += [[NAME[k], p + 1, who[b], hour(a), hour(m), hour(e)] for b, p, a, m, e in sorted(log, key=lambda v: (v[1], v[2]))]
    for f, head, body in (("charging_timetable", ["terminal", "from", "to", "bus", "chargers", "power limit kW", "energy reserved kWh", "next trip", "next line"], [r[:-1] for r in rows]),
                          ("bus_trips", ["bus", "trips (departure, line, from)", "km"], [[n, "; ".join(f"{hour(T[i]['dep'])} {T[i]['line']} {T[i]['a']}" for i in c), round(sum(T[i]["km"] for i in c), 1)] for n, c in enumerate(buses, 1)]),
                          ("night_timetable", ["terminal", "charger", "bus", "plug in", "80 %", "100 %, unplug"], night)):
        with open(f"{S.OUT}/{f}.csv", "w", newline="", encoding="utf-8-sig") as g:
            w = csv.writer(g); w.writerow(head); w.writerows(body)
    km = [sum(T[i]["km"] for i in c) for c in buses]
    peak = sum(any(D.PEAK_PRICE[0] <= t * B < D.PEAK_PRICE[1] for t, _ in w) for w in got.values())
    facts = dict(charges=len(rows), two_chargers=sum(r[4] == 2 for r in rows), max_kw=max(r[5] for r in rows), in_expensive_hours=peak, km_min=min(km), km_max=max(km), spare_minutes=spare,
                 start={k: sum(T[c[0]]["a"] == k for c in buses) for k in "SP"}, change_line=sum(len({T[i]["line"] for i in c}) > 1 for c in buses), by_terminal={k: sum(r[0] == NAME[k] for r in rows) for k in "SP"})
    json.dump(facts, open(S.OUT + "/facts.json", "w"), indent=1); print(facts)


if __name__ == "__main__":
    plan = W(R("plan_scenario")["plan"])
    power_day(plan); gantt(plan); gantt(plan, "slide_one_day", (11.6, 4.9), "Bahnschrift"); costs(); safety(); battery(plan); timetable(plan)
    json.dump(SLIDES, open(S.OUT + "/slides_data.json", "w"))
