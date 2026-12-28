import unittest
from unittest import mock

from pyviz_terminal import app
from pyviz_terminal.leetcode import InputError, trace_problem
from tests.programs import (
    LRU_CACHE,
    LRU_CALLS,
    REVERSE_BODY,
    TWO_SUM,
    solution,
)

REVERSE = solution(
    "rev(self, head: Optional[ListNode]) -> Optional[ListNode]", REVERSE_BODY
)
LOWEST_COMMON_ANCESTOR = solution(
    "lca(self, root: 'TreeNode', p: 'TreeNode', q: 'TreeNode') -> 'TreeNode'",
    "if root in (None, p, q):\n"
    "    return root\n"
    "a = self.lca(root.left, p, q)\n"
    "b = self.lca(root.right, p, q)\n"
    "return root if a and b else a or b",
)


class ProblemTestCase(unittest.TestCase):
    def check(self, code, cases):
        for text, expected in cases:
            with self.subTest(input=text):
                self.assertIn(expected, trace_problem(code, text)[2])

    def check_rejected(self, code, inputs):
        for text in inputs:
            with self.subTest(input=text):
                with self.assertRaises(InputError):
                    trace_problem(code, text)


class SolutionTest(ProblemTestCase):
    def test_ways_to_write_the_input(self):
        self.check(
            TWO_SUM,
            [
                ("nums = [2,7,11,15], target = 9", "returned [0, 1]"),
                ("Input: nums = [3,2,4], target = 6", "returned [1, 2]"),
                ("[2,7,11,15]\n9", "returned [0, 1]"),
                ("[2,7,11,15],\n9\n\n", "returned [0, 1]"),
                ("[\n 3,\n -1\n],\n2", "returned [0, 1]"),
            ],
        )

    def test_bad_input_is_explained(self):
        self.check_rejected(
            TWO_SUM,
            ["[1,2]", "nums = foo(), target=1", "[1],2,3", "nums=[1], tgt=3"],
        )

    def test_values_on_separate_lines_are_separate(self):
        self.check(
            solution("f(self, a: List[int], b: List[int])", "return a + b"),
            [("[1]\n[0]", "returned [1, 0]")],
        )
        self.check(
            solution("f(self, s: str, t: str)", "return s == t"),
            [('"a"\n"b"', "returned False")],
        )
        self.check(
            solution("f(self, a: int, b: int)", "return a - b"),
            [("5\n-1", "returned 6")],
        )

    def test_value_over_two_lines_and_default(self):
        self.check(
            solution(
                "f(self, grid: List[List[str]], k: int = 2)",
                "return len(grid) + k",
            ),
            [('[["1","0"],\n["0","1"]]', "returned 4")],
        )

    def test_linked_list(self):
        self.check(
            REVERSE,
            [("[1,2,3]", "returned [3, 2, 1]"), ("[]", "returned None")],
        )
        for signature in (
            'rev(self, head: "ListNode | None")',
            "rev(self, head)",
        ):
            self.check(
                solution(signature, REVERSE_BODY),
                [("head = [1,2]", "returned [2, 1]")],
            )

    def test_own_list_node_class(self):
        own = (
            "class ListNode:\n"
            "    def __init__(self, x):\n"
            "        self.val = x\n"
            "        self.next = None\n"
        )
        self.check(
            own + solution("rev(self, head: ListNode)", REVERSE_BODY),
            [("[1,2]", "returned [2, 1]")],
        )

    def test_list_of_linked_lists(self):
        code = solution(
            "m(self, lists: List[Optional[ListNode]])",
            "v = []\n"
            "for l in lists:\n"
            "    while l:\n"
            "        heappush(v, l.val)\n"
            "        l = l.next\n"
            "d = c = ListNode()\n"
            "while v:\n"
            "    c.next = ListNode(heappop(v))\n"
            "    c = c.next\n"
            "return d.next",
        )
        self.check(
            code, [("[[1,4,5],[],[2,6]]", "returned [1, 2, 4, 5, 6]")]
        )

    def test_returned_cycle_is_cut(self):
        self.check(
            solution(
                "f(self, head: ListNode)",
                "head.next.next = head\nreturn head",
            ),
            [("[1,2]", "(cycle)")],
        )

    def test_tree(self):
        code = solution(
            "inv(self, root: Optional[TreeNode])",
            "if root:\n"
            "    root.left, root.right = "
            "self.inv(root.right), self.inv(root.left)\n"
            "return root",
        )
        self.check(
            code, [("[3,9,20,null,null,15,7]", "returned [3, 20, 9, 7, 15]")]
        )

    def test_numbers_become_nodes_of_the_tree(self):
        self.check(
            LOWEST_COMMON_ANCESTOR,
            [("root = [3,5,1,6,2,0,8], p = 5, q = 1", "returned [3, 5, 1")],
        )
        self.check_rejected(
            LOWEST_COMMON_ANCESTOR, ["root = [3,5,1], p = 5, q = 99"]
        )

    def test_changed_argument_is_described(self):
        self.check(
            solution("mv(self, nums: List[int]) -> None", "nums.sort()"),
            [("[3,1,2]", "nums is now [1, 2, 3]")],
        )

    def test_helper_method_is_not_the_one_called(self):
        code = (
            "class Solution:\n"
            "    def helper(self, n):\n"
            "        return n * 2\n"
            "    def go(self, n):\n"
            "        return self.helper(n)\n"
        )
        self.check(code, [("4", "go returned 8")])

    def test_failing_code_has_no_result(self):
        for body in ("return 1 // n", "while True: n += 1"):
            with self.subTest(body=body):
                steps, output, summary = trace_problem(
                    solution("f(self, n: int)", body), "0"
                )
                self.assertTrue(steps)
                self.assertTrue(output)
                self.assertIsNone(summary)

    def test_only_the_call_is_traced(self):
        steps, _, _ = trace_problem(TWO_SUM, "[3,3]\n6")
        self.assertEqual(steps[0]["frames"][0]["func"], "twoSum")


