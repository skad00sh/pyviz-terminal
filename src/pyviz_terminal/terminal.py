"""Full-screen terminal version: code, frames, objects and output.

The render_* functions turn a step into lines of text without touching the
screen. A line is a list of (text, style) pairs; STYLES lists the styles.

There are two views of the frames and objects. The diagram (see diagram.py)
has boxes and arrows. The list is more compact: objects are numbered, "→#3"
points to object 3, and linked lists, trees and grids are drawn as such, with
the names of the variables pointing at them.
"""

import argparse
import curses
import locale
import os
import sys

from pyviz_terminal.app import clamp
from pyviz_terminal.diagram import Diagram, grid_rows
from pyviz_terminal.leetcode import InputError, trace_problem
from pyviz_terminal.text import clean, cut_line, flow, line_width, text_width

# Links that lead back or across, so they do not define a list or tree.
SIDE_LINKS = {"prev", "previous", "parent", "random"}
KEYS = "←/→ step  PgUp/PgDn 10 steps  Home/End  h/j/k/l move  v change view  q quit"
MIN_HEIGHT, MIN_WIDTH = 12, 40
MAX_WAITING = 5  # Waiting calls to show, so that the objects stay in view.

# Style: (color, attribute)
STYLES = {
    "": (None, curses.A_NORMAL),
    "muted": (None, curses.A_DIM),
    "bold": (None, curses.A_BOLD),
    "title": (curses.COLOR_BLUE, curses.A_BOLD),
    "ref": (curses.COLOR_CYAN, curses.A_NORMAL),
    "variable": (curses.COLOR_BLUE, curses.A_BOLD),
    "result": (curses.COLOR_YELLOW, curses.A_BOLD),
    "current": (None, curses.A_REVERSE),
}
ASCII = str.maketrans(
    "→⇄·…←◂●▶◀▲▼─┄│┆┌┐└┘├┤┬┴┼", ">=..<<*><^v--||+++++++++"
)


# Objects


class Run:
    """What stays the same in all steps, so that the drawing is steady."""

    def __init__(self, steps):
        self.numbers = {}
        links = {}  # Type: names of the fields that link to the same type.
        fields = {}  # Type: names of all fields, in order.
        for step in steps:
            heap = step["heap"]
            for object_id, entry in heap.items():
                key = (object_id, entry["type"])
                self.numbers.setdefault(key, len(self.numbers) + 1)
                if entry["kind"] != "instance":
                    continue
                for name, value in entry["items"]:
                    fields.setdefault(entry["type"], {})[name] = True
                    target = heap.get(value.get("ref"))
                    if target and target["type"] == entry["type"]:
                        links.setdefault(entry["type"], set()).add(name)

        self.next_links = {}  # Type of a linked list's nodes: its link.
        self.child_links = {}  # Type of a tree's nodes: links to children.
        for type_name, names in links.items():
            if names & {"left", "right"}:
                names |= {"left", "right"}  # A tree, even if one is not used.
            ordered = [n for n in fields[type_name] if n in names]
            forward = [n for n in ordered if n not in SIDE_LINKS] or ordered
            if "next" in forward or len(forward) == 1:
                self.next_links[type_name] = (
                    "next" if "next" in forward else forward[0]
                )
            else:
                self.child_links[type_name] = forward


