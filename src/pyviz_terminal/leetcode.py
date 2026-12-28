"""Run a pasted LeetCode class on test-case style input."""

import ast
import re
from collections import deque

from pyviz_terminal.app import safe_repr, trace_code

# Names LeetCode provides without an import. This runs in the same namespace
# as the pasted code, so a user's own ListNode or TreeNode replaces these.
PRELUDE = """
import bisect, collections, functools, heapq, itertools, math, random, re, string
from bisect import bisect_left, bisect_right, insort
from collections import Counter, OrderedDict, defaultdict, deque
from functools import cache, cmp_to_key, lru_cache, reduce
from heapq import heapify, heappop, heappush, heappushpop, heapreplace
from itertools import accumulate, combinations, permutations, product
from math import ceil, comb, floor, gcd, inf, sqrt
from typing import *

class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next

class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right
"""

NODE_TYPES = ("ListNode", "TreeNode")
LITERAL_NAMES = {
    "null": None,
    "None": None,
    "true": True,
    "True": True,
    "false": False,
    "False": False,
}
# Used only when a parameter has no type annotation.
LIST_NAMES = {"head", "l1", "l2", "list1", "list2", "headA", "headB"}
TREE_NAMES = {"root", "root1", "root2", "subRoot"}


class InputError(Exception):
    """The input text does not fit the pasted code."""


def literal(node):
    """Evaluate a literal, also accepting null, true and false."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.List):
        return [literal(item) for item in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(literal(item) for item in node.elts)
    if isinstance(node, ast.Dict) and None not in node.keys:
        return {literal(k): literal(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.Name) and node.id in LITERAL_NAMES:
        return LITERAL_NAMES[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = literal(node.operand)
        if isinstance(value, (int, float)):
            return -value
    raise ValueError("not a literal")


def clean_input(text):
    """Drop the headings and expected output of a copied example."""
    text = re.sub(r"\A\s*input\s*(:|\n)", "", text, flags=re.I)
    heading = r"^\s*(output|explanation)\s*(:|$)"
    return re.split(heading, text, maxsplit=1, flags=re.I | re.M)[0].strip()


def parse_inputs(text):
    """Parse `nums = [2,7], target = 9`, or one value per line.

    Returns (positional values, named values).
    """
    text = clean_input(text)
    lines = [line.strip().rstrip(",") for line in text.splitlines()]
    per_line = ",\n".join(line for line in lines if line)
    # Lines first: "[1]\n[0]" read as one expression would be an index.
    # The whole text second, for a value that is spread over several lines.
    for candidate in (per_line, text):
        try:
            call = ast.parse(f"_(\n{candidate}\n)", mode="eval").body
            if not isinstance(call, ast.Call):
                continue
            args = [literal(arg) for arg in call.args]
            named = {item.arg: literal(item.value) for item in call.keywords}
        except (SyntaxError, ValueError, TypeError):
            continue
        if None not in named:
            return args, named
    raise InputError(
        "Could not read the input. Use one value per line, or "
        "`nums = [2,7,11,15], target = 9`."
    )


def node_type(annotation):
    """Find ListNode/TreeNode in an annotation.

    Returns (name, is_list), or (None, False) for ordinary values.
    """
    if isinstance(annotation, ast.Constant) and isinstance(
        annotation.value, str
    ):
        try:
            annotation = ast.parse(annotation.value, mode="eval").body
        except SyntaxError:
            return None, False
    if isinstance(annotation, ast.Name) and annotation.id in NODE_TYPES:
        return annotation.id, False
    if isinstance(annotation, ast.BinOp):  # ListNode | None
        found = node_type(annotation.left)
        return found if found[0] else node_type(annotation.right)
    if isinstance(annotation, ast.Subscript):
        inner = annotation.slice
        if type(inner).__name__ == "Index":  # Python 3.8
            inner = inner.value
        name, is_list = node_type(inner)
        outer = annotation.value
        outer = getattr(outer, "id", getattr(outer, "attr", ""))
        return name, bool(name) and (is_list or outer in ("List", "list"))
    return None, False


def find_class(tree, name):
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == name:
            return node
    return None


def parse_design(text, tree):
    """Read `["LRUCache","put"]` and `[[2],[1,1]]`.

    Returns a list of (name, arguments), or None if the input is not in the
    format of a design problem.
    """
    try:
        args, named = parse_inputs(text)
    except InputError:
        return None
    if named or len(args) != 2:
        return None
    names, values = args
    if not (isinstance(names, list) and isinstance(values, list) and names):
        return None
    if not all(isinstance(name, str) for name in names):
        return None
    if not all(isinstance(value, list) for value in values):
        return None
    if len(names) != len(values):
        # Only certain to be a design problem if it names a class first.
        if find_class(tree, names[0]) is not None:
            raise InputError(
                f"The first line has {len(names)} calls, but the second "
                f"has arguments for {len(values)}."
            )
        return None
    return list(zip(names, values))


def match_arguments(method, args, named):
    """Pair the inputs with the method's parameters, or return None."""
    params = method.args.args[1:]
    names = [param.arg for param in params]
    required = len(names) - len(method.args.defaults)
    if len(args) > len(names) or any(name not in names for name in named):
        return None
    values = dict(zip(names, args))
    if set(values) & set(named):
        return None
    values.update(named)
    if any(name not in values for name in names[:required]):
        return None
    return [(param, values[param.arg]) for param in params if param.arg in values]


