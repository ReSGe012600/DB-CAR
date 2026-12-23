import sys
from pathlib import Path
import time
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mapf import Grid, Reservations, astar, metrics, solve, validate


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.grid = Grid(3, 2, set(range(6)))

    def test_validator_rejects_conflicts_and_bad_moves(self):
        self.assertFalse(validate(self.grid, [0, 2], [1, 1], [[0, 1], [2, 1]])["valid"])
        self.assertFalse(validate(self.grid, [0, 1], [1, 0], [[0, 1], [1, 0]])["valid"])
        self.assertFalse(validate(self.grid, [0], [2], [[0, 2]])["valid"])
        # The first agent remains at its goal while the other passes later.
        self.assertFalse(validate(self.grid, [0, 2], [0, 3], [[0], [2, 1, 0, 3]])["valid"])

    def test_wait_and_safe_terminal_occupancy(self):
        r = Reservations(8)
        r.add([2, 1, 0, 3])
        deadline = time.perf_counter()+1
        dist = self.grid.distances(1, deadline)
        path = astar(self.grid, 4, 1, dist, 8, r, {}, deadline)
        self.assertIsNotNone(path)
        self.assertTrue(validate(self.grid, [2, 4], [3, 1], [[2, 1, 0, 3], path])["valid"])

    def test_solver_swap_requires_detour(self):
        result = solve(self.grid, [0, 1], [1, 0], seconds=0.2, pricing=False)
        self.assertIsNotNone(result["paths"])
        self.assertTrue(validate(self.grid, [0, 1], [1, 0], result["paths"])["valid"])
        self.assertGreaterEqual(metrics(result["paths"])[0], 3)

    def test_disconnected_and_lower_bound(self):
        grid = Grid(3, 1, {0, 2})
        self.assertEqual(solve(grid, [0], [2])["status"], "disconnected")
        result = solve(self.grid, [0], [2], seconds=0.2)
        self.assertEqual(result["lower_bound"], 2)
        self.assertEqual(metrics(result["paths"]), (2, 2))

    def test_metric_final_arrival(self):
        self.assertEqual(metrics([[0, 1, 1, 1], [3, 4, 5]]), (2, 3))

    def test_reservation_latest_visit_is_order_independent(self):
        r = Reservations(8)
        r.add([0, 1, 2, 5, 4])
        r.add([3, 4, 1])
        self.assertEqual(r.last_visit[4], 8)
        deadline = time.perf_counter()+1
        path = astar(self.grid, 0, 4, self.grid.distances(4, deadline),
                     8, r, {}, deadline)
        self.assertIsNone(path)


if __name__ == "__main__":
    unittest.main()
