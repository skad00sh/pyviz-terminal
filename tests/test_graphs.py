import unittest

from pyviz_terminal.app import trace_code
from pyviz_terminal.graphs import GraphFinder, without_graphs
from pyviz_terminal.leetcode import trace_problem
from tests.graph_programs import COURSES, DIJKSTRA, PATHS
from tests.programs import solution


class GraphFinderTest(unittest.TestCase):
    def find(self, code, text=None):
        """The finder, and the graphs of each step that has one."""
        steps = (trace_problem(code, text) if text else trace_code(code))[0]
        finder = GraphFinder(code, steps)
        found = [(step, finder.at(step)) for step in steps]
        return finder, [(s, g, *g.values()) for s, g in found if g]

    def test_breadth_first_search(self):
        finder, found = self.find(PATHS, "[[1,2],[0,3],[0],[1]], 0")
        (summary,) = finder.summary.values()
        self.assertFalse(summary["directed"])
        self.assertEqual(summary["nodes"], ["0", "1", "2", "3"])
        seen = [dict(graph["visited"]).get("seen") for *_, graph in found]
        self.assertEqual(seen[-1], ["0", "1", "2", "3"])
        self.assertIn(["0", "1"], seen)
        edges = {graph["active"] for *_, graph in found}
        self.assertEqual(
            edges,
            {None, ("0", "1"), ("0", "2"), ("1", "0"), ("1", "3"), ("2", "0"),
             ("3", "1")},
        )
        marks = [dict(graph["marks"]) for *_, graph in found]
        self.assertIn({"node": "1", "nei": "3"}, marks)

    def test_large_graph_is_cut_off(self):
        ring = [[(i - 1) % 20, (i + 1) % 20] for i in range(20)]
        finder, found = self.find(PATHS, f"{ring}, 0")
        (summary,) = finder.summary.values()
        self.assertFalse(summary["directed"])
        self.assertEqual(len(summary["nodes"]), 14)  # 12, and 2 next to them.

    def test_graph_built_from_edges(self):
        finder, found = self.find(COURSES, "3, [[1,0],[2,1]]")
        (summary,) = finder.summary.values()
        self.assertTrue(summary["directed"])
        self.assertEqual(summary["edges"], [("0", "1"), ("1", "2")])
        # The graph grows as edges are added.
        self.assertEqual(
            sorted({len(graph["edges"]) for *_, graph in found}), [0, 1, 2]
        )
        names = {name for *_, g in found for name, _ in g["visited"]}
        self.assertEqual(names, {"path", "done"})
        self.assertIn(
            {"path": ["0", "1"], "done": ["2"]},
            [dict(graph["visited"]) for *_, graph in found],
        )

    def test_weights(self):
        _, found = self.find(DIJKSTRA, "[[2,1,7],[2,3,9]], 3, 2")
        self.assertEqual(
            found[-1][-1]["edges"], [("2", "1", "7"), ("2", "3", "9")]
        )
        code = (
            "graph = {'a': {'b': 5}, 'b': {}}\nfor n in graph:\n"
            "    for m, w in graph[n].items():\n        x = m\n"
        )
        graph = self.find(code)[1][-1][-1]
        self.assertEqual(graph["edges"], [("'a'", "'b'", "5")])

    def test_lists_that_are_not_graphs(self):
        programs = {
            "grid": (
                "f(self, grid)",
                "total = 0\nfor r in range(len(grid)):\n"
                "    for cell in grid[r]:\n        total += cell\n"
                "return total",
                "[[0,1],[1,0]]",
            ),
            "matrix called graph": (
                "f(self, graph)", "x = graph[0][1]\nreturn x",
                "[[1,1,0],[1,1,0],[0,0,1]]",
            ),
            "numbers out of range": (
                "f(self, graph)", "x = graph[0]\nreturn x", "[[1,5],[0]]",
            ),
            "groups of words": (
                "f(self, words)",
                "groups = defaultdict(list)\nfor w in words:\n"
                "    groups[len(w)].append(w)\nout = []\nfor k in groups:\n"
                "    for w in groups[k]:\n        out.append(w)\nreturn out",
                '["a","bb","c"]',
            ),
            "no lists": ("f(self, n)", "graph = n\nreturn graph", "3"),
        }
        for name, (signature, body, text) in programs.items():
            with self.subTest(name):
                self.assertEqual(self.find(solution(signature, body), text)[1], [])

    def test_graph_in_a_field(self):
        code = (
            "class S:\n    def __init__(self):\n"
            "        self.graph = {0: [1], 1: [0]}\n        self.seen = set()\n"
            "    def dfs(self, node):\n        self.seen.add(node)\n"
            "        for nei in self.graph[node]:\n"
            "            if nei not in self.seen:\n"
            "                self.dfs(nei)\nS().dfs(0)\n"
        )
        graph = self.find(code)[1][-1][-1]
        self.assertEqual(graph["visited"], [("seen", ["0", "1"])])

    def test_rows_are_kept_if_a_variable_has_them(self):
        code = solution(
            "f(self, graph)", "row = graph[1]\nx = len(row)\nreturn x"
        )
        _, found = self.find(code, "[[1],[0]]")
        kept = [len(without_graphs(step, graphs)) for step, graphs, _ in found]
        self.assertEqual((kept[0], kept[-1]), (1, 2))

    def test_unreadable_code(self):
        self.assertEqual(GraphFinder("x = = 1", []).summary, {})


if __name__ == "__main__":
    unittest.main()
