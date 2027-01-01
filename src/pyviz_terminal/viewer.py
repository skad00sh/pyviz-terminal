"""Build the interactive stepping view as one self-contained HTML page."""

import json
from pathlib import Path

from pyviz_terminal.calls import is_recursive, pack_calls
from pyviz_terminal.graphs import GraphFinder, without_graphs
from pyviz_terminal.indexes import IndexFinder

TEMPLATE = Path(__file__).with_name("viewer.html")
MAX_LOCAL_ITEMS = 100


def pack_steps(code, steps):
    """Shrink the steps for the page.

    Most frames and objects do not change from one step to the next, so each
    distinct one is stored once in a pool and steps refer to it by index.
    """
    pool, index_of, short_ids = [], {}, {}

    def intern(item):
        key = json.dumps(item)
        if key not in index_of:
            index_of[key] = len(pool)
            pool.append(item)
        return index_of[key]

    def short_id(object_id, heap):
        # Python may reuse the id of a deleted object, so the type is part
        # of the key.
        key = (object_id, heap[object_id]["type"])
        return short_ids.setdefault(key, len(short_ids))

    def pack_pairs(pairs, heap):
        return [
            [key, {"ref": short_id(value["ref"], heap)}]
            if "ref" in value
            else [key, value]
            for key, value in pairs
        ]

    def pack_local(name, entry):
        for kind in ("list_items", "dict_items"):
            items = entry.get(kind)
            if items is not None:
                rows = items[:MAX_LOCAL_ITEMS]
                if kind == "list_items":
                    rows = list(enumerate(rows))
                return [name, {"rows": rows, "hidden": len(items) - len(rows)}]
        return [name, {"text": entry["repr"]}]

    def visible(variables):
        # An object without fields, as in most solutions, only takes up space.
        return [
            (name, value)
            for name, value in variables
            if name != "self" or "ref" in value
        ]

    finder = IndexFinder(code)
    graph_finder = GraphFinder(code, steps)
    calls, shown = pack_calls(steps)
    packed, graph_ids = [], {}
    for step, views in zip(steps, shown):
        heap = step["heap"]
        graphs = graph_finder.at(step)
        for object_id in graphs:
            key = graph_finder.key(step, object_id)
            graph_ids[short_id(object_id, heap)] = graph_finder.summary[key]
        packed.append(
            {
                "line": step["lineno"],
                "call": step.get("call", ""),
                "hidden": step["hidden_frames"],
                "event": step["event"],
                "printed": step["printed"],
                "marks": [
                    [name, short_id(object_id, heap), place]
                    for name, object_id, place in finder.at(step)
                ],
                "frames": [
                    intern(
                        {
                            **view,
                            "vars": pack_pairs(visible(f["vars"]), heap),
                        }
                    )
                    for f, view in zip(step["frames"], views)
                ],
                "heap": {
                    short_id(object_id, heap): intern(
                        {**obj, "items": pack_pairs(obj["items"], heap)}
                    )
                    for object_id, obj in heap.items()
                },
                # What replaces the heap while graphs are drawn as graphs.
                "graphs": {
                    short_id(object_id, heap): intern(graph)
                    for object_id, graph in graphs.items()
                },
                "kept": [
                    short_id(object_id, heap)
                    for object_id in without_graphs(step, graphs)
                ]
                if graphs
                else None,
                "locals": [
                    intern(pack_local(name, entry))
                    for name, entry in step["locals"].items()
                ],
            }
        )
    return pool, packed, calls, graph_ids


def build_viewer(code, steps, output="", summary=None):
    pool, packed, calls, graphs = pack_steps(code, steps)
    data = json.dumps(
        {
            "code": code.splitlines(),
            "output": output,
            "summary": summary or "",
            "pool": pool,
            "steps": packed,
            "calls": calls,
            "graphs": graphs,
            "recursive": is_recursive(calls),
        }
    )
    # "<" is escaped so that no string can close the script element.
    return TEMPLATE.read_text(encoding="utf-8").replace(
        "__DATA__", data.replace("<", "\\u003c")
    )
