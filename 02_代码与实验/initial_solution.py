"""Initial-solution portfolio: bounded prioritized search and synchronous backtracking.

The synchronous routine follows the priority-inheritance/backtracking idea used
in PIBT. It is an independent heuristic implementation, not official PIBT code,
and does not claim its theoretical properties. No external solver is required.
"""
import random
import time
import heapq
import math

from mapf import BudgetExpired, Reservations, astar, check_time


class InitialReservations(Reservations):
    def __init__(self, horizon):
        super().__init__(horizon)
        self.busy = {}

    def add(self, path):
        from mapf import position
        for t in range(self.horizon+1):
            v = position(path, t)
            self.vertices.add((v, t))
            self.busy.setdefault(v, set()).add(t)
            self.last_visit[v] = max(t, self.last_visit.get(v, -1))
            if t:
                self.edges.add((position(path, t-1), v, t))


def initial_astar(grid, start, goal, distance, horizon, r, deadline, stats):
    """Unit-cost A*: among equal f values prefer larger g, not smaller g.

    Retains admissible f ordering. This prevents broad expansion of the many
    equally short ways through long open corridors before reaching the goal.
    """
    if (start, 0) in r.vertices or start not in distance:
        return None
    queue = [(distance[start], 0, start)]
    parent = {(start, 0): None}
    while queue:
        check_time(deadline)
        _, neg_t, v = heapq.heappop(queue)
        t = -neg_t
        stats["astar_expanded"] += 1
        if v == goal and r.last_visit.get(goal, -1) < t:
            state, path = (v, t), []
            while state is not None:
                path.append(state[0])
                state = parent[state]
            return path[::-1]
        if t >= horizon:
            continue
        for u in (*grid.neighbors(v), v):
            nt = t+1
            if (nt+distance.get(u, math.inf) > horizon or (u, nt) in r.vertices
                    or (u, v, nt) in r.edges or (u, nt) in parent):
                continue
            parent[u, nt] = (v, t)
            heapq.heappush(queue, (nt+distance[u], -nt, u))
    return None


def interval_search(grid, start, goal, distance, horizon, r, deadline, stats):
    """Safe-interval search: earliest arrival dominates within one free interval.

    Waiting is implicit, and reverse-edge reservations are checked at departure.
    This avoids expanding a separate waiting state for every grid/time pair.
    """
    cache = {}

    def intervals(v):
        if v not in cache:
            check_time(deadline)
            ranges, first = [], 0
            busy = sorted(r.busy.get(v, ())) if hasattr(r, "busy") else [
                t for t in range(horizon+1) if (v, t) in r.vertices]
            for t in busy:
                if first < t:
                    ranges.append((first, t-1))
                first = t+1
            if first <= horizon:
                ranges.append((first, horizon))
            cache[v] = ranges
        return cache[v]

    if start not in distance:
        return None
    start_intervals = intervals(start)
    if not start_intervals or start_intervals[0][0] != 0:
        return None
    initial = (start, 0)
    best, parent = {initial: 0}, {initial: None}
    queue = [(distance[start], 0, initial)]
    while queue:
        check_time(deadline)
        _, neg_t, state = heapq.heappop(queue)
        t = -neg_t
        if best[state] != t:
            continue
        stats["astar_expanded"] += 1
        u, index = state
        until = intervals(u)[index][1]
        if u == goal and until == horizon:
            chain = []
            while state is not None:
                chain.append((state[0], best[state]))
                state = parent[state]
            chain.reverse()
            path = [start]
            for (v, a), (w, b) in zip(chain, chain[1:]):
                path.extend([v]*(b-a-1))
                path.append(w)
            return path
        for v in grid.neighbors(u):
            for j, (a, b) in enumerate(intervals(v)):
                nt = max(t+1, a)
                last = min(b, until+1, horizon-distance.get(v, math.inf))
                while nt <= last and (v, u, nt) in r.edges:
                    nt += 1
                if nt <= last and nt < best.get((v, j), math.inf):
                    next_state = (v, j)
                    best[next_state], parent[next_state] = nt, state
                    heapq.heappush(queue, (nt+distance[v], -nt, next_state))
    return None


