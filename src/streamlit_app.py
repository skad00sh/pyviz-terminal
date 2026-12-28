import streamlit as st
import streamlit.components.v1 as components

from pyviz_terminal.leetcode import InputError, trace_problem
from pyviz_terminal.viewer import build_viewer


st.set_page_config(page_title="Python Code Visualizer", layout="wide")
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;600&family=JetBrains+Mono:wght@400;600&display=swap');
    .stApp {
        font-family: "Space Grotesk", sans-serif;
    }
    .block-container {
        max-width: 1500px;
        padding-top: 4.5rem;
        padding-bottom: 0;
    }
    h1, h2, h3, h4 {
        font-family: "Space Grotesk", sans-serif;
    }
    code, pre, .stTextInput, .stTextArea, .stCode {
        font-family: "JetBrains Mono", monospace;
    }
    iframe {
        height: calc(100vh - 9.5rem) !important;
        min-height: 480px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

DEFAULT_CODE = """class Solution:
    def twoSum(self, nums: List[int], target: int) -> List[int]:
        seen = {}
        for i, n in enumerate(nums):
            if target - n in seen:
                return [seen[target - n], i]
            seen[n] = i
"""
DEFAULT_INPUT = "nums = [2,7,11,15], target = 9"
VIEWER_HEIGHT = 700  # Used until the page CSS fits it to the window.


def trace_input(code, input_text):
    """Trace the code; returns (steps, output, summary)."""
    if not code.strip():
        raise InputError("Paste some code to run.")
    steps, output_text, summary = trace_problem(code, input_text)
    if not steps:
        raise InputError(output_text or "No steps recorded.")
    return steps, output_text, summary


def run_code():
    """Trace what is in the editor and switch to the stepping view."""
    state = st.session_state
    # Copied because widgets forget their text while they are hidden.
    state["code"] = state["code_box"]
    state["input_text"] = state["input_box"]
    try:
        steps, output_text, summary = trace_input(
            state["code"], state["input_text"]
        )
    except InputError as exc:
        state["error"] = str(exc)
        return
    state.update(
        steps=steps,
        output_text=output_text,
        summary=summary,
        editing=False,
    )


def show_editor():
    st.title("Python Code Visualizer")
    st.caption("Step through execution and see object references at a glance.")
    st.text_area(
        "Python code",
        value=st.session_state.get("code", DEFAULT_CODE),
        height=360,
        key="code_box",
    )
    st.text_area(
        "LeetCode input",
        value=st.session_state.get("input_text", DEFAULT_INPUT),
        height=100,
        key="input_box",
        help="Paste a LeetCode test case: `nums = [2,7], target = 9`, or "
        "one value per line. For design problems, paste both lines: "
        '`["LRUCache","put"]` and `[[2],[1,1]]`. Leave it empty if your '
        "code makes the calls itself.",
    )
    st.button(
        "Run", type="primary", on_click=run_code, use_container_width=True
    )
    error = st.session_state.pop("error", None)
    if error:
        st.error(error)


def edit_code():
    st.session_state["editing"] = True


def show_stepper():
    state = st.session_state
    st.button("Edit code", on_click=edit_code)
    # Stepping happens inside the page, so a dragged layout is not lost.
    components.html(
        build_viewer(
            state["code"], state["steps"], state["output_text"], state["summary"]
        ),
        height=VIEWER_HEIGHT,
    )


if st.session_state.get("editing", True):
    show_editor()
else:
    show_stepper()
