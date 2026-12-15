"""A failed metadata check should tell the reviewer what to inspect, without data leaks."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


class MetadataReports(unittest.TestCase):
    def run_export(self, extras, *, as_json=True):
        raw = (EXAMPLES / "clean.png").read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            export = Path(folder) / "private-fixture-name.png"
            export.write_bytes(raw[:33] + extras + raw[33:])
            result = subprocess.run(
                [sys.executable, "-B", str(ROOT / "png_mask_audit.py"),
                 str(EXAMPLES / "original.png"), str(EXAMPLES / "plan.json"),
                 str(export), *(["--json"] if as_json else [])],
                text=True, capture_output=True, timeout=10,
            )
        self.assertEqual(result.returncode, 1 if extras else 0)
        self.assertEqual(result.stderr, "")
        for private in ("private-fixture", "seCR", "Synthetic fixture data"):
            self.assertNotIn(private, result.stdout)
        return json.loads(result.stdout) if as_json else result.stdout

    def test_distinguish_resolution_from_private_chunks_without_printing_names(self):
        resolution = chunk(b"pHYs", struct.pack(">IIB", 3780, 3780, 1))
        unknown = chunk(b"seCR", b"private-fixture")
        density = self.run_export(resolution)
        private = self.run_export(unknown)
        self.assertEqual(density["ancillary_chunks"], private["ancillary_chunks"])
        self.assertEqual(density.get("ancillary_categories"), {"resolution": 1})
        self.assertEqual(private.get("ancillary_categories"), {"unclassified": 1})
        self.assertIn("resolution", self.run_export(resolution, as_json=False))
        self.assertIn("unclassified", self.run_export(unknown, as_json=False))

    def test_safe_groups_preserve_exact_copy_counts(self):
        text = chunk(b"tEXt", b"Comment\0Synthetic fixture data")
        extra = b"".join([
            chunk(b"gAMA", struct.pack(">I", 45455)),
            chunk(b"eXIf", b"II*\0\x08\0\0\0\0\0\0\0\0\0"),
            chunk(b"tIME", struct.pack(">HBBBBB", 2026, 12, 12, 3, 0, 0)),
            text, text,
            chunk(b"iTXt", b"Note\0\0\0\0\0private-fixture"),
            chunk(b"zTXt", b"Note\0\0" + zlib.compress(b"private-fixture")),
        ])
        report = self.run_export(extra)
        self.assertEqual(report["ancillary_chunks"], {"total": 7, "copied": 1, "other": 6})
        self.assertEqual(report.get("ancillary_categories"),
                         {"color": 1, "EXIF": 1, "time": 1, "text": 4})
        self.assertNotIn("ancillary_categories", self.run_export(b""))
