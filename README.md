# PNG Mask Audit

Verify a finished screenshot against the original and a hand-written rectangle plan. Run one local command before sharing the export. It reads three files, reports any mismatch and leaves the inputs untouched.

[中文快速开始](#cn) · [Sample plan](examples/plan.json) · [Alternatives and sources](ALTERNATIVES.md) · [MITNC-1.0](LICENSE)

| Synthetic original | Export with three faults |
| --- | --- |
| ![Synthetic dispatch log with two sample codes](examples/original.png) | ![The first box moved one pixel, the second has one nonopaque pixel, and the PNG retains a comment](examples/faults.png) |

The right-hand image looks covered. The checker finds a one-pixel shift, a single pixel with alpha 254 and a comment chunk shared with the original.

## Quick start

Use Python 3.12 with Pillow. In a terminal at the project root, set up a virtual environment if you need Pillow. The installation may use the network. After setup, verification and all tests run offline.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Run `python png_mask_audit.py --demo` to check the bundled clean example. It works from any directory when you give the path to the script. Use `--help` to see the inputs even before installing Pillow. If Pillow is missing, use the installation command above with the same Python interpreter.

To compare the clean and faulty exports with the same plan, run these commands from the project root.

```sh
python png_mask_audit.py examples/original.png examples/plan.json examples/clean.png
python png_mask_audit.py examples/original.png examples/plan.json examples/faults.png --json
```

Expect **PASS** with exit 0, then **fail** with exit 1. The second command intentionally fails. Omit `--json` for a readable report.

| Exit | Meaning | Next step |
| --- | --- | --- |
| 0 | The export matches the supplied plan and strict PNG policy. | Confirm the plan covers every intended area. |
| 1 | Dimensions, pixels or ancillary chunks failed a check. | Inspect the counts and first affected coordinates. Re-export in your editor. |
| 2 | An input, the command or the Python environment needs attention. | Check the indicated file, syntax or dependency and rerun. |
| 130 | You interrupted the audit before a verdict. | Rerun the check before sharing. |

With more than eight rectangles the text report summarizes totals and shows up to eight failed rectangles in plan order. Use `--json` for all of them. When an export has ancillary chunks, `ancillary_categories` counts broad groups such as text, EXIF, color, resolution and time. Unrecognized types are grouped as `unclassified`. The checker never prints private chunk names.

### Write a plan

Record the original's stored width and height, then list the rectangles to check. The [sample](examples/plan.json) is the exact plan used above.

```json
{
  "width": 720,
  "height": 360,
  "rectangles": [
    {"x": 65, "y": 182, "width": 224, "height": 38, "color": "#102641"},
    {"x": 395, "y": 182, "width": 204, "height": 38, "color": "#102641"}
  ]
}
```

Use integer **image pixels** from the top left, starting at zero. The first box includes columns 65 through 288 and rows 182 through 219. Its right and bottom endpoints are excluded. Convert screen points or CSS coordinates to stored pixels before writing the plan. The tool never rescales or rotates either image.

Use UTF-8 JSON without a BOM. Supply exactly the keys shown, 1–1024 non-overlapping rectangles, positive sizes and six-digit hex RGB colors. Edges may touch. Duplicate keys, out-of-bounds boxes, extra fields and fractional values are errors. The plan limit is 1 MiB. For JSON syntax errors, check the reported line and column (both start at 1).

### Read the result

- **Size** — the plan must match the original. A resized export fails. Its pixel results are `null` because coordinates no longer align.
- **Inside** — every pixel must match the specified RGB and alpha 255. Wrong RGB and nonopaque counts can overlap. A pixel that already had the right color and alpha can pass. The unchanged count is informational.
- **Outside** — every decoded RGBA sample must match, including RGB values beneath alpha zero. RGB images count as opaque. A shift can change both the inside and the outside. For the faulty example, 38 pixels have the wrong color starting at `[65,182]`, 38 changed outside starting at `[289,182]`, and the alpha fault is at `[598,219]`. Coordinates are reported left to right, then top to bottom.
- **Embedded data** — every ancillary chunk in the export fails the policy, including EXIF, text, color profiles and resolution. `copied` counts byte-identical chunk matches with the original, up to the original occurrence count. `other` counts the remainder. A match cannot establish provenance. Re-encoded metadata can still fail as `other`. Chunk values are never printed.

Use `--json` for a single JSON object on stdout, including input errors. Reports contain dimensions, counts and coordinates. Keep reports local if that geometry is sensitive. No images, metadata values, file paths or pixel colors are included in audit reports.

### Scope and limits

Only single-frame, non-interlaced 8-bit RGB/RGBA PNGs are supported. Each file is limited to 64 MiB, 16,777,216 pixels, 65,535 pixels per side and 8,192 chunks. The checker rejects palettes, `tRNS`, APNG, damaged core streams and trailing data. It validates chunk framing and CRCs, keeps ancillary payloads opaque and uses Pillow to decode the core image. Orientation and color profiles are ignored for sample comparisons.

**A pass only covers the supplied rectangles and file policy.** A missing rectangle or a wrong plan can leave content visible. The tool has no OCR, personal-data detection or editing function. A flattened blend can fail the RGB check, but final pixels alone cannot reveal the editor's opacity setting, explain the cause of a mismatch or detect every hidden channel. Filesystem attributes and external sidecars are outside scope.

<a id="cn"></a>

## 中文快速开始

把原始 PNG、手工标注的矩形清单和已经遮挡的交付 PNG 放在本机，用一条命令复核。工具只读这三个输入，不做 OCR、不识别个人信息，也不会生成或修改遮挡。

在项目根目录打开终端。已有 Python 3.12 和 Pillow 可跳过安装。首次安装依赖可能联网，之后检查和测试都可离线运行。

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

先运行 `python png_mask_audit.py --demo` 检查自带的合成样本。尚未安装 Pillow 也能用 `python png_mask_audit.py --help` 查看参数。若提示缺少 Pillow，请在同一个 Python 环境中执行上面的安装命令。

在项目根目录用同一份清单依次检查合格和故障样本。两张图都是合成数据。

```sh
python png_mask_audit.py examples/original.png examples/plan.json examples/clean.png
python png_mask_audit.py examples/original.png examples/plan.json examples/faults.png --json
```

第一条应显示 **PASS** 并返回 0。第二条故意返回 1，去掉 `--json` 可以直接阅读报告。第一个框向右偏移 1 像素，框内从 `[65,182]` 起有 38 个像素颜色不符，框外从 `[289,182]` 起有 38 个像素改变。第二个框在 `[598,219]` 有一个像素的 Alpha 为 254。交付图还保留了一块与原图相同的注释数据。

### 换成自己的清单

按 [plan.json](examples/plan.json) 的格式填写原图的实际像素宽高。坐标从左上角 `[0,0]` 开始，向右、向下递增。第一个矩形覆盖第 65 至 288 列和第 182 至 219 行，右、下边界不包含在内。高分屏的逻辑点和浏览器 CSS 坐标须先换算成原图像素。

JSON 语法错误提示中的行号和列号均从 1 开始。清单限 1 MiB，使用无 BOM 的 UTF-8 JSON。只接受示例中的字段，坐标和尺寸须为整数，宽高须为正，颜色按 `#RRGGBB` 填写。可写 1 至 1024 个矩形，允许贴边，禁止重叠、越界和重复键。

```sh
python png_mask_audit.py original.png plan.json export.png --json
```

- **返回 0** 表示满足清单和文件规则。仍要人工确认有没有漏标。
- **返回 1** 表示导出尺寸、像素或附加数据未通过。导出尺寸不同时跳过像素比较。工具不会自动缩放或旋转。框内要求颜色完全一致且 Alpha 等于 255，错色和透明计数可能重叠。原本已符合要求的像素也能通过。框外逐像素比较 RGBA，包括完全透明像素下的 RGB。
- **返回 2** 表示命令、清单或文件无效，或格式不支持。检查提示对应的文件是否存在、JSON 语法和依赖是否正确，再复查。
- **返回 130** 表示检查中途被打断。没有得出结论，交付前请重新运行。

超过 8 个矩形时，文字报告列出通过和失败总数，按清单顺序最多显示前 8 个失败矩形。`--json` 保留全部结果。交付图有附加块时，`ancillary_categories` 会按文本、EXIF、色彩、分辨率和时间等类别计数，未识别的类型归入 `unclassified`，不回显私有块名。

严格规则会拦下交付图中的所有附加块，包括 EXIF、文本、色彩配置和分辨率。`copied` 按完整块的字节匹配并考虑重复次数，不能证明来源。`other` 包括新增或重新编码的附加块。报告只列尺寸、数量和坐标等检查结果，不回显路径、像素颜色或元数据内容。

仅支持非交错、单帧、8 位 RGB 或 RGBA PNG。每张图最多 64 MiB、16,777,216 像素、单边 65,535 像素和 8,192 个数据块。调色板、`tRNS`、动画、损坏的核心数据和尾随数据都会报错。按文件中的采样值比较，不应用方向和色彩配置。压平后的混色可能导致错色，最终像素无法还原编辑时的透明度。工具不检查文件系统属性、旁文件或隐写内容。

## Verification · 验证环境

```sh
python -m unittest discover -s tests -v
python checks/acceptance.py
```

Tested on macOS 27.2.1 (26B131), arm64, CPython 3.12.16 and Pillow 13.0.0. The tests cover the examples, first run, metadata reports and input checks. Linux and Windows were not tested. The independent script runs 48 seeded image pairs and 26 boundary cases in separate CLI processes. It checks the verdicts, selected report fields, unchanged inputs and absence of extra files in the fixture directory.

实测环境为 macOS 27.2.1（26B131）、arm64、CPython 3.12.16、Pillow 13.0.0。测试涵盖快速开始、元数据报告和输入检查。未实测 Linux 和 Windows。独立脚本另跑 48 组合成图和 26 个边界用例，核对返回码、报告字段、输入文件是否原样保留以及样本目录内是否产生额外文件。

本分支中本项目有权授权的原创材料使用 [MITNC-1.0](LICENSE)。已发布的旧版、第三方组件和单独标注许可的快照，均保留各自的原许可。


## Localisation fields (Round 1 additions)

The JSON report adds `outside_bbox` (`[x0, y0, x1, y1]` half-open bounding box of all pixel differences outside the plan rectangles, or `null`), `masked_pixels` and `masked_fraction` (share of image pixels covered by the planned non-overlapping rectangles, rounded to 6 decimals). These are `null` when dimensions differ. Exit codes and pass/fail rules are unchanged. Input paths are opened non-blocking and verified to be regular files so FIFOs/devices cannot stall the check.
