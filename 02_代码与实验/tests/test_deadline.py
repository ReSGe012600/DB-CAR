import random
import time
import unittest
from mapf import Grid, validate
from deadline_method import (identify_critical, quality, SizeUCB, select_neighborhood,
    build_occupancy, conflicting_agents, predict_local_conflicts, solve)


class DeadlineTests(unittest.TestCase):
    def test_all_critical_mandatory(self):
        paths = [[0, 1], [2, 3], [4]]
        u, critical = identify_critical(paths)
        self.assertEqual((u, critical), (1, [0, 1]))
        self.assertEqual(select_neighborhood(paths, critical, 1, {}, random.Random(0)), [0, 1])

    def test_plateau_rule_can_accept_higher_soc(self):
        old = [[0]*41+[1], [2]*41+[3], [4]]
        new = [[0]*40+[1], [2]*41+[3], [4]*10+[5]]
        self.assertLess(quality(new), quality(old))

    def test_conflict_time_and_swap(self):
        vertices, edges = build_occupancy([[0, 1, 2], [5, 4, 3]], 4, time.perf_counter()+1)
        self.assertEqual(conflicting_agents(vertices, edges, 1, 4, 1, 1)[0], {0})
        self.assertEqual(conflicting_agents(vertices, edges, 1, 4, 1, 2)[0], set())
        self.assertEqual(conflicting_agents(vertices, edges, 1, 1, 0, 1)[1], {0})

    def test_ucb_and_prediction(self):
        b = SizeUCB([4, 8, 16], 5)
        self.assertEqual(b.options, [4, 5])
        b.update(b.select(), 0)
        self.assertEqual(b.select(), 5)
        grid = Grid(3, 2, set(range(6)))
        deadline = time.perf_counter()+1
        paths = [[0, 0, 1, 2], [4, 1, 0, 3]]
        distances = [grid.distances(g, deadline) for g in [2, 3]]
        scores, stats = predict_local_conflicts(grid, paths, [2, 3], distances,
                                               [0], 2, 2, 0, deadline)
        self.assertIn(1, scores)
        self.assertGreater(stats["expanded"], 0)

    def test_solve_zero_detour_and_timeout(self):
        grid = Grid(3, 2, set(range(6)))
        self.assertEqual(quality(solve(grid, [0], [0], seconds=0.1)["paths"]), (0, 1, 0))
        result = solve(grid, [0, 1], [1, 0], seconds=0.15)
        self.assertTrue(validate(grid, [0, 1], [1, 0], result["paths"])["valid"])
        self.assertGreater(len(result["iterations"]), 0)
        for event in result["iterations"]:
            if "subset" in event:
                self.assertTrue(set(event["critical"]) <= set(event["subset"]))
            if event["accepted"]:
                self.assertLess(event["new_quality"], event["old_quality"])

    def test_fixed_non_bandit_size(self):
        grid = Grid(3, 2, set(range(6)))
        result = solve(grid, [0, 1], [1, 0], seconds=0.05,
                       adaptive=False, fixed_size=1)
        self.assertTrue(validate(grid, [0, 1], [1, 0], result["paths"])["valid"])

    def test_supplied_start_is_validated_and_not_mutated(self):
        grid = Grid(3, 2, set(range(6)))
        initial = [[0, 0, 0, 1, 2]]
        result = solve(grid, [0], [2], seconds=0.2, initial_paths=initial)
        self.assertEqual(initial, [[0, 0, 0, 1, 2]])
        self.assertEqual(result["initial_quality"][0], 4)
        self.assertEqual(quality(result["paths"])[0], 2)
        with self.assertRaises(ValueError):
            solve(grid, [0], [2], seconds=0.2, initial_paths=[[0, 2]])


if __name__ == "__main__":
    unittest.main()
