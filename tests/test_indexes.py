import unittest

from pyviz_terminal.app import trace_code
from pyviz_terminal.indexes import IndexFinder
from pyviz_terminal.leetcode import trace_problem
from tests.programs import TWO_SUM, solution


class IndexFinderTest(unittest.TestCase):
    def marks(self, code, steps):
        """Every (variable, list contents, position) seen during the run."""
        finder, seen = IndexFinder(code), set()
        for step in steps:
            for name, object_id, place in finder.at(step):
                items = step["heap"][object_id]["items"]
                text = ",".join(v.get("text", "*") for _, v in items)
                seen.add((name, text, place))
        return seen

    def solve(self, signature, body, text):
        code = solution(signature, body)
        return self.marks(code, trace_problem(code, text)[0])

    def run_code(self, code):
        return self.marks(code, trace_code(code)[0])

    def test_loops(self):
        steps = trace_problem(TWO_SUM, "[3,4,3], 6")[0]
        self.assertEqual(
            self.marks(TWO_SUM, steps), {("i", "3,4,3", i) for i in range(3)}
        )
        self.assertEqual(
            self.run_code("a = [5, 6]\nfor i in range(len(a)):\n    pass\n"),
            {("i", "5,6", 0), ("i", "5,6", 1)},
        )

    def test_binary_search_shows_both_ends(self):
        for middle in ("(lo + hi) // 2", "lo + (hi - lo) // 2", "lo + hi >> 1"):
            with self.subTest(middle):
                marks = self.solve(
                    "search(self, nums, target)",
                    "lo, hi = 0, len(nums) - 1\nwhile lo < hi:\n"
                    f"    mid = {middle}\n    if nums[mid] < target:\n"
                    "        lo = mid + 1\n    else:\n        hi = mid\n"
                    "return lo",
                    "[1,3,5], 3",
                )
                names = {(name, place) for name, _, place in marks}
                self.assertEqual(
                    names,
                    {("lo", 0), ("hi", 2), ("mid", 1), ("hi", 1), ("mid", 0),
                     ("lo", 1)},
                )

    def test_offsets_are_not_indexes(self):
        marks = self.run_code(
            "dp = [0, 0, 0, 0]\ni = 3\nk = 2\nx = dp[i - k] + dp[1 + k]\ny = 1\n"
        )
        self.assertEqual({(m[0], m[2]) for m in marks}, {("i", 3), ("k", 2)})
        self.assertEqual(
            {m[0] for m in self.run_code("a = [1, 2]\nc = 1\nb = a[-c]\nx = 1\n")},
            set(),
        )

    def test_grid_rows_and_fields(self):
        self.assertEqual(
            self.run_code("g = [[1, 2], [3, 4]]\nr = 1\nc = 0\nx = g[r][c]\n"),
            {("r", "*,*", 1), ("c", "3,4", 0)},
        )
        self.assertIn(
            ("i", "7,8", 1),
            self.run_code(
                "class H:\n    def __init__(self):\n        self.a = [7, 8]\n"
                "    def get(self, i):\n        return self.a[i]\nH().get(1)\n"
            ),
        )

    def test_list_of_an_outer_function(self):
        marks = self.solve(
            "f(self, nums)",
            "def go(i):\n    if i < len(nums):\n        nums[i]\n"
            "        go(i + 1)\ngo(0)",
            "[4,5]",
        )
        self.assertEqual(marks, {("i", "4,5", 0), ("i", "4,5", 1)})

    def test_other_uses_are_left_out(self):
        programs = (
            "d = {1: 2}\nk = 1\nx = d[k]\ny = 1\n",  # a dict
            "a = [1, 2]\ni = 2\nb = a[i:]\ny = 1\n",  # past the end
            "a = [1, 2]\ni = True\nb = a[i]\ny = 1\n",  # not a number
            "a = [1]\nfor n, v in enumerate(a, 1):\n    pass\n",  # a count
        )
        for code in programs:
            with self.subTest(code):
                self.assertEqual(self.run_code(code), set())

    def test_a_local_list_does_not_borrow_the_callers(self):
        code = (
            "def f(i):\n    x = 1\n    a = [8, 9]\n    return a[i]\n"
            "a = [1, 2]\nf(0)\n"
        )
        self.assertEqual(self.run_code(code), {("i", "8,9", 0)})

    def test_unreadable_code(self):
        self.assertEqual(IndexFinder("x = = 1").module[2], [])


if __name__ == "__main__":
    unittest.main()
