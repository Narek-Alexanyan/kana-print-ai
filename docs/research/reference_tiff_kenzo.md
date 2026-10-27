# Reference TIFF analysis: KANA Photoshop W1 files

**Date:** 2026-10-26 · **Source:** founder's working Photoshop file in `dataset/reference/` (not in git) · **Method:** tifffile read and an 8BIM resource dump; read-only.
**Status:** `VERIFIED` on two files: `Kenzo dem 10x6 3 hat.tif` (white-only) and `Kenzo hetev 33x35 3 hat.tif` (coloured, added the same day). Both were saved by the same Photoshop 23.1 setup; other operators or versions may differ.

## File structure

| Property | Value | Meaning |
|---|---|---|
| Software | Adobe Photoshop 23.1 (Windows) | — |
| Size | 1181×747 px, 300 DPI (10.0×6.3 cm) | Matches the "10x6" in the name |
| Byte order / format | Little-endian (Intel), classic TIFF, 1 page, 1 strip | Not BigTIFF |
| Compression | 1 (none) | LZW/ZIP not tested yet |
| PhotometricInterpretation | **5 = Separated (CMYK)** | **CMYK document**, answers QUESTIONS Q2 for this file |
| SamplesPerPixel | **6** = C, M, Y, K + 2 extra | — |
| ExtraSamples | **(1, 0)** = associated alpha, then unspecified | Transparency is stored premultiplied; W1 is an "unspecified" extra sample |
| ICC (tag 34675) | **Coated FOGRA27 (ISO 12647-2:2004)**, 557 KB | CMYK profile used by the shop |
| Tag 34377 (Photoshop resources) | 9,358 bytes, 26 resources | See below |
| Tag 37724 (ImageSourceData) | 1.2 MB | **Layers were saved** in the TIFF |
| XMP, EXIF | present | — |

## Channel naming resources (decoded)

- **1006 (Pascal names):** `"Прозрачность"` (12 bytes, cp1251, the Russian UI name for transparency), then **`"W1"`**.
- **1045 (Unicode names):** `"Прозрачность"` (13 UTF-16 units incl. NUL), then **`"W1"`** (3 units incl. NUL).
- **1077 (DisplayInfo):** version 1; two 13-byte records:
  - Channel 1 (transparency): colour space 0 (RGB) = (65535, 0, 0) red, opacity 100, **kind 1**.
  - Channel 2 (W1): colour space 0 (RGB) = (65535, 0, 0) red, solidity 100, **kind 2 = spot**.
- **1053 (alpha identifiers):** `0, 13`.
- **1067 (alternate spot colours):** present, 18 bytes. Not decoded yet; it must be copied or reproduced.

This matches the structure from `tiff_spot_maintop.md`: names come from 1006/1045, and the spot type from 1077 kind = 2. The ANECDOTAL claim that 1053 appears in TIFFs is now confirmed for this file.

## Pixel data

| Channel | Finding |
|---|---|
| C, M, Y, K | ≈ 0 everywhere (max 10 of 255). **This design is white-ink only.** No colour artwork to check colour handling yet |
| Alpha (associated) | 14 % opaque, with anti-aliased edges |
| **W1** | **Stored inverted: 0 = full white ink, 255 = no ink.** This confirms the ANECDOTAL polarity claim. |
| W1 vs alpha | W1 never extends outside the alpha (0 px). **W1 = alpha eroded by a radius-1 round element: IoU 0.9998** (radius 0: 0.903, radius 2: 0.852) |
| W1 edge | **Soft:** W1 keeps anti-aliased intermediate values, like the alpha. The white is not thresholded |

**Choke:** 1 px at 300 DPI ≈ **0.085 mm**, applied to the white only, with the soft edge kept. This is a partial answer to QUESTIONS Q4.

## Source PNG (`kenzo.png`)

1360×1156 px RGB, **no alpha**, 72 DPI tag. The aspect ratio differs from the TIFF (1181×747), so the TIFF was cropped or re-composed, not just converted. The PNG is therefore not a pixel-exact source for a round-trip test. Use it as an example of a real customer input.

## Consequences for ADR-04 (encoder)

1. Write **CMYK + associated alpha + W1**, `ExtraSamples = (1, 0)`, uncompressed, little-endian, 300 DPI, with an embedded FOGRA27 profile, to mirror the reference.
2. Write W1 **inverted** (0 = ink).
3. Include resources 1006, 1045, 1077 (alpha kind 1 + spot kind 2), 1053 and 1067.
4. Unknown: whether Maintop needs the transparency channel, 1067, XMP or ImageSourceData. Find out with the one-change-at-a-time test files at the RIP.
5. The choke preset for this shop starts at 1 px at 300 DPI, applied as a soft erosion of alpha. Calibrate it with the swatch card.

## Still needed

- A **coloured** design TIFF from the same workflow, to check how CMYK + W1 interact under colour.
- A `w1` (lowercase) example, if any printer or profile uses it.
- The Maintop import test of the generated files. This is the only proof of compatibility.

