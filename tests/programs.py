"""Programs and test cases shared by the tests."""

LRU_CACHE = '''\
class Node:
    def __init__(self, key:int = 0, val: int = 0) -> None:
        self.key = key
        self.val = val
        self.next = None
        self.prev = None

class DoublyLinkedList:
    def __init__(self) -> None:
        self.head = Node()
        self.tail = Node()
        self.head.next = self.tail
        self.tail.prev = self.head

    def add_to_front(self, node: Node) -> None:
        tmp = self.head.next
        self.head.next = node
        node.prev = self.head
        node.next = tmp
        tmp.prev = node

    def delete_node(self, node: Node) -> None:
        next_node = node.next
        prev_node = node.prev

        prev_node.next = next_node
        next_node.prev = prev_node

    def delete_last_node(self) -> Node:
        node = self.tail.prev
        node.prev.next = self.tail
        self.tail.prev = node.prev
        return node


class LRUCache:
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.storage = DoublyLinkedList()
        self.cache = dict()

    def get(self, key:int) -> int:
        if key not in self.cache:
            return -1
        self.storage.delete_node(self.cache[key])
        self.storage.add_to_front(self.cache[key])
        return self.cache[key].val

    def put(self, key:int, value:int) -> None:
        if key not in self.cache:
            if len(self.cache) >= self.capacity:
                popped_node = self.storage.delete_last_node()
                self.cache.pop(popped_node.key)
        else:
            self.storage.delete_node(self.cache[key])
        self.cache[key] = Node(key, value)

        self.storage.add_to_front(self.cache[key])
'''

LRU_CALLS = """\
["LRUCache","put","put","get","put","get","put","get","get","get"]
[[2],[1,1],[2,2],[1],[3,3],[2],[4,4],[1],[3],[4]]"""

LIST_NODE = """\
class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next
"""

TREE_NODE = """\
class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right
"""

TWO_SUM = """\
class Solution:
    def twoSum(self, nums: List[int], target: int) -> List[int]:
        seen = {}
        for i, n in enumerate(nums):
            if target - n in seen:
                return [seen[target - n], i]
            seen[n] = i
"""

REVERSE_BODY = """\
p = None
while head:
    head.next, p, head = p, head, head.next
return p"""


def solution(signature, body):
    """A Solution class with one method."""
    lines = "".join(f"        {line}\n" for line in body.splitlines())
    return f"class Solution:\n    def {signature}:\n{lines}"
