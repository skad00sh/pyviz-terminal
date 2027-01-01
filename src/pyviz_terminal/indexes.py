"""Find variables that hold a position in a list, such as i in nums[i].

The code says which variables are used that way, and the steps say where each
one points. Only the running function is looked at, one step at a time.
"""

import ast

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def walk_scope(scope):
    """Nodes of a module or function, without the functions inside it."""
    pending = list(ast.iter_child_nodes(scope))
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, FUNCTIONS + (ast.Lambda,)):
            pending.extend(ast.iter_child_nodes(node))


def bound_names(scope):
    """Names that belong to this scope and not to one around it."""
    names, borrowed = set(), set()
    for node in walk_scope(scope):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            borrowed.update(node.names)
    if isinstance(scope, FUNCTIONS):
        args = ast.walk(scope.args)
        names.update(a.arg for a in args if isinstance(a, ast.arg))
    return names - borrowed


def subscript_index(node):
    # Python 3.8 wraps the index in one more node.
    index = node.slice
    return index.value if type(index).__name__ == "Index" else index


def path_to(node):
    """How to reach a list from a variable: nums, self.items or grid[i].

    Returns None for anything less direct, such as a function call.
    """
    if isinstance(node, ast.Name):
        return (("name", node.id),)
    if isinstance(node, ast.Attribute):
        start, step = path_to(node.value), ("field", node.attr)
    elif isinstance(node, ast.Subscript):
        index = subscript_index(node)
        if not isinstance(index, ast.Name):
            return None
        start, step = path_to(node.value), ("item", index.id)
    else:
        return None
    return start and start + (step,)


def index_name(node):
    """The variable in i, i + 1 or i - k that is the position."""
    if isinstance(node, ast.Slice):
        return index_name(node.lower)
    while isinstance(node, ast.BinOp) and isinstance(
        node.op, (ast.Add, ast.Sub)
    ):
        node = node.right if isinstance(node.left, ast.Constant) else node.left
    return node.id if isinstance(node, ast.Name) else None


def loop_index(target, loop):
    """(name, list) for enumerate(nums) and range(len(nums)) loops."""
    if not isinstance(loop, ast.Call) or not isinstance(loop.func, ast.Name):
        return
    if loop.func.id == "enumerate" and len(loop.args) == 1:
        if not loop.keywords and isinstance(target, ast.Tuple):
            yield target.elts[0], loop.args[0]
    elif loop.func.id == "range":
        for arg in loop.args:
            for node in ast.walk(arg):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "len"
                    and node.args
                ):
                    yield target, node.args[0]


def middle_of(node):
    """The names in (low + high) // 2 or low + (high - low) // 2."""
    nodes = list(ast.walk(node))
    halves = any(
        isinstance(n, ast.BinOp)
        and isinstance(n.right, ast.Constant)
        and (type(n.op), n.right.value)
        in ((ast.FloorDiv, 2), (ast.RShift, 1))
        for n in nodes
    )
    simple = (ast.BinOp, ast.Name, ast.Constant, ast.operator, ast.Load)
    if halves and all(isinstance(n, simple) for n in nodes):
        return [n.id for n in nodes if isinstance(n, ast.Name)]
    return []


def scope_indexes(scope):
    """(variable, path to the list) pairs, in the order they are written."""
    found, middles = [], []

    def add(node, name, target):
        path = path_to(target)
        if name and path:
            found.append((node.lineno, node.col_offset, name, path))

    for node in walk_scope(scope):
        if isinstance(node, ast.Subscript):
            add(node, index_name(subscript_index(node)), node.value)
        elif isinstance(node, (ast.For, ast.comprehension)):
            for target, sequence in loop_index(node.target, node.iter):
                if isinstance(target, ast.Name):
                    add(target, target.id, sequence)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name):
                middles.append((node, node.targets[0].id))
    # The ends of a binary search are often only used to find the middle.
    for node, name in middles:
        for *_, known, path in list(found):
            if known == name:
                for end in middle_of(node.value):
                    found.append((node.lineno, node.col_offset, end, path))
    found.sort(key=lambda item: item[:2])
    return list(dict.fromkeys(item[2:] for item in found))


class IndexFinder:
    def __init__(self, code):
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError):
            tree = ast.Module(body=[], type_ignores=[])
        self.module = (tree, bound_names(tree), scope_indexes(tree))
        self.functions = [
            (node, bound_names(node), scope_indexes(node))
            for node in ast.walk(tree)
            if isinstance(node, FUNCTIONS)
        ]

    def scope_at(self, func, line):
        if func == "Global frame":
            return self.module
        around = [
            item
            for item in self.functions
            if item[0].name == func
            and item[0].lineno <= line <= item[0].end_lineno
        ]
        return max(around, key=lambda item: item[0].lineno, default=None)

    def at(self, step):
        """[variable, id of the list, position] for each index in a step."""
        frames, heap = step["frames"], step["heap"]
        scope = self.scope_at(frames[-1]["func"], step["lineno"])
        if scope is None:
            return []
        _, bound, indexes = scope

        def variable(name):
            # Names of an outer function are shown in that function's frame.
            places = frames[-1:] if name in bound else reversed(frames[:-1])
            for frame in places:
                for key, value in frame["vars"]:
                    if key == name:
                        return value
            return {}

        def position(name):
            text = variable(name).get("text", "")
            # isdecimal is also true for digits of other scripts.
            return int(text) if text.isascii() and text.isdecimal() else None

        def follow(path):
            value = {}
            for kind, name in path:
                if kind == "name":
                    value = variable(name)
                    continue
                obj = heap.get(value.get("ref"))
                wanted = position(name) if kind == "item" else name
                if obj is None or wanted is None:
                    return None
                if obj["kind"] != (
                    "sequence" if kind == "item" else "instance"
                ):
                    return None
                value = dict(obj["items"]).get(wanted, {})
            return value.get("ref")

        marks = []
        for name, path in indexes:
            object_id, place = follow(path), position(name)
            obj = heap.get(object_id)
            if obj is None or obj["kind"] != "sequence" or place is None:
                continue
            mark = [name, object_id, place]
            if place < len(obj["items"]) and mark not in marks:
                marks.append(mark)
        return marks