def choose_method(solution, args, named):
    """Pick the method to run and pair it with its arguments."""
    methods = [
        node
        for node in solution.body
        if isinstance(node, ast.FunctionDef)
        and not node.name.startswith("_")
        and not node.decorator_list
    ]
    if not methods:
        raise InputError("The Solution class has no method to run.")
    # A helper is a method that another method calls through self.
    helpers = {
        node.attr
        for method in methods
        for node in ast.walk(method)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        and node.attr != method.name
    }
    methods.sort(key=lambda method: method.name in helpers)
    for method in methods:
        pairs = match_arguments(method, args, named)
        if pairs is not None:
            return method.name, pairs
    names = ", ".join(param.arg for param in methods[0].args.args[1:])
    raise InputError(
        f"The input does not fit `{methods[0].name}`, which takes: "
        f"{names or 'no arguments'}."
    )


def build_list(values, cls):
    head = None
    for value in reversed(values):
        node = cls(value)
        node.next = head
        head = node
    return head


def build_tree(values, cls):
    """Build a tree from LeetCode's level order, where null is a gap."""
    if not values or values[0] is None:
        return None
    root = cls(values[0])
    parents = deque([root])
    rest = iter(values[1:])
    while parents:
        parent = parents.popleft()
        for side in ("left", "right"):
            value = next(rest, None)
            if value is not None:
                child = cls(value)
                setattr(parent, side, child)
                parents.append(child)
    return root


def find_node(root, value):
    pending = deque([root])
    while pending:
        node = pending.popleft()
        if node is None:
            continue
        if node.val == value:
            return node
        pending.extend((node.left, node.right))
    raise InputError(f"There is no node with value {value} in the tree.")


def build_arguments(pairs, env):
    """Turn plain values into linked lists and trees where needed."""
    arguments = {}
    first_tree = None
    for param, value in pairs:
        kind, is_list = node_type(param.annotation)
        if param.annotation is None and isinstance(value, list):
            if param.arg in LIST_NAMES:
                kind = "ListNode"
            elif param.arg in TREE_NAMES:
                kind = "TreeNode"
        if kind is not None and value is not None:
            build = build_list if kind == "ListNode" else build_tree
            cls = env[kind]
            if is_list:
                value = [build(item or [], cls) for item in value]
            elif isinstance(value, list):
                value = build(value, cls)
                first_tree = first_tree or (
                    value if kind == "TreeNode" else None
                )
            elif first_tree is not None:
                # Such as p and q in "lowest common ancestor".
                value = find_node(first_tree, value)
            else:
                raise InputError(f"`{param.arg}` should be a list like [1,2,3].")
        arguments[param.arg] = value
    return arguments