## Second reference: `Kenzo hetev 33x35 3 hat.tif` (coloured)

- **Structure:** 3895×4064 px at 300 DPI (33×34.4 cm), 132.5 MB, uncompressed, one strip. It is **identical in structure to the first file**:
  - same tags, same 6-sample CMYK + associated alpha + W1 layout, same `ExtraSamples (1, 0)`;
  - same ICC bytes (FOGRA27);
  - same 28 resources in the same order, with identical 1005/1006/1045/1077 bytes;
  - layers saved (37 MB of ImageSourceData).
- **The only structural difference** is the per-document channel ID: 1053 = `[0, 7]` and 1067 refers to channel 7 (the first file used 13). The IDs are arbitrary but must agree between 1053 and 1067.
- **Colour:** CMYK carries the artwork (mean ink at opaque pixels C 146 / M 142 / Y 98 / K 112). Ink is 0 wherever the image is transparent, and ink ≤ alpha wherever it is semi-transparent. **This is consistent with ink premultiplied by alpha (associated alpha).**
- **No black knockout:** 4.3 M opaque pixels with K > 200 all have full white underneath.
- **W1:** inverted again; no ink outside the transparency.

## Photoshop's "Contract" reproduced exactly

For both files, **W1 ink = grey-level minimum filter of the transparency with a disk x² + y² ≤ r²**, where pixels outside the canvas count as transparent. The radius is **r = 1 px** in the white-only file and **r = 2 px** in the coloured one. The result is **byte-identical** to Photoshop's W1 in both files: 0 differing pixels out of 0.9 M and 15.8 M.

Square, cross and OpenCV-ellipse kernels all mismatch at r = 2. With replicated borders, a few edge rows mismatch.

**Consequence:** the choke **varies per job** (1 or 2 px here), so it is a per-job or per-preset parameter, not a constant. Our `prepress.white_from_alpha` implements exactly this rule.

## Encoder validation (M3)

`kana-lab tiff matrix` re-encodes each reference with our encoder (tifffile).

- **v00_mirror:** every pixel of all 6 channels is identical, and every RIP-relevant field matches:
  - layout, channels, names, spot type, IDs, ICC, DPI, byte order;
  - resources 1005/1006/1045/1077 byte for byte.
- **Deliberately not written:** layers (37724), XMP, EXIF, DateTime, and 22 Photoshop UI resources.
- **v01** adds those UI resources back, in case Maintop needs them.
- The full Python path (`kana-lab tiff make`, from the tiger PNG through Lanczos, sRGB→FOGRA27 conversion (relative intent with black-point compensation), premultiplication and a 2 px choke) also produces a structurally equivalent file. Its mean ink (C 140 / M 141 / Y 98 / K 110) is close to Photoshop's for the same artwork. Pixels are not comparable, because the Photoshop file was cropped differently.

**Not proven until the RIP test:** that Maintop imports and prints our files like Photoshop's (gate G1).

## Maintop round 1 (founder test, 2026-10-26) and the top-right clipping diagnosis

**Reported:**
- Most files printed correctly, with correct CMYK and W1 alignment.
- `B/v00_mirror.tif` and `B/v02_python_w1.tif` printed with artwork missing in the top-right area.

**Investigation** (all checks read-only; original checksums unchanged):

| Check | Result |
|---|---|
| B/v00 vs the original, pixel by pixel, all 6 channels | **Identical** (0 differing values) in the crop window x 882–2063, y 2793–3974 of 3895×4064 |
| B/v02 vs the original | CMYK and alpha identical. W1 differs in 5,197 px, all within 1 px of the canvas edge: the regenerated W1 contracts at the cut edge, which is expected |
| Missing art in the generated file? | No. The top-right quadrant of B is 100 % opaque, with full white |
| Tags, orientation, strips, RowsPerStrip, channel order, metadata | Same as A/v00, which printed correctly: one strip, RowsPerStrip = height, Orientation 1, CMYK + alpha + W1, same resources. Only the dimensions differ |
| Artwork at the canvas edge | **B is the only file whose artwork covers its edges:** top 100 %, right 69 %. Every file that printed correctly has a transparent or almost-empty edge (the Photoshop originals touch only at single points) |
| Artwork just outside B's window | 100 % opaque above and to the right. The design continues past the top and right edges of the window |

