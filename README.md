# Trips, charging and contracted power for Asunción's electric buses

Operations Research II term project, Group 1, NTUST, Fall 2026. The report, submitted with the course, explains the model (Section 4), the data (Section 5) and the results (Section 7). This repository has the same files as its folder `3 Model and data`, without the solver logs.

If you only want to look at the data and the results, open `Input data and results.xlsx`. Nothing has to be installed.

## Folders

| Folder | Content |
|---|---|
| `model` | AMPL models (`buses.mod`, `fleet.mod`) and Python scripts |
| `results` | One JSON file for each plan and case, and three CSV timetables for the operator |
| `results/work` | The complete plans: trips, charging windows and contract |
| `figures` | Figures of the report |

## How to run it

You need AMPL with Gurobi (full license: the model is larger than the limits of the free version), CPLEX for the minimum fleet and the comparison of solvers, and Python 3.10 or later with `numpy`, `scipy` and `matplotlib`. `ampl` must be in the PATH, or the variable `AMPL_DIR` must give its folder. Run from the folder `model`, in this order:

```
python plans.py average
python plans.py margin 1.59 1.62 1.65
python plans.py scenario 0 2.5 5
python plans.py choose
python rules.py nocap
python rules.py cap few need         (one of the 12 versions; the first lines of rules.py list them)
python rules.py choose
python experiments.py stops_15     (one case; without a name it lists them all)
python experiments.py retune port_3 (raises the margin where the first one was not safe)
python analysis.py months
python analysis.py draw 1
python plans.py full 1500
python figures.py
python tests.py
```

A plan takes less than one minute on a laptop. The cases can be run one by one.

## Files

| File | What it does |
|---|---|
| `data.py` | Data and assumptions, each one with its source or its code (A1 to A26, Appendix A of the report). Creates the random days |
| `solve.py` | Writes the AMPL data, runs the solver, saves the plan |
| `plans.py` | Average, margin and scenario plans |
| `rules.py` | Uncontrolled charging and the simple rules with a power cap |
| `simulate.py`, `night.py` | Simulate random days and nights |
| `check.py` | Recomputes a plan without the solver |
| `tests.py` | Small cases solved by trying everything, plans broken on purpose, tariff |
| `experiments.py`, `analysis.py` | Cases, other random days, value of information, Gurobi against CPLEX |
| `figures.py` | Figures and timetables |

Random seeds: 2026 to plan, 2027 to tune, 2028 to test. Money is in guaraníes (G).
