import unittest
from pathlib import Path

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

APP = Path(__file__).resolve().parent.parent / "src" / "streamlit_app.py"


@unittest.skipUnless(AppTest, "needs Streamlit")
class StreamlitAppTest(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(str(APP), default_timeout=30).run()
        self.assertFalse(self.app.exception)

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def run_code(self, code, text):
        self.app.text_area[0].set_value(code)
        self.app.text_area[1].set_value(text)
        self.click("Run")

    def page(self):
        return self.app.get("iframe")[0].proto.srcdoc

    def test_example_runs_and_input_can_be_changed(self):
        self.click("Run")
        self.assertIn("twoSum returned [0, 1]", self.page())
        self.assertFalse(self.app.text_area)
        self.click("Edit code")
        code, text = (area.value for area in self.app.text_area)
        self.assertIn("twoSum", code)
        self.assertTrue(text.startswith("nums"))
        self.run_code(code, "[3,3]\n6")
        self.assertIn("twoSum returned [0, 1]", self.page())
        self.click("Edit code")
        self.assertEqual(self.app.text_area[1].value, "[3,3]\n6")

    def test_problems_are_shown_in_the_editor(self):
        for code, text in (
            ("x = = 1", ""),
            ("", ""),
            ("class Solution:\n  def f(self,a): return a", "1\n2"),
        ):
            with self.subTest(code=code):
                self.run_code(code, text)
                self.assertEqual(len(self.app.error), 1)
                self.assertEqual(self.app.text_area[0].value, code)
                self.assertFalse(self.app.get("iframe"))


if __name__ == "__main__":
    unittest.main()
