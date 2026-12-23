import random
import time
import unittest
from unittest.mock import patch
from mapf import Grid, validate, metrics
from optimized_repair import fast_repair, trajectory_blockers
from deadline_method import solve


class OptimizedRepairTests(unittest.TestCase):
    def test_repair_avoids_swaps_and_retains_frozen_paths(self):
        grid = Grid(3, 2, set(range(6)))
        paths = [[0, 3, 4, 1], [1, 0], [5, 2]]
        deadline = time.perf_counter()+1
        distances = [grid.distances(g,deadline) for g in [1,0,2]]
        candidate = fast_repair(grid,[0,1,5],[1,0,2],distances,paths,[0,1],
                                3,deadline,random.Random(0),2)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate[2], paths[2])
        self.assertTrue(validate(grid,[0,1,5],[1,0,2],candidate)["valid"])

    def test_probe_identifies_time_specific_blocker(self):
        grid = Grid(3, 2, set(range(6)))
        paths = [[0,0,1,2],[4,1,0,3]]
        deadline = time.perf_counter()+1
        distances = [grid.distances(g,deadline) for g in [2,3]]
        scores = trajectory_blockers(grid,paths,[2,3],distances,[0],2,
                                      random.Random(0),deadline)
        self.assertGreater(scores[1], 0)
        self.assertNotIn(0,scores)

    def test_enhanced_removes_waits_from_supplied_solution(self):
        grid = Grid(3,2,set(range(6)))
        initial = [[0,0,0,1,2]]
        result = solve(grid,[0],[2],seconds=0.2,initial_paths=initial,enhanced=True)
        self.assertEqual(metrics(result["paths"])[0],2)
        self.assertEqual(initial,[[0,0,0,1,2]])

    def test_cache_ablation_recomputes_identical_random_probes(self):
        from collections import Counter
        grid = Grid(3,2,set(range(6)))
        initial = [[0,3,4,1],[1,0]]
        draws = []

        def probe(grid, paths, goals, distances, critical, horizon, rng, deadline):
            draws.append(rng.random())
            return Counter()

        with patch("deadline_method.trajectory_blockers",side_effect=probe):
            on = solve(grid,[0,1],[1,0],seconds=0.05,initial_paths=initial,enhanced=True)
        self.assertEqual(len(draws),1)
        self.assertTrue(any(e.get("prediction",{}).get("cache")=="hit" for e in on["iterations"]))
        draws.clear()
        with patch("deadline_method.trajectory_blockers",side_effect=probe):
            off = solve(grid,[0,1],[1,0],seconds=0.05,initial_paths=initial,
                        enhanced=True,cache_enabled=False)
        self.assertGreater(len(draws),1)
        self.assertEqual(len(set(draws)),1)
        self.assertTrue(validate(grid,[0,1],[1,0],off["paths"])["valid"])


if __name__ == "__main__":
    unittest.main()
