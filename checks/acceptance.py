"""Independently exercise the CLI on synthetic bytes. No imports from the tool or Pillow."""

import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import zlib


CLI = Path(__file__).resolve().parents[1] / "png_mask_audit.py"
SENTINEL = "private-sentinel-ace9"
HEADER = b"\x89PNG\r\n\x1a\n"


def chunk(tag, data=b""):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def png(w, h, pixels, *, pre=b"", post=b"", rgb=False, split=False, compressed=None):
    """Write raw synthetic scanlines with filter 0, independent of the production decoder."""
    head = struct.pack(">IIBBBBB", w, h, 8, 2 if rgb else 6, 0, 0, 0)
    if compressed is None:
        rows = []
        for i in range(0, w * h, w):
            row = b"".join(bytes(p[:3] if rgb else p) for p in pixels[i:i + w])
            rows.append(b"\0" + row)
        compressed = zlib.compress(b"".join(rows))
    if split:
        data = b"".join(chunk(b"IDAT", bytes([byte])) for byte in compressed)
    else:
        data = chunk(b"IDAT", compressed)
    return HEADER + chunk(b"IHDR", head) + pre + data + post + chunk(b"IEND")


def check(root, original, plan, export, expected):
    paths = [root / (SENTINEL + ext) for ext in ("-src.png", "-plan.json", "-export.png")]
    files = [original, plan if isinstance(plan, bytes) else json.dumps(plan).encode(), export]
    for path, data in zip(paths, files):
        path.write_bytes(data)
    result = subprocess.run(
        [sys.executable, "-B", str(CLI), *paths, "--json"], capture_output=True, timeout=12
    )
    assert result.returncode == expected and not result.stderr, result
    assert SENTINEL.encode() not in result.stdout and str(root).encode() not in result.stdout
    got = json.loads(result.stdout)
    assert got["status"] == ("pass", "fail", "error")[expected], got
    assert all(p.read_bytes() == data for p, data in zip(paths, files))
    assert set(root.iterdir()) == set(paths)
    return got


def first(indices, width):
    if indices:
        row, col = divmod(min(indices), width)
        return [col, row]
    return None


