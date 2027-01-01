"""Boxes and arrows for the terminal version.

Positions are in characters. As in the web version, each object keeps one
position for the whole run, so that nothing jumps between steps.
"""

import heapq
from collections import Counter

from pyviz_terminal.text import char_width, clean, text_width

COLUMN_GAP = 5
ROW_GAP = 2
FRAMES_GAP = 6  # Between the frames and the objects.
MAX_TEXT = 16
MAX_LINE = 44  # Longer rows of list items are wrapped.
MAX_WAITING = 5  # Waiting calls to show.
MAX_TRIES = 6  # Orders in which to draw the arrows, until all of them fit.
MAX_SEARCH = 30000  # Positions to try before giving up on an arrow.
# Links drawn dashed, and followed last when arranging the objects.
BACKWARD = {"prev", "previous", "parent", "tail", "last", "rear"}

RIGHT, DOWN, LEFT, UP = 1, 2, 4, 8  # Sides of a character that a line touches.
MOVES = {RIGHT: (1, 0), DOWN: (0, 1), LEFT: (-1, 0), UP: (0, -1)}
OPPOSITE = {RIGHT: LEFT, LEFT: RIGHT, UP: DOWN, DOWN: UP}
ACROSS = {RIGHT | LEFT: UP | DOWN, UP | DOWN: RIGHT | LEFT}
HEADS = {RIGHT: "▶", DOWN: "▼", LEFT: "◀", UP: "▲"}
LINES = dict(
    zip((5, 10, 3, 6, 9, 12, 7, 13, 11, 14, 15), "─│┌┐└┘┬┴├┤┼")
)
DASHED = {5: "┄", 10: "┆"}
# Entering a box from the left reads best.
ENTRY_COST = {RIGHT: 0, DOWN: 3, UP: 3, LEFT: 5}


def grid_rows(heap, entry):
    """Ids of the rows, if this is a list of lists of plain values."""
    if entry["kind"] != "sequence" or not entry["items"]:
        return []
    rows = [value.get("ref") for _, value in entry["items"]]
    if None in rows or len(set(rows)) < len(rows):
        return []
    for row in rows:
        if heap[row]["kind"] != "sequence" or any(
            "ref" in value for _, value in heap[row]["items"]
        ):
            return []
    return rows


def short(text, limit=MAX_TEXT):
    text = clean(str(text))
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Canvas:
    """A sheet of characters, each with a style."""

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.rows = [[(" ", "")] * width for _ in range(height)]

    def put(self, x, y, text, style=""):
        for char in text:
            size = char_width(char)
            if size and 0 <= x and x + size <= self.width:
                self.rows[y][x] = (char, style)
                if size == 2:
                    self.rows[y][x + 1] = ("", style)
            x += size

    def trim(self):
        """Drop the empty space at the bottom and on the right."""
        while self.rows and not any(c.strip() for c, _ in self.rows[-1]):
            self.rows.pop()
        self.height = len(self.rows)
        self.width = max(
            (
                x + 1
                for row in self.rows
                for x, (char, _) in enumerate(row)
                if char != " "
            ),
            default=0,
        )

    def lines(self, top=0, left=0, height=None, width=None):
        height = self.height if height is None else height
        width = self.width if width is None else width
        result = []
        for row in self.rows[top : top + height]:
            line = []
            for char, style in row[left : min(self.width, left + width)]:
                if line and line[-1][1] == style:
                    line[-1] = (line[-1][0] + char, style)
                else:
                    line.append((char, style))
            result.append(line)
        return result


class Box:
    """The contents of a frame or object.

    Each row is (cells, target): cells are (offset, text, style), and target
    is the id of the object that an arrow from this row leads to, if any.
    """

    def __init__(self, title, rows):
        self.title = title
        self.rows = rows
        ends = [text_width(title) + 2]
        for cells, target in rows:
            space = target is None  # Before the border, unless a dot is on it.
            ends += [x + text_width(text) + space for x, text, _ in cells]
        self.width = max(ends) + 3
        self.height = len(rows) + 2


def named_rows(items, digits, name_style="muted"):
    """One row for each name and value."""
    names = [short(name) for name, _ in items]
    size = max(map(text_width, names), default=0)
    rows = []
    for name, (_, value) in zip(names, items):
        # A name with a space is a result, not a variable.
        cells = [(0, name, "result" if " " in name else name_style)]
        if "ref" in value:
            # Room for "→#12", in case there is none for the arrow.
            cells.append((size + 2, " " * (digits + 2), ""))
        else:
            cells.append((size + 2, short(value["text"]), ""))
        rows.append((cells, value.get("ref")))
    return rows


