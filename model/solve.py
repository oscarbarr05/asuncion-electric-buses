"""Writes the AMPL data, runs the solver and saves the plan as JSON."""
import json, os, re, subprocess, sys, time
import data as D

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "results")          # tables with the results
WORK = os.path.join(OUT, "work")                                # data, run files, logs and plans of every solve
os.makedirs(WORK, exist_ok=True)
DIR = os.environ.get("AMPL_DIR", os.path.expanduser("~/AMPL")).replace("\\", "/")     # folder with ampl, gurobi and cplex; if it does not exist, the PATH is used
DIR = DIR.rstrip("/") + "/" if os.path.isdir(DIR) else ""
AMPL = DIR + "ampl"
OPTIONS = {
    "gurobi": "outlev=1 timelimit={time} mipgap={gap} threads={threads} nodefilestart=0.5 mipstart=1 {extra}",
    "cplex": "outlev=1 timelimit={time} mipgap={gap} threads={threads}",
}


def make_case(trips=None, chargers=None, price_peak=None, price_off=None, price_kw=None, fleet=D.FLEET, penalty=D.PENALTY,
              block=D.BLOCK, max_wait=D.MAX_WAIT, reserve=0.0, turn=D.TURN):
    """reserve = kWh above 20 % that the plan keeps (A23)."""
    T = trips or D.trips()
    A = D.arcs(T, max_wait, turn)
    longest = {}
    for i, j in A:
        longest[i] = max(longest.get(i, 0), T[j]["dep"])
    slots = []
    for i, end in longest.items():
        t = -int(-(T[i]["arr"] - 1e-9) // block)                # first whole block after arrival
        while (t + 1) * block <= min(end, T[i]["arr"] + D.CHARGE_WINDOW) + 1e-9:
            slots.append((i, t))
            t += 1
    return dict(trips=T, arcs=A, slots=slots, block=block, low=D.LOW + reserve, fleet=fleet, penalty=penalty,
                chargers=chargers or D.CHARGERS, price_kw=D.PRICE_KW if price_kw is None else price_kw,
                price_peak=D.PRICE["peak"] if price_peak is None else price_peak, price_off=D.PRICE["off"] if price_off is None else price_off)


def write_dat(path, C, scen, soft):
    T = C["trips"]
    n = range(len(T))
    p = ["data;", "set TERMS := S P;", "set TRIPS := " + " ".join(map(str, n)) + ";",
         "set ARCS := " + " ".join(f"({i},{j})" for i, j in C["arcs"]) + ";",
         "set SLOTS := " + " ".join(f"({i},{t})" for i, t in C["slots"]) + ";",
         f"param nS := {len(scen)};",
         "param prob := " + " ".join(f"{s+1} {1/len(scen):.12g}" for s in range(len(scen))) + ";",
         "param: from to dep := " + "\n".join(f"{i} {T[i]['a']} {T[i]['b']} {T[i]['dep']}" for i in n) + ";",
         "param use := " + "\n".join(f"[{i},{s+1}] {scen[s][i]*T[i]['km']:.6f}" for s in range(len(scen)) for i in n) + ";",
         f"param block := {C['block']}; param B := {D.BATTERY}; param LOW := {C.get('low', D.LOW)}; param HIGH := {D.HIGH};",
         f"param kw := 1 {D.KW[1]} 2 {D.KW[2]};",
         "param: chargers site := " + " ".join(f"{k} {C['chargers'][k]} {D.SITE_KW[k]}" for k in "SP") + f"; param top_min := {D.TOP_MIN};",
         f"param top_kw := {D.TOP_KW}; param nN := {D.NIGHT_N}; param nb := {D.NIGHT_BLOCK};",
         f"param eff := {D.EFF}; param price_kw := {C['price_kw']/D.DAYS};",
         f"param price_peak := {C['price_peak']}; param price_off := {C['price_off']};",
         f"param penalty := {C['penalty']}; param soft := {int(soft)}; param fleet_max := {C['fleet']};",
         f"param pk0 := {D.PEAK_PRICE[0]}; param pk1 := {D.PEAK_PRICE[1]};"]
    open(path, "w").write("\n".join(p) + "\n")


def run_ampl(text, name):
    path = os.path.join(WORK, name + ".run")
    open(path, "w").write(text)
    with open(os.path.join(WORK, name + ".log"), "w") as log:
        subprocess.run([AMPL, name + ".run"], cwd=WORK, stdout=log, stderr=subprocess.STDOUT)
    return open(os.path.join(WORK, name + ".log"), errors="replace").read()


def min_fleet(C, name="fleet"):
    T = C["trips"]
    dat = ["data;", "set TERMS := S P;", "set TRIPS := " + " ".join(map(str, range(len(T)))) + ";",
           "set ARCS := " + " ".join(f"({i},{j})" for i, j in C["arcs"]) + ";",
           "param: from to := " + "\n".join(f"{i} {t['a']} {t['b']}" for i, t in enumerate(T)) + ";"]
    open(os.path.join(WORK, name + ".dat"), "w").write("\n".join(dat) + "\n")
    log = run_ampl(f"model '../../model/fleet.mod';\ndata {name}.dat;\n"
                   "option solver '" + DIR + "cplex';\nsolve;\nprintf \"FLEET %g\\n\", Fleet;\n", name)
    return round(float(re.search(r"FLEET (\S+)", log).group(1)))


def solve(C, scen, name, goal="Cost", soft=False, fix=None, freeze=None, free_contract=False, start=None, seconds=7200, gap=0.001,
          solver="gurobi", threads=10, extra=""):
    """goal = Buses or Cost. fix = plan whose trips are kept.
    freeze = plan whose trips, windows, reserved power and contract are all kept. start = plan used as starting point."""
    write_dat(os.path.join(WORK, name + ".dat"), C, scen, soft)
    r = ["model '../../model/buses.mod';", f"data {name}.dat;", f"option solver '{DIR}{solver}';",
         f"option {solver}_options '{OPTIONS[solver].format(time=seconds, gap=gap, threads=threads, extra=extra)}';",
         ]
    base = fix or freeze or start
    if base:
        r += [f"let x[{i},{j}] := 1;" for i, j in base["x"]]
        r += [f"let first[{i}] := 1;" for i in base["first"]] + [f"let last[{i}] := 1;" for i in base["last"]]
    if start:
        r += [f"let u[{i},{t},{m}] := 1;" for i, t, m in start["u"]]
        r += [f"let a['{k}',{t}] := {v};" for k, t, v in start.get("a", [])]
    if fix:
        r += ["fix x; fix first; fix last;"]
    if freeze:
        r += [f"let u[{i},{t},{m}] := 1;" for i, t, m in freeze["u"]] + [f"let r[{i},{t}] := {v};" for i, t, v in freeze["r"]]
        r += [f"let P['{k}'] := {v + 0.01};" for k, v in freeze["P"].items()] + ["fix x; fix first; fix last; fix u; fix r;" + ("" if free_contract else " fix P;")]
    r += [f"objective {goal};", "solve;",
          'printf "STATUS %s\\n", solve_result; printf "OBJ %.6f\\n", ' + goal + ";",
          'printf "PCOST %.6f\\n", PowerCost; printf "ECOST %.6f\\n", sum {s in SCEN} prob[s]*EnergyCost[s];',
          'printf "SHORT %.6f\\n", sum {s in SCEN} prob[s]*Short[s];',
          "printf {(i,j) in ARCS: x[i,j] > 0.5} \"X %d %d\\n\", i, j;",
          "printf {i in TRIPS: first[i] > 0.5} \"F %d\\n\", i;",
          "printf {i in TRIPS: last[i] > 0.5} \"L %d\\n\", i;",
          "printf {(i,t) in SLOTS, m in 1..2: u[i,t,m] > 0.5} \"U %d %d %d\\n\", i, t, m;",
          "printf {(i,t) in SLOTS: r[i,t] > 1e-6} \"R %d %d %.6f\\n\", i, t, r[i,t];",
          "printf {k in TERMS} \"P %s %.6f\\n\", k, P[k];",
          "printf {k in TERMS, t in NIGHT: a[k,t] > 0.5} \"A %s %d %.0f\\n\", k, t, a[k,t];",
          "printf {i in TRIPS, b in BANDS, s in SCEN: e[i,b,s] > 1e-6} \"E %d %s %d %.6f\\n\", i, b, s, e[i,b,s];",
          "printf {i in TRIPS, s in SCEN: d[i,s] > 1e-6} \"D %d %d %.6f\\n\", i, s, d[i,s];"]
    t0 = time.time()
    log = run_ampl("\n".join(r) + "\n", name)
    get = lambda k: [l.split()[1:] for l in log.splitlines() if l.startswith(k + " ")]
    if not get("STATUS") or get("STATUS")[0][0] not in ("solved", "limit") or not get("F"):
        raise RuntimeError(f"{name}: no plan, see {name}.log\n" + log[-1500:])
    bound = re.findall(r"best bound ([\d.e+-]+)", log) or re.findall(r"Current MIP best bound =\s+([\d.e+-]+)", log)
    plan = dict(name=name, status=get("STATUS")[0][0], obj=float(get("OBJ")[0][0]), goal=goal, seconds=round(time.time() - t0, 1),
                bound=float(bound[-1]) if bound else None, power_cost=float(get("PCOST")[0][0]), energy_cost=float(get("ECOST")[0][0]),
                short=float(get("SHORT")[0][0]), x=[[int(a), int(b)] for a, b in get("X")], first=[int(a[0]) for a in get("F")],
                last=[int(a[0]) for a in get("L")], u=[list(map(int, a)) for a in get("U")],
                r=[[int(a), int(b), float(c)] for a, b, c in get("R")], P={a: float(b) for a, b in get("P")},
                a=[[k, int(t), int(v)] for k, t, v in get("A")],
                e=[[int(a), b, int(s), float(v)] for a, b, s, v in get("E")], d=[[int(a), int(b), float(c)] for a, b, c in get("D")],
                case=C, scen=scen, soft=soft)
    json.dump(plan, open(os.path.join(WORK, name + ".json"), "w"))
    return plan
