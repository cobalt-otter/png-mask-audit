"""Exercise the published quick start without importing the implementation."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


PROJECT = Path(__file__).resolve().parents[1]


def run_example(name, code):
    folder = PROJECT / "examples"
    result = subprocess.run(
        [sys.executable, str(PROJECT / "png_mask_audit.py"),
         str(folder / "original.png"), str(folder / "plan.json"),
         str(folder / name), "--json"],
        capture_output=True, text=True, timeout=15,
    )
    if result.returncode != code or result.stderr:
        raise AssertionError((result.returncode, result.stderr, result.stdout))
    return json.loads(result.stdout)


class PublishedExamples(unittest.TestCase):
    def test_clean_export(self):
        report = run_example("clean.png", 0)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["ancillary_chunks"]["total"], 0)
        self.assertEqual(report["outside_changed_pixels"], 0)
        self.assertEqual([rect["status"] for rect in report["rectangles"]], ["pass", "pass"])

    def test_shift_alpha_and_metadata_together(self):
        report = run_example("faults.png", 1)
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["ancillary_chunks"], {"total": 1, "copied": 1, "other": 0})
        self.assertEqual(report["outside_changed_pixels"], 38)
        self.assertEqual(report["first_outside_change"], [289, 182])
        left, right = report["rectangles"]
        self.assertEqual(left["first_mismatch"], [65, 182])
        self.assertEqual(left["wrong_rgb_pixels"], 38)
        self.assertEqual(left["nonopaque_pixels"], 0)
        self.assertEqual(right["first_mismatch"], [598, 219])
        self.assertEqual(right["nonopaque_pixels"], 1)
        self.assertEqual(right["wrong_rgb_pixels"], 0)