class ObjectsView:
    """Draws all objects of one step, each of them once."""

    def __init__(self, step, run, width):
        self.heap = step["heap"]
        self.run = run
        self.width = width
        self.drawn = set()
        self.variables = {}  # Object id: names in the running function.
        if step["frames"]:
            for name, value in step["frames"][-1]["vars"]:
                if "ref" in value:
                    names = self.variables.setdefault(value["ref"], [])
                    names.append(clean(str(name)))

    def number(self, object_id):
        entry = self.heap[object_id]
        return self.run.numbers[object_id, entry["type"]]

    def value(self, value):
        if "ref" in value:
            return [(f"→#{self.number(value['ref'])}", "ref")]
        return [(clean(value["text"]), "")]

    def names(self, object_id):
        return ", ".join(self.variables.get(object_id, ()))

    def header(self, object_id):
        entry = self.heap[object_id]
        line = [
            (f"#{self.number(object_id)} ", "ref"),
            (entry["type"], "bold"),
        ]
        if object_id in self.variables:
            line.append((f" ◂ {self.names(object_id)}", "variable"))
        return line

    def inner_objects(self, object_id):
        """Ids of the objects that are drawn as part of this one."""
        entry = self.heap[object_id]
        if entry["type"] in self.run.next_links:
            links = [self.run.next_links[entry["type"]]]
        else:
            links = self.run.child_links.get(entry["type"], ())
        if links:
            fields = dict(entry["items"])
            return [
                fields[name]["ref"]
                for name in links
                if "ref" in fields.get(name, ())
            ]
        return grid_rows(self.heap, entry)

    def lines(self):
        ids = sorted(self.heap, key=self.number)
        inner = {
            other
            for object_id in ids
            for other in self.inner_objects(object_id)
            if other != object_id
        }
        lines = []
        # The second round draws what only a cycle leads to.
        for object_id in [i for i in ids if i not in inner] + ids:
            if object_id not in self.drawn:
                lines += self.draw(object_id) + [[]]
        return lines[:-1]

    def draw(self, object_id):
        entry = self.heap[object_id]
        if entry["type"] in self.run.next_links:
            return self.draw_chain(object_id)
        if entry["type"] in self.run.child_links:
            return self.draw_tree(object_id)
        rows = grid_rows(self.heap, entry)
        if rows and not self.drawn.intersection(rows):
            return self.draw_grid(object_id, rows)
        return self.draw_simple(object_id)

    def draw_simple(self, object_id):
        self.drawn.add(object_id)
        entry = self.heap[object_id]
        header = self.header(object_id)
        cells = []
        for key, value in entry["items"]:
            text = self.value(value)
            if entry["kind"] == "sequence":
                cells.append(
                    ([(f"  {key} ", "muted")], [("│ ", "muted")] + text + [(" ", "")])
                )
            elif entry["kind"] == "set":
                cells.append((text + [("  ", "")], []))
            else:
                sign = ": " if entry["kind"] == "dict" else "="
                name = (clean(str(key)) + sign, "muted")
                cells.append(([name] + text + [("  ", "")], []))
        if not cells:
            return [header + [("  empty", "muted")]]

        more = [(f"… {entry['hidden']} more", "muted")] if entry["hidden"] else []
        if entry["kind"] == "sequence":
            cells.append(([], [("│ ", "muted")] + more))
        elif more:
            cells.append((more, []))
        lines = flow(cells, self.width - 2)
        if len(lines) == 1:
            joined = header + [("  ", "")] + lines[0]
            if line_width(joined) <= self.width:
                return [joined]
        return [header] + [[("  ", "")] + line for line in lines]

    def draw_grid(self, object_id, rows):
        self.drawn.update([object_id], rows)
        entry = self.heap[object_id]
        texts = [
            [clean(value["text"]) for _, value in self.heap[row]["items"]]
            for row in rows
        ]
        columns = max(map(len, texts))
        sizes = [
            max(
                [len(str(column))]
                + [text_width(row[column]) for row in texts if column < len(row)]
            )
            for column in range(columns)
        ]
        margin = max(len(f"{i} #{self.number(row)}") for i, row in enumerate(rows))
        heading = "".join(f"  {i:<{size}}" for i, size in enumerate(sizes))
        lines = [
            self.header(object_id),
            [(" " * (margin + 3) + heading, "muted")],
        ]
        for index, (row, cells) in enumerate(zip(rows, texts)):
            number = f"#{self.number(row)}"
            space = " " * (margin - len(f"{index} {number}") + 1)
            line = [("  ", ""), (f"{index} ", "muted"), (number, "ref"), (space, "")]
            for size, text in zip(sizes, cells):
                line += [("│", "muted"), (text + " " * (size - text_width(text) + 1), "")]
            line.append(("│", "muted"))
            if self.heap[row]["hidden"]:
                line.append((f" … {self.heap[row]['hidden']} more", "muted"))
            if row in self.variables:
                line.append((f" ◂ {self.names(row)}", "variable"))
            lines.append(line)
        if entry["hidden"]:
            lines.append([(f"  … {entry['hidden']} more", "muted")])
        return lines

    def node(self, object_id, links):
        """A node of a list or tree: its number and its other fields."""
        line = [(f"#{self.number(object_id)}", "ref")]
        fields = [
            (name, value)
            for name, value in self.heap[object_id]["items"]
            if name not in links and name not in SIDE_LINKS
        ]
        for name, value in fields:
            line.append((" ", ""))
            if len(fields) > 1:
                line.append((f"{clean(name)}=", "muted"))
            line += self.value(value)
        return line

    def draw_chain(self, object_id):
        type_name = self.heap[object_id]["type"]
        link = self.run.next_links[type_name]
        cells = []
        before = None
        while object_id is not None:
            self.drawn.add(object_id)
            fields = dict(self.heap[object_id]["items"])
            top = self.node(object_id, [link])
            # A link back to the node before is shown by the arrow instead.
            for name in SIDE_LINKS.intersection(fields) - {link}:
                target = fields[name].get("ref")
                if target is not None and (target != before or name == "random"):
                    top += [(f" ({name}", "muted")]
                    top += self.value(fields[name]) + [(")", "muted")]

            following = fields.get(link)
            after = None
            if following is not None:
                target = following.get("ref")
                if target is None:
                    top += [(" → ", "ref")] + self.value(following)
                elif (
                    target in self.drawn
                    or self.heap[target]["type"] != type_name
                ):
                    top += [(" ", "")] + self.value(following)
                else:
                    after = target
                    back = dict(self.heap[target]["items"])
                    both = any(
                        back.get(name, {}).get("ref") == object_id
                        for name in ("prev", "previous")
                    )
                    top.append((" ⇄ " if both else " → ", "ref"))
            names = self.names(object_id)
            cells.append((top, [(names + " ", "variable")] if names else []))
            before, object_id = object_id, after
        lines = flow(cells, self.width - 2)
        return [[(type_name, "bold")]] + [[("  ", "")] + line for line in lines]

    def draw_tree(self, object_id):
        type_name = self.heap[object_id]["type"]
        links = self.run.child_links[type_name]
        lines = [[(type_name, "bold")]]

        def add(node_id, prefix, indent):
            self.drawn.add(node_id)
            line = prefix + self.node(node_id, links)
            if node_id in self.variables:
                line.append((f" ◂ {self.names(node_id)}", "variable"))
            lines.append(line)
            fields = dict(self.heap[node_id]["items"])
            children = [(name, fields[name]) for name in links if name in fields]
            if not any("ref" in value for _, value in children):
                return
            for index, (name, value) in enumerate(children):
                is_last = index == len(children) - 1
                branch = [
                    (indent + ("└ " if is_last else "├ ") + f"{name} ", "muted")
                ]
                target = value.get("ref")
                # A branch that gets too deep is drawn by itself below.
                if (
                    target is None
                    or target in self.drawn
                    or self.heap[target]["type"] != type_name
                    or len(indent) > self.width // 2
                ):
                    lines.append(branch + self.value(value))
                else:
                    add(target, branch, indent + ("    " if is_last else "│   "))

        add(object_id, [("  ", "")], "  ")
        return lines


