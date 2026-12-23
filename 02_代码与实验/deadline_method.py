"""Latest design: deadline-guided critical-agent neighborhood replanning.

Reuses only map IO, space-time A*, reservations and independent validation.
Equation numbers refer to LATEST_METHODOLOGY.md.
"""
from collections import Counter, defaultdict
import math
import random
import time

from mapf import BudgetExpired, check_time, metrics, plan_order, position, validate
from initial_solution import construct_initial
from optimized_repair import trajectory_blockers, fast_repair


def identify_critical(paths):
    arrivals = [metrics([path])[0] for path in paths]
    u = max(arrivals)
    return u, [i for i, t in enumerate(arrivals) if t == u]


def quality(paths, bottleneck=True):
    u, critical = identify_critical(paths)
    return (u, len(critical), metrics(paths)[1]) if bottleneck else metrics(paths)


class SizeUCB:
    def __init__(self, sizes, n, c=0.5):
        self.options = sorted({min(n, k) for k in sizes})
        self.count = {k: 0 for k in self.options}
        self.mean = {k: 0.0 for k in self.options}
        self.c = c

    def select(self):
        for k in self.options:
            if not self.count[k]:
                return k
        total = sum(self.count.values())
        return max(self.options, key=lambda k: self.mean[k] + self.c*math.sqrt(
            math.log(1+total)/self.count[k]))

    def update(self, k, reward):
        self.count[k] += 1
        self.mean[k] += (reward-self.mean[k])/self.count[k]


def build_occupancy(paths, horizon, deadline):
    vertices, edges = defaultdict(set), defaultdict(set)
    for i, path in enumerate(paths):
        for t in range(horizon+1):
            check_time(deadline)
            v = position(path, t)
            vertices[v, t].add(i)
            if t:
                u = position(path, t-1)
                if u != v:
                    edges[u, v, t].add(i)
    return vertices, edges


def conflicting_agents(vertices, edges, i, u, v, nt):
    # A different-time visit is not a conflict. Wait is not a reverse edge.
    owners = set(vertices.get((v, nt), ())) - {i}
    swaps = (set(edges.get((v, u, nt), ())) - {i}) if u != v else set()
    return owners, swaps


def predict_local_conflicts(grid, paths, goals, distances, critical, horizon,
                            window, alpha, deadline):
    vertices, edges = build_occupancy(paths, horizon, deadline)
    scores = Counter()
    stats = {"windows": 0, "failed_windows": 0, "expanded": 0}
    for i in critical:
        path = paths[i]
        distance = distances[i]
        first = next((t for t in range(len(path)-1)
                      if distance[path[t+1]] >= distance[path[t]]), 0)
        for start_t in sorted({0, max(0, first-1)}):
            check_time(deadline)
            start = position(path, start_t)
            if start_t > horizon or start_t+distance[start] > horizon:
                continue
            end_t = min(start_t+window, horizon)
            # Eq. (9): all candidate segments have the same duration.
            layer, parents = {start: 0.0}, {}
            for t in range(start_t, end_t):
                next_layer = {}
                for u, value in layer.items():
                    check_time(deadline)
                    stats["expanded"] += 1
                    for v in (*grid.neighbors(u), u):
                        if t+1+distance.get(v, math.inf) > horizon:
                            continue
                        owners, swaps = conflicting_agents(vertices, edges, i, u, v, t+1)
                        cost = value+alpha*(len(owners)+len(swaps))
                        if cost < next_layer.get(v, math.inf):
                            next_layer[v] = cost
                            parents[v, t+1] = u
                layer = next_layer
                if not layer:
                    break
            stats["windows"] += 1
            if not layer:
                stats["failed_windows"] += 1
                continue
            v = min(layer, key=lambda node: (layer[node]+distance[node], distance[node], node))
            for nt in range(end_t, start_t, -1):
                u = parents[v, nt]
                owners, swaps = conflicting_agents(vertices, edges, i, u, v, nt)
                scores.update(owners)
                scores.update(swaps)
                v = u
    for i in critical:
        scores.pop(i, None)
    return scores, stats


