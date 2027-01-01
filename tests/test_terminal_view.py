import unittest
from itertools import product

try:
    import curses  # noqa: F401
except ImportError:
    raise unittest.SkipTest("needs curses")

from pyviz_terminal.leetcode import trace_problem
from pyviz_terminal.terminal import (
    Run,
    cut_line,
    line_width,
    plan_areas,
    render_code,
    render_frames,
    render_objects,
    render_title,
)
from tests.programs import (
    LIST_NODE,
    LRU_CACHE,
    LRU_CALLS,
    REVERSE_BODY,
    TREE_NODE,
    solution,
)

REVERSE = solution("rev(self, head: ListNode)", REVERSE_BODY)


def plain(lines):
    return "\n".join("".join(t for t, _ in line).rstrip() for line in lines)


class ObjectsTest(unittest.TestCase):
    maxDiff = None

    def objects(self, code, text="", step=-1, width=70):
        steps, _, _ = trace_problem(code, text)
        return plain(render_objects(steps[step], Run(steps), width))

    def test_linked_list_and_the_variables_pointing_at_it(self):
        self.assertEqual(
            self.objects(REVERSE, "[1,2,3]", 0),
            "ListNode\n  #1 1 → #2 2 → #3 3 → None\n  head",
        )
        # Numbers stay the same when the links change.
        self.assertEqual(
            self.objects(REVERSE, "[1,2,3]", 6),
            "ListNode\n  #2 2 → #1 1 → None\n  p\n\n"
            "ListNode\n  #3 3 → None\n  head",
        )

    def test_circular_list(self):
        code = LIST_NODE + "a = ListNode(1)\nb = ListNode(2, a)\na.next = b\n"
        self.assertEqual(
            self.objects(code), "ListNode\n  #1 1 → #2 2 →#1\n  a      b"
        )

    def test_doubly_linked_list(self):
        steps, _, _ = trace_problem(LRU_CACHE, LRU_CALLS)
        text = plain(render_objects(steps[-1], Run(steps), 100))
        self.assertRegex(
            text,
            r"key=0 val=0 ⇄ #\d+ key=4 val=4 ⇄ #\d+ key=3 val=3 ⇄ "
            r"#\d+ key=0 val=0 → None",
        )

    def test_tree(self):
        code = TREE_NODE + (
            "root = TreeNode(3, TreeNode(9), TreeNode(20, None, TreeNode(7)))\n"
        )
        lines = self.objects(code).splitlines()
        shape = [line.split("#")[0] for line in lines]
        self.assertEqual(
            shape,
            [
                "TreeNode",
                "  ",
                "  ├ left ",
                "  └ right ",
                "      ├ left None",
                "      └ right ",
            ],
        )
        self.assertTrue(lines[1].endswith(" 3 ◂ root"))
        self.assertTrue(lines[-1].endswith(" 7"))

    def test_tree_with_only_right_children(self):
        code = TREE_NODE + "t = TreeNode(1, None, TreeNode(2))\n"
        text = self.objects(code)
        self.assertIn("├ left None", text)
        self.assertIn("└ right #", text)

    def test_grid(self):
        self.assertEqual(
            self.objects("g = [[1, 0], [0, 10]]\nr = g[1]\n"),
            "#1 list ◂ g\n"
            "         0  1\n"
            "  0 #2 │1 │0  │\n"
            "  1 #3 │0 │10 │ ◂ r",
        )

    def test_list_dict_set_and_empty(self):
        self.assertEqual(
            self.objects("a = [5, 6]\nd = {1: a}\ns = {7}\ne = []\n"),
            "#1 list ◂ a\n    0   1\n  │ 5 │ 6 │\n\n"
            "#2 dict ◂ d  1: →#1\n\n#3 set ◂ s  7\n\n#4 list ◂ e  empty",
        )

    def test_every_object_is_drawn_once_within_the_width(self):
        programs = {
            "cycles": "a = []\na.append(a)\nb = [a, [a]]\nd = {}\nd[1] = d\n",
            "shared rows": "r = [1]\na = [r, r]\nb = [[2], r]\nc = [[3], r]\n",
            "deep tree": TREE_NODE
            + "t = None\nfor i in range(60):\n    t = TreeNode(i, t, None)\n"
            "u = TreeNode(1, None, t)\n",
            "long list": LIST_NODE
            + "h = None\nfor i in range(150):\n    h = ListNode(i, h)\n",
            "joined lists": LIST_NODE
            + "c = ListNode(3)\na = ListNode(1, c)\nb = ListNode(2, c)\n",
        }
        for name, code in programs.items():
            with self.subTest(name):
                steps, _, _ = trace_problem(code, "")
                run = Run(steps)
                for step in steps[:: max(1, len(steps) // 40)]:
                    lines = render_objects(step, run, 60)
                    self.assertLessEqual(max(map(line_width, lines), default=0), 60)
                    # Everything but a pointer ("→#1") is where it is drawn.
                    drawn = [
                        int(text.strip().strip("#"))
                        for line in lines
                        for text, style in line
                        if style == "ref" and text.strip().startswith("#")
                    ]
                    expected = [
                        run.numbers[key, entry["type"]]
                        for key, entry in step["heap"].items()
                    ]
                    self.assertEqual(sorted(drawn), sorted(expected))


class PanelsTest(unittest.TestCase):
    def test_frames(self):
        code = "def f(n):\n    a = [n]\n    if n:\n        f(n - 1)\nf(30)\n"
        steps, _, _ = trace_problem(code, "")
        step = max(steps, key=lambda s: len(s["frames"]) + s["hidden_frames"])
        lines = plain(render_frames(step, Run(steps))).splitlines()
        self.assertEqual(lines[0], "Global frame")
        self.assertEqual(lines[1], "… 26 more calls")
        self.assertRegex(lines[2], r"^f\(4\)  n=4  a=→#\d+ list$")
        self.assertEqual(lines[6], "f(0)")
        self.assertEqual(lines[7].split(), ["n", "0"])

    def test_title(self):
        steps, _, _ = trace_problem("def f():\n    return [1]\nf()\n", "")
        titles = [
            plain([render_title(steps, i, Run(steps))]) for i in range(len(steps))
        ]
        self.assertEqual(titles[0], "Step 1 of 5")
        self.assertEqual(titles[3], "Step 4 of 5 · f() returns →#1 list")
        self.assertEqual(titles[4], "Step 5 of 5 · finished")

    def test_code_follows_the_current_line(self):
        code = [f"line{i}" for i in range(1, 101)]
        for lineno in (1, 50, 100):
            lines = render_code(code, lineno, 10)
            self.assertEqual(len(lines), 10)
            current = [line for line in lines if line[0][1] == "current"]
            self.assertEqual(plain(current).split(), [str(lineno), f"line{lineno}"])

    def test_panels_do_not_overlap(self):
        for height in (12, 13, 24, 50):
            for width, has_output, is_diagram in product(
                (40, 69, 70, 89, 90, 200), (False, True), (False, True)
            ):
                with self.subTest(size=(height, width), diagram=is_diagram):
                    used = set()
                    areas = plan_areas(height, width, has_output, is_diagram)
                    for name, (y, x, rows, columns) in areas.items():
                        if name != "output":
                            self.assertGreaterEqual(rows, 3)
                        cells = {
                            (i, j)
                            for i in range(y, y + rows)
                            for j in range(x, x + columns)
                        }
                        self.assertFalse(used & cells)
                        used |= cells
                    rows = {i for i, _ in used}
                    self.assertEqual(rows, set(range(1, height - 2)))
                    self.assertEqual(max(j for _, j in used), width - 1)

    def test_wide_characters_are_measured(self):
        line = [("日本", ""), ("ab", "")]
        self.assertEqual(line_width(line), 6)
        self.assertEqual(plain([cut_line(line, 4)]), "日…")


if __name__ == "__main__":
    unittest.main()
