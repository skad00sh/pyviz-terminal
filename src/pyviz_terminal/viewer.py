"""Build the interactive stepping view as one self-contained HTML page."""

import json
from pathlib import Path

TEMPLATE = Path(__file__).with_name("viewer.html")
MAX_LOCAL_ITEMS = 100


def pack_steps(steps):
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

    packed = []
    for step in steps:
        heap = step["heap"]
        packed.append(
            {
                "line": step["lineno"],
                "call": step.get("call", ""),
                "hidden": step["hidden_frames"],
                "event": step["event"],
                "printed": step["printed"],
                "frames": [
                    intern(
                        {
                            "func": f["func"],
                            "vars": pack_pairs(f["vars"], heap),
                        }
                    )
                    for f in step["frames"]
                ],
                "heap": {
                    short_id(object_id, heap): intern(
                        {**obj, "items": pack_pairs(obj["items"], heap)}
                    )
                    for object_id, obj in heap.items()
                },
                "locals": [
                    intern(pack_local(name, entry))
                    for name, entry in step["locals"].items()
                ],
            }
        )
    return pool, packed


def build_viewer(code, steps, output="", summary=None):
    pool, packed = pack_steps(steps)
    data = json.dumps(
        {
            "code": code.splitlines(),
            "output": output,
            "summary": summary or "",
            "pool": pool,
            "steps": packed,
        }
    )
    # "<" is escaped so that no string can close the script element.
    return TEMPLATE.read_text(encoding="utf-8").replace(
        "__DATA__", data.replace("<", "\\u003c")
    )
