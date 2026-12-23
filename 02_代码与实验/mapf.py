"""MAPF prototype. Standard library only. Coordinates use x-right/y-down."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
import heapq
import math
import random
import time
from pathlib import Path


class BudgetExpired(Exception):
    pass


def check_time(deadline):
    if time.perf_counter() >= deadline:
        raise BudgetExpired


@dataclass
class Grid:
    width: int
    height: int
    free: set[int]

    @classmethod
    def read(cls, path):
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        marker = lines.index("map")
        header = dict(line.split(maxsplit=1) for line in lines[:marker])
        w, h = int(header["width"]), int(header["height"])
        rows = lines[marker + 1:]
        if len(rows) != h or any(len(row) != w for row in rows):
            raise ValueError("Invalid map dimensions")
        # MovingAI ground / out-of-bounds / trees / water conventions.
        return cls(w, h, {y*w+x for y, row in enumerate(rows)
                          for x, value in enumerate(row) if value in ".GS"})

    def neighbors(self, v):
        x, y = v % self.width, v // self.width
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            u = ny*self.width + nx
            if 0 <= nx < self.width and 0 <= ny < self.height and u in self.free:
                yield u

    def distances(self, goal, deadline):
        dist, queue = {goal: 0}, deque([goal])
        while queue:
            check_time(deadline)
            v = queue.popleft()
            for u in self.neighbors(v):
                if u not in dist:
                    dist[u] = dist[v] + 1
                    queue.append(u)
        return dist


def read_scenario(path, grid, n, map_name=None):
    starts, goals = [], []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].startswith("version"):
        raise ValueError("Invalid scenario header")
    for line in lines[1:]:
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) < 9:
            raise ValueError("Invalid scenario record")
        if map_name and Path(fields[1]).name != map_name:
            raise ValueError("Scenario belongs to a different map")
        if (int(fields[2]), int(fields[3])) != (grid.width, grid.height):
            raise ValueError("Scenario/map dimensions differ")
        coords = list(map(int, fields[4:8]))
        for x, y in (coords[:2], coords[2:]):
            if not (0 <= x < grid.width and 0 <= y < grid.height):
                raise ValueError("Scenario coordinates out of bounds")
        starts.append(coords[1]*grid.width + coords[0])
        goals.append(coords[3]*grid.width + coords[2])
        if len(starts) == n:
            break
    if n <= 0 or len(starts) != n:
        raise ValueError("Insufficient scenario records")
    if len(set(starts)) != n or len(set(goals)) != n:
        raise ValueError("Starts and goals must each be distinct")
    if not set(starts + goals) <= grid.free:
        raise ValueError("Scenario contains blocked endpoints")
    return starts, goals


def position(path, t):
    return path[min(t, len(path)-1)]


def metrics(paths):
    arrivals = []
    for path in paths:
        final = len(path)-1
        while final and path[final-1] == path[-1]:
            final -= 1
        arrivals.append(final)
    return max(arrivals, default=0), sum(arrivals)


def validate(grid, starts, goals, paths):
    """Independent full replay. Agents stay at their last location forever."""
    if len(paths) != len(starts):
        return {"valid": False, "reason": "path_count"}
    for i, path in enumerate(paths):
        if not path or path[0] != starts[i] or path[-1] != goals[i]:
            return {"valid": False, "reason": "endpoint", "agent": i}
        if any(v not in grid.free for v in path):
            return {"valid": False, "reason": "obstacle", "agent": i}
        for a, b in zip(path, path[1:]):
            if a != b and b not in set(grid.neighbors(a)):
                return {"valid": False, "reason": "illegal_move", "agent": i}
    for t in range(max(map(len, paths))):
        occupied, moves = {}, {}
        for i, path in enumerate(paths):
            v = position(path, t)
            if v in occupied:
                return {"valid": False, "reason": "vertex", "time": t}
            occupied[v] = i
            if t:
                u = position(path, t-1)
                if u != v and (v, u) in moves:
                    return {"valid": False, "reason": "swap", "time": t}
                moves[u, v] = i
    return {"valid": True}


class Reservations:
    def __init__(self, horizon):
        self.horizon = horizon
        self.vertices, self.edges = set(), set()
        self.last_visit = {}

    def add(self, path):
        for t in range(self.horizon + 1):
            v = position(path, t)
            self.vertices.add((v, t))
            self.last_visit[v] = max(t, self.last_visit.get(v, -1))
            if t:
                self.edges.add((position(path, t-1), v, t))


def astar(grid, start, goal, distance, horizon, reservations, prices, deadline):
    """Minimize steps plus nonnegative heuristic resource charges, within horizon.

    Charges are a planning heuristic, NOT a certified makespan dual bound.
    """
    if start not in distance or (start, 0) in reservations.vertices:
        return None
    initial = (start, 0)
    best, parent = {initial: 0.0}, {}
    queue = [(distance[start], 0, 0.0, start)]
    while queue:
        check_time(deadline)
        _, t, cost, v = heapq.heappop(queue)
        state = v, t
        if cost != best.get(state):
            continue
        if v == goal and reservations.last_visit.get(goal, -1) < t:
            path = [v]
            while state in parent:
                state = parent[state]
                path.append(state[0])
            return path[::-1]
        if t >= horizon:
            continue
        for u in (*grid.neighbors(v), v):
            nt = t + 1
            if nt + distance.get(u, math.inf) > horizon:
                continue
            if (u, nt) in reservations.vertices or (u, v, nt) in reservations.edges:
                continue
            nc = cost + 1 + prices.get(("v", u, nt), 0)
            if u != v:
                nc += prices.get(("e", min(u, v), max(u, v), nt), 0)
            key = u, nt
            if nc < best.get(key, math.inf):
                best[key], parent[key] = nc, state
                heapq.heappush(queue, (nc + distance[u], nt, nc, u))
    return None


def learn_prices(grid, starts, goals, distances, horizon, rounds, step, deadline,
                 prices, history):
    empty = Reservations(horizon)
    for iteration in range(rounds):
        counts = Counter()
        for i in range(len(starts)):
            path = astar(grid, starts[i], goals[i], distances[i], horizon, empty,
                         prices, deadline)
            if path is None:
                continue
            for t in range(1, horizon+1):
                u, v = position(path, t-1), position(path, t)
                counts["v", v, t] += 1
                if u != v:
                    counts["e", min(u, v), max(u, v), t] += 1
        history.append({"round": iteration, "excess": sum(max(0, x-1) for x in counts.values())})
        for key in set(prices) | set(counts):
            value = max(0.0, prices.get(key, 0) + step/math.sqrt(iteration+1)*(counts[key]-1))
            if value:
                prices[key] = value
            else:
                prices.pop(key, None)
    return prices, history


def plan_order(grid, starts, goals, distances, order, fixed, horizon, prices, deadline):
    reservations = Reservations(horizon)
    output = dict(fixed)
    for path in fixed.values():
        reservations.add(path)
    for i in order:
        path = astar(grid, starts[i], goals[i], distances[i], horizon,
                     reservations, prices, deadline)
        if path is None:
            return None
        reservations.add(path)
        output[i] = path
    return [output[i] for i in range(len(starts))]


def solve(grid, starts, goals, *, seconds=2.0, seed=0, pricing=True,
          critical=True, lns=True, neighborhood=8, price_rounds=3, price_step=0.5):
    begin = time.perf_counter()
    deadline = begin + seconds
    rng = random.Random(seed)
    result = {"status": "timeout", "paths": None, "history": [], "price_history": [],
              "first_solution_seconds": None, "preprocess_seconds": None,
              "lower_bound": None, "attempts": 0, "accepted": 0}
    best = None
    try:
        distances = [grid.distances(goal, deadline) for goal in goals]
        if any(starts[i] not in distances[i] for i in range(len(starts))):
            result["status"] = "disconnected"
            return result
        lower = max(distances[i][starts[i]] for i in range(len(starts)))
        result["lower_bound"] = lower
        result["preprocess_seconds"] = time.perf_counter()-begin
        horizon = max(lower+16, math.ceil(lower*1.5))
        prices = {}
        if pricing:
            # Preserve construction time even if price learning is expensive.
            price_deadline = min(deadline, time.perf_counter()+(deadline-time.perf_counter())*0.2)
            try:
                learn_prices(grid, starts, goals, distances, horizon, price_rounds,
                             price_step, price_deadline, prices, result["price_history"])
            except BudgetExpired:
                result["pricing_interrupted"] = True
        order = sorted(range(len(starts)), key=lambda i: distances[i][starts[i]], reverse=True)
        retry = 0
        while best is None:
            check_time(deadline)
            result["attempts"] += 1
            best = plan_order(grid, starts, goals, distances, order, {}, horizon, prices, deadline)
            if best is None:
                retry += 1
                rng.shuffle(order)
                if retry % 3 == 0:
                    horizon += max(8, lower//4)
        result["first_solution_seconds"] = time.perf_counter()-begin
        result["history"].append({"seconds": time.perf_counter()-begin,
                                  "makespan": metrics(best)[0], "soc": metrics(best)[1]})
        weights = [1.0, 1.0]  # critical-path neighborhood / random neighborhood
        while lns and metrics(best)[0] > lower:
            check_time(deadline)
            operator = rng.choices((0, 1), weights=weights)[0] if critical else 1
            n = len(starts)
            size = min(neighborhood, n)
            if operator == 0:
                arrivals = [metrics([p])[0] for p in best]
                maximum = max(arrivals)
                anchor = rng.choice([i for i, a in enumerate(arrivals) if a == maximum])
                cells = set(best[anchor])
                candidates = [i for i in range(n) if i != anchor]
                rng.shuffle(candidates)
                candidates.sort(key=lambda i: len(cells.intersection(best[i])), reverse=True)
                subset = [anchor] + candidates[:size-1]
            else:
                subset = rng.sample(range(n), size)
            fixed = {i: path for i, path in enumerate(best) if i not in subset}
            rng.shuffle(subset)
            result["attempts"] += 1
            candidate = plan_order(grid, starts, goals, distances, subset, fixed,
                                   metrics(best)[0], prices, deadline)
            if candidate is not None and metrics(candidate) < metrics(best):
                best = candidate
                result["accepted"] += 1
                weights[operator] += 1.0
                result["history"].append({"seconds": time.perf_counter()-begin,
                                          "makespan": metrics(best)[0], "soc": metrics(best)[1]})
            else:
                weights[operator] = max(0.2, weights[operator]*0.99)
        result["status"] = "solved"
    except BudgetExpired:
        result["status"] = "solved" if best is not None else "timeout"
    finally:
        result["solve_seconds"] = time.perf_counter()-begin
        result["paths"] = best
    return result