**Conclusion:**
- **Most likely cause: the test design.** The B window was cut from the middle of the artwork, so the parts above and to the right were never in the file. The raster data, transparency, W1 and TIFF structure are not the cause.
- **Not yet excluded:** RIP or printer clipping of artwork that touches the canvas edge (top-right is where B's artwork is densest at the edge).
- **Round 2** (`dataset/maintop_test/round2/`) separates the two:
  - an edge-touching vs 5 mm margin corner test;
  - the same window with a margin;
  - a full-size, pixel-identical copy of the complete design.
- **Tool changes:**
  - `tiff matrix` now records the crop box, supports `--pad-mm` and `--only`, and writes a README that warns about cropping.
  - New `tiff edgetest` command.
  - Colour conversion and W1 logic were not changed.

## Maintop round 2 (founder test, 2026-10-27): edge-clipping excluded

**Reported by the founder:**
- `round2/F_edge_test/edge_touching_100mm.tif` (art touching all four canvas edges) and `edge_margin_5mm_110mm.tif` (same art inside a 5 mm transparent margin) were printed in Maintop.
- **Both printed identically.** There was no visible difference in the printed artwork.
- The Python-generated TIFFs printed successfully, with correct CMYK colours and W1 white alignment (round 1 + round 2).

**Conclusion:**
- Maintop and the printer **do not clip artwork that touches the canvas edge**, at least on KANA's current setup.
- The missing top-right in round-1 `B/v00` and `B/v02` was **caused by the intentional 10 × 10 cm crop** (the design continues past the window), not by the TIFF encoder. The round-1 diagnosis is confirmed.
- **Decision: no automatic margins.** `--pad-mm` stays opt-in (default 0) in `tiff matrix`; `tiff make` adds none. Revisit only if a print shows edge loss.
- The QA L1 "art touching the edge" check stays at REVIEW (not FAIL). Its purpose is to warn about artwork that may have been cut off in the *source*, not about RIP clipping.

**Not tested in round 2 (optional, no longer needed for the diagnosis):** `D_colour_crop_10cm_margin5mm/` and `E_colour_full_33x35cm/`.

## Gate G1 status (BENCHMARK_PLAN §6), 2026-10-27

G1 PASS requires G1.3, G1.4 and G1.6 for the founder's normal configuration.

| Step | Status | Evidence / what is missing |
|---|---|---|
| G1.1 inspect | **Pass** | `tiff inspect` reports on both references; polarity determined (0 = full ink) from the reference pixels. No separate 100/75/50/25/0 % patch file was used |
| G1.2 structure parity | **Pass** | `tiff compare` / v00: same tags and RIP-relevant resources; all 6 channels pixel-identical |
| G1.3 Photoshop Channels panel | **Pass** (founder, 2026-10-27) | Photoshop recognises the spot channel `W1` in our files |
| G1.4 Maintop import | **Pass** | Files import and print with white recognised |
| G1.5 ablations | **Partly known** | "Most files printed correctly", but the per-variant result (which of v01–v12 worked) was not recorded. Not required for PASS; it decides the minimal structure and whether LZW/ZIP *file compression* works in Maintop (smaller files on disk; unrelated to the W1 Contract) |
| G1.6 side-by-side print | **Printing passed; formal comparison pending** | Ours printed with correct CMYK and W1 alignment; no edge clipping. Pending: (a) printed **next to the Photoshop original**, (b) transferred to a **black garment**, (c) judged by **2 raters** |
| G1.7 transparent PNG import | **Not reported** | Decides AUDIT S1-1. Not a G1 pass condition |
| Profile label | **Missing data** | Maintop version, printer model and profile (QUESTIONS Q5) are needed for the label "Maintop-tested (printer/profile X)" |

**G1 status (updated 2026-10-27):** Photoshop spot-channel recognition passed; Maintop printing passed. **Only the formal G1.6 side-by-side comparison (black garment, 2 raters) is pending.** The thresholds have not been changed.

## W1 Contract in the PNG/JPEG → TIFF path (verified 2026-10-27)

**Terminology:** "contract" or "choke" means Photoshop **Select → Modify → Contract** applied to the artwork selection before creating W1. It is unrelated to LZW/ZIP file compression.

The founder's workflow is: select artwork pixels → Contract 1 or 2 px → new W1 spot channel from the selection → save TIFF.

`kana-lab tiff make` reproduces this automatically when it creates a new W1:
- **Rule:** W1 = transparency contracted with a round (disk) element of radius r. Pixels outside the canvas count as unselected. This rule is byte-identical to Photoshop's W1 in both references (r = 1 and r = 2).
- **Per-job setting:** `--choke-px N` is **required** for `tiff make` since 2026-10-27 (issue #6). 1 px ≈ 0.085 mm, 2 px ≈ 0.17 mm at 300 DPI; 0 = none. A negative value is an error.
- **Affects only W1:** CMYK and transparency are byte-identical for 0, 1 and 2 px.
- **Soft edges kept:** anti-aliased edges keep their intermediate values (no threshold). W1 never exceeds the transparency, and black artwork keeps full white underneath.
- **Tests:** `tests/test_choke.py` (synthetic, end to end through `make_spot_tiff`):
  - independent distance-transform check;
  - inset of r ± 1 px at 24 angles (round, not square);
  - only-W1-changes;
  - soft edges;
  - negative value rejected.
- **`C_python_from_png_tiger_10cm.tif`** was made with **`--choke-px 2` at 300 DPI (≈ 0.17 mm)**. Measured from the file: radius 2, byte-identical to the rule, 0 white pixels outside the transparency, 12,905 soft-edge W1 pixels kept.
- **JPEG or PNG without transparency:** the selection is the whole rectangle, so W1 covers the full image (contracted only at the canvas edges). Such inputs need background removal (M4) or an existing transparency first.
