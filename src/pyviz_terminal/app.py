import contextlib
import ctypes
import curses
import io
import opcode
import re
import sys
import threading
import types
from collections import deque
from itertools import islice


USER_FILENAME = "<user_code>"
MAX_STEPS = 1000
TIME_LIMIT = 10  # seconds
EXCLUDED_LOCALS = {"__builtins__", "__name__"}
# Limits that keep a single step small enough to store and draw.
MAX_FRAMES = 20
MAX_OBJECTS = 200
MAX_ITEMS = 12
RETURNS = ("RETURN_VALUE", "RETURN_CONST")  # Instructions.
RETURN_VALUE = "Return value"
YIELD_VALUE = "Yielded value"
# Fields that tell one node from another in a label such as TreeNode(9).
NAMING_FIELDS = ("val", "value", "key", "name", "data")
COMPREHENSIONS = {"<listcomp>", "<setcomp>", "<dictcomp>", "<genexpr>"}


class LimitReached(SystemExit):
    """Stops the traced code.

    Not an Exception, so that `except Exception` in that code lets it pass.
    A SystemExit, so that a thread it ends does not print a traceback.
    """


def run_with_time_limit(function):
    """Run function in its own thread and return the exception it raised.

    The step limit is not enough: Python 3.10 and 3.11 report no new line for
    a loop such as `while True: pass`. The separate thread keeps an exception
    that arrives late from hitting anything but the traced code.
    """
    errors = []

    def run():
        try:
            function()
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(TIME_LIMIT)
    if not worker.is_alive():
        return errors[0] if errors else None
    # Again if the code catches it, but give up on code that always does.
    for _ in range(3):
        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(worker.ident), ctypes.py_object(LimitReached)
        )
        worker.join(1)
        if not worker.is_alive():
            break
    return LimitReached(f"Time limit of {TIME_LIMIT} seconds reached.")


def safe_repr(value, limit=200):
    try:
        text = repr(value)
    except Exception as exc:
        text = f"<repr error: {exc}>"
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def short_repr(value):
    """repr without memory addresses, which are noise in a diagram."""
    text = safe_repr(value)
    if " at 0x" in text:
        text = re.sub(r" at 0x[0-9a-fA-F]+", "", text)
    return text


def is_definition(value):
    """Classes, functions and modules are code, not data worth drawing."""
    return isinstance(
        value,
        (type, types.FunctionType, types.BuiltinFunctionType, types.ModuleType),
    )


