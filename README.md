# pyviz-terminal
Visualize Python variables in your terminal as you step through execution.

## What it does
- Runs your Python code under a tracer
- Shows the current line, local variables, and stdout/stderr output
- Lets you step forward/backward through execution in a curses UI

## Requirements
- Python 3.8+
- A terminal that supports curses

## Quick start
```bash
python src/app.py
```
Paste Python code, then finish with a line containing only `END`.

## Full terminal version
```bash
python src/terminal_app.py                          # paste code and test case
python src/terminal_app.py solution.py -i "[3,3], 6"
python src/terminal_app.py solution.py case.txt     # test case in a file
```
Shows the code, frames, objects and output of each step. Objects are numbered,
and `→#3` points to object 3. Linked lists, trees and grids are drawn as such:
```
ListNode
  #2 2 → #1 1 → None
  p
```
It takes the same [LeetCode input](#leetcode-problems) as the web version, and
puts the code on the left if the window is at least 90 columns wide.

Keys: arrows to step, `PgUp`/`PgDn` for 10 steps, `Home`/`End` for the first and
last step, `j`/`k` to scroll the objects, `q` to quit.

## Streamlit UI
```bash
streamlit run src/streamlit_app.py
```
Live demo: https://pyviz-terminal.streamlit.app/

After you run the code, step with the buttons, the slider or the arrow keys.
Drag boxes in the diagram to rearrange them, drag the background to pan, and
pinch or Ctrl/Cmd + scroll to zoom. Your arrangement is kept while you step.

### LeetCode problems
Paste just your class and a test case, with no setup code:
- `nums = [2,7,11,15], target = 9`, or one value per line
- Design problems work too: paste `["LRUCache","put","get"]` and
  `[[2],[1,1],[1]]` on separate lines
- `ListNode` and `TreeNode` arguments are built from lists such as `[1,2,3]`
  and `[3,9,20,null,null,15,7]`
- The usual imports (`List`, `Optional`, `deque`, `heapq`, ...) are available

Leave the input empty if your code makes the calls itself.

## Screenshot
![Terminal visualizer screenshot](screenshots/screenshot_0.png)
![Streamlit UI screenshot](screenshots/streamlit_0.png)

Example input:
```python
total = 0
for i in range(3):
    total += i
print(total)
END
```

## Controls
- `n` / Right / Down: next step
- `p` / Left / Up: previous step
- `q`: quit

## Notes
- Execution is limited to 1000 traced steps and 10 seconds.
- Each function return is a step of its own, except for `__init__`.
- Only lines from your pasted code are traced.

## Tests
```bash
python -m unittest
```
Nothing extra to install. The diagram tests need Node.js and the web page tests
need Streamlit; without them those tests are skipped.
