import unittest

from pyviz_terminal.diagram import DOWN, LEFT, RIGHT, UP, Diagram, Router
from pyviz_terminal.leetcode import trace_problem
from tests.programs import (
    LIST_NODE,
    LRU_CACHE,
    LRU_CALLS,
    REVERSE_BODY,
    TREE_NODE,
    solution,
)


def make_diagram(code, text=""):
    steps, _, _ = trace_problem(code, text)
    numbers = {}
    for step in steps:
        for object_id, entry in step["heap"].items():
            key = (object_id, entry["type"])
            numbers.setdefault(key, len(numbers) + 1)
    return Diagram(steps, numbers)


def draw(diagram, index):
    lines = diagram.draw(index % len(diagram.steps)).lines()
    return ["".join(text for text, _ in line).rstrip() for line in lines]


class DrawingTest(unittest.TestCase):
    maxDiff = None

    def test_reversing_a_list_moves_only_the_arrows(self):
        diagram = make_diagram(
            solution("rev(self, head: ListNode)", REVERSE_BODY), "[1,2,3]"
        )
        self.assertEqual(
            draw(diagram, 0),
            """\
┌ rev ─────────────────────┐      ┌ #1 ListNode ─┐     ┌ #2 ListNode ─┐     ┌ #3 ListNode ─┐
│ self  Solution()         │      │ val   1      │     │ val   2      │     │ val   3      │
│ head                     ●─────▶│ next         ●────▶│ next         ●────▶│ next  None   │
└──────────────────────────┘      └──────────────┘     └──────────────┘     └──────────────┘""".splitlines(),
        )
        later = draw(diagram, 6)
        self.assertEqual(later[0], draw(diagram, 0)[0])
        self.assertIn("next  None   │◀", later[2])

    def test_object_that_contains_itself(self):
        self.assertEqual(
            draw(make_diagram("a = []\na.append(a)\n"), -1),
            """\
┌ Global frame ─┐      ┌ #1 list ─┐
│ a             ●─────▶│ 0        ●┐
└───────────────┘      └──────────┘│
                                 ▲ │
                                 └─┘""".splitlines(),
        )

    def test_grid_is_one_box(self):
        text = "\n".join(draw(make_diagram("g = [[1, 0], [0, 10]]\nx = 1\n"), -1))
        self.assertIn("│    0  1  │", text)
        self.assertIn("│ 1  0  10 │", text)
        self.assertNotIn("#2", text)

    def test_running_function_is_on_top_and_long_stacks_are_cut(self):
        diagram = make_diagram("def f(n):\n    if n:\n        f(n - 1)\nf(12)\n")
        deepest = max(
            range(len(diagram.steps)),
            key=lambda i: len(diagram.steps[i]["frames"]),
        )
        lines = draw(diagram, deepest)
        self.assertRegex(lines[1], r"│ n  0 +│")
        self.assertEqual(lines[-1].strip(), "… 8 more calls")

    def test_wide_characters_keep_the_borders_straight(self):
        lines = draw(make_diagram("s = '日本'\nt = 'ab'\n"), -1)
        self.assertEqual(lines[1], "│ s  '日本'     │")
        self.assertEqual(lines[2], "│ t  'ab'       │")


class LayoutTest(unittest.TestCase):
    def test_boxes_never_overlap_and_all_links_are_drawn(self):
        reverse = solution("rev(self, head: ListNode)", REVERSE_BODY)
        programs = {
            "lru cache": (LRU_CACHE, LRU_CALLS),
            "reverse": (reverse, "[1,2,3,4]"),
            "tree": (
                TREE_NODE
                + "t = TreeNode(1, TreeNode(2, TreeNode(3)), TreeNode(4))\nx = t\n",
                "",
            ),
            "come and go": (
                "a = []\nfor i in range(40):\n    b = [i, [i]]\n"
                "    a = a[-3:] + [b]\n    c = {i: a}\n",
                "",
            ),
            "boxes grow": (
                "a = []\nb = {}\nc = [1]\nfor i in range(12):\n"
                "    a.append(i * 100)\n    b[i] = c\n",
                "",
            ),
            "long list": (
                LIST_NODE
                + "h = None\nfor i in range(40):\n    h = ListNode(i, h)\n",
                "",
            ),
        }
        for name, (code, text) in programs.items():
            with self.subTest(name):
                diagram = make_diagram(code, text)
                jump = max(1, len(diagram.steps) // 50)
                for index in range(0, len(diagram.steps), jump):
                    self.check_boxes(diagram, diagram.steps[index])
                    # "→#3" would mean that there was no way for an arrow.
                    self.assertNotIn("→#", "".join(draw(diagram, index)))

    def check_boxes(self, diagram, step):
        used = set()
        for object_id in diagram.visible(step):
            number = diagram.number(step["heap"], object_id)
            x, y, width, height = diagram.homes[number]
            self.assertGreaterEqual(x, diagram.left)
            cells = {
                (i, j)
                for i in range(x, x + width)
                for j in range(y, y + height)
            }
            self.assertFalse(used & cells)
            used |= cells


class RouterTest(unittest.TestCase):
    def test_goes_around_a_box(self):
        router = Router(30, 10)
        router.block(10, 0, 5, 6)
        router.block(20, 0, 5, 4)
        self.assertTrue(router.connect(0, 2, "b", (20, 0, 5, 4), "", False))
        self.assertFalse(router.blocked & set(router.used))
        self.assertEqual(router.heads, {(19, 2): (RIGHT, "b", "")})

    def test_other_arrows_are_only_crossed(self):
        router = Router(30, 12)
        router.block(20, 5, 5, 4)
        router.block(10, 9, 5, 3)
        self.assertTrue(router.connect(0, 6, "right", (20, 5, 5, 4), "", False))
        self.assertTrue(router.connect(0, 2, "low", (10, 9, 5, 3), "", False))
        shared = [lines for lines in router.used.values() if len(lines) > 1]
        self.assertEqual(len(shared), 1)
        self.assertEqual(
            {name: line[0] for name, line in shared[0].items()},
            {"right": LEFT | RIGHT, "low": UP | DOWN},
        )

    def test_reports_when_there_is_no_way(self):
        router = Router(20, 5)
        router.block(8, 0, 2, 5)
        router.block(12, 0, 5, 4)
        self.assertFalse(router.connect(0, 2, "a", (12, 0, 5, 4), "", False))
        self.assertFalse(router.used)


if __name__ == "__main__":
    unittest.main()