def select_neighborhood(paths, critical, k, scores, rng):
    size = min(len(paths), max(k, len(critical)))
    others = [i for i in range(len(paths)) if i not in critical]
    rng.shuffle(others)
    others.sort(key=lambda i: scores.get(i, 0), reverse=True)
    return list(critical)+others[:size-len(critical)]


def compute_reward(old, new, initial, n, elapsed, rho):
    if new[0] < old[0]:
        delta = (old[0]-new[0])/max(1, initial[0])
    elif new[1] < old[1]:
        delta = rho*(old[1]-new[1])/n
    elif new[1] == old[1]:
        delta = rho*rho*max(0, old[2]-new[2])/max(1, initial[2])
    else:
        delta = 0
    return min(1.0, delta/max(elapsed, 0.001))


def repair_with_deadline(grid, starts, goals, distances, paths, subset,
                         horizon, deadline, rng, retries):
    fixed = {i: p for i, p in enumerate(paths) if i not in subset}
    if any(metrics([p])[0] > horizon for p in fixed.values()):
        raise ValueError("Frozen paths violate trial deadline")
    for _ in range(retries):
        check_time(deadline)
        order = list(subset)
        rng.shuffle(order)
        candidate = plan_order(grid, starts, goals, distances, order, fixed,
                               horizon, {}, deadline)
        if candidate is not None:
            return candidate
    return None


