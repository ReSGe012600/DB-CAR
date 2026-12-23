import random
import time
import unittest

from mapf import Grid, Reservations, astar, validate
from initial_solution import (InitialReservations, interval_search,
                              synchronous_backtracking, construct_initial)


class InitialSolutionTests(unittest.TestCase):
    def test_interval_search_matches_time_expanded_reference(self):
        rng = random.Random(62)
        grid = Grid(4, 3, set(range(12)))
        for _ in range(60):
            fixed = [rng.randrange(12)]
            for t in range(5):
                fixed.append(rng.choice([fixed[-1], *grid.neighbors(fixed[-1])]))
            start, goal = rng.sample(sorted(grid.free), 2)
            if start == fixed[0]:
                continue
            r = InitialReservations(12)
            r.add(fixed)
            deadline = time.perf_counter()+2
            dist = grid.distances(goal, deadline)
            reference = astar(grid, start, goal, dist, 12, r, {}, deadline)
            actual = interval_search(grid, start, goal, dist, 12, r, deadline,
                                     {"astar_expanded": 0})
            self.assertEqual(reference is None, actual is None)
            if actual is not None:
                self.assertEqual(len(reference), len(actual))
                self.assertTrue(validate(grid, [fixed[0], start], [fixed[-1], goal],
                                         [fixed, actual])["valid"])

    def test_goal_wait_is_permanent(self):
        grid = Grid(3, 2, set(range(6)))
        r = InitialReservations(10)
        r.add([2, 1, 0, 3, 4])
        end = time.perf_counter()+1
        p = interval_search(grid, 5, 4, grid.distances(4, end), 10, r, end,
                            {"astar_expanded": 0})
        self.assertIsNone(p)

    def test_joint_rotation_and_reverse_swap_safety(self):
        grid = Grid(2, 2, set(range(4)))
        end = time.perf_counter()+1
        starts, goals = [0, 1, 3, 2], [1, 3, 2, 0]
        ds = [grid.distances(g, end) for g in goals]
        stats = dict(joint_restarts=0, joint_calls=0, joint_steps=0, joint_step_failures=0)
        p = synchronous_backtracking(grid, starts, goals, ds, end, random.Random(0), stats)
        self.assertTrue(validate(grid, starts, goals, p)["valid"])
        grid = Grid(2, 1, {0, 1})
        end = time.perf_counter()+0.03
        ds = [grid.distances(g, end) for g in [1, 0]]
        from mapf import BudgetExpired
        try:
            p = synchronous_backtracking(grid, [0, 1], [1, 0], ds, end, random.Random(0), stats)
        except BudgetExpired:
            p = None
        self.assertIsNone(p)


if __name__ == "__main__":
    unittest.main()
