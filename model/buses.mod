# Trips and charging together. One scenario = plan B. Many scenarios = two-stage plan (chapter 7).
set TRIPS;
set ARCS within {TRIPS, TRIPS};
set TERMS;
set SLOTS dimen 2;                       # (i,t): the bus that finished trip i may charge in block t
param nS; set SCEN = 1..nS;
param prob {SCEN};
param from {TRIPS} symbolic in TERMS;
param to   {TRIPS} symbolic in TERMS;
param dep {TRIPS};                       # minutes
param use {TRIPS, SCEN};                 # kWh of each trip
param block;                             # minutes
param B; param LOW; param HIGH;          # battery, 20 %, 80 %
param kw {1..2};                         # kW to the battery with 1 or 2 chargers
param chargers {TERMS}; param site {TERMS};
param top_min; param top_kw;             # last 20 %: minutes and kW
param eff;
param nN; param nb;                      # night: number of blocks and minutes of each one
set NIGHT = 1..nN;
param price_kw; param price_peak; param price_off;
param penalty; param soft;               # soft = 1: going below 20 % is allowed and paid
param pk0; param pk1;                    # peak price hours
param fleet_max;
set BANDS = {"peak", "off"};
set BL = setof {(i,t) in SLOTS} t;
set QUARTERS = setof {t in BL} (t*block) div 15;

# First stage: decided before the day
var x {ARCS} binary;                     # same bus does j right after i
var first {TRIPS} >= 0, <= 1;
var last  {TRIPS} >= 0, <= 1;
var u {SLOTS, 1..2} binary;              # charging with m chargers
var go {SLOTS, 1..2} >= 0, <= 1;         # charging starts in this block
var r {SLOTS} >= 0;                      # kWh reserved in the block
var P {k in TERMS} >= 0, <= site[k];     # contracted kW
var a {k in TERMS, NIGHT} integer >= 0, <= chargers[k];   # night: chargers doing the last 20 %
# Second stage: one copy per scenario
var w {TERMS, NIGHT, SCEN} >= 0;         # night: kWh charged below 80 %
var f {ARCS, SCEN} >= 0;                 # battery carried from trip i to trip j
var g {TRIPS, SCEN} >= 0;                # battery at the end of the day
var y {TRIPS, SCEN} >= 0;                # battery when trip i arrives
var e {TRIPS, BANDS, SCEN} >= 0;         # kWh charged after trip i
var d {TRIPS, SCEN} >= 0;                # kWh below 20 %

var PowerCost = sum {k in TERMS} P[k]*price_kw;
var EnergyCost {s in SCEN} = ( sum {i in TRIPS} (price_peak*e[i,"peak",s] + price_off*e[i,"off",s])
                             + price_off * sum {i in TRIPS} (B*last[i] - g[i,s]) ) / eff;
var Short {s in SCEN} = sum {i in TRIPS} d[i,s];

minimize Buses: sum {j in TRIPS} first[j];
minimize Cost: PowerCost + sum {s in SCEN} prob[s]*(EnergyCost[s] + penalty*Short[s]);   # G per day

s.t. Before {j in TRIPS}: sum {(i,j) in ARCS} x[i,j] + first[j] = 1;
s.t. After  {i in TRIPS}: sum {(i,j) in ARCS} x[i,j] + last[i]  = 1;
s.t. Return {k in TERMS}: sum {j in TRIPS: from[j]=k} first[j] = sum {i in TRIPS: to[i]=k} last[i];
s.t. FleetMax: sum {j in TRIPS} first[j] <= fleet_max;
# Night (A16): every bus needs top_min minutes of charger for the last 20 %, at top_kw. The other chargers fill buses up to 80 %.
# Nobody changes plugs inside a block, and the contracted power is respected in every block.
s.t. NightTop   {k in TERMS}: nb*sum {t in NIGHT} a[k,t] >= top_min*sum {i in TRIPS: to[i]=k} last[i];
s.t. NightFirst {k in TERMS}: a[k,1] = 0;                          # the first buses have to reach 80 % before
s.t. NightOrder {k in TERMS, t in NIGHT: t < nN}: a[k,t] <= a[k,t+1];
s.t. NightNeed  {k in TERMS, s in SCEN}: sum {t in NIGHT} w[k,t,s] >= sum {i in TRIPS: to[i]=k} (HIGH*last[i] - g[i,s]);
s.t. NightRate  {k in TERMS, t in NIGHT, s in SCEN}: w[k,t,s] <= kw[1]*nb/60*(chargers[k] - a[k,t]);
s.t. NightPower {k in TERMS, t in NIGHT, s in SCEN}: (w[k,t,s]*60/nb + top_kw*a[k,t])/eff <= P[k];

s.t. Arrive {j in TRIPS, s in SCEN}: y[j,s] = sum {(i,j) in ARCS} f[i,j,s] + B*first[j] - use[j,s];
s.t. Leave  {i in TRIPS, s in SCEN}: sum {(i,j) in ARCS} f[i,j,s] + g[i,s] = y[i,s] + sum {b in BANDS} e[i,b,s];
s.t. Carry  {(i,j) in ARCS, s in SCEN}: f[i,j,s] <= max(HIGH, B - use[i,s])*x[i,j];
s.t. End    {i in TRIPS, s in SCEN}: g[i,s] <= (B - use[i,s])*last[i];
s.t. Min20  {i in TRIPS, s in SCEN}: y[i,s] + d[i,s] >= LOW;
s.t. Hard {i in TRIPS, s in SCEN: soft = 0}: d[i,s] = 0;

s.t. Wait {(i,t) in SLOTS}: sum {m in 1..2} u[i,t,m] <= sum {(i,j) in ARCS: dep[j] >= (t+1)*block} x[i,j];
s.t. Start {(i,t) in SLOTS, m in 1..2}: go[i,t,m] >= u[i,t,m] - (if (i,t-1) in SLOTS then u[i,t-1,m] else 0);
s.t. Once {i in TRIPS}: sum {(i,t) in SLOTS, m in 1..2} go[i,t,m] <= 1;
s.t. Rate {(i,t) in SLOTS}: r[i,t] <= sum {m in 1..2} kw[m]*block/60*u[i,t,m];
s.t. Band {i in TRIPS, b in BANDS, s in SCEN}:
     e[i,b,s] <= sum {(i,t) in SLOTS: (if t*block >= pk0 and t*block < pk1 then "peak" else "off") = b} r[i,t];
# Only the first trip of a bus can arrive above 80 % (it starts full). In that case it cannot charge, and it loses nothing.
s.t. Until80 {i in TRIPS, s in SCEN}: y[i,s] + sum {b in BANDS} e[i,b,s]
     <= HIGH + max(0, B - use[i,s] - HIGH)*first[i];

s.t. Plugs {k in TERMS, t in BL}: sum {(i,t) in SLOTS, m in 1..2: to[i]=k} m*u[i,t,m] <= chargers[k];
s.t. Peak15 {k in TERMS, q in QUARTERS}: sum {(i,t) in SLOTS: to[i]=k and (t*block) div 15 = q} r[i,t]/eff*4 <= P[k];