def table_rows(items):
    """List items next to each other, below their index."""
    rows = []
    top, bottom, x = [], [], 0
    for key, value in items:
        text = short(value["text"])
        size = max(text_width(text), len(str(key))) + 2
        if x and x + size > MAX_LINE:
            rows += [(top, None), (bottom, None)]
            top, bottom, x = [], [], 0
        top.append((x, str(key), "muted"))
        bottom.append((x, text, ""))
        x += size
    return rows + [(top, None), (bottom, None)]


def matrix_rows(heap, rows):
    """A list of lists as a table. Marks rows that are cut short with "…"."""
    texts = [
        [short(value["text"], 8) for _, value in heap[row]["items"]]
        for row in rows
    ]
    columns = max(map(len, texts))
    sizes = [
        max([len(str(i))] + [text_width(t[i]) for t in texts if i < len(t)])
        for i in range(columns)
    ]
    margin = len(str(len(rows) - 1)) + 2
    starts = [margin + sum(sizes[:i]) + 2 * i for i in range(columns)]
    result = [([(x, str(i), "muted") for i, x in enumerate(starts)], None)]
    for index, (row, cells) in enumerate(zip(rows, texts)):
        line = [(0, str(index), "muted")]
        line += [(x, text, "") for x, text in zip(starts, cells)]
        if heap[row]["hidden"]:
            line.append((margin + sum(sizes) + 2 * columns, "…", "muted"))
        result.append((line, None))
    return result


def object_box(title, heap, entry, digits):
    items = entry["items"]
    matrix = grid_rows(heap, entry)
    if not items:
        rows = [([(0, "empty", "muted")], None)]
    elif matrix:
        rows = matrix_rows(heap, matrix)
    elif entry["kind"] == "sequence" and not any("ref" in v for _, v in items):
        rows = table_rows(items)
    elif entry["kind"] == "set":
        rows = [([(0, short(v["text"]), "")], None) for _, v in items]
    else:
        rows = named_rows(items, digits)
    if entry["hidden"]:
        rows = rows + [([(0, f"… {entry['hidden']} more", "muted")], None)]
    return Box(title, rows)


def overlaps(x, y, box, other, gap_x, gap_y):
    return (
        x < other[0] + other[2] + gap_x
        and other[0] < x + box[0] + gap_x
        and y < other[1] + other[3] + gap_y
        and other[1] < y + box[1] + gap_y
    )