def describe(value, env):
    """Show a result the way LeetCode does: nodes become lists."""
    if isinstance(value, env["ListNode"]):
        items, seen = [], set()
        while value is not None:
            if id(value) in seen:
                return safe_repr(items)[:-1] + ", ... (cycle)]"
            seen.add(id(value))
            items.append(value.val)
            value = value.next
        return safe_repr(items)
    if isinstance(value, env["TreeNode"]):
        items, seen, pending = [], set(), deque([value])
        while pending:
            node = pending.popleft()
            if node is None:
                items.append(None)
            elif id(node) not in seen:
                seen.add(id(node))
                items.append(node.val)
                pending.extend((node.left, node.right))
        while items and items[-1] is None:
            items.pop()
        return safe_repr(items)
    if isinstance(value, list) and any(
        isinstance(item, (env["ListNode"], env["TreeNode"])) for item in value
    ):
        return "[" + ", ".join(describe(item, env) for item in value) + "]"
    return safe_repr(value)


def trace_problem(code, input_text):
    """Trace the code on the input, if it is a LeetCode problem.

    Returns (steps, output, summary); summary is None if the run did not
    finish. Code without a matching class runs as an ordinary script.
    Raises InputError when the input does not fit the code.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        tree = None
    if tree is not None and input_text.strip():
        solution = find_class(tree, "Solution")
        design = parse_design(input_text, tree)
        if design:
            target = find_class(tree, design[0][0])
            if target is not None:
                return trace_design(code, target, design)
            if solution is None:
                raise InputError(
                    f"There is no class named `{design[0][0]}` in the code."
                )
        if solution is not None:
            return trace_solution(code, solution, input_text)
    steps, output = trace_code(code)
    return steps, output, None


def match_design_call(target, name, values):
    """Pair one design call's values with the method's parameters."""
    is_constructor = name == target.name
    method_name = "__init__" if is_constructor else name
    for node in target.body:
        if isinstance(node, ast.FunctionDef) and node.name == method_name:
            pairs = match_arguments(node, values, {})
            if pairs is None:
                takes = ", ".join(arg.arg for arg in node.args.args[1:])
                raise InputError(
                    f"`{name}` got {len(values)} values, but it takes: "
                    f"{takes or 'no arguments'}."
                )
            return pairs
    if not target.bases and not (is_constructor and not values):
        raise InputError(f"`{target.name}` has no method `{method_name}`.")
    return None  # Possibly inherited, so there are no type hints to use.


def trace_design(code, target, design):
    """Trace a design problem: a constructor, then calls on that object.

    Each step gets a "call" label saying which call it belongs to.
    """
    matched = [
        (name, values, match_design_call(target, name, values))
        for name, values in design
    ]
    starts = []
    results = []

    def make_call(env, steps):
        def call():
            instance = None
            for name, values, pairs in matched:
                named = {}
                if pairs is not None:
                    values, named = [], build_arguments(pairs, env)
                if instance is None:
                    function = env[name]
                else:
                    function = getattr(instance, name)
                starts.append(len(steps))
                result = function(*values, **named)
                if instance is None:
                    instance, result = result, None
                results.append(describe(result, env))

        return call

    steps, output = trace_code(code, prelude=PRELUDE, make_call=make_call)
    for index, start in enumerate(starts):
        name, values = design[index]
        label = f"{name}({', '.join(safe_repr(v, 40) for v in values)})"
        if index < len(results) and results[index] != "None":
            label += f" returned {results[index]}"
        end = starts[index + 1] if index + 1 < len(starts) else len(steps)
        for step in steps[start:end]:
            step["call"] = f"Call {index + 1} of {len(design)}: {label}"
    if len(results) < len(design):
        return steps, output, None
    return steps, output, f"Results: [{', '.join(results)}]"


def trace_solution(code, solution, input_text):
    """Trace the Solution method that fits the input."""
    name, pairs = choose_method(solution, *parse_inputs(input_text))
    state = {}

    def make_call(env, steps):
        try:
            arguments = build_arguments(pairs, env)
        except InputError as exc:
            state["error"] = exc
            raise
        method = getattr(env["Solution"](), name)

        def call():
            result = method(**arguments)
            state["done"] = (result, arguments, env)

        return call

    steps, output = trace_code(code, prelude=PRELUDE, make_call=make_call)
    if "error" in state:
        raise state["error"]
    if "done" not in state:
        return steps, output, None

    result, arguments, env = state["done"]
    summary = f"{name} returned {describe(result, env)}"
    if result is None and arguments:
        # In-place problems are judged on the changed argument.
        first, value = next(iter(arguments.items()))
        if isinstance(value, (list, env["ListNode"], env["TreeNode"])):
            summary += f"; {first} is now {describe(value, env)}"
    return steps, output, summary