def solve(grid, starts, goals, *, seconds=2.0, seed=0, prediction=True,
          adaptive=True, bottleneck=True, window=10, alpha=1.0,
          sizes=(4, 8, 16), fixed_size=8, ucb_c=0.5, rho=0.1, retries=2,
          initializer="portfolio", initial_paths=None, enhanced=False,
          enhanced_guidance=True, cache_enabled=True):
    if (not starts or len(starts) != len(goals) or seconds <= 0 or window < 1
            or alpha < 0 or retries < 1 or not sizes or min(sizes) < 1
            or fixed_size < 1 or ucb_c < 0 or rho < 0
            or initializer not in ("portfolio", "legacy")):
        raise ValueError("Invalid solver options")
    begin = time.perf_counter()
    deadline = begin+seconds
    rng = random.Random(seed)
    best = None
    result = dict(status="timeout", paths=None, history=[], iterations=[],
                  first_solution_seconds=None, preprocess_seconds=None,
                  lower_bound=None, attempts=0, accepted=0,
                  algorithm="deadline_critical_replanning")
    try:
        distances = [grid.distances(g, deadline) for g in goals]
        result["preprocess_seconds"] = time.perf_counter()-begin
        if any(starts[i] not in distances[i] for i in range(len(starts))):
            result["status"] = "disconnected"
            return result
        lower = max(distances[i][starts[i]] for i in range(len(starts)))
        result["lower_bound"] = lower
        horizon = max(lower+16, math.ceil(1.5*lower))
        result["initializer"] = initializer
        result["initialization_stats"] = {}
        if initial_paths is not None:
            if not validate(grid, starts, goals, initial_paths)["valid"]:
                raise ValueError("Supplied initial paths are invalid")
            best = [list(p) for p in initial_paths]
            result["initializer"] = "provided_for_mechanism_diagnostic"
            check_time(deadline)
        if initializer == "portfolio" and best is None:
            candidate = construct_initial(grid, starts, goals, distances, horizon,
                                          deadline, seed, result["initialization_stats"])
            if candidate is not None:
                if not validate(grid, starts, goals, candidate)["valid"]:
                    raise RuntimeError("Portfolio returned invalid paths")
                check_time(deadline)
                best = candidate
            else:
                check_time(deadline)
                raise BudgetExpired
        order = sorted(range(len(starts)), key=lambda i: distances[i][starts[i]], reverse=True)
        while best is None:
            check_time(deadline)
            result["attempts"] += 1
            candidate = plan_order(grid, starts, goals, distances, order, {}, horizon, {}, deadline)
            if candidate is not None:
                if not validate(grid, starts, goals, candidate)["valid"]:
                    raise RuntimeError("Initial solution failed independent validation")
                check_time(deadline)
                best = candidate
            else:
                rng.shuffle(order)
                if result["attempts"] % 3 == 0:
                    horizon += max(8, lower//4)
        result["first_solution_seconds"] = time.perf_counter()-begin
        initial = quality(best)
        result["initial_quality"] = initial
        result["history"].append(dict(seconds=time.perf_counter()-begin, quality=initial))
        bandit = SizeUCB(sizes, len(starts), ucb_c)
        cached_paths, cached_scores, probe_rng_state = None, None, None
        repair_fn = fast_repair if enhanced else repair_with_deadline
        while metrics(best)[0] > lower:
            check_time(deadline)
            tick = time.perf_counter()
            trial_end = min(deadline, tick+max(0.05, 0.05*seconds))
            old = quality(best)
            u, critical = identify_critical(best)
            k = bandit.select() if adaptive else min(fixed_size, len(starts))
            event = dict(old_quality=old, requested_size=k, critical=critical,
                         accepted=False, phase="prediction", outcome="budget")
            candidate = None
            try:
                if enhanced and prediction and enhanced_guidance:
                    if cached_paths is not best:
                        probe_rng_state = rng.getstate()
                        scores = trajectory_blockers(grid, best, goals, distances,
                                                     critical, u-1, rng, trial_end)
                        cached_paths, cached_scores = best, scores
                        cache_event = "miss"
                    elif not cache_enabled:
                        # Same probe evidence and main RNG stream as caching.
                        # Only redundant computation differs in this ablation.
                        probe_rng = random.Random()
                        probe_rng.setstate(probe_rng_state)
                        scores = trajectory_blockers(grid, best, goals, distances,
                                                     critical, u-1, probe_rng, trial_end)
                        cache_event = "recomputed"
                    else:
                        scores = cached_scores
                        cache_event = "hit"
                    event["prediction"] = {"kind": "full_trajectory_blockers",
                                           "cache": cache_event}
                elif prediction:
                    scores, stats = predict_local_conflicts(
                        grid, best, goals, distances, critical, u-1, window, alpha, trial_end)
                    event["prediction"] = stats
                else:
                    cells = set().union(*(set(best[i]) for i in critical))
                    scores = {i: len(cells.intersection(p)) for i, p in enumerate(best)}
                event["prediction_seconds"] = time.perf_counter()-tick
                subset = select_neighborhood(best, critical, k, scores, rng)
                event["subset"] = subset
                event["actual_size"] = len(subset)
                check_time(trial_end)
                # Allocate half of the remaining per-iteration time to H=U-1.
                strict_end = time.perf_counter()+(trial_end-time.perf_counter())/2
                event["phase"] = "strict_repair"
                result["attempts"] += 1
                try:
                    candidate = repair_fn(grid, starts, goals, distances,
                        best, subset, u-1, strict_end, rng, retries)
                except BudgetExpired:
                    candidate = None
                if candidate is None:
                    event["phase"] = "transition_repair"
                    result["attempts"] += 1
                    candidate = repair_fn(grid, starts, goals, distances,
                        best, subset, u, trial_end, rng, retries)
                event["outcome"] = "candidate" if candidate is not None else "repair_failed"
                if candidate is not None:
                    event["phase"] = "validation"
                    if not validate(grid, starts, goals, candidate)["valid"]:
                        raise RuntimeError("Repair failed independent validation")
                    check_time(trial_end)
                    event["candidate_quality"] = quality(candidate)
                    if quality(candidate, bottleneck) < quality(best, bottleneck):
                        best = candidate
                        event["accepted"] = True
                        result["accepted"] += 1
                        result["history"].append(dict(seconds=time.perf_counter()-begin,
                                                      quality=quality(best)))
            except BudgetExpired:
                event["outcome"] = "budget"
            elapsed = time.perf_counter()-tick
            reward = compute_reward(old, quality(best), initial, len(starts), elapsed, rho) if event["accepted"] else 0
            if adaptive:
                bandit.update(k, reward)
            event.update(seconds=elapsed, reward=reward, new_quality=quality(best))
            result["iterations"].append(event)
        result["status"] = "solved"
    except BudgetExpired:
        result["status"] = "solved" if best is not None else "timeout"
    finally:
        stats = result.get("initialization_stats", {})
        result["attempts"] += stats.get("pp_attempts", 0)+stats.get("joint_restarts", 0)
        result["paths"] = best
        result["solve_seconds"] = time.perf_counter()-begin
    return result