def bounded_prioritized(grid, starts, goals, distances, horizon, deadline, rng, stats):
    order = sorted(range(len(starts)), key=lambda i: distances[i][starts[i]], reverse=True)
    attempt = 0
    while time.perf_counter() < deadline:
        stats["pp_attempts"] += 1
        r = InitialReservations(horizon)
        paths = {}
        failed = None
        for i in order:
            try:
                # A single impossible low-priority path must not consume all time.
                local = min(deadline, time.perf_counter()+0.1)
                p = interval_search(grid, starts[i], goals[i], distances[i], horizon, r, local, stats)
            except BudgetExpired:
                p = None
                stats["agent_search_timeouts"] += 1
            if p is None:
                failed = i
                break
            paths[i] = p
            r.add(p)
        if failed is None:
            stats["selected"] = "bounded_prioritized"
            return [paths[i] for i in range(len(starts))]
        stats["last_failed_agent"] = failed
        # Give the blocked robot priority, periodically restart the ordering.
        order.remove(failed)
        order.insert(0, failed)
        attempt += 1
        if attempt % 3 == 0:
            rng.shuffle(order)
    return None


def synchronous_backtracking(grid, starts, goals, distances, deadline, rng, stats):
    n = len(starts)
    neighbors = {v: tuple(grid.neighbors(v)) for v in grid.free}
    max_steps = max(256, 8*max(distances[i][starts[i]] for i in range(n)))
    while time.perf_counter() < deadline:
        stats["joint_restarts"] += 1
        current = list(starts)
        paths = [[s] for s in starts]
        age = [0]*n
        tie = [rng.random() for _ in range(n)]
        seen = {}
        for step in range(max_steps):
            check_time(deadline)
            if current == goals:
                stats["selected"] = "synchronous_backtracking"
                stats["joint_solution_steps"] = step
                return paths
            state = tuple(current)
            seen[state] = seen.get(state, 0)+1
            if seen[state] > 4:
                break
            occupied = {v: i for i, v in enumerate(current)}
            next_pos, assigned = {}, {}
            trail = []

            def rollback(mark):
                while len(trail) > mark:
                    agent, vertex = trail.pop()
                    del next_pos[agent]
                    del assigned[vertex]

            def assign(i):
                check_time(deadline)
                stats["joint_calls"] += 1
                u = current[i]
                candidates = list(neighbors[u]) + [u]
                rng.shuffle(candidates)
                # Distance first, prefer unoccupied equal-distance alternatives.
                candidates.sort(key=lambda v: (distances[i][v], v in occupied))
                for v in candidates:
                    if v in assigned:
                        continue
                    j = occupied.get(v)
                    if j is not None and j != i and next_pos.get(j) == u:
                        continue
                    mark = len(trail)
                    next_pos[i] = v
                    assigned[v] = i
                    trail.append((i, v))
                    if j is None or j == i or j in next_pos or assign(j):
                        return True
                    rollback(mark)
                return False

            success = True
            order = sorted(range(n), key=lambda i: (age[i], tie[i]), reverse=True)
            for i in order:
                if i not in next_pos and not assign(i):
                    success = False
                    break
            if not success:
                stats["joint_step_failures"] += 1
                break
            current = [next_pos[i] for i in range(n)]
            for i, v in enumerate(current):
                paths[i].append(v)
                age[i] = age[i]+1 if v != goals[i] else 0
            stats["joint_steps"] += 1
        # Returning paths padded to a common endpoint is intentional.
    return None


def construct_initial(grid, starts, goals, distances, horizon, deadline, seed, stats):
    rng = random.Random(seed)
    stats.update(pp_attempts=0, agent_search_timeouts=0, joint_restarts=0,
                 joint_calls=0, joint_step_failures=0, joint_steps=0, selected=None,
                 astar_expanded=0)
    begin = time.perf_counter()
    # Cap the failed whole-path phase; reserve the rest for joint movement.
    pp_deadline = min(deadline, begin+min(1.5, (deadline-begin)*0.3))
    paths = bounded_prioritized(grid, starts, goals, distances, horizon, pp_deadline, rng, stats)
    stats["pp_seconds"] = time.perf_counter()-begin
    if paths is not None:
        return paths
    return synchronous_backtracking(grid, starts, goals, distances, deadline, rng, stats)