def render_objects(step, run, width):
    return ObjectsView(step, run, width).lines()


# Frames and the rest


def frame_value(value, step, run):
    if "ref" not in value:
        return (clean(value["text"]), "")
    type_name = step["heap"][value["ref"]]["type"]
    number = run.numbers[value["ref"], type_name]
    return (f"→#{number} {type_name}", "ref")


def render_frames(step, run):
    """Waiting calls take one line; the running one shows a line per variable."""
    lines = []
    last = len(step["frames"]) - 1
    skipped = max(0, last - MAX_WAITING)
    for index, frame in enumerate(step["frames"]):
        if 0 < index <= skipped:
            continue
        variables = [
            (clean(str(name)), frame_value(value, step, run))
            for name, value in frame["vars"]
        ]
        if index < last:
            line = [(clean(frame["label"]), "muted")]
            for name, value in variables:
                line += [(f"  {name}=", "muted"), value]
            lines.append(line)
            more = skipped + step["hidden_frames"]
            if index == 0 and more:
                lines.append([(f"… {more} more calls", "muted")])
            continue
        lines.append([(clean(frame["label"]), "title")])
        size = max([text_width(name) for name, _ in variables], default=0)
        for name, value in variables:
            # A name with a space is the result, not a variable.
            style = "result" if " " in name else ""
            space = " " * (size - text_width(name) + 2)
            lines.append([("  " + name + space, style), value])
    return lines


