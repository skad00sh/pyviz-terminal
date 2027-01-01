import unittest

from pyviz_terminal.app import trace_code
from pyviz_terminal.calls import is_recursive, pack_calls
from pyviz_terminal.leetcode import trace_problem
from tests.programs import LRU_CACHE, LRU_CALLS, TREE_NODE, solution

FIB = solution(
    "fib(self, n)",
    "if n < 2:\n    return n\nreturn self.fib(n - 1) + self.fib(n - 2)",
)


def tree(calls):
    """Each call as (label, label of its caller, result)."""
    labels = [call["label"] for call in calls]
    return [
        (
            call["label"],
            None if call["parent"] is None else labels[call["parent"]],
            call["result"],
        )
        for call in calls
    ]


class CallsTest(unittest.TestCase):
    def calls(self, code, steps=None):
        return pack_calls(steps or trace_code(code)[0])

    def test_recursion(self):
        steps = trace_problem(FIB, "3")[0]
        calls, shown = self.calls(FIB, steps)
        self.assertEqual(
            tree(calls),
            [
                ("fib(3)", None, "2"),
                ("fib(2)", "fib(3)", "1"),
                ("fib(1)", "fib(2)", "1"),
                ("fib(0)", "fib(2)", "0"),
                ("fib(1)", "fib(3)", "1"),
            ],
        )
        self.assertTrue(is_recursive(calls))
        self.assertEqual(calls[0]["last"], len(steps) - 1)
        # While fib(0) runs, its caller shows what fib(1) returned.
        outer, caller, running = shown[calls[3]["start"]]
        self.assertEqual(outer["calls"], "fib(2)")
        self.assertEqual(caller["calls"], "fib(0)")
        self.assertEqual(caller["notes"], [["fib(1)", "1"]])
        self.assertEqual((running["calls"], running["notes"]), (None, []))
        # Both results are there when it adds them up and returns.
        self.assertEqual(
            shown[calls[1]["end"]][-1]["notes"],
            [["fib(1)", "1"], ["fib(0)", "0"]],
        )

    def test_results_go_away_on_the_next_line(self):
        code = "def g():\n    return 5\ndef f():\n    a = g()\n    b = 1\nf()\n"
        steps = trace_code(code)[0]
        _, shown = self.calls(code, steps)
        notes = {
            step["lineno"]: views[-1]["notes"]
            for step, views in zip(steps, shown)
            if step["func"] == "f" and step["event"] == "line"
        }
        self.assertEqual(notes, {4: [], 5: []})

    def test_labels(self):
        code = TREE_NODE + (
            "def f(a, *rest, k=1):\n    return a\n"
            "class C:\n    def m(self, node):\n        node = None\n"
            "        return node\n"
            "f([1, 2, 3, 4, 5, 6], 7, k='x')\nC().m(TreeNode(9))\n"
            "(lambda v: v)(2)\n"
        )
        labels = [call["label"] for call in self.calls(code)[0]]
        self.assertEqual(
            labels,
            ["f([1, 2, 3,..., 'x')", "TreeNode(9, None, None)",
             "m(TreeNode(9))", "<lambda>(2)"],
        )

    def test_repeated_calls_are_not_recursion(self):
        programs = {
            "def f(n):\n    return n\nf(1)\nf(2)\n": False,
            "def f(n):\n    return n\ndef g(n):\n    return f(n)\ng(1)\n": False,
            "def f(n):\n    return g(n)\n"
            "def g(n):\n    return n and f(n - 1)\nf(1)\n": True,
            "class A:\n    def go(self):\n        return 1\n"
            "class B:\n    def go(self):\n        return A().go()\n"
            "B().go()\n": False,
            "def f(n):\n    return [f(i) for i in range(n)]\nf(2)\n": True,
        }
        for code, expected in programs.items():
            with self.subTest(code):
                self.assertEqual(is_recursive(self.calls(code)[0]), expected)

        steps = trace_problem(LRU_CACHE, LRU_CALLS)[0]
        self.assertFalse(is_recursive(self.calls("", steps)[0]))

    def test_a_generator_is_one_call(self):
        code = (
            "def g(n):\n    yield n\n    yield n + 1\n"
            "for x in g(1):\n    y = x\nfor x in g(5):\n    y = x\n"
        )
        labels = [call["label"] for call in self.calls(code)[0]]
        self.assertEqual(labels, ["g(1)", "g(5)"])

    def test_exceptions_end_a_call_without_a_result(self):
        code = (
            "def f(n):\n    if n == 0:\n        raise ValueError\n"
            "    f(n - 1)\ntry:\n    f(2)\nexcept ValueError:\n    x = 1\ny = 2\n"
        )
        steps = trace_code(code)[0]
        calls, _ = self.calls(code, steps)
        self.assertEqual([c["result"] for c in calls], [None] * 3)
        self.assertTrue(all(c["last"] < len(steps) - 1 for c in calls))

    def test_callers_in_the_hidden_part_of_a_deep_stack(self):
        code = "def f(n):\n    return n and f(n - 1)\nf(60)\n"
        calls, shown = self.calls(code)
        self.assertEqual(len(calls), 61)
        self.assertEqual(
            [call["parent"] for call in calls], [None] + list(range(60))
        )
        self.assertGreater(calls[30]["last"], calls[40]["last"])
        deepest = shown[calls[60]["start"]]
        self.assertIsNone(deepest[0]["calls"])


if __name__ == "__main__":
    unittest.main()
