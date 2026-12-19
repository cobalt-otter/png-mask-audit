"""Check first-run guidance, safe diagnostics and report lengths."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import png_mask_audit as audit


SCRIPT = Path(audit.__file__).resolve()
EXAMPLES = SCRIPT.parent / "examples"
CLEAN = (EXAMPLES / "original.png", EXAMPLES / "plan.json", EXAMPLES / "clean.png")


class CommandLine(unittest.TestCase):
    def cli(self, *args, code=0, no_site=False):
        # An unrelated working directory must not determine the demo inputs.
        command = [sys.executable, "-B"]
        if no_site:
            command.append("-S")
        result = subprocess.run(
            [*command, SCRIPT, *args], cwd=SCRIPT.parent / "tests",
            capture_output=True, text=True, timeout=15,
        )
        output = result.stdout + result.stderr
        self.assertNotIn(str(SCRIPT.parent), output)
        self.assertNotIn("secret-stub", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(result.returncode, code, output)
        if "--json" in args:
            self.assertEqual(result.stderr, "")
            self.assertEqual(len(result.stdout.splitlines()), 1)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], ("pass", "fail", "error")[code])
            return report
        if code == 2:
            self.assertEqual(result.stdout, "")
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_quick_start_and_help_without_pillow(self):
        for no_site in (False, True):
            with self.subTest(no_site=no_site):
                start = self.cli(code=2, no_site=no_site)
                self.assertIn("python png_mask_audit.py --demo", start)
                self.assertIn("ORIGINAL.png PLAN.json EXPORT.png", start)
                self.assertIn("--help", start)
                help_text = self.cli("--help", no_site=no_site)
                for term in ("--demo", "--json", "rectangles", "Exit", "2"):
                    self.assertIn(term, help_text)

    def test_missing_pillow_reports_setup_steps(self):
        text = self.cli(*CLEAN, code=2, no_site=True)
        error = self.cli("--demo", "--json", code=2, no_site=True)["error"]
        self.assertIn("Pillow", error)
        self.assertIn("python -m pip install -r requirements.txt", error)
        self.assertIn(error, text)

    def test_demo_uses_the_real_audit(self):
        self.assertEqual(self.cli("--json", "--demo"), self.cli(*CLEAN, "--json"))
        text = self.cli("--demo")
        self.assertIn("synthetic", text.lower())
        self.assertIn("PASS", text)
        self.assertIn("ORIGINAL.png PLAN.json EXPORT.png", text)

    def test_faulty_sample_explains_metadata_and_both_rectangles(self):
        text = self.cli(*CLEAN[:2], EXAMPLES / "faults.png", code=1)
        self.assertIn("Metadata groups: text 1", text)
        self.assertIn("Rectangle 1 [fail]", text)
        self.assertIn("Rectangle 2 [fail]", text)
        self.assertIn("1 nonopaque", text)

    def test_input_errors_distinguish_paths_encoding_and_syntax(self):
        with tempfile.TemporaryDirectory() as directory:
            plan = Path(directory) / "secret-stub.json"
            self.assertIn("Original: File not found", self.cli(plan, *CLEAN[1:], code=2))
            self.assertIn("Export: Expected a file", self.cli(*CLEAN[:2], directory, code=2))
            for data, hint in [
                (b'{"secret-stub": 1,\n  ]', "line 2, column 3"),
                (b"\xef\xbb\xbf{}", "BOM"),
                (b"secret-stub\xff", "UTF-8"),
            ]:
                with self.subTest(hint=hint):
                    plan.write_bytes(data)
                    error = self.cli(CLEAN[0], plan, CLEAN[2], "--json", code=2)["error"]
                    self.assertTrue(error.startswith("Plan: "))
                    self.assertIn(hint, error)

    def test_invalid_arguments_cannot_pass_or_echo_input(self):
        self.assertIn("--help", self.cli("--secret-stub", code=2))
        for args in [(), ("--dem",), ("--demo", "--demo"), ("--demo", "--help"),
                     ("--demo", "secret-stub"), (*CLEAN, "--demo"), (*CLEAN, "--secret-stub")]:
            with self.subTest(args=args):
                self.assertIn("error", self.cli(*args, "--json", code=2))

    def test_unsupported_python_reports_setup_error(self):
        out, err = StringIO(), StringIO()
        with patch.object(sys, "version_info", (3, 10)), redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(audit.main(["--demo", "--json"]), 2)
        self.assertEqual(err.getvalue(), "")
        self.assertIn("Python 3.11", json.loads(out.getvalue())["error"])

    def test_interrupted_audit_has_no_verdict(self):
        out, err = StringIO(), StringIO()
        with patch.object(audit, "audit", side_effect=KeyboardInterrupt):
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    self.assertEqual(audit.main([*map(str, CLEAN), "--json"]), 130)
                except KeyboardInterrupt:
                    self.fail("An interrupted audit must exit cleanly")
        self.assertEqual(err.getvalue(), "")
        report = json.loads(out.getvalue())
        self.assertEqual(report["status"], "error")
        self.assertIn("interrupt", report["error"].lower())

    def test_large_plan_prioritizes_failures_and_keeps_json_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "secret-stub.png"
            plan = Path(directory) / "secret-stub.json"
            Image.new("RGB", (32, 32), "white").save(image)
            rects = [dict(x=i % 32, y=i // 32, width=1, height=1, color="#FFFFFF")
                     for i in range(1024)]
            spec = dict(width=32, height=32, rectangles=rects)
            plan.write_text(json.dumps(spec))
            passed = self.cli(image, plan, image)
            self.assertIn("1024 passed, 0 failed", passed)
            self.assertIn("1024 omitted", passed)

            for rect in rects[-10:]:
                rect["color"] = "#000000"
            plan.write_text(json.dumps(spec))
            failed = self.cli(image, plan, image, code=1)
            self.assertIn("1014 passed, 10 failed", failed)
            self.assertIn("1016 omitted", failed)
            self.assertIn("--json", failed)
            self.assertEqual(failed.count("Rectangle "), 8)
            self.assertIn("Rectangle 1015 [fail]", failed)
            self.assertIn("Rectangle 1022 [fail]", failed)
            report = self.cli(image, plan, image, "--json", code=1)
            self.assertEqual(len(report["rectangles"]), 1024)
            self.assertEqual(report["rectangles"][-1]["first_mismatch"], [31, 31])
