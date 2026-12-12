"""Check an exported PNG against a manually supplied opaque mask plan."""

import argparse
from collections import Counter
import hashlib
from io import BytesIO
import json
import re
import struct
import sys
import zlib

from PIL import Image, ImageChops


MAX_PLAN = 1 << 20
MAX_RECTS = 1024
MAX_PNG = 64 << 20
MAX_PIXELS = 1 << 24
MAX_SIDE = 65535
MAX_CHUNKS = 8192
SIGNATURE = b"\x89PNG\r\n\x1a\n"


class InvalidInput(Exception):
    """Only fixed messages safe to show in a report."""


def require(condition, message):
    if not condition:
        raise InvalidInput(message)


def read_limited(path, limit):
    with open(path, "rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "File exceeds size limit.")
    return data


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON key.")
    return obj


def check_size(width, height):
    require(
        type(width) is int and type(height) is int
        and 0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE
        and width * height <= MAX_PIXELS,
        "Invalid or excessive image dimensions.",
    )


def read_plan(path):
    raw = read_limited(path, MAX_PLAN)
    plan = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    require(isinstance(plan, dict) and plan.keys() == {"width", "height", "rectangles"},
            "Expected width, height and rectangles.")
    width, height = plan["width"], plan["height"]
    check_size(width, height)
    rects = plan["rectangles"]
    require(isinstance(rects, list) and 1 <= len(rects) <= MAX_RECTS,
            "Expected 1 to 1024 rectangles.")
    masks = []
    for index, rect in enumerate(rects, 1):
        label = f"Rectangle {index}"
        require(isinstance(rect, dict) and
                rect.keys() == {"x", "y", "width", "height", "color"},
                f"{label} requires exactly x, y, width, height and color.")
        x, y, w, h, color = (rect[k] for k in ("x", "y", "width", "height", "color"))
        require(all(type(v) is int for v in (x, y, w, h)),
                f"{label} coordinates and sizes must be integers.")
        require(w > 0 and h > 0, f"{label} needs positive width and height.")
        require(0 <= x and x+w <= width and 0 <= y and y+h <= height,
                f"{label} extends outside the image.")
        require(isinstance(color, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", color),
                f"{label} color must be #RRGGBB.")
        for (left, top, right, bottom), _ in masks:
            require(x >= right or y >= bottom or x+w <= left or y+h <= top,
                    f"Rectangle {index} overlaps another rectangle.")
        masks.append(((x, y, x+w, y+h), tuple(bytes.fromhex(color[1:]))))
    return (width, height), masks


def check_idat(decoder, data, remaining):
    # Pillow may finish once it has enough rows. Independently enforce exactly
    # one complete zlib stream, with the expected number of scanline bytes.
    while data:
        require(not decoder.eof, "Extra compressed image data.")
        remaining -= len(decoder.decompress(data, min(remaining + 1, 1 << 20)))
        require(remaining >= 0 and not decoder.unused_data, "Extra image data.")
        data = decoder.unconsumed_tail
    return remaining


def inspect_png(raw):
    """Validate the core stream. Treat ancillary payloads as opaque bytes."""
    require(raw.startswith(SIGNATURE), "Expected a PNG.")
    core = BytesIO()
    core.write(SIGNATURE)
    extra = Counter()
    decoder = zlib.decompressobj()
    offset = len(SIGNATURE)
    seen_data = closed_data = False
    for index in range(MAX_CHUNKS):
        require(offset + 12 <= len(raw), "Incomplete PNG.")
        length, kind = struct.unpack_from(">I4s", raw, offset)
        end = offset + length + 12
        require(end <= len(raw), "Truncated PNG chunk.")
        require(re.fullmatch(rb"[A-Za-z]{2}[A-Z][A-Za-z]", kind), "Invalid PNG chunk type.")
        chunk = memoryview(raw)[offset:end]
        data = chunk[8:-4]
        require(zlib.crc32(chunk[4:-4]) == int.from_bytes(chunk[-4:]), "PNG CRC mismatch.")
        offset = end
        if index == 0:
            require(kind == b"IHDR" and length == 13, "Invalid PNG header.")
            width, height, depth, mode, comp, filt, interlace = struct.unpack(">IIBBBBB", data)
            check_size(width, height)
            require(depth == 8 and mode in (2, 6) and (comp, filt, interlace) == (0, 0, 0),
                    "Expected noninterlaced 8-bit RGB or RGBA PNG.")
            remaining = height * (1 + width * (3 if mode == 2 else 4))
        elif kind == b"IDAT":
            require(not closed_data, "Nonconsecutive PNG image chunks.")
            seen_data = True
            # Bound copies of zlib's unconsumed_tail even for a single large IDAT.
            for start in range(0, length, 65536):
                remaining = check_idat(decoder, data[start:start + 65536], remaining)
        elif kind == b"IEND":
            require(length == 0 and offset == len(raw), "Invalid PNG end or trailing bytes.")
            require(seen_data and decoder.eof and remaining == 0, "Incomplete PNG image data.")
            core.write(chunk)
            core.seek(0)
            return core, extra
        else:
            require(kind not in (b"acTL", b"fcTL", b"fdAT", b"tRNS", b"PLTE"),
                    "Animation, palettes and tRNS are unsupported.")
            require(kind[:1].islower(), "Unexpected critical PNG chunk.")
            closed_data = seen_data
            extra[hashlib.sha256(chunk).digest()] += 1
            continue
        core.write(chunk)
    raise InvalidInput("Too many PNG chunks.")


def read_png(path):
    core, extras = inspect_png(read_limited(path, MAX_PNG))
    with core, Image.open(core, formats=["PNG"]) as image:
        return image.convert("RGBA"), extras


def difference(a, b):
    # Merge channel differences explicitly. RGBA bounding boxes can ignore
    # differences in RGB when the alpha channel is unchanged.
    diff = ImageChops.difference(a, b)
    peak = diff.getchannel(0)
    for channel in range(1, len(diff.getbands())):
        peak = ImageChops.lighter(peak, diff.getchannel(channel))
    return peak


def nonzero(image):
    return image.width * image.height - image.histogram()[0]


def first_pixel(image, x=0, y=0):
    bounds = image.getbbox()
    if bounds is None:
        return None
    row = bounds[1]
    column = image.crop((0, row, image.width, row + 1)).getbbox()[0]
    return [x + column, y + row]


def read_input(role, reader, path):
    try:
        return reader(path)
    except InvalidInput as exc:
        raise InvalidInput(f"{role}: {exc}") from None
    except (OSError, ValueError, RecursionError, zlib.error, SyntaxError,
            OverflowError, struct.error):
        raise InvalidInput(f"{role}: Cannot read or decode input.") from None


def audit(original_path, plan_path, export_path):
    size, masks = read_input("Plan", read_plan, plan_path)
    original, source_chunks = read_input("Original", read_png, original_path)
    require(original.size == size, "Plan: Dimensions differ from original.")
    export, chunks = read_input("Export", read_png, export_path)
    total = chunks.total()
    copied = (chunks & source_chunks).total()
    report = {
        "status": "fail",
        "original_size": list(size),
        "export_size": list(export.size),
        "dimensions_match": size == export.size,
        "ancillary_chunks": {"total": total, "copied": copied, "other": total - copied},
        "outside_changed_pixels": None,
        "first_outside_change": None,
        "rectangles": None,
    }
    if size != export.size:
        return report

    outside = difference(original, export)
    results = []
    for index, (box, color) in enumerate(masks, 1):
        actual = export.crop(box)
        pixels = actual.width * actual.height
        changed = nonzero(outside.crop(box))
        outside.paste(0, box)  # Remove authorized differences from the difference map.
        wrong = difference(actual.convert("RGB"), Image.new("RGB", actual.size, color))
        alpha = ImageChops.invert(actual.getchannel("A"))
        first = first_pixel(ImageChops.lighter(wrong, alpha), box[0], box[1])
        results.append({
            "index": index, "pixels": pixels, "wrong_rgb_pixels": nonzero(wrong),
            "nonopaque_pixels": nonzero(alpha), "unchanged_pixels": pixels - changed,
            "first_mismatch": first, "status": "fail" if first else "pass",
        })
    report.update(outside_changed_pixels=nonzero(outside), rectangles=results,
                  first_outside_change=first_pixel(outside))
    if not total and not report["outside_changed_pixels"] and all(r["status"] == "pass" for r in results):
        report["status"] = "pass"
    return report


def summary(report):
    print(report["status"].upper())
    for key in ("original", "export"):
        w, h = report[key + "_size"]
        print(f"{key.title()} size: {w} x {h}")
    print("Export ancillary chunks: {total} ({copied} copied, {other} other)".format(
        **report["ancillary_chunks"]))
    if not report["dimensions_match"]:
        print("Dimensions differ. Pixel checks skipped.")
        return
    print("Changed pixels outside rectangles:", report["outside_changed_pixels"])
    if report["first_outside_change"]:
        print("First outside change:", report["first_outside_change"])
    for rect in report["rectangles"]:
        print("Rectangle {index} [{status}] of {pixels} pixels: {wrong_rgb_pixels} wrong RGB, "
              "{nonopaque_pixels} nonopaque, {unchanged_pixels} unchanged (informational)"
              .format(**rect))
        if rect["first_mismatch"]:
            print("  First mismatch:", rect["first_mismatch"])


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InvalidInput("Expected ORIGINAL.png PLAN.json EXPORT.png [--json].")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    parser = Parser(description=__doc__, allow_abbrev=False, prog="png_mask_audit.py")
    parser.add_argument("original", metavar="ORIGINAL.png")
    parser.add_argument("plan", metavar="PLAN.json")
    parser.add_argument("export", metavar="EXPORT.png")
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    try:
        options = parser.parse_args(args)
        report = audit(options.original, options.plan, options.export)
    except InvalidInput as exc:
        message = str(exc)
        if "--json" in args:
            print(json.dumps({"status": "error", "error": message}))
        else:
            print("ERROR:", message, file=sys.stderr)
        return 2
    if options.json:
        print(json.dumps(report))
    else:
        summary(report)
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
