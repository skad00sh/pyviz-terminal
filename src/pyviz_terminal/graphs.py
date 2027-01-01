"""Recognise adjacency lists, so that they can be drawn as graphs.

To Python, a graph such as [[1, 2], [3], [3], []] is only a list of lists,
just like a grid. Two things have to agree before it counts as a graph: the
code uses it like one, and its values fit in every step.
"""

import ast
import re

from pyviz_terminal.indexes import (
    FUNCTIONS,
    path_to,
    subscript_index,
    walk_scope,
)

GRAPH_NAME = re.compile(r"graph|^adj|neighbou?r|^g$", re.IGNORECASE)
VISITED_NAME = re.compile(r"visit|seen", re.IGNORECASE)
MAX_MARKED = 2  # As many as there are colors for them.
COLLECT = {"add", "append", "appendleft", "push", "put"}


def plain_path(node):
    """The path to a variable or field, such as graph or self.graph."""
    path = path_to(node) if node is not None else None
    if path and all(kind != "item" for kind, _ in path):
        return path
    return None


def name_of(node):
    return node.id if isinstance(node, ast.Name) else None


def neighbours_of(node):
    """(graph, variable) for graph[x], graph[x].items() and graph.get(x)."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "items" and not node.args:
            return neighbours_of(node.func.value)
        if node.func.attr == "get" and node.args:
            return plain_path(node.func.value), name_of(node.args[0])
    if isinstance(node, ast.Subscript):
        return plain_path(node.value), name_of(subscript_index(node))
    return None, None


class GraphClues(ast.NodeVisitor):
    """What the code says about graphs, gathered from all its functions."""

    def __init__(self, tree):
        self.named = set()  # Paths with a name such as graph.
        self.walked = set()  # Paths whose items are used as neighbours.
        self.variables = {}  # Function name: variables that hold a node.
        self.loops = {}  # Function name: (graph, node, neighbour).
        self.visited = []  # Paths of sets, dicts and lists of visited nodes.
        functions = [n for n in ast.walk(tree) if isinstance(n, FUNCTIONS)]
        self.defined = {function.name for function in functions}
        for scope in [tree] + functions:
            self.read_scope(scope)

    def read_scope(self, scope):
        name = getattr(scope, "name", "Global frame")
        nodes = list(walk_scope(scope))
        nodes.sort(key=lambda n: getattr(n, "lineno", 0))
        args = scope.args.args if isinstance(scope, FUNCTIONS) else []
        for item in [ast.Name(id=a.arg) for a in args] + nodes:
            if isinstance(item, (ast.Name, ast.Attribute)):
                path = plain_path(item)
                if path and GRAPH_NAME.search(path[-1][1]):
                    self.named.add(path)

        variables = self.variables.setdefault(name, {})
        loops = self.loops.setdefault(name, [])
        for item in nodes:
            if not isinstance(item, (ast.For, ast.comprehension)):
                continue
            path, node = neighbours_of(item.iter)
            targets = [item.target]
            if isinstance(item.target, ast.Tuple):
                targets = item.target.elts
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            used = [n for n in names if self.is_used_as_node(n, nodes)]
            if path and used:
                self.walked.add(path)
                variables.setdefault(used[0], set()).add(path)
                if node:
                    loops.append((path, node, used[0]))
        for item in nodes:
            path, node = neighbours_of(item)
            if path in self.named | self.walked and node:
                variables.setdefault(node, set()).add(path)
            elif isinstance(item, ast.For):  # for node in graph
                path = plain_path(item.iter)
                if path in self.named | self.walked and name_of(item.target):
                    variables.setdefault(item.target.id, set()).add(path)
        for item in nodes:
            path = self.visited_path(item, variables)
            if path and path not in self.visited:
                self.visited.append(path)

    def is_used_as_node(self, name, nodes):
        """Whether a loop variable is looked up, collected or passed on."""
        for node in nodes:
            if isinstance(node, ast.Subscript):
                if name_of(subscript_index(node)) == name:
                    return True
            elif isinstance(node, ast.Compare):
                if name_of(node.left) == name and isinstance(
                    node.ops[0], (ast.In, ast.NotIn)
                ):
                    return True
            elif isinstance(node, ast.Call):
                function = node.func
                called = getattr(function, "attr", name_of(function))
                if called in self.defined | COLLECT and any(
                    name_of(part) == name
                    for arg in node.args
                    for part in getattr(arg, "elts", [arg])
                ):
                    return True
        return False

    def visited_path(self, node, variables):
        """(path, is it a collection of nodes) for a check such as x in seen.

        seen[x] is a lookup instead, in a list with a flag for each node.
        """
        found, is_collection = None, True
        if isinstance(node, ast.Compare):
            if name_of(node.left) in variables and isinstance(
                node.ops[0], (ast.In, ast.NotIn)
            ):
                found = plain_path(node.comparators[0])
        elif isinstance(node, ast.Call):
            if getattr(node.func, "attr", "") == "add" and len(node.args) == 1:
                if name_of(node.args[0]) in variables:
                    found = plain_path(node.func.value)
        elif isinstance(node, ast.Subscript):
            if name_of(subscript_index(node)) in variables:
                found, is_collection = plain_path(node.value), False
        if found is None or found in self.named | self.walked:
            return None
        return found, is_collection


def follow(step, path, frames=None):
    """The value at a path, looked up from the running function outwards."""
    value = None
    for kind, name in path:
        if kind == "name":
            for frame in reversed(frames or step["frames"]):
                variables = dict(frame["vars"])
                if name in variables:
                    value = variables[name]
                    break
        elif value is not None:
            obj = step["heap"].get(value.get("ref"))
            if obj is None or obj["kind"] != "instance":
                return None
            value = dict(obj["items"]).get(name)
    return value


def edge_end(value, heap, place):
    """(node, weight) for a neighbour such as 3, (3, 10) or (0, 1)."""
    if "text" in value:
        return value["text"], None
    obj = heap[value["ref"]]
    texts = [item.get("text") for _, item in obj["items"]]
    if obj["kind"] != "sequence" or len(texts) != 2 or None in texts:
        return None, None
    if place is None:  # The node is itself a pair, as for cells of a grid.
        return f"({', '.join(texts)})", None
    return texts[place], texts[1 - place]


def read_graph(obj, heap, place=0):
    """Nodes and (from, to, weight) edges, or None if it is not a graph."""
    is_list = obj["kind"] == "sequence"
    if not is_list and obj["kind"] != "dict":
        return None
    size = len(obj["items"]) + obj["hidden"]
    nodes, edges = {}, []
    for key, value in obj["items"]:
        row = heap.get(value.get("ref"))
        if row is None or row["kind"] == "instance":
            return None
        key = str(key)
        nodes[key] = True
        ends = set()
        for name, item in row["items"]:
            if row["kind"] == "dict":
                end, weight = name, item.get("text")
            else:
                end, weight = edge_end(item, heap, place)
            if end is None or end in ends:
                return None  # A grid, in which values repeat.
            if is_list and not (end.isdecimal() and int(end) < size):
                return None
            ends.add(end)
            edges.append((key, end, weight))
    for _, end, _ in edges:
        nodes.setdefault(end, True)
    return list(nodes), edges


class GraphFinder:
    def __init__(self, code, steps):
        try:
            self.clues = GraphClues(ast.parse(code))
        except (SyntaxError, ValueError):
            self.clues = GraphClues(ast.Module(body=[], type_ignores=[]))
        self.places = {}  # Object key: how to read its neighbours.
        self.summary = {}  # Object key: everything it contains in the run.
        named, walked = set(), set()
        for step in steps:
            for paths, found in (
                (self.clues.named, named),
                (self.clues.walked, walked),
            ):
                for path in paths:
                    object_id = (follow(step, path) or {}).get("ref")
                    if object_id is not None:
                        found.add(self.key(step, object_id))
        for key in named | walked:
            self.check(key, steps, key in named)

    @staticmethod
    def key(step, object_id):
        # Python may reuse the id of a deleted object.
        return object_id, step["heap"][object_id]["type"]

    def check(self, key, steps, is_named):
        versions = [
            (step["heap"][key[0]], step["heap"])
            for step in steps
            if key[0] in step["heap"] and self.key(step, key[0]) == key
        ]
        for place in (0, 1, None):
            graphs = [read_graph(obj, heap, place) for obj, heap in versions]
            if None in graphs:
                continue
            nodes = dict.fromkeys(n for graph in graphs for n in graph[0])
            edges = dict.fromkeys(e[:2] for graph in graphs for e in graph[1])
            keys = {str(k) for obj, _ in versions for k, _ in obj["items"]}
            # Grouped words are also a dict of lists, but lead nowhere.
            if not edges or not (is_named or any(b in keys for _, b in edges)):
                continue
            last = {e[:2] for e in max(graphs, key=lambda g: len(g[1]))[1]}
            if any(obj["hidden"] for obj, _ in versions):
                # The way back from a node that is cut off is not known.
                last = {(a, b) for a, b in last if b in keys}
            self.places[key] = place
            self.summary[key] = {
                "nodes": list(nodes),
                "edges": list(edges),
                "directed": any((b, a) not in last for a, b in last),
            }
            return

    def visited(self, step, nodes):
        """[name, nodes in it] for what marks nodes, such as a visited set."""
        marked = {}
        for path, is_collection in self.clues.visited:
            obj = step["heap"].get((follow(step, path) or {}).get("ref"))
            if obj is None or obj["kind"] == "instance":
                continue
            name, items = path[-1][1], obj["items"]
            if is_collection:
                is_dict = obj["kind"] == "dict"
                found = [
                    str(key) if is_dict else value.get("text")
                    for key, value in items
                ]
            else:
                flags = [value.get("text") for _, value in items]
                # Other lists with a number per node, such as distances, say
                # nothing about visits.
                is_flags = set(flags) <= {"True", "False"}
                if obj["kind"] != "sequence" or not (
                    is_flags or VISITED_NAME.search(name)
                ):
                    continue
                unset = ("False", "0", "None", "-1")
                found = [str(i) for i, f in enumerate(flags) if f not in unset]
            marked.setdefault(name, [n for n in nodes if n in found])
        return list(marked.items())[:MAX_MARKED]

    def at(self, step):
        """{object id: graph} for the graphs in a step."""
        found = {}
        func = step["frames"][-1]["func"]
        for object_id, obj in step["heap"].items():
            key = self.key(step, object_id)
            if key not in self.places:
                continue
            nodes, edges = read_graph(obj, step["heap"], self.places[key])
            running = step["frames"][-1:]

            def node_in(name):
                value = follow(step, (("name", name),), running) or {}
                text = value.get("text")
                return text if text in nodes else None

            def is_this(path):
                return (follow(step, path) or {}).get("ref") == object_id

            marks = [
                [name, node_in(name)]
                for name, paths in self.clues.variables.get(func, {}).items()
                if node_in(name) is not None and any(map(is_this, paths))
            ]
            active = None
            for path, node, neighbour in self.clues.loops.get(func, []):
                pair = (node_in(node), node_in(neighbour))
                if is_this(path) and pair in {e[:2] for e in edges}:
                    active = pair
            found[object_id] = {
                "nodes": nodes,
                "edges": edges,
                "marks": marks,
                "active": active,
                "visited": self.visited(step, nodes),
            }
        return found


def without_graphs(step, graphs):
    """Ids of the objects that are still needed when graphs are drawn.

    The lists of neighbours are left out, unless a variable leads to them.
    """
    heap = step["heap"]
    pending = [
        value["ref"]
        for frame in step["frames"]
        for _, value in frame["vars"]
        if "ref" in value
    ]
    kept = set()
    while pending:
        object_id = pending.pop()
        if object_id in kept:
            continue
        kept.add(object_id)
        if object_id not in graphs:
            pending.extend(
                v["ref"] for _, v in heap[object_id]["items"] if "ref" in v
            )
    return [object_id for object_id in heap if object_id in kept]
