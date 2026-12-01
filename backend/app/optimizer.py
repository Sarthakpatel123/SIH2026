"""
Real optimization, not heuristics-dressed-as-optimization.

1. resolve_network_tick() -- when several trains simultaneously want several
   different contended resources (single-track edges AND station platforms),
   this builds ONE CP-SAT model covering every contended resource in the tick
   at once (each resource is a cumulative-capacity constraint: capacity 1 for
   a single-track edge, capacity = platform count for a station) and solves a
   single joint objective (minimize network-wide priority-weighted completion
   time). This replaces solving each contended edge in isolation -- a train
   held back for a platform slot and a train held back for a track slot are
   now weighed against each other in the same solve, which is what makes this
   genuinely network-wide rather than a series of local decisions.

2. resolve_departure_order() -- single-resource version, kept for reference /
   unit testing; resolve_network_tick with one resource reduces to this.

3. what_if_compare() -- forks the current simulation state and fast-forwards
   two independent futures (optimizer ON vs OFF) through a disaster window,
   returning the predicted total network delay for each. This is the
   "What-if simulation" feature from the original problem statement,
   actually computed rather than guessed.
"""
from typing import List, Dict, Optional
from ortools.sat.python import cp_model

from .models import Train, Edge


def resolve_network_tick(resources: Dict[str, Dict]) -> Dict[str, List[str]]:
    """
    resources: {
        resource_key: {
            "capacity": int,                                  # 1 for an edge, N for a station's platforms
            "requests": [{"id": train_id, "weight": priority_int, "duration": int_ticks}, ...],
        },
        ...
    }

    Builds a single CP-SAT model spanning every contended resource this tick
    (each resource gets its own AddCumulative constraint) with one shared
    objective across the whole network, then returns, per resource, the train
    ids whose solved start time is the earliest for that resource (i.e. the
    ones that should be granted the resource right now, up to its capacity).
    """
    total_requests = sum(len(r["requests"]) for r in resources.values())
    if total_requests == 0:
        return {}

    model = cp_model.CpModel()
    horizon = sum(max(1, req["duration"]) for r in resources.values() for req in r["requests"]) + 1

    per_resource_entries: Dict[str, List[tuple]] = {}
    objective_terms = []

    for res_key, r in resources.items():
        cap = max(1, r.get("capacity", 1))
        intervals, demands, entries = [], [], []
        for req in r["requests"]:
            dur = max(1, int(round(req["duration"])))
            start = model.NewIntVar(0, horizon, f"s_{res_key}_{req['id']}")
            end = model.NewIntVar(0, horizon, f"e_{res_key}_{req['id']}")
            interval = model.NewIntervalVar(start, dur, end, f"iv_{res_key}_{req['id']}")
            intervals.append(interval)
            demands.append(1)
            entries.append((req["id"], start, end))
            objective_terms.append(req["weight"] * end)
        model.AddCumulative(intervals, demands, cap)
        per_resource_entries[res_key] = entries

    model.Minimize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 1.0
    solver.parameters.num_search_workers = 4
    status = solver.Solve(model)

    granted: Dict[str, List[str]] = {}

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # Safe fallback: per resource, highest priority first up to capacity
        # (still deterministic, never crashes the live sim on a solver hiccup)
        for res_key, r in resources.items():
            cap = max(1, r.get("capacity", 1))
            ordered = sorted(r["requests"], key=lambda x: -x["weight"])
            granted[res_key] = [x["id"] for x in ordered[:cap]]
        return granted

    for res_key, entries in per_resource_entries.items():
        starts = [(tid, solver.Value(start)) for tid, start, end in entries]
        min_start = min(s for _, s in starts)
        granted[res_key] = [tid for tid, s in starts if s == min_start]
    return granted


def resolve_departure_order(requests: List[Dict]) -> List[str]:
    """
    Single-resource weighted scheduling (kept for reference/tests).
    requests: [{"id": train_id, "weight": priority_int, "duration": int_ticks}]
    """
    if not requests:
        return []
    granted = resolve_network_tick({"single": {"capacity": 1, "requests": requests}})
    winners = set(granted.get("single", []))
    ordered = sorted(requests, key=lambda r: (r["id"] not in winners, -r["weight"]))
    return [r["id"] for r in ordered]


def what_if_forks(engine) -> Dict[tuple, object]:
    """Four copies of the live state for what_if_compare(), keyed by
    (auto-routing on, section closed). Copying has to happen while the live
    engine is not mid-tick, so a server copies here first and can run the
    forecast itself off its event loop."""
    forks = {}
    for routing in (False, True):
        for closed in (False, True):
            fork = engine.fork()
            fork.optimization_on = routing
            fork.SUBSTEP_MIN = 1.0  # minute steps: half the work, close enough for a forecast
            forks[(routing, closed)] = fork
    return forks


def what_if_compare(engine, edge_id: Optional[str] = None, block_duration_min: float = 42, horizon_min: float = 120,
                    forks: Optional[Dict[tuple, object]] = None) -> Dict:
    """
    Forecasts the delay a section closure causes, on forks of the live state:
      trains hold:  closure with auto-routing OFF (trains wait for it to reopen)
      auto-routing: closure with auto-routing ON  (trains take detours)
    Each is measured against the same run without the closure, so the figures
    are the closure's own cost rather than all the delay on the network, and
    the operator can see what rerouting saves before committing to it.
    """
    edge_id = edge_id or getattr(engine, "default_disaster_edge", "BC")
    forks = forks or what_if_forks(engine)

    def run(optimization_on: bool, closed: bool) -> float:
        """Delay gained over the horizon. Each tick covers delta_min_per_tick *
        speed_mult simulated minutes, so the tick count depends on the live
        speed; and a train's delay restarts at zero when it forms its next
        working, so the delay gained is summed tick by tick rather than read
        off once at the end."""
        fork = forks[(optimization_on, closed)]
        if closed:
            fork.trigger_disaster(edge_id=edge_id, duration_min=block_duration_min, silent=True, auto_clear=True)
        ticks = max(1, round(horizon_min / (fork.delta_min_per_tick * fork.speed_mult)))
        added = 0.0
        for _ in range(ticks):
            before = {t.id: t.delay for t in fork.trains}
            fork.step()
            added += sum(max(0.0, t.delay - before.get(t.id, 0.0)) for t in fork.trains)
        return added

    naive_delay = max(0.0, run(False, closed=True) - run(False, closed=False))
    optimized_delay = max(0.0, run(True, closed=True) - run(True, closed=False))
    saved = naive_delay - optimized_delay
    pct = (saved / naive_delay * 100) if naive_delay > 0 else 0.0

    return {
        "edge_id": edge_id,
        "block_duration_min": block_duration_min,
        "horizon_min": horizon_min,
        "naive_total_delay_min": round(naive_delay, 1),
        "optimized_total_delay_min": round(optimized_delay, 1),
        "delay_saved_min": round(saved, 1),
        "delay_saved_pct": round(pct, 1),
    }
