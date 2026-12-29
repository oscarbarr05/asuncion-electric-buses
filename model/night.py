"""The night (A16), without the solver. power = the formula of the model. schedule = one bus after the other, minute by minute."""
import functools
import data as D


@functools.lru_cache(None)
def topping(n, c):
    """Chargers doing the last 20 % in each block, spread evenly and never in the first block. None if there is no time."""
    need, blocks = -(-n * D.TOP_MIN // D.NIGHT_BLOCK), D.NIGHT_N - 1
    base, extra = divmod(need, blocks)
    a = [0] + [base] * (blocks - extra) + [base + 1] * extra
    return a if max(a) <= c else None


def power(n, kwh, c):
    """Smallest contract (kW) that fills n buses. kwh = energy they need to reach 80 %, all together."""
    a = topping(n, c)
    if a is None:
        return float("inf")
    fill = lambda p: sum(min((c - k) * D.KW[1], p * D.EFF - k * D.TOP_KW) for k in a) * D.NIGHT_BLOCK / 60
    lo, hi = max(a) * D.TOP_KW / D.EFF, 1500.0
    if fill(hi) < kwh:
        return float("inf")
    if fill(lo) >= kwh:
        return lo
    while hi - lo > 0.01:
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if fill(mid) >= kwh else (mid, hi)
    return hi


def schedule(buses, leave, c, contract, step=1):
    """buses = [(arrival, battery)]. leave = minutes at which the buses of the next day go out. Any bus can take any of those trips. Each bus is plugged once: up to 80 %, then the last 20 %. The power is shared and never
    goes above the contract. Tries four orders. Returns (minutes late of the worst bus, 0 or less is fine; plan [(bus, plug, start, at 80 %, end)])."""
    best, leave = (9999, []), sorted(t + 1440 for t in leave)
    orders = [lambda b: buses[b][0], lambda b: buses[b][1], lambda b: -buses[b][1], lambda b: (buses[b][0] > D.NIGHT[0], -buses[b][1])]
    for key in orders:
        soc, left = [v for _, v in buses], {b: D.TOP_MIN for b in range(len(buses))}
        wait, plug, log = sorted(range(len(buses)), key=key), {}, {}
        t = D.NIGHT[0]
        while (wait or plug) and t < 2000:
            for p in range(c):
                if p not in plug:
                    ready = [b for b in wait if buses[b][0] <= t]
                    if ready:
                        plug[p] = ready[0]; wait.remove(ready[0]); log[ready[0]] = [ready[0], p, t, None, None]
            room = contract * D.EFF - D.TOP_KW * sum(soc[b] >= D.HIGH - 1e-6 for b in plug.values())
            for p, b in sorted(plug.items()):
                if soc[b] >= D.HIGH - 1e-6:
                    log[b][3] = log[b][3] or t
                    left[b] -= step
                else:
                    add = min(D.KW[1], max(0.0, room), (D.HIGH - soc[b]) * 60 / step)
                    room -= add
                    soc[b] += add * step / 60
            t += step
            for p in [p for p, b in plug.items() if left[b] <= 0]:
                log[plug.pop(p)][4] = t
        late = max(e - x for e, x in zip(sorted(v[4] or 9999 for v in log.values()), leave))
        if late < best[0]:
            best = (late, list(log.values()))
    return best