class Diagram:
    def __init__(self, steps, numbers):
        self.steps = steps
        self.numbers = numbers
        self.digits = len(str(len(numbers)))
        self.sizes = {}  # Number: largest (width, height) in the run.
        self.shown = {}  # Number: bits of the steps that show the object.
        self.last_drawn = (None, None)
        self.measure()
        self.frame_width = self.measure_frames()
        self.left = self.frame_width + FRAMES_GAP
        self.homes = {}  # Number: (x, y, width, height)
        self.plan_homes()

    def number(self, heap, object_id):
        return self.numbers[object_id, heap[object_id]["type"]]

    def visible(self, step):
        """Ids of the objects with a box: all but the rows of a matrix."""
        heap = step["heap"]
        inside = set()
        for entry in heap.values():
            inside.update(grid_rows(heap, entry))
        return [object_id for object_id in heap if object_id not in inside]

    def measure(self):
        known = {}
        for index, step in enumerate(self.steps):
            heap = step["heap"]
            for object_id in self.visible(step):
                entry = heap[object_id]
                key = (
                    entry["type"],
                    entry["kind"],
                    entry["hidden"],
                    tuple((k, v.get("text")) for k, v in entry["items"]),
                )
                if key not in known or grid_rows(heap, entry):
                    title = f"#{'0' * self.digits} {entry['type']}"
                    box = object_box(title, heap, entry, self.digits)
                    known[key] = (box.width, box.height)
                size = known[key]
                number = self.number(heap, object_id)
                old = self.sizes.get(number, (0, 0))
                self.sizes[number] = tuple(map(max, old, size))
                self.shown[number] = self.shown.get(number, 0) | 1 << index

    def measure_frames(self):
        widest = 12
        seen = set()
        for step in self.steps:
            for frame in step["frames"]:
                key = (
                    frame["label"],
                    tuple((n, v.get("text")) for n, v in frame["vars"]),
                )
                if key not in seen:
                    seen.add(key)
                    widest = max(widest, self.frame_box(frame).width)
        return widest

    def frame_box(self, frame):
        rows = named_rows(frame["vars"], self.digits, "")
        return Box(short(frame["label"], 24), rows)

    # Positions

    def links(self, step):
        """The objects that each object leads to, and those of the frames."""
        heap = step["heap"]
        visible = set(self.visible(step))
        children = {}
        for object_id in heap:
            if object_id not in visible:
                continue
            refs = [
                (str(name) in BACKWARD, value["ref"])
                for name, value in heap[object_id]["items"]
                if value.get("ref") in visible
            ]
            refs.sort(key=lambda ref: ref[0])
            children[self.number(heap, object_id)] = tuple(
                self.number(heap, ref) for _, ref in refs
            )
        roots = tuple(
            self.number(heap, value["ref"])
            for frame in step["frames"]
            for _, value in frame["vars"]
            if value.get("ref") in visible
        )
        return children, roots

    def arrange(self, children, roots):
        """Lay out one step: lists become rows, trees branch to the right.

        Returns {number: (x, y, parent)} in the order of placement.
        """
        pointed_at = {
            child
            for number, others in children.items()
            for child in others
            if child != number
        }
        placed = {}
        bottom = 0
        # Start with what nothing points to, so that lists are not split. End
        # with everything, for objects that only frames not shown lead to.
        ordered = sorted(roots, key=lambda number: number in pointed_at)
        for root in ordered + list(children):
            stack = [(root, self.left, None, None)]
            while stack:
                number, x, y, parent = stack.pop()
                if number in placed:
                    continue
                y = bottom if y is None else y
                placed[number] = (x, y, parent)
                width, height = self.sizes[number]
                bottom = max(bottom, y + height + ROW_GAP)
                fresh = [c for c in children[number] if c not in placed]
                for index in reversed(range(len(fresh))):
                    right = x + width + COLUMN_GAP
                    row = y if index == 0 else None
                    stack.append((fresh[index], right, row, number))
        return placed

    def free_spot(self, number, x, y):
        """The closest spot that is free whenever the object is shown.

        Moving down counts as closer, which keeps rows in order.
        """
        size = self.sizes[number]
        shown = self.shown[number]
        others = [
            home
            for other, home in self.homes.items()
            if self.shown[other] & shown
        ]
        spots = [(0, x, y)]
        tried = {(x, y)}
        for _ in range(400):
            if not spots:
                break
            _, left, top = heapq.heappop(spots)
            for other in others:
                if overlaps(
                    left, top, size, other, COLUMN_GAP - 1, ROW_GAP - 1
                ):
                    break
            else:
                return (left, top) + size
            for spot in (
                (other[0] + other[2] + COLUMN_GAP, top),
                (left, other[1] + other[3] + ROW_GAP),
                (left, other[1] - size[1] - ROW_GAP),
            ):
                if spot[1] >= 0 and spot not in tried:
                    tried.add(spot)
                    # A character is about twice as high as it is wide.
                    far = (0.75 * (spot[0] - x)) ** 2 + (spot[1] - y) ** 2
                    heapq.heappush(spots, (far,) + spot)
        return (x, max(o[1] + o[3] for o in others) + ROW_GAP) + size

    def plan_homes(self):
        """Give each object one position for the whole run.

        Structures that are large, well linked and shown for many steps are
        arranged first. The others are fitted in around them.
        """
        shapes = {}
        times = Counter()
        for step in self.steps:
            children, roots = self.links(step)
            key = tuple(children.items())
            shapes.setdefault(key, (children, roots))
            times[key] += 1

        def score(key):
            linked = {child for _, others in key for child in others}
            return times[key] * (len(key) + 3 * len(linked))

        scores = {key: score(key) for key in shapes}
        order = sorted(shapes, key=lambda key: -scores[key])
        # Of the best few, start with the earliest, since that is seen first.
        best = scores[order[0]]
        order.insert(0, next(k for k in shapes if scores[k] >= 0.85 * best))
        for key in order:
            children, roots = shapes[key]
            if all(number in self.homes for number in children):
                continue
            added = set()
            placed = self.arrange(children, roots)
            for number, (x, y, parent) in placed.items():
                if number in self.homes:
                    continue
                if parent in added:
                    # Follow the object that points here, if that had to move.
                    x += self.homes[parent][0] - placed[parent][0]
                    y = max(0, y + self.homes[parent][1] - placed[parent][1])
                added.add(number)
                self.homes[number] = self.free_spot(number, x, y)

    # Drawing

    def draw(self, index):
        """The canvas with a step. The running function is at the top."""
        if self.last_drawn[0] != index:
            self.last_drawn = (index, self.draw_step(self.steps[index]))
        return self.last_drawn[1]

    def draw_step(self, step):
        heap = step["heap"]
        boxes = []  # (x, y, width, box, style of the border, number)
        y = 0
        waiting = step["frames"][:-1]
        shown = step["frames"][-1:] + waiting[::-1][:MAX_WAITING]
        for frame in shown:
            box = self.frame_box(frame)
            style = "muted" if y else "title"
            boxes.append((0, y, self.frame_width, box, style, None))
            y += box.height
        more = len(waiting) - MAX_WAITING + step["hidden_frames"]
        note = y
        y += more > 0

        where = {}
        for object_id in self.visible(step):
            entry = heap[object_id]
            number = self.number(heap, object_id)
            title = f"#{number} {entry['type']}"
            box = object_box(title, heap, entry, self.digits)
            left, top = self.homes[number][:2]
            where[object_id] = (left, top, box.width, box.height)
            boxes.append((left, top, box.width, box, "ref", object_id))

        # Leave room for arrows around the boxes. What is not used is cut.
        arrows = sum(
            target is not None for box in boxes for _, target in box[3].rows
        )
        room = 4 + min(arrows, 12)
        width = max(x + w for x, _, w, _, _, _ in boxes) + room
        height = max([y] + [top + b.height for _, top, _, b, _, _ in boxes])
        height += room
        canvas = Canvas(width, height)
        if more > 0:
            canvas.put(1, note, f"… {more} more calls", "muted")

        dots = []
        for x, y, w, box, style, owner in boxes:
            dots += self.draw_box(canvas, x, y, w, box, style, owner is None)
        # Short arrows first: they have the fewest ways to go.
        dots.sort(key=lambda dot: (dot[4], self.distance(dot, where)))
        router, failed = self.connect(dots, boxes, where, width, height)
        for x, y, target, style, _ in failed:
            text = f"→#{self.number(heap, target)}"
            canvas.put(x, y, "│", style)
            canvas.put(x - 1 - len(text), y, text, "ref")
        router.draw(canvas)
        canvas.trim()
        return canvas

    @staticmethod
    def connect(dots, boxes, where, width, height):
        """Find a way for all arrows. Returns the router and what failed."""
        hidden = [dot for dot in dots if dot[2] not in where]
        order = [dot for dot in dots if dot[2] in where]
        best = None
        for _ in range(MAX_TRIES):
            router = Router(width, height)
            for x, y, w, box, _, _ in boxes:
                router.block(x, y, w, box.height)
            router.starts.update((x + 1, y) for x, y, *_ in order)
            failed = [
                dot
                for dot in order
                if not router.connect(
                    dot[0], dot[1], dot[2], where[dot[2]], dot[3], dot[4]
                )
            ]
            if best is None or len(failed) < len(best[1]):
                best = (router, failed)
            if not failed or len(order) > 60:
                break
            # Earlier arrows were in the way, so let these go first.
            order = failed + [dot for dot in order if dot not in failed]
        return best[0], best[1] + hidden

    @staticmethod
    def distance(dot, where):
        if dot[2] not in where:
            return 0
        x, y, _, _ = where[dot[2]]
        return abs(x - dot[0]) + abs(y - dot[1])

    @staticmethod
    def draw_box(canvas, x, y, width, box, style, is_frame):
        """Draw a box. Returns where its arrows start."""
        title = f" {box.title} "
        line = "─" * (width - 2 - text_width(title))
        canvas.put(x, y, f"┌{title}{line}┐", style)
        dots = []
        right = x + width - 1
        for index, (cells, target) in enumerate(box.rows, y + 1):
            canvas.put(x, index, "│", style)
            canvas.put(right, index, "│", style)
            for offset, text, text_style in cells:
                canvas.put(x + 2 + offset, index, text, text_style)
            if target is not None:
                canvas.put(right, index, "●", style)
                is_dashed = not is_frame and cells[0][1] in BACKWARD
                dots.append((right, index, target, style, is_dashed))
        bottom = "─" * (width - 2)
        canvas.put(x, y + box.height - 1, f"└{bottom}┘", style)
        return dots


