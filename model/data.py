"""Data and assumptions. Every fixed number is here, with its source or its code (A1..A26, see report)."""
import math, random

# ---------- Published data ----------
KM = {"E1": (18.0, 17.7), "E2": (19.0, 19.2)}  # MOPC tender, 6.1 and 6.2 (to Port, from Port)
PEAK = [(300, 480), (1020, 1200)]      # 5-8 h and 17-20 h, minutes of the day (MOPC, table 3)
DAY = (300, 1320)                      # departures from 5:00, before 22:00 (MOPC, table 3)
BATTERY = 109.0                        # kWh (MOPC, table 1)
CHARGERS = {"S": 6, "P": 2}            # San Lorenzo, Port (MOPC, 7.1.3)
SITE_KW = {"S": 1500.0, "P": 1000.0}   # Vice-Ministry of Transport
EFF = 0.95                             # charger efficiency (MOPC, table 2)
PRICE = {"peak": 331.93, "off": 144.83}  # G/kWh, ANDE tariff 21, category 412 (A18)
PRICE_KW = 41126.0                     # G/kW-month
PRICE_EXCESS = 87533.0                 # G/kW-month when the peak is more than 10 % above the contract (ANDE tariff 21, 4.3.1)
EXCESS_FREE = 0.10                     # up to 10 % above, the excess is paid at the normal price (same article)
PEAK_PRICE = (1080, 1320)              # 18-22 h, ANDE resolution 49888

# ---------- Travel times (A7) ----------
# Car minutes read in Google Maps on 27/12/2026: typical traffic, Wednesday 10/03/2027, between the two terminals,
# E1 by Eusebio Ayala and E2 by Mariscal Lopez. The minutes in between are interpolated.
HOURS = (300, 360, 420, 510, 600, 720, 900, 1020, 1080, 1140, 1230, 1290)      # 5:00 ... 21:30
CAR = {("E1", "S"): (50, 75, 75, 60, 55, 55, 55, 55, 55, 50, 45, 45),          # San Lorenzo to Port
       ("E1", "P"): (45, 50, 55, 50, 55, 55, 60, 70, 70, 55, 45, 45),          # Port to San Lorenzo
       ("E2", "S"): (45, 70, 75, 60, 55, 55, 55, 60, 60, 50, 45, 45),
       ("E2", "P"): (45, 50, 60, 55, 60, 65, 70, 85, 80, 70, 55, 50)}
STOPS = 10                             # A7, minutes added to the car time for the bus stops

# ---------- Assumptions ----------
FLEET = 27                             # A4, buses in service (30 minus 3 spare)
TURN = 5                               # A9, minutes
MAX_WAIT = 180                         # A24
CHARGE_WINDOW = 120                    # A24
SHIFT = 5                              # A3, minutes: E2 leaves 5 minutes after E1
LOW, HIGH = 0.20 * BATTERY, 0.80 * BATTERY   # A12, A14
KW = {1: (HIGH - LOW) * 4 * 2 / 3, 2: (HIGH - LOW) * 4}      # A13: 174.4 and 261.6 kW
MEAN, DAY_VAR, TRIP_VAR = 1.35, 0.20, 0.15   # A10, kWh/km
NIGHT = (1320, 1740)                   # A16, 22:00 (end of the peak price) to 5:00
NIGHT_BLOCK = 20                       # A16, minutes
NIGHT_N = (NIGHT[1] - NIGHT[0]) // NIGHT_BLOCK
TOP_MIN = 40                           # minutes from 80 to 100 % (MOPC, table 1)
TOP_KW = (BATTERY - HIGH) / (TOP_MIN / 60)   # 32.7 kW, average of those 40 minutes
SCENARIOS = 40                         # A22, days used to plan
DAYS = 30                              # A2
PENALTY = 5000.0                       # A20, G per kWh below 20 %
BLOCK = 5                              # A15, minutes
SEED = dict(plan=2026, tune=2027, test=2028)   # three different sets of random days


def is_peak(t):
    return any(a <= t < b for a, b in PEAK)


def departures(peak, rest, start=DAY[0]):
    t, out = start, []                  # the headway is set when a bus leaves
    while t < DAY[1]:
        out.append(t)
        t += peak if is_peak(t) else rest
    return out


def car(line, a, t):
    """Car minutes of a trip that leaves terminal a at minute t."""
    y = CAR[line, a]
    for k in range(len(HOURS) - 1):
        p, q = HOURS[k], HOURS[k + 1]
        if p <= t <= q:
            return y[k] + (y[k + 1] - y[k]) * (t - p) / (q - p)
    return y[-1]


def trips(stops=STOPS, speed=None, e1=(15, 30), e2=(15, 30), shift=SHIFT):
    """List of trips: dict(line, dep, arr, a, b, km). S = San Lorenzo, P = Port. shift = minutes between E1 and E2.
    speed = (peak, rest) in km/h replaces the times of Google Maps."""
    out = []
    for line, freq in (("E1", e1), ("E2", e2)):
        start = DAY[0] + (shift if line == "E2" else 0)
        for t in departures(*freq, start):
            for a, b, km in (("S", "P", KM[line][0]), ("P", "S", KM[line][1])):
                minutes = 60 * km / (speed[0] if is_peak(t) else speed[1]) if speed else car(line, a, t) + stops
                out.append(dict(line=line, dep=t, arr=t + minutes, a=a, b=b, km=km))
    out.sort(key=lambda k: (k["dep"], k["line"], k["a"]))
    return out


def arcs(T, max_wait=MAX_WAIT, turn=TURN):
    """Pairs (i, j): the bus that did trip i can do trip j next."""
    return [(i, j) for i, p in enumerate(T) for j, q in enumerate(T)
            if p["b"] == q["a"] and turn - 1e-9 <= q["dep"] - p["arr"] <= max_wait + 1e-9]


def scenarios(T, n, seed, mean=MEAN, day=DAY_VAR, trip=TRIP_VAR):
    """n days; each day is a list with the kWh/km of every trip (A10)."""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        d = rng.uniform(-day, day)
        out.append([mean + d + rng.uniform(-trip, trip) for _ in T])
    return out


def margin(mean=MEAN, day=DAY_VAR, trip=TRIP_VAR):
    """kWh/km exceeded only 5 % of the times (chance constraint, A23)."""
    return mean + day + trip - math.sqrt(0.05 * 2 * (2 * day) * (2 * trip))