class DesignTest(ProblemTestCase):
    def test_lru_cache(self):
        steps, _, summary = trace_problem(LRU_CACHE, LRU_CALLS)
        results = "Results: [None, None, None, 1, None, -1, None, -1, 3, 4]"
        self.assertEqual(summary, results)
        self.assertTrue(all("call" in step for step in steps))
        whole_example = (
            f"Input\n{LRU_CALLS}\nOutput\n[null, null]\n\n"
            "Explanation\nLRUCache lRUCache = new LRUCache(2);"
        )
        self.check(LRU_CACHE, [(whole_example, results)])

    def test_bad_input_is_explained(self):
        self.check_rejected(
            LRU_CACHE,
            [
                '["LRUCache","put"]\n[[2]]',
                '["LFUCache"]\n[[2]]',
                '["LRUCache","pop"]\n[[2],[1]]',
                '["LRUCache","put"]\n[[2],[1]]',
            ],
        )

    def test_tree_argument(self):
        code = (
            "class BSTIterator:\n"
            "    def __init__(self, root: Optional[TreeNode]):\n"
            "        self.s = []\n"
            "        self.push(root)\n"
            "    def push(self, n):\n"
            "        while n:\n"
            "            self.s.append(n)\n"
            "            n = n.left\n"
            "    def next(self) -> int:\n"
            "        n = self.s.pop()\n"
            "        self.push(n.right)\n"
            "        return n.val\n"
        )
        text = (
            '["BSTIterator","next","next","next"]\n'
            "[[[7,3,15,null,null,9,20]],[],[],[]]"
        )
        self.check(code, [(text, "[None, 3, 7, 9]")])

    def test_failing_calls_have_no_result(self):
        code = (
            "class Q:\n"
            "    def bad(self):\n"
            "        return 1 // 0\n"
            "    def loop(self):\n"
            "        while True: pass\n"
        )
        for name in ("bad", "loop"):
            with self.subTest(call=name), mock.patch.object(
                app, "TIME_LIMIT", 1
            ):
                result = trace_problem(code, f'["Q","{name}"]\n[[],[]]')
                self.assertIsNone(result[2])

    def test_lists_of_words_are_not_a_design_problem(self):
        code = solution(
            "f(self, words: List[str], g: List[List[str]])",
            "return len(words) + len(g)",
        )
        self.check(
            code,
            [
                ('["a","b"]\n[["c"],["d"]]', "returned 4"),
                ('["Hi"]\n[["c"],["d"]]', "returned 3"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
