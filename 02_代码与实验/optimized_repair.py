"""Faster neighborhood repair and full-trajectory blocker evidence.

Safety remains enforced by hard reservations and the independent validator.
Probe trajectories are deliberately collision-allowing selection heuristics.
"""
from collections import Counter
import time

from mapf import check_time, metrics, position
from initial_solution import InitialReservations, interval_search


def trajectory_blockers(grid, paths, goals, distances, critical, horizon, rng, deadline):
    vertices, edges = {}, {}
    for i, path in enumerate(paths):
        for t in range(horizon+1):
            check_time(deadline)
            v = position(path, t)
            vertices[v, t] = i
            if t:
                u = position(path, t-1)
                if u != v:
                    edges[u, v, t] = i
    scores = Counter()
    for i in critical:
        # Two counterfactual routes: remove waiting/cycles from current path,
        # and a shortest static route. Neither is accepted as a feasible solution.
        compact, indices = [], {}
        for v in paths[i]:
            if v in indices:
                compact = compact[:indices[v]+1]
                indices = {u: j for j, u in enumerate(compact)}
            else:
                indices[v] = len(compact)
                compact.append(v)
        shortest = [paths[i][0]]
        while shortest[-1] != goals[i]:
            check_time(deadline)
            u = shortest[-1]
            candidates = [v for v in grid.neighbors(u) if distances[i][v] == distances[i][u]-1]
            shortest.append(rng.choice(candidates))
        for probe in (compact, shortest):
            for t in range(1, min(horizon, len(probe)-1)+1):
                check_time(deadline)
                u, v = probe[t-1], probe[t]
                j = vertices.get((v, t))
                if j is not None and j not in critical:
                    scores[j] += 1
                j = edges.get((v, u, t))
                if u != v and j is not None and j not in critical:
                    scores[j] += 1
    return scores


def fast_repair(grid, starts, goals, distances, paths, subset, horizon, deadline, rng, retries):
    fixed = {i: p for i, p in enumerate(paths) if i not in subset}
    if any(metrics([p])[0] > horizon for p in fixed.values()):
        raise ValueError("Frozen paths exceed requested horizon")
    for attempt in range(retries):
        check_time(deadline)
        order = list(subset)
        rng.shuffle(order)
        if attempt == 0:
            # Put difficult deadline-constrained robots first. Randomize ties.
            order.sort(key=lambda i: distances[i][starts[i]], reverse=True)
        r = InitialReservations(horizon)
        output = dict(fixed)
        for path in fixed.values():
            r.add(path)
        for i in order:
            p = interval_search(grid, starts[i], goals[i], distances[i], horizon,
                                r, deadline, {"astar_expanded": 0})
            if p is None:
                break
            output[i] = p
            r.add(p)
        else:
            return [output[i] for i in range(len(starts))]
    return None
