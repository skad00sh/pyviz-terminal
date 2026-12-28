"""Measuring and laying out text for the terminal.

A line is a list of (text, style) pairs; terminal.STYLES lists the styles.
"""

import unicodedata


def clean(text):
    """Make text safe to draw: no tabs, control characters or surrogates."""
    text = text.expandtabs(4).encode("utf-8", "replace").decode("utf-8")
    return "".join(c if c.isprintable() else "?" for c in text)


def char_width(char):
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def text_width(text):
    return sum(map(char_width, text))


def line_width(line):
    return sum(text_width(text) for text, _ in line)


def cut_line(line, width):
    """Shorten a line to fit, ending it with "…" if anything is lost."""
    if line_width(line) <= width:
        return line
    result = []
    left = width - 1
    for text, style in line:
        kept = ""
        for char in text:
            if char_width(char) > left:
                return result + [(kept + "…", style)]
            kept += char
            left -= char_width(char)
        result.append((text, style))
    return result


def flow(cells, width):
    """Lay out cells from left to right in as many rows as needed.

    A cell is a pair of lines, drawn above each other. Rows without anything
    in the second line take only one line.
    """
    rows = [[]]
    used = 0
    for top, bottom in cells:
        size = max(line_width(top), line_width(bottom))
        if rows[-1] and used + size > width:
            rows.append([])
            used = 0
        rows[-1].append((top, bottom, size))
        used += size

    lines = []
    for row in rows:
        for part in (0, 1):
            if part and not any(cell[1] for cell in row):
                continue
            line = []
            for cell in row:
                space = cell[2] - line_width(cell[part])
                line += cell[part] + [(" " * space, "")]
            lines.append(line)
    return lines
