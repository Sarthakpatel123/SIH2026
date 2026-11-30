"""
Congestion-aware route scoring for the synthetic Rail-Twin network.
"""
from __future__ import annotations
from dataclasses import dataclass
from heapq import heappush, heappop
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

@dataclass(frozen=True)
class EdgeState:
    src: str
    dst: str
    distance: float = 1.0
    occupancy: int = 0
    capacity: int = 1
    delay_min: float = 0.0
    risk: float = 0.0
    blocked: bool = False

    @property
    def congestion_ratio(self) -> float:
        if self.capacity <= 0:
            return 1.0
        return min(2.0, max(0.0, self.occupancy / self.capacity))

@dataclass(frozen=True)
class RouteWeights:
    distance: float = 1.0
    congestion: float = 8.0
    delay: float = 3.0
    risk: float = 10.0

def edge_cost(edge: EdgeState, weights: RouteWeights = RouteWeights()) -> float:
    if edge.blocked:
        return float("inf")
    # Strongly discourage saturated sections without making them impossible;
    # the caller can still decide whether a safe alternative is preferable.
    congestion_penalty = edge.congestion_ratio ** 2
    return (
        weights.distance * edge.distance
        + weights.congestion * congestion_penalty
        + weights.delay * max(0.0, edge.delay_min)
        + weights.risk * max(0.0, edge.risk)
    )

def score_route(route: Sequence[EdgeState],
                weights: RouteWeights = RouteWeights()) -> float:
    return sum(edge_cost(e, weights) for e in route)

def find_best_route(
    edges: Iterable[EdgeState],
    origin: str,
    destination: str,
    weights: RouteWeights = RouteWeights(),
    avoid_node_ids: Optional[set] = None,
) -> Optional[Tuple[List[str], float, Dict[str, float]]]:
    """Dijkstra over a bidirectional safe network.

    avoid_node_ids: stations to steer away from when possible (e.g. ground
    already covered by the train). The caller should retry with
    avoid_node_ids=None if this returns nothing, rather than leave the train
    stranded.
    """
    avoid_node_ids = (avoid_node_ids or set()) - {origin, destination}
    graph: Dict[str, List[EdgeState]] = {}
    for e in edges:
        if e.blocked or e.dst in avoid_node_ids:
            continue
        graph.setdefault(e.src, []).append(e)

    # Predecessor map instead of carrying a copy of the path in every heap
    # entry: identical results, but linear memory on national-scale routes.
    pq = [(0.0, origin)]
    best: Dict[str, float] = {origin: 0.0}
    via: Dict[str, EdgeState] = {}

    while pq:
        cost, node = heappop(pq)
        if cost > best.get(node, float("inf")):
            continue
        if node == destination:
            used: List[EdgeState] = []
            cur = node
            while cur != origin:
                used.append(via[cur])
                cur = via[cur].src
            used.reverse()
            return (
                [origin] + [e.dst for e in used],
                cost,
                {
                    "distance": sum(e.distance for e in used),
                    "congestion": sum(e.congestion_ratio for e in used),
                    "delay_min": sum(max(0.0, e.delay_min) for e in used),
                    "risk": sum(max(0.0, e.risk) for e in used),
                },
            )

        for edge in graph.get(node, []):
            step = edge_cost(edge, weights)
            if step == float("inf"):
                continue
            new_cost = cost + step
            if new_cost < best.get(edge.dst, float("inf")):
                best[edge.dst] = new_cost
                via[edge.dst] = edge
                heappush(pq, (new_cost, edge.dst))
    return None

def explain_route(route: Sequence[EdgeState],
                  weights: RouteWeights = RouteWeights()) -> Dict[str, object]:
    if not route:
        return {"status": "NO_ROUTE", "reason": "No route edges supplied"}
    return {
        "status": "SAFE",
        "score": round(score_route(route, weights), 2),
        "distance": round(sum(e.distance for e in route), 2),
        "congestion": round(sum(e.congestion_ratio for e in route), 2),
        "predicted_delay_min": round(sum(max(0.0, e.delay_min) for e in route), 2),
        "risk": round(sum(max(0.0, e.risk) for e in route), 2),
    }