def instance_fields(value):
    """Fields of an object whose class was defined in the traced code.

    Returns None for every other object. Reads storage directly so that
    user-defined properties are not executed.
    """
    cls = type(value)
    if cls.__module__ != "__main__":
        return None
    fields = {}
    for base in reversed(cls.__mro__):
        slots = base.__dict__.get("__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        for name in slots:
            if name in ("__dict__", "__weakref__"):
                continue
            try:
                fields[name] = object.__getattribute__(value, name)
            except AttributeError:
                pass
    try:
        fields.update(object.__getattribute__(value, "__dict__"))
    except AttributeError:
        pass
    return fields


def argument_text(value, limit=12):
    """A value as it is shown in the label of a call."""
    fields = instance_fields(value)
    if fields is None:
        text = short_repr(value)
    else:
        named = [fields[key] for key in NAMING_FIELDS if key in fields]
        inner = short_repr(named[0]) if named else ""
        text = f"{type(value).__name__}({inner})"
    return text if len(text) <= limit else text[: limit - 3] + "..."


def call_label(frame):
    """Describe a call the way it is written, such as fib(3)."""
    code, name = frame.f_code, frame.f_code.co_name
    names = list(code.co_varnames[: code.co_argcount + code.co_kwonlyargcount])
    if names and names[0] in ("self", "cls"):
        if name == "__init__":
            name = type(frame.f_locals.get(names[0])).__name__
        del names[0]
    values = [
        argument_text(frame.f_locals[key])
        for key in names
        if key in frame.f_locals
    ]
    return f"{name}({', '.join(values)})"


class CallLog:
    """Gives every function call of the traced code a number and a label.

    Frames are told apart by id, because keeping them would also keep the
    objects they hold alive.
    """

    GENERATOR = 0x20 | 0x80 | 0x200  # Code flags, including async ones.

    def __init__(self):
        self.calls = {}
        self.count = 0

    def start(self, frame):
        code = frame.f_code
        # Not a call: the program itself, a class body or a comprehension.
        if not code.co_flags & 1 or code.co_name in COMPREHENSIONS:
            self.calls.pop(id(frame), None)
            return
        known = self.calls.get(id(frame))
        if known and known["code"] is code and code.co_flags & self.GENERATOR:
            return  # A generator that continues.
        caller = frame.f_back
        while caller is not None and self.get(caller) is None:
            caller = caller.f_back
        self.count += 1
        self.calls[id(frame)] = {
            "code": code,
            "call": self.count,
            "caller": self.get(caller)["call"] if caller else None,
            "label": call_label(frame),
        }

    def finish(self, frame):
        """Forget a call, since a later one can get the same id."""
        code = frame.f_code
        instruction = opcode.opname[code.co_code[frame.f_lasti]]
        # A generator also gets here at each yield, and goes on later.
        if not code.co_flags & self.GENERATOR or instruction in RETURNS:
            self.calls.pop(id(frame), None)

    def get(self, frame):
        known = self.calls.get(id(frame))
        return known if known and known["code"] is frame.f_code else None

    def describe(self, frame):
        name = frame.f_code.co_name
        if name == "<module>":
            name = "Global frame"
        known = self.get(frame) or {"call": None, "caller": None, "label": name}
        return {
            "func": name,
            "function": f"{name}:{frame.f_code.co_firstlineno}",
            **{key: known[key] for key in ("call", "caller", "label")},
        }


def snapshot_heap(frames):
    """Encode the variables of each frame and every object they reach.

    A value is either {"text": ...} or {"ref": object_id}. Objects live in
    the returned heap, keyed by id, so shared references stay shared.
    """
    heap = {}
    pending = deque()

    def encode(value):
        object_id = id(value)
        if object_id in heap:
            return {"ref": object_id}
        if isinstance(value, dict):
            kind = "dict"
        elif isinstance(value, (list, tuple, deque)):
            kind = "sequence"
        elif isinstance(value, (set, frozenset)):
            kind = "set"
        else:
            fields = instance_fields(value)
            if fields is None:
                return {"text": short_repr(value)}
            if not fields:
                return {"text": f"{type(value).__name__}()"}
            kind = "instance"
        if len(heap) >= MAX_OBJECTS:
            return {"text": f"<{type(value).__name__}>"}
        heap[object_id] = {"type": type(value).__name__, "kind": kind}
        pending.append(value)
        return {"ref": object_id}

    encoded_frames = []
    for about, variables in frames:
        encoded_frames.append(
            {
                **about,
                "vars": [(key, encode(value)) for key, value in variables],
            }
        )

    # Breadth first, so long chains cannot hit the recursion limit.
    while pending:
        value = pending.popleft()
        entry = heap[id(value)]
        if entry["kind"] == "dict":
            size = len(value)
            pairs = (
                (short_repr(k), v) for k, v in islice(value.items(), MAX_ITEMS)
            )
        elif entry["kind"] == "instance":
            fields = instance_fields(value)
            size = len(fields)
            pairs = islice(fields.items(), MAX_ITEMS)
        else:
            size = len(value)
            pairs = islice(enumerate(value), MAX_ITEMS)
        entry["items"] = [(key, encode(v)) for key, v in pairs]
        entry["hidden"] = max(0, size - MAX_ITEMS)
    return encoded_frames, heap


def is_borrowed(name, value, frame, outer_frames):
    """Whether a variable belongs to an enclosing function that is shown.

    Closures whose outer function has already returned keep their borrowed
    variables, because nothing else on the stack would show them.
    """
    return name in frame.f_code.co_freevars and any(
        name in outer.f_code.co_cellvars and outer.f_locals.get(name) is value
        for outer in outer_frames
    )


def result_label(frame, value):
    """Say what a "return" trace event means for this frame.

    Python also sends that event for a yield, and when an exception leaves
    the frame, so the last instruction tells them apart. Returns None if
    there is no result worth a step of its own.
    """
    code = frame.f_code
    is_class_body = not code.co_flags & 1 and code.co_name != "<module>"
    if is_class_body or code.co_name in COMPREHENSIONS | {"__init__"}:
        return None
    instruction = opcode.opname[code.co_code[frame.f_lasti]]
    if instruction.startswith("YIELD") or instruction == "RESUME":
        # Python 3.13 has already moved on to the RESUME after the yield.
        # Closing an unfinished generator looks like yielding None.
        return None if value is None else YIELD_VALUE
    if instruction in RETURNS:
        return RETURN_VALUE
    return None


def snapshot_stack(frame, calls, result=None):
    """Snapshot the user's call stack, outermost frame first.

    The result is a (label, value) pair to show in the innermost frame.
    """
    stack = []
    frame_now = frame
    while frame is not None:
        if frame.f_code.co_filename == USER_FILENAME:
            stack.append(frame)
        frame = frame.f_back
    stack.reverse()

    hidden = max(0, len(stack) - MAX_FRAMES)
    if hidden:
        # Keep the global frame and the innermost calls.
        stack = stack[:1] + stack[hidden + 1 :]

    frames = []
    for index, item in enumerate(stack):
        variables = [
            (key, value)
            for key, value in item.f_locals.items()
            if not key.startswith(("__", "."))
            and not is_definition(value)
            and not is_borrowed(key, value, item, stack[:index])
        ]
        if item is frame_now and result is not None:
            variables.append(result)
        frames.append((calls.describe(item), variables))
    encoded_frames, heap = snapshot_heap(frames)
    return encoded_frames, heap, hidden


def read_code_from_stdin():
    print("Paste Python code. End with a line containing only END.")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip() == "END":
            break
        lines.append(line)
    return "\n".join(lines)


def trace_code(code, prelude="", make_call=None):
    """Run code and record a step before each line and at each return.

    Each step's "printed" says how much of the output existed by then.

    The prelude runs first, untraced, in the same namespace. If make_call is
    given, it receives that namespace and the list of steps once the code has
    run, and returns a function; only the steps of calling it are kept.
    """
    steps = []
    calls = CallLog()

    def tracer(frame, event, arg):
        if frame.f_code.co_filename != USER_FILENAME:
            return None
        if event == "call":
            calls.start(frame)
        label = result_label(frame, arg) if event == "return" else None
        if event == "line" or label:
            if len(steps) >= MAX_STEPS:
                raise LimitReached(f"Step limit {MAX_STEPS} reached.")
            locals_snapshot = {}
            for key in sorted(frame.f_locals.keys()):
                if key in EXCLUDED_LOCALS:
                    continue
                value = frame.f_locals.get(key)
                entry = {
                    "repr": safe_repr(value),
                    "type": type(value).__name__,
                    "id": id(value),
                }
                if isinstance(value, list):
                    entry["list_items"] = [
                        safe_repr(item) for item in value
                    ]
                elif isinstance(value, dict):
                    entry["dict_items"] = [
                        (safe_repr(k), safe_repr(v))
                        for k, v in value.items()
                    ]
                locals_snapshot[key] = entry
            is_end = label and frame.f_code.co_name == "<module>"
            result = (label, arg) if label and not is_end else None
            frames, heap, hidden_frames = snapshot_stack(
                frame, calls, result
            )
            steps.append(
                {
                    "lineno": frame.f_lineno,
                    "locals": locals_snapshot,
                    "func": frame.f_code.co_name,
                    "frames": frames,
                    "heap": heap,
                    "hidden_frames": hidden_frames,
                    "event": "end" if is_end else label or "line",
                    "result": safe_repr(arg) if result else None,
                    "printed": printed.tell(),
                }
            )
        if event == "return":
            calls.finish(frame)
        return tracer

    printed = io.StringIO()
    error_message = ""

    try:
        compiled = compile(code, USER_FILENAME, "exec")
    except SyntaxError as exc:
        return steps, f"SyntaxError: {exc}"

    def run():
        exec_env = {"__name__": "__main__"}
        exec(prelude, exec_env, exec_env)
        try:
            sys.settrace(tracer)
            exec(compiled, exec_env, exec_env)
            if make_call is not None:
                sys.settrace(None)
                call = make_call(exec_env, steps)
                steps.clear()
                sys.settrace(tracer)
                call()
        finally:
            sys.settrace(None)

    with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(
        printed
    ):
        error = run_with_time_limit(run)
    if isinstance(error, LimitReached):
        error_message = str(error)
    elif isinstance(error, Exception):
        error_message = f"RuntimeError: {error}"

    output = printed.getvalue()
    if error_message:
        if output and not output.endswith("\n"):
            output += "\n"
        output += error_message
    output = output.rstrip()
    if steps:
        # Nothing runs after the last step, so it also shows any error.
        steps[-1]["printed"] = len(output)
    return steps, output


def clamp(value, low, high):
    return max(low, min(high, value))


def compute_code_height(height, header_lines):
    available = height - header_lines - 2
    if available < 1:
        return 0
    min_height = min(6, available)
    ideal = int((height - header_lines - 1) * 0.55)
    return clamp(ideal, min_height, available)


def draw_view(stdscr, code_lines, steps, output_text, current_step, top_line):
    stdscr.erase()
    height, width = stdscr.getmaxyx()

    header_lines = 2
    code_height = compute_code_height(height, header_lines)
    stdscr.addstr(0, 0, "Python Code Visualizer in Terminal)")
    stdscr.addstr(
        1, 0, "Keys: n/Right/Down next, p/Left/Up prev, q quit"
    )

    if height < 8 or width < 40 or code_height == 0:
        stdscr.addstr(3, 0, "Window too small.")
        stdscr.refresh()
        return top_line

    divider_y = header_lines + code_height
    stdscr.hline(divider_y, 0, "-", width)

    code_start = header_lines
    bottom_start = divider_y + 1
    bottom_height = height - bottom_start

    current_lineno = None
    if steps:
        current_lineno = steps[current_step]["lineno"]

    visible_lines = code_lines[top_line : top_line + code_height]
    for idx, line in enumerate(visible_lines):
        lineno = top_line + idx + 1
        prefix = f"{lineno:>4} "
        text = (prefix + line)[: width - 1]
        if current_lineno == lineno:
            stdscr.addstr(code_start + idx, 0, text, curses.A_REVERSE)
        else:
            stdscr.addstr(code_start + idx, 0, text)

    left_width = max(20, width // 2)
    right_width = width - left_width - 1

    stdscr.addstr(bottom_start, 0, "Locals")
    stdscr.addstr(bottom_start, left_width + 1, "Output")

    locals_lines = ["<no steps>"]
    if steps:
        locals_dict = steps[current_step]["locals"]
        locals_lines = [
            f"{k} = {entry['repr']}" for k, entry in locals_dict.items()
        ]
        if steps[current_step]["result"] is not None:
            step = steps[current_step]
            locals_lines.insert(0, f"{step['event']}: {step['result']}")
        output_text = output_text[: steps[current_step]["printed"]]
        if not locals_lines:
            locals_lines = ["<no locals>"]

    output_lines = output_text.splitlines() if output_text else ["<no output>"]

    locals_height = bottom_height - 1
    for i in range(locals_height):
        line = locals_lines[i] if i < len(locals_lines) else ""
        stdscr.addstr(bottom_start + 1 + i, 0, line[: left_width - 1])

    output_height = bottom_height - 1
    if output_height > 0:
        start_idx = max(0, len(output_lines) - output_height)
        visible_output = output_lines[start_idx:]
        for i, line in enumerate(visible_output):
            stdscr.addstr(
                bottom_start + 1 + i,
                left_width + 1,
                line[: right_width - 1],
            )

    status = "Step 0/0"
    if steps:
        status = f"Step {current_step + 1}/{len(steps)}"
    stdscr.addstr(0, width - len(status) - 1, status)

    stdscr.refresh()
    return top_line


def adjust_top_line(current_step, steps, code_height, top_line, total_lines):
    if not steps:
        return top_line
    lineno = steps[current_step]["lineno"]
    if lineno < top_line + 1:
        top_line = lineno - 1
    elif lineno > top_line + code_height:
        top_line = lineno - code_height
    return clamp(top_line, 0, max(0, total_lines - code_height))


def run_viewer(code, steps, output_text):
    code_lines = code.splitlines()

    def curses_main(stdscr):
        current_step = 0
        top_line = 0
        curses.curs_set(0)
        stdscr.keypad(True)

        height, width = stdscr.getmaxyx()
        header_lines = 2
        code_height = compute_code_height(height, header_lines)

        top_line = adjust_top_line(
            current_step, steps, code_height, top_line, len(code_lines)
        )

        draw_view(
            stdscr, code_lines, steps, output_text, current_step, top_line
        )

        while True:
            key = stdscr.getch()
            if key in (ord("q"), ord("Q")):
                break
            elif key in (ord("n"), curses.KEY_RIGHT, curses.KEY_DOWN):
                if steps and current_step < len(steps) - 1:
                    current_step += 1
            elif key in (ord("p"), curses.KEY_LEFT, curses.KEY_UP):
                if steps and current_step > 0:
                    current_step -= 1

            height, width = stdscr.getmaxyx()
            code_height = compute_code_height(height, header_lines)
            top_line = adjust_top_line(
                current_step, steps, code_height, top_line, len(code_lines)
            )
            draw_view(
                stdscr, code_lines, steps, output_text, current_step, top_line
            )

    curses.wrapper(curses_main)


def main():
    code = read_code_from_stdin()
    if not code.strip():
        print("No code provided.")
        return
    steps, output_text = trace_code(code)
    run_viewer(code, steps, output_text)


if __name__ == "__main__":
    main()