def render_code(code_lines, lineno, height):
    """The part of the code around the current line."""
    top = clamp(lineno - 1 - height // 2, 0, max(0, len(code_lines) - height))
    digits = len(str(len(code_lines)))
    lines = []
    for index in range(top, min(len(code_lines), top + height)):
        text = clean(code_lines[index])
        if index + 1 == lineno:
            lines.append([(f"{index + 1:>{digits}}  {text} ", "current")])
        else:
            lines.append([(f"{index + 1:>{digits}}  ", "muted"), (text, "")])
    return lines


def render_title(steps, current, run):
    step = steps[current]
    line = [(f"Step {current + 1} of {len(steps)}", "bold")]
    if step["event"] == "end":
        line.append((" · finished", "result"))
    elif step["event"] != "line":
        verb = "yields" if step["event"].startswith("Yield") else "returns"
        _, value = step["frames"][-1]["vars"][-1]
        text, _ = frame_value(value, step, run)
        line.append((f" · {clean(step['frames'][-1]['label'])} {verb} {text}", "result"))
    if step.get("call"):
        line.append((f"   {clean(step['call'])}", ""))
    return line


# Screen


class Screen:
    def __init__(self, window):
        self.window = window
        self.is_unicode = "UTF" in window.encoding.upper()
        self.attributes = {}
        has_colors = curses.has_colors()
        if has_colors:
            curses.use_default_colors()
        colors = sorted({c for c, _ in STYLES.values() if c is not None})
        for style, (color, attribute) in STYLES.items():
            if has_colors and color is not None:
                pair = colors.index(color) + 1
                curses.init_pair(pair, color, -1)
                attribute |= curses.color_pair(pair)
            self.attributes[style] = attribute

    def put(self, y, x, line, width):
        for text, style in cut_line(line, width):
            size = text_width(text)
            if not self.is_unicode:
                text = text.translate(ASCII).encode("ascii", "replace").decode()
            try:
                self.window.addstr(y, x, text, self.attributes[style])
            except curses.error:
                pass  # Drawing in the bottom right corner always "fails".
            x += size

    def put_panel(self, area, title, lines, scroll=0):
        """Draw a titled part of the screen. Returns the scroll that fits."""
        y, x, height, width = area
        space = height - 1
        scroll = clamp(scroll, 0, max(0, len(lines) - space))
        heading = [(title, "title")]
        if len(lines) > space:
            end = min(len(lines), scroll + space)
            heading.append((f"  lines {scroll + 1}-{end} of {len(lines)}", "muted"))
        self.put(y, x, heading, width)
        for index, line in enumerate(lines[scroll : scroll + space]):
            self.put(y + 1 + index, x, line, width)
        return scroll


def plan_areas(height, width, has_output, is_diagram):
    """Split the screen: (y, x, height, width) of each panel.

    The diagram gets the full width below the code, or everything right of it
    on a very wide screen. The list needs less width, so it goes on the right
    from 90 columns. On other screens it goes below the code, with the objects
    next to the frames if they fit. Without an area of their own, the objects
    go below the frames.
    """
    top, bottom = 1, height - 2
    room = bottom - top
    output = clamp(room // 4, 3, 8) if has_output else 0
    state = "diagram" if is_diagram else "frames"
    if width >= (170 if is_diagram else 90):
        left = min(width // 2, 60 if is_diagram else 80) - 2
        right = left + 3
        code = room - output
        return {
            "code": (top, 0, code, left),
            "output": (top + code, 0, output, left),
            state: (top, right, room, width - right),
        }
    if is_diagram and width >= 70:
        code = clamp(room // 3, 4, 14)
        left = width * 3 // 5 if has_output else width
        areas = {
            "code": (top, 0, code, left - 2),
            "diagram": (top + code, 0, room - code, width),
        }
        if has_output:
            areas["output"] = (top, left, code, width - left)
        return areas
    output = min(output, 4)
    code = clamp((room - output) * 2 // 5, 3, 14)
    areas = {
        "code": (top, 0, code, width),
        state: (top + code, 0, room - code - output, width),
        "output": (bottom - output, 0, output, width),
    }
    if width >= 70:
        y, _, rows, _ = areas["frames"]
        left = width * 2 // 5
        areas["frames"] = (y, 0, rows, left - 2)
        areas["objects"] = (y, left, rows, width - left)
    return areas


def clean_lines(text):
    return [[(clean(line), "")] for line in text.splitlines()]


class Viewer:
    def __init__(self, window, code, steps, output, summary):
        self.window = window
        self.screen = Screen(window)
        self.code_lines = code.splitlines()
        self.steps = steps
        self.output = output
        self.summary = clean(summary or "")
        self.run = Run(steps)
        self.diagram = Diagram(steps, self.run.numbers)
        self.is_diagram = True
        self.current = 0
        self.scroll = 0  # First line of the list.
        self.pan = (0, 0)  # First row and column of the diagram.

    def draw(self):
        self.window.erase()
        height, width = self.window.getmaxyx()
        if height < MIN_HEIGHT or width < MIN_WIDTH:
            message = f"Please enlarge the window to {MIN_WIDTH}x{MIN_HEIGHT}."
            self.screen.put(0, 0, [(message, "")], width)
            self.window.refresh()
            return

        step = self.steps[self.current]
        areas = plan_areas(height, width, bool(self.output), self.is_diagram)
        title = render_title(self.steps, self.current, self.run)
        self.screen.put(0, 0, title, width)
        code = render_code(self.code_lines, step["lineno"], areas["code"][2] - 1)
        self.screen.put_panel(areas["code"], "Code", code)
        if self.output:
            printed = clean_lines(self.output[: step["printed"]])
            self.screen.put_panel(
                areas["output"], "Output so far", printed, len(printed)
            )
        if self.is_diagram:
            self.draw_diagram(areas["diagram"])
        else:
            self.draw_list(step, areas)
        self.screen.put(height - 2, 0, [(self.summary, "bold")], width)
        self.screen.put(height - 1, 0, [(KEYS, "muted")], width)
        self.window.refresh()

    def draw_diagram(self, area):
        y, x, height, width = area
        rows = height - 1
        canvas = self.diagram.draw(self.current)
        self.pan = tuple(
            clamp(start, 0, max(0, size - space))
            for start, size, space in zip(
                self.pan, (canvas.height, canvas.width), (rows, width)
            )
        )
        top, left = self.pan
        heading = [("Frames and objects", "title")]
        hidden = [
            name
            for name, is_hidden in (
                ("left", left > 0),
                ("right", canvas.width > left + width),
                ("above", top > 0),
                ("below", canvas.height > top + rows),
            )
            if is_hidden
        ]
        if hidden:
            heading.append((f"  more {', '.join(hidden)}: h/j/k/l", "muted"))
        self.screen.put(y, x, heading, width)
        for index, line in enumerate(canvas.lines(top, left, rows, width)):
            self.screen.put(y + 1 + index, x, line, width)

    def draw_list(self, step, areas):
        put_panel = self.screen.put_panel
        frames = render_frames(step, self.run)
        width = areas.get("objects", areas["frames"])[3]
        objects = render_objects(step, self.run, width)
        if "objects" in areas:
            # The running function is at the end, so that has to be visible.
            put_panel(areas["frames"], "Frames", frames, len(frames))
            self.scroll = put_panel(
                areas["objects"], "Objects", objects, self.scroll
            )
        else:
            if objects:
                frames += [[], [("Objects", "title")]] + objects
            self.scroll = put_panel(
                areas["frames"], "Frames", frames, self.scroll
            )

    def handle(self, key):
        last = len(self.steps) - 1
        steps = {
            ord("n"): 1,
            curses.KEY_RIGHT: 1,
            curses.KEY_DOWN: 1,
            ord("p"): -1,
            curses.KEY_LEFT: -1,
            curses.KEY_UP: -1,
            curses.KEY_NPAGE: 10,
            curses.KEY_PPAGE: -10,
            curses.KEY_HOME: -last,
            ord("g"): -last,
            curses.KEY_END: last,
            ord("G"): last,
        }
        self.current = clamp(self.current + steps.get(key, 0), 0, last)
        moves = {"h": (0, -8), "l": (0, 8), "j": (2, 0), "k": (-2, 0)}
        down, right = moves.get(chr(key) if 0 < key < 128 else "", (0, 0))
        if self.is_diagram:
            self.pan = (self.pan[0] + down, self.pan[1] + right)
        else:
            self.scroll += down // 2
        if key == ord("v"):
            self.is_diagram = not self.is_diagram


def run_viewer(code, steps, output, summary=None):
    def show(window):
        curses.curs_set(0)
        viewer = Viewer(window, code, steps, output, summary)
        while True:
            viewer.draw()
            key = window.getch()
            if key in (ord("q"), ord("Q")):
                return
            viewer.handle(key)

    locale.setlocale(locale.LC_ALL, "")
    try:
        curses.wrapper(show)
    except KeyboardInterrupt:
        pass


# Command line


def read_block(prompt):
    print(prompt)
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


def read_file(path):
    try:
        with open(path, encoding="utf-8") as file:
            return file.read()
    except (OSError, UnicodeDecodeError) as exc:
        sys.exit(f"Cannot read {path}: {exc}")


def main(arguments=None):
    parser = argparse.ArgumentParser(
        description="Step through Python code in the terminal.",
        epilog="Without a file, paste the code and the test case.",
    )
    parser.add_argument("file", nargs="?", help="Python file to run")
    parser.add_argument(
        "input", nargs="?", help="file with the LeetCode test case"
    )
    parser.add_argument(
        "-i",
        "--input",
        dest="text",
        metavar="TEXT",
        help='the test case itself, such as "nums = [3,3], target = 6"',
    )
    options = parser.parse_args(arguments)
    if options.input and options.text is not None:
        parser.error("give the test case as a file or as text, not both")

    if options.file:
        code = read_file(options.file)
        text = options.text or ""
        if options.input:
            text = read_file(options.input)
    else:
        code = read_block("Paste Python code. End with a line containing only END.")
        text = options.text
        if text is None:
            text = read_block(
                "Paste the LeetCode test case, or nothing. End with END again."
            )

    if not code.strip():
        sys.exit("There is no code to run.")
    try:
        steps, output, summary = trace_problem(code, text)
    except InputError as exc:
        sys.exit(str(exc))
    if not steps:
        sys.exit(output or "No steps recorded.")
    if not sys.stdout.isatty():
        sys.exit("The viewer needs a terminal.")
    if not sys.stdin.isatty():
        # The code was piped in, so read the keys from the terminal itself.
        os.dup2(os.open("/dev/tty", os.O_RDONLY), 0)
    run_viewer(code, steps, output, summary)