class Router:
    """Finds ways for arrows around the boxes.

    Arrows to the same object may join. Others may only cross each other.
    """

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.blocked = set()
        self.starts = set()  # Kept free for the arrow of the dot beside it.
        self.used = {}  # (x, y): {target: [sides, style, is_dashed]}
        self.heads = {}  # (x, y): (direction, target, style)

    def block(self, x, y, width, height):
        for row in range(y, y + height):
            self.blocked.update((i, row) for i in range(x, x + width))

    def can_pass(self, cell, came, going, target):
        """Whether a line may take this way through a cell."""
        if cell in self.heads and self.heads[cell][1] != target:
            return False
        for other, (sides, _, _) in self.used.get(cell, {}).items():
            if other != target and (
                came != going or sides != ACROSS[came | OPPOSITE[came]]
            ):
                return False
        return True

    def connect(self, x, y, target, box, style, is_dashed):
        """Draw an arrow from a dot to a box, if there is a way."""
        way = self.find_way((x + 1, y), target, box)
        if not way:
            return False
        for index, (cell, came) in enumerate(way):
            is_last = index == len(way) - 1
            going = came if is_last else way[index + 1][1]
            lines = self.used.setdefault(cell, {})
            line = lines.setdefault(target, [0, style, is_dashed])
            line[0] |= OPPOSITE[came] | going
            line[2] = line[2] and is_dashed
            if is_last:
                self.heads[cell] = (came, target, style)
        return True

    def find_way(self, start, target, box):
        """The cheapest way, as a list of (cell, direction it is entered in)."""
        if start in self.blocked:
            return None
        left, top, width, height = box
        right, bottom = left + width - 1, top + height - 1

        def guess(cell):
            across = max(left - cell[0], cell[0] - right, 0)
            down = max(top - cell[1], cell[1] - bottom, 0)
            return across + down

        first = (start, RIGHT)
        costs = {first: 0}
        before = {}
        queue = [(guess(start), 0, start, RIGHT, False)]
        for _ in range(MAX_SEARCH):
            if not queue:
                return None
            _, cost, cell, came, is_done = heapq.heappop(queue)
            state = (cell, came)
            if is_done:
                way = [state]
                while state in before:
                    state = before[state]
                    way.append(state)
                return way[::-1]
            if cost > costs[state]:
                continue
            for going, (dx, dy) in MOVES.items():
                if going == OPPOSITE[came]:
                    continue
                if not self.can_pass(cell, came, going, target):
                    continue
                following = (cell[0] + dx, cell[1] + dy)
                turn = 0 if going == came else 2
                if following in self.blocked:
                    # Into a side of the box, not a corner. The head takes
                    # the whole cell, so it cannot be on a turn or crossing.
                    inside = (
                        top < following[1] < bottom
                        if dx
                        else left < following[0] < right
                    )
                    is_hit = (
                        left <= following[0] <= right
                        and top <= following[1] <= bottom
                    )
                    others = set(self.used.get(cell, ())) - {target}
                    if is_hit and inside and going == came and not others:
                        total = cost + ENTRY_COST[going]
                        heapq.heappush(queue, (total, total, cell, came, True))
                    continue
                if not (
                    0 <= following[0] < self.width
                    and 0 <= following[1] < self.height
                    and following not in self.starts
                ):
                    continue
                lines = self.used.get(following, {})
                step = 0.6 if target in lines else 1 + 3 * len(lines)
                total = cost + step + turn
                state_after = (following, going)
                if total < costs.get(state_after, float("inf")):
                    costs[state_after] = total
                    before[state_after] = state
                    heapq.heappush(
                        queue,
                        (total + guess(following), total, following, going, False),
                    )
        return None

    def draw(self, canvas):
        for (x, y), lines in self.used.items():
            # Where two arrows cross, the one going across is on top.
            sides, style, is_dashed = max(
                lines.values(), key=lambda line: line[0] == RIGHT | LEFT
            )
            char = LINES[sides]
            if is_dashed:
                char = DASHED.get(sides, char)
            canvas.put(x, y, char, style)
        for (x, y), (direction, _, style) in self.heads.items():
            canvas.put(x, y, HEADS[direction], style)
