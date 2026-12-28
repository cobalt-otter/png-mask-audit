"""Tests for outside_bbox, mask coverage metrics and non-blocking file open."""
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest

from PIL import Image

import png_mask_audit as app

ROOT = Path(__file__).resolve().parents[1]


def png_bytes(image):
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


class V11Tests(unittest.TestCase):
    def make_case(self, root, edit_fn=None):
        original = Image.new("RGBA", (20, 20), (10, 20, 30, 255))
        export = original.copy()
        for x in range(2, 8):
            for y in range(2, 8):
                export.putpixel((x, y), (255, 0, 0, 255))
        plan = {"width": 20, "height": 20, "rectangles": [
            {"x": 2, "y": 2, "width": 6, "height": 6, "color": "#FF0000"}
        ]}
        if edit_fn:
            edit_fn(export)
        p_orig = root / "original.png"
        p_plan = root / "plan.json"
        p_exp = root / "export.png"
        p_orig.write_bytes(png_bytes(original))
        p_plan.write_text(json.dumps(plan), encoding="utf-8")
        p_exp.write_bytes(png_bytes(export))
        return p_orig, p_plan, p_exp

    def test_clean_export_has_coverage_and_none_bbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = app.audit(*self.make_case(Path(tmp)))
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["masked_pixels"], 36)
            self.assertAlmostEqual(report["masked_fraction"], 36 / 400, places=6)
            self.assertIsNone(report["outside_bbox"])

    def test_two_outside_edits_produce_covering_bbox(self):
        def edit(im):
            im.putpixel((1, 1), (99, 99, 99, 255))
            im.putpixel((18, 17), (99, 99, 99, 255))
        with tempfile.TemporaryDirectory() as tmp:
            report = app.audit(*self.make_case(Path(tmp), edit))
            self.assertEqual(report["status"], "fail")
            self.assertEqual(report["outside_changed_pixels"], 2)
            self.assertEqual(report["outside_bbox"], [1, 1, 19, 18])

    def test_dimension_mismatch_leaves_metrics_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p1, p2, _ = self.make_case(root)
            other = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
            p3 = root / "other.png"
            p3.write_bytes(png_bytes(other))
            report = app.audit(p1, p2, p3)
            self.assertEqual(report["status"], "fail")
            self.assertIsNone(report["outside_bbox"])
            self.assertIsNone(report["masked_pixels"])
            self.assertIsNone(report["masked_fraction"])

    def test_fifo_rejected_without_blocking(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO unsupported")
        with tempfile.TemporaryDirectory() as tmp:
            fifo = Path(tmp) / "pipe"
            os.mkfifo(fifo)
            with self.assertRaises(app.InvalidInput):
                app.read_limited(fifo, 100)


if __name__ == "__main__":
    unittest.main()
