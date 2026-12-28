import time
import unittest
from unittest import mock

from pyviz_terminal import app
from pyviz_terminal.app import trace_code


def results(steps):
    """The steps that are not plain lines, as (function, event, result)."""
    return [
        (step["func"], step["event"], step["result"])
        for step in steps
        if step["event"] != "line"
    ]


def printed(steps, output):
    return [output[: step["printed"]] for step in steps]


END = ("<module>", "end", None)


class ReturnsTest(unittest.TestCase):
    def test_recursion_returns_innermost_first(self):
        steps, _ = trace_code(
            "def f(n):\n"
            "    if n == 0:\n"
            "        return 0\n"
            "    return n + f(n - 1)\n"
            "f(2)\n"
        )
        values = [("f", "Return value", text) for text in "013"]
        self.assertEqual(results(steps), values + [END])

    def test_generator_yields(self):
        steps, _ = trace_code(
            "def g():\n    yield 1\n    yield 2\nfor x in g():\n    print(x)\n"
        )
        self.assertEqual(
            results(steps),
            [
                ("g", "Yielded value", "1"),
                ("g", "Yielded value", "2"),
                ("g", "Return value", "None"),
                END,
            ],
        )

    def test_abandoned_generator_does_not_yield_none(self):
        steps, _ = trace_code(
            "def g():\n    yield 1\n    yield 2\n"
            "def h():\n    for x in g():\n        break\n    return 3\n"
            "h()\n"
        )
        self.assertEqual(
            results(steps),
            [("g", "Yielded value", "1"), ("h", "Return value", "3"), END],
        )

    def test_exception_is_not_a_return(self):
        steps, output = trace_code(
            "def bad():\n"
            '    print("x", end="")\n'
            '    raise ValueError("no")\n'
            "bad()\n"
        )
        self.assertEqual(results(steps), [])
        self.assertEqual(output, "x\nRuntimeError: no")

    def test_handled_exception_lambda_and_skipped_results(self):
        steps, _ = trace_code(
            "def safe():\n"
            "    try:\n"
            "        return 1 // 0\n"
            "    except ZeroDivisionError:\n"
            "        return -1\n"
            "    finally:\n"
            "        x = 1\n"
            "class A:\n"
            "    def __init__(self):\n"
            "        self.y = [i for i in range(2)]\n"
            "A()\n"
            "k = lambda: 5\n"
            "k()\n"
            "safe()\n"
        )
        self.assertEqual(
            results(steps),
            [
                ("<lambda>", "Return value", "5"),
                ("safe", "Return value", "-1"),
                END,
            ],
        )


class OutputTest(unittest.TestCase):
    def test_output_grows_with_the_steps(self):
        steps, output = trace_code('print("a")\nx = 1\nprint("b")\n')
        self.assertEqual(
            printed(steps, output), ["", "a\n", "a\n", "a\nb"]
        )

    def test_stderr_is_in_order(self):
        _, output = trace_code(
            "import sys\n"
            'print("\\n  \u00e9\U0001f600")\n'
            'print("err", file=sys.stderr)\n'
            'print("z")\n'
        )
        self.assertEqual(output, "\n  \u00e9\U0001f600\nerr\nz")

    def test_error_is_shown_only_at_the_last_step(self):
        steps, output = trace_code('print("a")\nx = 1 // 0\n')
        *before, last = printed(steps, output)
        self.assertIn("RuntimeError", last)
        self.assertNotIn("RuntimeError", "".join(before))

    def test_syntax_error(self):
        steps, output = trace_code("x = = 1")
        self.assertEqual(steps, [])
        self.assertIn("SyntaxError", output)

    def test_exit_ends_the_program_quietly(self):
        _, output = trace_code("print(1)\nraise SystemExit\nprint(2)\n")
        self.assertEqual(output, "1")


class ObjectsTest(unittest.TestCase):
    def test_shared_and_circular_references(self):
        steps, _ = trace_code("a = []\nb = a\na.append(a)\n")
        variables = dict(steps[-1]["frames"][0]["vars"])
        self.assertEqual(variables["a"], variables["b"])
        entry = steps[-1]["heap"][variables["a"]["ref"]]
        self.assertEqual(entry["items"], [(0, variables["a"])])

    def test_user_code_is_not_executed_to_draw_an_object(self):
        steps, output = trace_code(
            "class P:\n"
            '    __slots__ = ("x", "y")\n'
            "    def __init__(self):\n"
            "        self.x = 1\n"
            "class Q:\n"
            "    @property\n"
            "    def boom(self):\n"
            '        print("SIDE EFFECT")\n'
            "    def __init__(self):\n"
            "        self.v = P()\n"
            "    def __repr__(self):\n"
            '        raise RuntimeError("no")\n'
            "q = Q()\n"
            'print("ok")\n'
        )
        self.assertEqual(output, "ok")
        entries = {e["type"]: e for e in steps[-1]["heap"].values()}
        self.assertEqual(entries["P"]["items"], [("x", {"text": "1"})])
        self.assertEqual([k for k, _ in entries["Q"]["items"]], ["v"])

    def test_big_data_is_cut(self):
        steps, _ = trace_code(
            "a = list(range(10000))\nh = 0\nfor i in range(300):\n    h = [h]\n"
        )
        heap = steps[-1]["heap"]
        self.assertEqual(len(heap), app.MAX_OBJECTS)
        for entry in heap.values():
            self.assertLessEqual(len(entry["items"]), app.MAX_ITEMS)
        big = heap[dict(steps[-1]["frames"][0]["vars"])["a"]["ref"]]
        self.assertEqual(big["hidden"], 10000 - app.MAX_ITEMS)