def seeded_pairs(root):
    rng = random.Random(0xB0C5)
    for trial in range(48):
        w, h = rng.randint(4, 13), rng.randint(3, 11)
        src = [tuple(rng.randrange(256) for _ in range(4)) for _ in range(w * h)]
        rgb = trial % 3 == 0
        if rgb:
            src = [p[:3] + (255,) for p in src]
        dst = src.copy()
        at = rng.randint(1, w - 2)
        plan = dict(width=w, height=h, rectangles=[])
        regions = []
        for x, count in ((0, at), (at, w - at)):
            y = rng.randint(0, h - 1)
            color = bytes(rng.randrange(256) for _ in range(3))
            plan["rectangles"].append(
                dict(x=x, y=y, width=count, height=h - y, color="#" + color.hex())
            )
            ids = [i for i in range(w * h) if x <= i % w < x + count and i // w >= y]
            regions.append((ids, tuple(color)))
            for i in ids:
                dst[i] = tuple(color) + (255,)
        if trial % 4:
            for _ in range(rng.randint(1, 8)):
                i = rng.randrange(w * h)
                channel = rng.choice([0, 1, 2, 3, 3, 3])
                sample = list(dst[i])
                sample[channel] ^= 1
                dst[i] = tuple(sample)

        # Use ordinary tuple comparison as an oracle for the production image arithmetic.
        covered = set(regions[0][0] + regions[1][0])
        outside = [i for i in range(w * h) if i not in covered and dst[i] != src[i]]
        rects = []
        for j, (ids, col) in enumerate(regions, 1):
            wrong = {i for i in ids if dst[i][:3] != col}
            alpha = {i for i in ids if dst[i][3] != 255}
            rects.append(dict(
                index=j, pixels=len(ids), wrong_rgb_pixels=len(wrong),
                nonopaque_pixels=len(alpha), first_mismatch=first(wrong | alpha, w),
                unchanged_pixels=sum(src[i] == dst[i] for i in ids),
                status="fail" if wrong | alpha else "pass",
            ))
        verdict = int(bool(outside) or any(r["status"] == "fail" for r in rects))
        got = check(root, png(w, h, src, rgb=rgb), plan,
                    png(w, h, dst, split=trial % 7 == 0), verdict)
        assert got["rectangles"] == rects, (trial, got, rects)
        assert got["outside_changed_pixels"] == len(outside)
        assert got["first_outside_change"] == first(outside, w)
    print("48 seeded RGB/RGBA cases passed.")


def boundaries(root):
    src = [(250, 99, 41, 0), (9, 8, 7, 255), (13, 17, 43, 255), (0, 0, 0, 255)]
    dst = [(0, 0, 0, 255)] + src[1:]
    rect = dict(x=0, y=0, width=1, height=1, color="#000000")
    plan = dict(width=2, height=2, rectangles=[rect])
    a = png(2, 2, src)
    b = png(2, 2, dst, rgb=True)
    text = chunk(b"tEXt", b"Comment\0" + SENTINEL.encode())
    xmp = chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + SENTINEL.encode())
    exif = chunk(b"eXIf", b"II*\0\x08\0\0\0\0\0\0\0\0\0")
    with_meta = png(2, 2, src, pre=exif + text, post=xmp)
    check(root, with_meta, plan, b, 0)
    assert check(root, b, plan, b, 0)["rectangles"][0]["unchanged_pixels"] == 1
    for atom in (exif, text, xmp):
        report = check(root, with_meta, plan, png(2, 2, dst, post=atom), 1)
        assert report["ancillary_chunks"] == dict(total=1, copied=1, other=0)
    compressed = chunk(b"zTXt", b"Comment\0\0" + zlib.compress(SENTINEL.encode()))
    mixed = png(2, 2, dst, pre=text + text + xmp, post=compressed)
    report = check(root, with_meta, plan, mixed, 1)
    assert report["ancillary_chunks"] == dict(total=4, copied=2, other=2)
    for bad_pixel, key in [((0, 0, 0, 254), "nonopaque_pixels"), ((1, 0, 0, 255), "wrong_rgb_pixels")]:
        got = check(root, a, plan, png(2, 2, [bad_pixel] + dst[1:]), 1)
        assert got["rectangles"][0][key] == 1
    assert check(root, a, plan, png(1, 4, dst), 1)["rectangles"] is None
    for bad in [
        b + SENTINEL.encode(), b[:30] + b"\0" + b[31:],
        png(2, 2, dst, pre=chunk(b"acTL", b"\0" * 8)),
        png(2, 2, dst, pre=chunk(b"tRNS", b"\0" * 6), rgb=True),
        b[:24], b"", b"\xff\xd8\xff",
        png(2, 2, dst, compressed=zlib.compress(b"\0" * 18) + zlib.compress(SENTINEL.encode())),
        png(2, 2, dst, compressed=zlib.compress(b"\0" * 19)),
    ]:
        check(root, a, plan, bad, 2)
    for bad in [
        dict(plan, width=4), dict(plan, rectangles=[]), dict(plan, rectangles=[rect, rect]),
        dict(plan, rectangles=[dict(rect, x=True)]), dict(plan, rectangles=[dict(rect, height=3)]),
        json.dumps(plan).replace('"x": 0', '"x": 1,"x": 0').encode(),
        b"\xef\xbb\xbf" + json.dumps(plan).encode(), b"[" * 10000 + b"]" * 10000,
    ]:
        check(root, a, bad, b, 2)
    print("26 metadata, geometry and malformed input cases passed.")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run acceptance checks without Python optimization.")
    with tempfile.TemporaryDirectory() as directory:
        seeded_pairs(Path(directory))
        boundaries(Path(directory))
    print("Input bytes and fixture directory contents were unchanged in every case.")
