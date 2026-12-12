"""All fixtures are tiny synthetic images. No external files are required."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

import png_mask_audit as audit


def chunk(kind, data=b""):
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data)))


def header(width=5, height=4, depth=8, mode=2, interlace=0):
    return chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, mode, 0, 0, interlace))


END = chunk(b"IEND")
ROWS = (b"\0" + b"\xff" * 15) * 4
COMPRESSED = zlib.compress(ROWS)
IDAT = chunk(b"IDAT", COMPRESSED)
SECRET = b"secret-fixture"
TEXT = chunk(b"tEXt", b"Author\0" + SECRET)


def insert_chunks(path, *extras):
    raw = path.read_bytes()
    path.write_bytes(raw[:33] + b"".join(extras) + raw[33:])


class AuditTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.original = root / "secret-fixture-original.png"
        self.export = root / "secret-fixture-export.png"
        self.plan = root / "secret-fixture-plan.json"
        self.paths = [str(self.original), str(self.plan), str(self.export)]
        self.rect = dict(x=1, y=1, width=2, height=2, color="#01aBfC")
        self.spec = dict(width=5, height=4, rectangles=[self.rect])
        self.plan.write_text(json.dumps(self.spec))
        self.source = Image.new("RGB", (5, 4), "white")
        self.source.save(self.original)
        self.result = self.source.convert("RGBA")
        self.result.paste((1, 171, 252, 255), (1, 1, 3, 3))
        self.result.save(self.export)

    def report(self, expected=0, args=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = audit.main((self.paths if args is None else args) + ["--json"])
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn(SECRET.decode(), out.getvalue())
        self.assertEqual(code, expected, out.getvalue())
        result = json.loads(out.getvalue())
        self.assertEqual(result["status"], ["pass", "fail", "error"][expected])
        return result

    def test_rgb_to_rgba_and_already_covered(self):
        rect = self.report()["rectangles"][0]
        self.assertEqual(rect, dict(index=1, status="pass", pixels=4, wrong_rgb_pixels=0,
                                    nonopaque_pixels=0, unchanged_pixels=0, first_mismatch=None))
        self.result.save(self.original)
        self.assertEqual(self.report()["rectangles"][0]["unchanged_pixels"], 4)

    def test_adjacent_rectangles_and_last_pixel(self):
        self.spec["rectangles"].extend([
            dict(self.rect, x=3, width=2, color="#FFFFFF"),
            dict(self.rect, x=4, y=3, width=1, height=1, color="#ffffff"),
        ])
        self.plan.write_text(json.dumps(self.spec))
        self.report()
        self.result.putpixel((4, 3), (255, 255, 255, 254))
        self.result.save(self.export)
        report = self.report(1)
        self.assertEqual(report["outside_changed_pixels"], 0)
        self.assertEqual([r["status"] for r in report["rectangles"]], ["pass", "pass", "fail"])
        self.assertEqual(report["rectangles"][2]["first_mismatch"], [4, 3])

    def test_wrong_color_alpha_and_both(self):
        self.result.putpixel((2, 1), (1, 171, 252, 127))
        self.result.putpixel((1, 2), (1, 171, 251, 255))
        self.result.putpixel((2, 2), (0, 171, 252, 0))
        self.result.save(self.export)
        rect = self.report(1)["rectangles"][0]
        self.assertEqual(rect["wrong_rgb_pixels"], 2)
        self.assertEqual(rect["nonopaque_pixels"], 2)
        self.assertEqual(rect["first_mismatch"], [2, 1])

    def test_one_pixel_shift(self):
        self.result.paste("white", (1, 1, 2, 3))
        self.result.paste((1, 171, 252, 255), (3, 1, 4, 3))
        self.result.save(self.export)
        report = self.report(1)
        self.assertEqual(report["rectangles"][0]["wrong_rgb_pixels"], 2)
        self.assertEqual(report["rectangles"][0]["unchanged_pixels"], 2)
        self.assertEqual(report["outside_changed_pixels"], 2)
        self.assertEqual(report["first_outside_change"], [3, 1])

    def test_outside_invisible_rgb_and_alpha(self):
        source = self.source.convert("RGBA")
        source.putpixel((4, 0), (0, 0, 0, 0))
        source.save(self.original)
        self.result.putpixel((4, 0), (1, 0, 0, 0))
        self.result.putpixel((0, 3), (255, 255, 255, 254))
        self.result.save(self.export)
        report = self.report(1)
        self.assertEqual(report["first_outside_change"], [4, 0])
        self.assertEqual(report["outside_changed_pixels"], 2)

    def test_dimensions(self):
        self.source.resize((6, 4)).save(self.export)
        insert_chunks(self.export, TEXT)
        report = self.report(1)
        self.assertFalse(report["dimensions_match"])
        self.assertEqual(report["export_size"], [6, 4])
        self.assertIsNone(report["rectangles"])
        self.assertIsNone(report["outside_changed_pixels"])
        self.assertIsNone(report["first_outside_change"])
        self.assertEqual(report["ancillary_chunks"]["total"], 1)
        self.plan.write_text(json.dumps(dict(self.spec, width=6)))
        self.report(2)

    def test_opaque_metadata_and_multiset_matching(self):
        # Invalid zTXt payload is intentionally never inflated or interpreted.
        opaque = chunk(b"zTXt", b"memo\0\0bad-zlib")
        insert_chunks(self.original, TEXT, opaque)
        self.report()
        insert_chunks(self.export, TEXT, TEXT, opaque, chunk(b"vpAg", SECRET),
                      chunk(b"eXIf", SECRET), chunk(b"tIME", SECRET), chunk(b"iCCP", SECRET))
        report = self.report(1)
        self.assertEqual(report["ancillary_chunks"], dict(total=7, copied=2, other=5))
        self.assertNotIn("vpAg", json.dumps(report))
        self.assertEqual(report["outside_changed_pixels"], 0)

    def test_split_idat_and_post_image_metadata(self):
        parts = [chunk(b"IDAT", bytes([byte])) for byte in COMPRESSED]
        self.original.write_bytes(audit.SIGNATURE + header() + b"".join(parts) + TEXT + END)
        self.report()
        self.export.write_bytes(self.export.read_bytes()[:-12] + TEXT + END)
        self.assertEqual(self.report(1)["ancillary_chunks"]["copied"], 1)

    def test_invalid_plans(self):
        for change in [dict(x=-1), dict(x=False), dict(y=1.0), dict(width=0), dict(height=-1),
                       dict(color="#000"), dict(color="#000000ff"), dict(color=1), dict(y=3),
                       dict(x=4), dict(extra=1)]:
            with self.subTest(change=change):
                self.plan.write_text(json.dumps(dict(self.spec, rectangles=[dict(self.rect, **change)])))
                self.report(2)
        for change in [dict(width=True), dict(extra=0), dict(rectangles=[]),
                       dict(rectangles=[self.rect, dict(self.rect, x=2)]),
                       dict(rectangles=[self.rect] * 1025)]:
            with self.subTest(key=next(iter(change))):
                self.plan.write_text(json.dumps(dict(self.spec, **change)))
                self.report(2)
        for raw in [b"[]", b"\xff", b"{" * 10000, b" " * (audit.MAX_PLAN + 1),
                    json.dumps(self.spec).replace('"x": 1', '"x": 1, "x": 1').encode()]:
            self.plan.write_bytes(raw)
            self.report(2)

    def test_invalid_chunk_structure(self):
        valid = header() + IDAT + END
        for payload in [
            valid + SECRET, valid[:-1], valid[:-1] + b"\0", header() + END,
            TEXT + valid, header() + valid, header() + IDAT + chunk(b"IEND", b"a"),
            header() + IDAT + TEXT + chunk(b"IDAT") + END,
            header() + TEXT[:-1] + bytes([TEXT[-1] ^ 1]) + IDAT + END,
            *(header() + chunk(k) + IDAT + END for k in
              [b"PLTE", b"tRNS", b"acTL", b"fcTL", b"fdAT", b"ABCD", b"abcD", b"12AB"]),
            *(h + IDAT + END for h in [header(mode=3), header(mode=0), header(depth=16),
                                        header(interlace=1), header(width=65536), header(5000, 5000)]),
        ]:
            with self.subTest(payload=payload[:50]):
                self.export.write_bytes(audit.SIGNATURE + payload)
                self.report(2)

    def test_invalid_idat(self):
        for stream in [COMPRESSED + SECRET, COMPRESSED + COMPRESSED, COMPRESSED[:-1],
                       zlib.compress(ROWS[:-1]), zlib.compress(ROWS + b"\0"),
                       zlib.compress(b"\x05" + ROWS[1:]), b"broken"]:
            self.export.write_bytes(audit.SIGNATURE + header() + chunk(b"IDAT", stream) + END)
            self.report(2)
        self.original.write_bytes(audit.SIGNATURE + header() + IDAT + chunk(b"IDAT", SECRET) + END)
        self.result.save(self.export)
        self.report(2)

    def test_limits_and_bad_arguments(self):
        with patch.object(audit, "MAX_CHUNKS", 2):
            self.report(2)
        with patch.object(audit, "MAX_PNG", 32):
            self.report(2)
        self.report(2, [])
        self.report(2, self.paths + ["--secret-fixture"])
        self.original.unlink()
        self.report(2)

    def test_errors_identify_input_without_leaking_paths_or_contents(self):
        for path, role in [(self.plan, "Plan"), (self.original, "Original"), (self.export, "Export")]:
            with self.subTest(role=role):
                previous = path.read_bytes()
                path.write_bytes(SECRET)
                self.assertTrue(self.report(2)["error"].startswith(role + ": "))
                path.write_bytes(previous)
        self.rect["color"] = SECRET.decode()
        self.plan.write_text(json.dumps(self.spec))
        self.assertEqual(self.report(2)["error"], "Plan: Rectangle 1 color must be #RRGGBB.")

    def test_command_line(self):
        command = [sys.executable, audit.__file__, *self.paths]
        proc = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("secret-fixture", proc.stdout + proc.stderr)
        self.export.write_bytes(b"not a png")
        proc = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("ERROR", proc.stderr)
        self.assertNotIn("secret-fixture", proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
