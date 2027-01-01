import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pyviz_terminal.app import trace_code
from pyviz_terminal.leetcode import trace_problem
from pyviz_terminal.viewer import build_viewer
from tests.graph_programs import COURSES, DIJKSTRA, PATHS
from tests.programs import (
    LIST_NODE,
    LRU_CACHE,
    LRU_CALLS,
    REVERSE_BODY,
    TREE_NODE,
    solution,
)

SCRIPT = Path(__file__).with_name("viewer_check.js")
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "needs Node.js")
class ViewerTest(unittest.TestCase):
    def view(self, code, steps, output, summary=None):
        """Run the page's script; it fails if a box moves or overlaps."""
        page = build_viewer(code, steps, output, summary)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "page.html")
            path.write_text(page, encoding="utf-8")
            result = subprocess.run(
                [NODE, str(SCRIPT), str(path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                timeout=60,
            )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.pages = json.loads(result.stdout)
        return self.pages["graph"]

    def view_code(self, code):
        return self.view(code, *trace_code(code))

    def places(self, view, type_name, field):
        """Position of each object of a type, by the value of one field."""
        return {
            item["fields"].get(field): (item["x"], item["y"])
            for item in view["objects"]
            if item["type"] == type_name
        }

    def test_boxes_stay_in_place(self):
        programs = {
            "cycle": LIST_NODE
            + "a = ListNode(1)\nb = ListNode(2, a)\na.next = b\n"
            "x = []\nx.append(x)\nd = {}\nd['d'] = d\nprint(1)\n",
            "containers": "from collections import deque, Counter\n"
            'g = [["1", "0"], ["0", "1"]]\n'
            "h = g\nq = deque([(0, 0)])\ns = {1, 2}\n"
            "d = {\"a<b&'\": [1]}\nc = Counter('aab')\ne = []\nx = 1\n",
            "deep stack": "def f(n):\n    if n:\n        f(n - 1)\nf(100)\n",
            "long list": LIST_NODE
            + "h = None\nfor i in range(150):\n    h = ListNode(i, h)\n",
            "objects come and go": "a = []\nfor i in range(300):\n"
            "    b = [i, [i]]\n    a = a[-3:] + [b]\n    c = {i: a}\n",
            "boxes grow": "a = []\nb = {}\nc = [1]\nfor i in range(12):\n"
            "    a.append(i * 100)\n    b[i] = c\n",
            "control characters": 's = "\\x00\\x01"\nk = {"\\x02": 1}\nx = 1\n',
        }
        for name, code in programs.items():
            with self.subTest(name):
                self.view_code(code)

    def test_code_cannot_break_out_of_the_page(self):
        self.view_code(
            's = "</script><!-- <script>alert(1)</script> & \\ud800"\n'
            'd = {"</script>": [s]}\nprint(s[:9])\n'
        )

    def test_linked_list_is_one_row_in_order(self):
        code = solution("rev(self, head: ListNode)", REVERSE_BODY)
        view = self.view(code, *trace_problem(code, "[1,2,3]"))
        places = self.places(view, "ListNode", "val")
        (x1, y1), (x2, y2), (x3, y3) = (places[key] for key in "123")
        self.assertTrue(x1 < x2 < x3)
        self.assertEqual((y1, y2), (y2, y3))

    def test_tree_children_are_right_of_their_parent(self):
        view = self.view_code(
            TREE_NODE
            + "root = TreeNode(3, TreeNode(9), "
            "TreeNode(20, TreeNode(15), TreeNode(7)))\nx = 1\n"
        )
        x = {
            key: place[0]
            for key, place in self.places(view, "TreeNode", "val").items()
        }
        self.assertTrue(x["3"] < x["9"] == x["20"] < x["15"] == x["7"])

    def test_lru_cache_nodes_stay_between_head_and_tail(self):
        view = self.view(LRU_CACHE, *trace_problem(LRU_CACHE, LRU_CALLS))
        nodes = [i for i in view["objects"] if i["type"] == "Node"]
        ends = [i["x"] for i in nodes if i["fields"]["key"] == "0"]
        inner = [i["x"] for i in nodes if i["fields"]["key"] != "0"]
        # A new node can reuse the box of a deleted one, if Python gives it
        # the same address, so the number of inner nodes varies.
        self.assertEqual(len(ends), 2)
        self.assertGreaterEqual(len(inner), 2)
        self.assertTrue(min(ends) < min(inner) <= max(inner) < max(ends))

    def test_swapped_items_slide_and_indexes_are_marked(self):
        code = solution(
            "moveZeroes(self, nums)",
            "slow = 0\nfor fast in range(len(nums)):\n"
            "    if nums[fast]:\n"
            "        nums[slow], nums[fast] = nums[fast], nums[slow]\n"
            "        slow += 1",
        )
        view = self.view(code, *trace_problem(code, "[0,1,0,3]"))
        self.assertEqual(
            view["slides"],
            [["list", [[0, 1], [1, 0]]], ["list", [[1, 3], [3, 1]]]],
        )
        marks = [dict(step["marks"]) for step in view["steps"]]
        self.assertIn({"slow": 1, "fast": 3}, marks)

    def test_only_moved_items_slide(self):
        # Copying an item or adding one is not a move; removing the first is.
        view = self.view_code(
            "a = [1, 2, 3]\na[0] = a[1]\na.append(9)\na.pop(0)\nx = 1\n"
        )
        self.assertEqual(view["slides"], [["list", [[1, 2], [2, 3]]]])

    def test_recursion_shows_who_calls_whom(self):
        code = solution(
            "fib(self, n)",
            "if n < 2:\n    return n\n"
            "return self.fib(n - 1) + self.fib(n - 2)",
        )
        view = self.view(code, *trace_problem(code, "4"))
        self.assertEqual(len(view["tree"]), 9)
        titles = " ".join(step["title"] for step in view["steps"])
        self.assertIn("fib(4) calls fib(3)", titles)
        self.assertIn("fib(3) returns 2", titles)
        self.assertEqual(self.view_code("def f():\n    return 1\nf()\n")["tree"], [])

    def test_graphs_can_also_be_shown_as_lists(self):
        ring = [[(i - 1) % 12, (i + 1) % 12] for i in range(12)]
        for code, text in (
            (PATHS, "[[1,2],[0,3],[0,3,4],[1,2,5],[2,5],[3,4]], 0"),
            (PATHS, f"{ring}, 3"),
            (PATHS, "[[1],[0],[],[],[],[]], 0"),
            (COURSES, "5, [[1,0],[2,0],[3,1],[3,2],[4,3]]"),
            (DIJKSTRA, "[[2,1,1],[2,3,4],[1,3,2],[3,4,1]], 4, 2"),
        ):
            with self.subTest(text):
                view = self.view(code, *trace_problem(code, text))
                self.assertEqual(len(view["graphs"]), 1)
                self.assertLess(view["graphs"][0]["w"], 700)
                lists = self.pages["lists"]
                self.assertEqual(lists["graphs"], [])
                self.assertGreater(len(lists["objects"]), len(view["objects"]))
        self.view_code("a = [[1], [0]]\nx = 1\n")
        self.assertNotIn("lists", self.pages)

    def test_returns_and_output_are_shown_step_by_step(self):
        view = self.view_code(
            "def f():\n    print('\U0001f600 a')\n    return 42\nf()\nprint('b')\n"
        )
        titles = [step["title"] for step in view["steps"]]
        self.assertEqual(sum("f() returns 42" in t for t in titles), 1)
        self.assertIn("finished", titles[-1])
        outputs = list(dict.fromkeys(s["output"] for s in view["steps"]))
        self.assertEqual(outputs, ["", "\U0001f600 a\n", "\U0001f600 a\nb"])


if __name__ == "__main__":
    unittest.main()
