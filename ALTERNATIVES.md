# Choosing a screenshot check · 选型记录

Reviewed on 2026-12-12. The question was whether someone with an existing PNG, a hand-written rectangle plan and a separate editor's export can obtain one offline pass or fail result. The check needs exact color and opacity inside each box, unchanged samples elsewhere, and a comparison of embedded data. No text recognition or additional image export is required.

| Tool and evidence | Documented workflow | Step still needed for this task |
| --- | --- | --- |
| [ImageMagick compare](https://imagemagick.org/compare/) · [source](https://github.com/ImageMagick/ImageMagick) | Compare two images visually or with a numerical metric. | A correct mask changes pixels too. Supply a policy for where differences are permitted, the expected color and alpha, and the separate metadata check. |
| [ExifTool PNG tags](https://github.com/exiftool/exiftool/blob/master/html/TagNames/PNG.html) · [official reference, p. 512](https://exiftool.org/TagNames.pdf#page=512) | Inspect PNG metadata including text, EXIF and data beyond the end marker. | Check decoded samples against the plan and compare unmasked areas separately. |
| [Cove Image Lab](https://github.com/Sin213/cove-image-lab/blob/master/README.md) | Compare two images, review metadata and draw opaque boxes in separate desktop views. | Interpret differences against the external plan and consolidate the verdict for a supplied export. |
| [Privamon verifier](https://github.com/shreyash718/Privamon/blob/c438dba575a32b8ffa57fc1aa6c0a533d098a2dd/privacy/verifier.js) | Check every pixel of an in-memory box for opaque black, expand and repaint failing boxes. | Independently inspect a finished PNG, accept per-box colors, check outside pixels and report retained chunks without repainting anything. |
| [ContextLeak Lens](https://github.com/chandan-an-2001/contextleak-lens/blob/main/README.md) | Detect visible text, apply masks and scan its flattened export again with OCR. | Check independently produced files against exact stored pixel values, including a one-step alpha error. |
| [Proof Picture Verify](https://github.com/proofpicture/proofpicture-verify/blob/main/README.md) | Verify a Proof Picture bundle or a signed manifest and its artifact hash locally. | Establish whether an arbitrary unsigned export satisfies a geometric and color policy. A signature answers a different question. |
| [ShadowBuster](https://github.com/didrod205/shadowbuster/blob/main/README.md) | Check PNG and JPEG files for data appended beyond their end markers. | Inspect embedded chunks within the PNG and validate the requested areas. |

The search included GitHub repository and code queries for `screenshot redaction verifier`, `redaction checker screenshot`, `png redaction verify` and related terms, plus official documentation and web search. This is a comparison of the linked workflows. General-purpose tools can be scripted, and the search is not exhaustive.

## 选择依据

公开交付前，编辑者已在别处完成遮挡。复核者只需核对原始 PNG、事先写好的坐标与交付 PNG。ImageMagick 能比图，ExifTool 能查元数据，Cove Image Lab 也能手动复核。Privamon 在内存中检查纯黑区域并重画不合格的矩形。ContextLeak Lens 复扫文字，Proof Picture Verify 验证签名，ShadowBuster 检查文件末尾的附加内容。上表列出的公开流程里，仍需自己把矩形内的颜色与透明度、矩形外的差异、原图附加块的残留合并成一次可重复的判定。本项目只补这一段。检索范围有限，通用工具也可自行组合。

The [PNG specification](https://www.w3.org/TR/png-3/) defines the file structure. Rejecting every ancillary chunk in an export is this tool's deliberately strict release policy. Valid PNGs may include useful profiles or resolution data.
