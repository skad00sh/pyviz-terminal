# pyviz-terminal
Step through Python code and see its variables, objects and pointers, in your
terminal or in the browser. Made for LeetCode: paste your class and a test case,
with no setup code.

![Terminal version, stepping through a tree problem](screenshots/terminal_tree.png)

**Try it online:** https://pyviz-terminal.streamlit.app/

## What it does
- Draws the call stack and objects with arrows, so you can watch pointers change
- Keeps every box in place while you step forward and backward
- Shows return values, and output as it is printed
- Builds linked lists and trees from LeetCode input, and runs design problems
  such as LRU Cache

## Requirements
- Python 3.8+
- Terminal version: a terminal that supports curses (macOS, Linux or WSL)
- Web version: `pip install streamlit`

## Terminal version
```bash
python src/terminal_app.py                          # paste code and test case
python src/terminal_app.py solution.py -i "[3,3], 6"
python src/terminal_app.py solution.py case.txt     # test case in a file
```
When pasting, end the code with a line containing only `END`, then do the same
for the test case:
```
class Solution:
    def reverseList(self, head):
        prev = None
        while head:
            head.next, prev, head = prev, head, head.next
        return prev
END
[1,2,3]
END
```

| Key | Action |
|---|---|
| arrows, `n`/`p` | next or previous step |
| `PgDn`/`PgUp` | 10 steps |
| `Home`/`End` | first or last step |
| `h`/`j`/`k`/`l` | move the diagram left, down, up or right |
| `v` | switch between the diagram and a compact list |
| `q` | quit |

Large structures need a wide window, or moving around with `h`/`j`/`k`/`l`. This
is an LRU cache at 156 columns:

![LRU cache in the terminal version](screenshots/terminal_lru_cache.png)

If there is no room for an arrow, the number of the object is shown instead, such
as `→#3`. The compact list suits small windows: it shows linked lists as
`1 → 2 → 3` and trees as branches, with the variables that point at each object.

## Web version
```bash
streamlit run src/streamlit_app.py
```
![Web version, stepping through a tree problem](screenshots/web_tree.jpg)

Step with the buttons, the slider or the arrow keys. Drag boxes to rearrange
them, drag the background to pan, and pinch or Ctrl/Cmd + scroll to zoom. Your
arrangement is kept while you step.

## LeetCode input
Both versions accept a test case the way LeetCode shows it:
- `nums = [2,7,11,15], target = 9`, or one value per line
- Design problems: `["LRUCache","put","get"]` and `[[2],[1,1],[1]]` on separate
  lines
- `ListNode` and `TreeNode` arguments are built from lists such as `[1,2,3]` and
  `[3,9,20,null,null,15,7]`

The usual imports (`List`, `Optional`, `deque`, `heapq`, ...) are available. Leave
the input empty if your code makes the calls itself.

## Simple viewer
```bash
python src/app.py
```
The original terminal viewer, with just the code, local variables and output. It
does not take LeetCode input.

## Notes
- Execution is limited to 1000 traced steps and 10 seconds.
- Each function return is a step of its own, except for `__init__`.
- Only lines from your pasted code are traced.

## Tests
```bash
python -m unittest
```
Nothing extra to install. The web diagram tests need Node.js and the web page
tests need Streamlit; without them those tests are skipped.
