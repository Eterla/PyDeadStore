import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from textwrap import indent

from deadstore import analyze, main


class LivenessTests(unittest.TestCase):
    def check(self, body, expected):
        findings, skipped = analyze("def f(flag, xs):\n" + indent(body, "    "))
        self.assertFalse(skipped)
        self.assertEqual([(f["line"], f["variable"]) for f in findings], expected)

    def test_overwrite(self):
        self.check("x = 0\nx = 2\nreturn x", [(2, "x")])

    def test_read_on_one_branch(self):
        self.check("x = 0\nif flag: x = 2\nreturn x", [])

    def test_both_branches_overwrite(self):
        self.check("x = 0\nif flag: x = 2\nelse: x = 3\nreturn x", [(2, "x")])

    def test_loop_carried_read(self):
        self.check("x = 0\nwhile flag:\n    print(x)\n    x = 1", [])

    def test_zero_iterations(self):
        self.check("x = 0\nfor x in xs: pass\nreturn x", [])

    def test_break_bypasses_else(self):
        self.check("x = 0\nwhile flag:\n    break\nelse: x = 1\nreturn x", [])

    def test_continue(self):
        self.check("x = 0\nfor i in xs:\n    print(x)\n    x = i\n    continue\n    x = 5", [])

    def test_augmented_assignment(self):
        self.check("n = 0\nn += 1", [(3, "n")])

    def test_early_exit(self):
        self.check("x = 1\nreturn 0\nprint(x)\ny = 2", [(2, "x")])

    def test_annotation_and_intentional_discard(self):
        self.check("x: int = 1\n_ = 2", [(2, "x")])

    def test_closure_is_skipped(self):
        hits, gaps = analyze("def f():\n    x = 1\n    return lambda: x")
        self.assertFalse(hits)
        self.assertEqual(gaps[0]["reason"], "Lambda")

    def test_directory_with_syntax_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "broken.py").write_text("def broken(")
            (root / "valid.py").write_text("def f(): x = 1")
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([tmp, "--json"]), 2)
            data = json.loads(output.getvalue())
            self.assertEqual(len(data["errors"]), 1)
            self.assertEqual(data["findings"][0]["variable"], "x")