class ClosuresTest(unittest.TestCase):
    """Variables borrowed from an outer function are drawn only once."""

    @staticmethod
    def names(step):
        return [[name for name, _ in f["vars"]] for f in step["frames"]]

    @staticmethod
    def deepest(steps):
        return max(
            steps, key=lambda s: len(s["frames"]) + s["hidden_frames"]
        )

    def test_borrowed_variables_are_hidden(self):
        steps, _ = trace_code(
            "def go(nums):\n"
            "    out, count = [], 0\n"
            "    def dfs(i):\n"
            "        nonlocal count\n"
            "        count += 1\n"
            "        if i == len(nums):\n"
            "            out.append(i)\n"
            "            return\n"
            "        dfs(i + 1)\n"
            "    dfs(0)\n"
            "    return count\n"
            "go([1, 2])\n"
        )
        step = self.deepest(steps)
        _, outer, *inner = self.names(step)
        self.assertEqual(set(outer), {"nums", "out", "count"})
        self.assertEqual(inner, [["i"]] * 3)
        # The Locals tab still lists them.
        self.assertLessEqual({"out", "count", "nums"}, step["locals"].keys())
        # The outer frame follows changes made by the inner calls.
        counts = [
            dict(s["frames"][1]["vars"])["count"]["text"]
            for s in steps
            if s["func"] == "dfs"
        ]
        self.assertEqual(counts[-1], "3")

    def test_kept_when_the_outer_function_has_returned(self):
        steps, _ = trace_code(
            "def make():\n"
            "    total = []\n"
            "    def add(x):\n"
            "        total.append(x)\n"
            "    return add\n"
            "make()(1)\n"
        )
        step = next(s for s in steps if s["func"] == "add")
        self.assertIn("total", self.names(step)[-1])

    def test_kept_when_another_call_of_the_outer_function_runs(self):
        steps, _ = trace_code(
            "def make(prev):\n"
            "    t = [prev]\n"
            "    def add():\n"
            "        return t\n"
            "    if prev: prev()\n"
            "    return add\n"
            "f = make(None)\n"
            "make(f)\n"
        )
        step = next(s for s in steps if s["func"] == "add")
        self.assertIn("t", self.names(step)[-1])

    def test_kept_when_the_outer_frame_is_cut_from_a_deep_stack(self):
        steps, _ = trace_code(
            "def outer():\n"
            "    b = []\n"
            "    def r(n):\n"
            "        b.append(n)\n"
            "        if n: r(n - 1)\n"
            "    r(30)\n"
            "outer()\n"
        )
        step = self.deepest(steps)
        self.assertEqual(len(step["frames"]), app.MAX_FRAMES)
        self.assertEqual(step["hidden_frames"], 32 + 1 - app.MAX_FRAMES)
        self.assertIn("b", self.names(step)[-1])


class LimitsTest(unittest.TestCase):
    def trace(self, code, limit):
        with mock.patch.object(app, "TIME_LIMIT", limit):
            return trace_code(code)

    def assert_next_run_works(self):
        steps, output = trace_code("x = 1\nprint(x)\n")
        self.assertEqual((len(steps), output), (3, "1"))

    def test_step_limit(self):
        for code in (
            "while True:\n    pass\n",
            # The limit must get past `except Exception`.
            "try:\n"
            "    while True:\n"
            "        x = 1\n"
            "except Exception:\n"
            "    print('caught')\n",
        ):
            with self.subTest(code=code):
                steps, output = trace_code(code)
                self.assertEqual(len(steps), app.MAX_STEPS)
                self.assertIn("Step limit", output)
                self.assertNotIn("caught", output)

    def test_loop_on_one_line_ends(self):
        # Python 3.10 and 3.11 report no new line here, so only the time
        # limit ends it. Other versions reach the step limit first.
        _, output = self.trace("while True: pass\n", 0.5)
        self.assertRegex(output, "(Step|Time) limit")
        self.assert_next_run_works()

    def test_code_that_catches_everything_is_given_up_on(self):
        # Ends by itself in the end, so that it does not slow other tests.
        code = (
            "import time\n"
            "end = time.time() + 5\n"
            "while time.time() < end:\n"
            "    try:\n"
            "        while time.time() < end: pass\n"
            "    except:\n"
            "        pass\n"
        )
        start = time.time()
        _, output = self.trace(code, 0.3)
        self.assertRegex(output, "(Step|Time) limit")
        self.assertLess(time.time() - start, 4.8)
        self.addCleanup(time.sleep, max(0, start + 5.5 - time.time()))

    def test_sleep_is_given_up_on(self):
        start = time.time()
        _, output = self.trace("import time\ntime.sleep(5)\n", 0.3)
        self.assertIn("Time limit", output)
        self.assertLess(time.time() - start, 4.8)
        # Python 3.11 cannot trace other code until the sleep is over.
        self.addCleanup(time.sleep, max(0, start + 5.5 - time.time()))

    def test_late_time_limit_does_not_hit_the_next_run(self):
        busy = (
            "import time\n"
            "end = time.perf_counter() + 0.006\n"
            "while time.perf_counter() < end: pass\n"
        )
        for i in range(200):
            self.trace(busy, 0.004 + (i % 30) * 0.0002)
            self.assert_next_run_works()


if __name__ == "__main__":
    unittest.main()
