"""Work out which call made which, for the stepping view."""

MAX_NOTES = 3  # Results shown in a frame that is still on the same line.


def result_text(step):
    """What the running call returns, short enough for a box."""
    _, value = step["frames"][-1]["vars"][-1]
    if "ref" in value:
        obj = step["heap"][value["ref"]]
        return obj["type"] if obj["kind"] == "instance" else step["result"]
    return value["text"]


def pack_calls(steps):
    """Return every call in the run, and what each step's frames show.

    A call has a label such as fib(2), the index of the call that made it,
    the steps it starts and ends in, and its result. A frame shows its own
    call, the one it is waiting for, and the results it already received
    while on the same line, which no variable holds.
    """
    calls, numbers, received, shown = [], {}, {}, []
    for index, step in enumerate(steps):
        frames = step["frames"]
        for frame in frames:
            call = frame["call"]
            if call is not None and call not in numbers:
                numbers[call] = len(calls)
                calls.append(
                    {
                        "label": frame["label"],
                        "function": frame["function"],
                        "parent": numbers.get(frame["caller"]),
                        "start": index,
                        "last": index,
                        "end": None,
                        "result": None,
                    }
                )
            if call is not None:
                calls[numbers[call]]["last"] = index
        running = frames[-1]
        if step["event"] == "line":
            received[running["call"]] = []
        views = []
        for place, frame in enumerate(frames):
            is_waiting = place < len(frames) - 1
            is_gap = place == 0 and step["hidden_frames"]
            call = frame["call"]
            notes = received.get(call, []) if call is not None else []
            views.append(
                {
                    "call": numbers.get(call),
                    "label": frame["label"],
                    "notes": notes[-MAX_NOTES:],
                    "calls": frames[place + 1]["label"]
                    if is_waiting and not is_gap
                    else None,
                }
            )
        shown.append(views)
        if step["event"] == "Return value" and running["call"] is not None:
            text = result_text(step)
            calls[numbers[running["call"]]].update(end=index, result=text)
            received.setdefault(running["caller"], []).append(
                [running["label"], text]
            )
    # A caller is hidden in very deep stacks, but it lasts as long as its calls.
    for call in reversed(calls):
        if call["parent"] is not None:
            parent = calls[call["parent"]]
            parent["last"] = max(parent["last"], call["last"])
    return calls, shown


def is_recursive(calls):
    """Whether any function is called again before it has returned."""
    above = []  # The functions around each call, which come before it.
    for call in calls:
        outer = set() if call["parent"] is None else above[call["parent"]]
        if call["function"] in outer:
            return True
        above.append(outer | {call["function"]})
    return False
