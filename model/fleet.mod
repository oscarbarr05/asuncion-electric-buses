# Minimum fleet as a network flow (chapter 10). Batteries are not considered here.
set TRIPS;
set ARCS within {TRIPS, TRIPS};
set TERMS;
param from {TRIPS} symbolic in TERMS;
param to   {TRIPS} symbolic in TERMS;

var x {ARCS} >= 0;        # 1 if the same bus does j right after i
var first {TRIPS} >= 0;   # 1 if the trip is the first of a bus
var last  {TRIPS} >= 0;   # 1 if the trip is the last of a bus

minimize Fleet: sum {j in TRIPS} first[j];
s.t. Before {j in TRIPS}: sum {(i,j) in ARCS} x[i,j] + first[j] = 1;
s.t. After  {i in TRIPS}: sum {(i,j) in ARCS} x[i,j] + last[i]  = 1;
s.t. Return {k in TERMS}: sum {j in TRIPS: from[j]=k} first[j] = sum {i in TRIPS: to[i]=k} last[i];
