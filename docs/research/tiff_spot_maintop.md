# Photoshop spot-channel TIFF ("W1") for Maintop / PrintExp: research notes

All URLs accessed 2026-10-26. Confidence tags:
- **VERIFIED**: stated in a primary spec or in open-source code I read.
- **ANECDOTAL**: forum post, vendor blog or third-party reverse engineering.
- **UNVERIFIED / HYPOTHESIS**: my inference, not confirmed.

Downloaded sources were kept in a temporary session folder and are not preserved; cite the URLs below. The proof of concept is `research/poc_w1.py` (superseded by `src/kana_engine/tiff/encoder.py`).

---

## 0. Primary sources

| # | Source | URL |
|---|---|---|
| S1 | Adobe Photoshop File Format Specification (HTML) | https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/ |
| S2 | Adobe Photoshop TIFF Technical Notes, 2002-03-22 | https://download.osgeo.org/libtiff/doc/TIFFphotoshop.pdf |
| S3 | TIFF 6.0 specification | https://download.osgeo.org/libtiff/doc/TIFF6.pdf |
| S4 | ExifTool Photoshop tags (doc) | https://exiftool.org/TagNames/Photoshop.html |
| S5 | ExifTool source, `Photoshop.pm` (ChannelOptions = 1077 parser) | https://raw.githubusercontent.com/exiftool/exiftool/master/lib/Image/ExifTool/Photoshop.pm |
| S6 | GIMP PSD resource loader (1007/1077 parsers) | https://gitlab.gnome.org/GNOME/gimp/-/raw/master/plug-ins/file-psd/psd-image-res-load.c |
| S7 | GIMP `psd.h` (DisplayInfo structs, kind/mode enums) | https://gitlab.gnome.org/GNOME/gimp/-/raw/master/plug-ins/file-psd/psd.h |
| S8 | GIMP PSD export (writes 1006 + 1077, including for TIFF) | https://gitlab.gnome.org/GNOME/gimp/-/raw/master/plug-ins/file-psd/psd-export.c |
| S9 | GIMP TIFF export ("Photoshop TIFF" mode, writes 34377 and 37724) | https://gitlab.gnome.org/GNOME/gimp/-/raw/master/plug-ins/file-tiff/file-tiff-export.c |
| S10 | tifffile 2026.10.15 source (BSD-3) | https://raw.githubusercontent.com/cgohlke/tifffile/master/tifffile/tifffile.py |
| S11 | libvips `vips2tiff.c` / `tiff2vips.c` | https://raw.githubusercontent.com/libvips/libvips/master/libvips/foreign/vips2tiff.c |
| S12 | Pillow `TiffImagePlugin.py` | https://raw.githubusercontent.com/python-pillow/Pillow/main/src/PIL/TiffImagePlugin.py |
| S13 | ImageMagick `coders/tiff.c` | https://raw.githubusercontent.com/ImageMagick/ImageMagick/main/coders/tiff.c |

---

## 1. How Photoshop stores spot channels in a flat TIFF

### 1.1 TIFF baseline tags

- **VERIFIED (S1, "TIFF Tags" table).** Photoshop reads only the first IFD and writes one IFD per file.
  - SamplesPerPixel: reads and writes 1 to 24.
  - PhotometricInterpretation: reads 0,1,2,3,5,8,9; writes 0 (1-bit), 1 (8-bit), 2, 3, 5, 8.
  - Compression: reads 1, 2, 5, 7, 8, 32773; writes 1 (none), 5 (LZW), 7 (JPEG), 8 (ZIP).
  - PlanarConfiguration: reads 1 or 2; writes 1.
  - BitsPerSample: writes 1, 8, 16.
  - Predictor: reads and writes 1 or 2.
  - RowsPerStrip: a single strip if uncompressed, multiple strips if compressed.
  - ImageWidth/Length: 1 to 30000 in this table. **UNVERIFIED** whether this is still current; the spec page is old (CS-era).
  - InkSet (332): read as 1; **Photoshop does not write it** ("No").
- **VERIFIED (S1).** ExtraSamples (338): "Ignored (except for count). Photoshop 5.5 and earlier writes 0. Photoshop 6.0 and later writes 0 or 1 based on the spec."
  - Consequence (**HYPOTHESIS**): Photoshop uses the count of extra samples, not their values, plus the image resources (below) to decide which extra sample is transparency, alpha or spot.
- **VERIFIED (S3, TIFF 6.0 p.31).** ExtraSamples values:
  - 0 = Unspecified data
  - 1 = Associated alpha (premultiplied)
  - 2 = Unassociated alpha

  SamplesPerPixel = colour samples + number of ExtraSamples entries.
- **VERIFIED (S3).** InkSet (332): 1 = CMYK, 2 = not CMYK.
  - InkNames (333) are NUL-separated ASCII and "should not exist when InkSet=1".
  - NumberOfInks (334) is "Usually equal to SamplesPerPixel, unless there are extra samples."
  - For CMYK, 0 = 0% ink and 255 = 100% ink.
  - Photoshop does not write InkSet (S1), so it does **not** use InkNames to name spot channels. Names come from tag 34377 resources.
- **ANECDOTAL** (third-party reverse engineering against Photoshop 27.11 on macOS; PR not necessarily merged). https://github.com/storytold/photocraft/pull/7415:
  - Flat RGB 8-bit with 3 extra (spot/alpha) channels: SPP = 6, ExtraSamples = [0,0,0].
  - With "Save Transparency": SPP = 7, ExtraSamples = [1,0,0,0], i.e. transparency first, written as associated alpha.
  - CMYK 8-bit + 3 channels: SPP = 7, [0,0,0].
  - A CMYK Photoshop 26.4 file with one spot is reported as `ExtraSamples=(0)`, 5 samples (https://github.com/storytold/photocraft/pull/8163, https://github.com/storytold/photocraft/issues/8122).

### 1.2 Tag 34377 (Photoshop image resources) and tag 37724

- **VERIFIED (S1).** Tag 34377 = "Photoshop image resources", with the same 8BIM block format as the PSD Image Resources section.
  - Block layout: `'8BIM'` (4) + resource ID (2) + Pascal name padded to even length (minimum 2 bytes `00 00`) + data size (4) + data, padded to even.
- **VERIFIED (S1, S2).** Tag 37724 ImageSourceData begins with NUL-terminated "Adobe Photoshop Document Data Block" (PSB: "...Data V0002"). It is followed by `8BIM` + type (`Layr`, `LMsk`, `Patt`, `Anno`) + length blocks.
  - It holds **layers only**. It is not required to represent channels in a flat TIFF.
  - **HYPOTHESIS:** a RIP reading the flat composite ignores it, so we should not write it.

Relevant resource IDs (S1, VERIFIED unless noted):

| ID | Hex | Meaning (S1 wording) |
|---|---|---|
| 1006 | 0x03EE | "Names of the alpha channels as a series of Pascal strings." |
| 1007 | 0x03EF | "(Obsolete) See ID 1077 DisplayInfo structure." |
| 1045 | 0x0415 | (PS 5.0) "Unicode Alpha Names. Unicode string". A PSD Unicode string is a 4-byte count of UTF-16 code units + UTF-16BE. |
| 1053 | 0x041D | (PS 6.0) "Alpha Identifiers. 4 bytes of length, followed by 4 bytes each for every alpha identifier." |
| 1077 | 0x0435 | (CS3) "DisplayInfo structure to support floating point colors... See Appendix A in Photoshop API Guide.pdf" |
| 1067 | 0x042B | Alternate Spot Colors: "not read or used by Photoshop". Ignore it. |
| 1057 | 0x0421 | Version Info (hasRealMergedData, writer/reader names). Probably irrelevant for TIFF (UNVERIFIED). |

- **ANECDOTAL.** "Photoshop writes 1053 in every PSD in the corpus that has an extra channel; numbers alpha and spot channels 3, 4, 5" (PR #7415). That observation covers PSD; TIFF is UNVERIFIED.
- **ANECDOTAL.** Photoshop listed an extra sample as "Transparency" instead of a spot until 1006/1045 were rebuilt with the channel name and 1077 had "one record of kind 2 (spot, ink colour, 100% opacity)" (PR #8163 comments). This shows the **resources, not ExtraSamples, decide channel kind/name**, consistent with S1's "ExtraSamples ignored except count".

### 1.3 DisplayInfo byte layout

**1007 (old).** VERIFIED from GIMP loader S6/S7. 14 bytes per channel, big-endian:

| Bytes | Field |
|---|---|
| 0–1 | int16 colorSpace |
| 2–9 | uint16 color[4] |
| 10–11 | int16 opacity (0–100) |
| 12 | uint8 kind (0 = Selected, 1 = Protected) |
| 13 | uint8 padding |

**1077 (CS3+).** VERIFIED by three independent readers: GIMP `load_resource_1077` (S6), GIMP `psd.h` (S7) and ExifTool `ProcessChannelOptions` (S5).

```
offset 0  uint32  version = 1        (GIMP: "seems to be a version number that is always one")
then N records of 13 bytes each (no padding byte):
  +0   int16   colorSpace            0=RGB 1=HSB 2=CMYK 7=Lab 8=Gray (+3 Pantone,4 Focoltone,5 Trumatch,6 Toyo,10 HKS)
  +2   uint16  color[4]              per S1 "Color structure" (unused comps = 0)
  +10  int16   opacity               0..100 (= Photoshop "Solidity" for spot, "Opacity" for alpha)
  +12  uint8   mode/kind             0 = alpha "Selected areas", 1 = alpha "Masked areas"/inverted, 2 = SPOT
```

- Kind values: GIMP S7 comment "Alpha = 0, Inverted alpha = 1, Spot = 2"; ExifTool S5 "0 Selected Areas, 1 Masked Areas, 2 Spot Color".
- ExifTool reads the opacity as a single byte at offset 11, i.e. the low byte of the int16. That is consistent with the table.
- Resource length = 4 + 13·N, padded to even.
- **HYPOTHESIS:** N counts only the extra channels (alpha/spot), and possibly includes the transparency channel when Save Transparency is used. GIMP's writer (S8) writes a record for "Transparency" first when the composite has alpha, kind 1.

**Colour data.** VERIFIED (S1 "Color structure") for the encodings below.
- Spot ink colour is stored in whatever colour space Photoshop chose (often CMYK or Lab; library colours may be custom IDs 3–6, 10 whose "internal data is not public").
  - CMYK: 0 = 100% ink.
  - Lab: L 0..10000, a/b −12800..12700.
- **UNVERIFIED** which colour space Photoshop writes for a user-picked white spot. Read it from a reference file.

**What GIMP writes (VERIFIED, S8).** For each extra channel GIMP writes 1006 (with a Pascal name per channel) and 1077 (version 1; records with colorSpace = RGB, opacity, **mode = 1**). It writes them only when the image is not CMYK.
- So GIMP marks channels as alpha, **not spot (2)**.
- GIMP's "Photoshop TIFF" export (S9) puts these into TIFFTAG_PHOTOSHOP (34377) and writes extra channels with EXTRASAMPLE_UNSPECIFIED (0).
- This is the closest open-source reference writer. The one change we need is kind = 2.

### 1.4 Polarity of spot data

- **Not documented by Adobe in anything I found.** UNVERIFIED in primary sources.
- **ANECDOTAL** (PR #7415, probe of Photoshop 27.11 TIFFs): "Photoshop stores spot ink as 0 = solid and alpha as 255 = selected."
  - 8-bit probes 0 / 191 / 64 / 255 correspond to 100 / 25 / 75 / 0% ink.
  - That is, value = 255·(1 − ink); white W1 coverage is stored **inverted**, 255 = no ink.
- **ANECDOTAL** (PR #8163): "a spot plate is stored inverted in PSD (maximum = no ink)" and "TIFF reuses these planes without a second flip".
  - That suggests PSD and TIFF share the same polarity: 0 = full ink.
  - A commenter in the same PR states the opposite convention for PhotoCraft's internal storage. The thread is internally inconsistent; treat it as a lead, not a fact.
- **Contrast:** colour CMYK samples in TIFF are 255 = 100% ink (S3), so the spot extra sample does **not** follow the TIFF CMYK convention.
- **Must be confirmed** by diffing a Photoshop-saved reference (§7).

---

## 2. Photoshop TIFF save behaviour

- **ANECDOTAL.** Spot channels in RGB TIFF: the PR #7415 corpus shows RGB, CMYK, Gray and Lab TIFFs each carrying extra unspecified samples for spot and alpha channels.
  - The user's own production workflow (RGB doc + W1 → TIFF → Maintop works) is itself evidence that RGB works with Maintop. **UNVERIFIED** whether the shop's docs are RGB or CMYK; check.
- **ANECDOTAL** (dtflinko guide, Nonstop Printing KB per search). The TIFF dialog must have **"Spot Colors"** ticked or spot channels are not saved. Guides also tick "Layers" and "Save Transparency".
  - https://www.dtflinko.com/technical-services/photoshop-image-editing-guide/
  - https://help.nonstopprinting.com/portal/en/kb/articles/white-ink-file-setup-in-photoshop
  - **HYPOTHESIS:** "Layers" only adds tag 37724 and is irrelevant to a RIP that reads the composite. Test this (§7).
- **Compression.** VERIFIED (S1): Photoshop writes none, LZW, JPEG and ZIP for TIFF. S2 documents ZIP = Compression 8 with zlib, and Predictor 2 works with LZW and Deflate. Which ones *Maintop* reads is **UNVERIFIED** (§4).
- **4 GB limit.** VERIFIED-ish: an Adobe help page (via search snippet; the page returned 403 to the fetcher) says TIFF "saves documents up to 4GB".
  - Source: https://helpx.adobe.com/photoshop/desktop/save-and-export/export-files-to-different-formats/image-file-formats-supported-in-photoshop.html
  - **ANECDOTAL:** Photoshop does **not write BigTIFF**; it can read it. BigTIFF has been a long-standing feature request.
    - https://community.adobe.com/t5/photoshop-ecosystem-ideas/p-support-for-bigtiff-file-format/idc-p/13619439
    - https://community.adobe.com/t5/photoshop-ecosystem-discussions/when-will-photoshop-update-it-antiquated-tiff-file-size-limits/td-p/11082967
- **PSB.** VERIFIED (S1): "supports documents up to 300,000 pixels in any dimension". PSD is limited to 30,000 px and 1–56 channels.
- **Adobe's own "export spot channels" guidance** names DCS 2.0 and Photoshop PDF ("retain spot channels"), not TIFF (ANECDOTAL via search summary of Adobe help/community). TIFF-with-spot is industry practice: "Most or all RIPs... recognize... TIFFs with spot channels" (ANECDOTAL).
  - https://community.adobe.com/t5/photoshop-ecosystem-discussions/saving-files-with-spot-color-channels/m-p/12880822

---

## 3. Libraries that can write extra samples + arbitrary tag 34377

### tifffile — BSD-3-Clause (S10)

**VERIFIED:**
- `imwrite(..., photometric='rgb'|'separated', extrasamples=[...], extratags=[(code, dtype, count, value, writeonce)])`.
- `extrasamples` accepts UNSPECIFIED/ASSOCALPHA/UNASSALPHA per sample, so `[0]` or `[1,0]` matches Photoshop.
- `extratags` are dropped only if in `TAG_FILTERED`, which lists structural tags (256–339 subset, 400, 32997/8). **34377 is not filtered.**
- Supports BigTIFF (`bigtiff=True`). LZW, Deflate and others need `imagecodecs`.

**VERIFIED locally** (`research/poc_w1.py`, tifffile 2026.10.15 + imagecodecs 2026.10.10): wrote RGB + 1 extra sample, ExtraSamples=(0,), 34377 = 68-byte blob (1006 + 1045 + 1077 kind=2), with none, LZW and Deflate compression. All read back byte-exact. Not yet validated in Photoshop or Maintop.

### libtiff (C) — permissive libtiff license (https://gitlab.com/libtiff/libtiff/-/raw/master/LICENSE.md)

- `TIFFSetField(tif, TIFFTAG_PHOTOSHOP, len, data)` and `TIFFTAG_EXTRASAMPLES` are used exactly this way by libvips (S11), ImageMagick (S13) and GIMP (S9). VERIFIED via those call sites.

### libvips / pyvips — libvips LGPL-2.1, pyvips MIT

- **VERIFIED (S11).** On load, tag 34377 → blob metadata `"photoshop-data"` (`VIPS_META_PHOTOSHOP_NAME`). On tiffsave, the blob is written back to TIFFTAG_PHOTOSHOP.
  - So pyvips can set it: `im.set_type(pyvips.GValue.blob_type, "photoshop-data", bytes)`.
- **VERIFIED (S11).** All bands beyond the colour bands are written as **EXTRASAMPLE_UNASSALPHA (2)**, or ASSOCALPHA for the first band if premultiplying. **Unspecified (0) is not available.**
  - Photoshop ignores the values (S1), so this may still work. UNVERIFIED for Maintop, which might treat 2 as transparency.
  - MAX_ALPHA = 64.

### Pillow — MIT-CMU/HPND

- **VERIFIED (S12).** Write modes are fixed (`SAVE_INFO`); maximum 4 samples.
  - Mode `"RGBX"` writes RGB + 1 extra sample with ExtraSamples = 0, which happens to equal RGB + W1 without transparency.
  - CMYK + spot (5 samples) and RGB + alpha + spot (5 samples) are impossible.
- Tag 34377 is preserved from a source TIFF and can be passed via `tiffinfo`. **UNVERIFIED** for compressed (libtiff) writes.
- Not recommended.

### ImageMagick 7 — ImageMagick License (Apache-2.0-style)

- **VERIFIED (S13).** Reads 34377 as profile `"8bim"` and writes the `8bim` profile back to TIFFTAG_PHOTOSHOP.
- Meta channels are written as extra samples; ExtraSamples[0] is UNASSALPHA if alpha, else UNSPECIFIED (overridable with `-define tiff:alpha=...`). Other entries are 0.
- Workable from the CLI, but control is coarser than tifffile.

### GIMP 3.x (master) — GPL-3

- **VERIFIED (S9).** Has a "Photoshop TIFF" export mode writing 34377 (via `file-psd-export-metadata`) and 37724. Extra channels are written as ExtraSamples 0, but 1077 kind = 1, not spot.
- Useful as a reference or second opinion, not as a dependency.

**Recommendation (HYPOTHESIS):** tifffile + hand-built 8BIM blob (~60 lines of Python) is the shortest path with full control and a BSD license.

---

## 4. Maintop / HosonSoft PrintExp

- **Product split.**
  - **Maintop** is a third-party Windows RIP (Shanghai), sold with a USB dongle; v6.1 is the commonly sold version. Sources:
    - https://www.subli-star.com/dtf-printer/rip-software/maintop-rip-software/ (VERIFIED vendor/dealer page: lists only 6.1, "may upgrade without prior notification")
    - Epson RIP list (search snippet): https://bizijdevelopers.ebz.epson.net/rip/f9300_86/
  - **PrintExp** is HosonSoft's printer control and alignment software for Hoson mainboards: head-space and bidirectional calibration, white/colour head alignment, printing jobs.
    - https://printexp.co.za/ (VERIFIED dealer: "printer control and alignment software, designed for DTF and UVDTF printers"; versions V5.7.6.5.86 (2023-11-06), V5.7.9.4.94 Lite (2024-08-19), V5.8.1.1.119 Unicode (2025-10-20))
    - https://www.inkdropprinterservices.com/post/printer-alignment-in-printexp (ANECDOTAL)
    - https://www.textek.cn/support/download/PrintExp/ (V5.7.6.0.34)
  - **HYPOTHESIS / UNVERIFIED:** Maintop rasterises the TIFF and sends output to PrintExp or the Hoson driver. PrintExp does not interpret Photoshop spot channels itself. I found no document describing the hand-off format.
- **Import formats.** VERIFIED dealer FAQ (subli-star): Maintop prints "JPG, TIFF, EPS, PS, and PDF". PNG is **not** listed. UNVERIFIED whether newer Maintop builds accept PNG.
- **Channel naming.**
  - **ANECDOTAL (strong, consistent across sources):** white spot channel named **"W1"** (W2…W4 for extra white passes), solidity 100%.
    - dtflinko guide: "Channel names are case-sensitive… 'W' is correct. 'w' will not be recognized". Its Maintop row says "Capital letters must be used, otherwise it will not work."
    - **Signs101 thread (Mar 2025):** user's white wouldn't print; "Upper case W in W1 is my answer." https://www.signs101.com/threads/will-not-print-my-white-channels.179617/
    - Maell (vendor of a spot-builder tool): "W1 for MainTop". https://maell.pl/en/blog/affinity-maintop-rip-without-pain-spot-channel-builder-from-layer/
    - Hanrun guide: the recognised name "will vary depending on the software version and the printer board". https://www.hanrunpaper.com/news/Printing-Guide-Color-Processing-in-DTF-Printing.html
  - **⚠ The brief says operators use "W1" or "w1".** Evidence says lowercase may fail. Maybe the shop's Maintop build or config is case-insensitive or maps a custom name. Verify on the shop's own installation.
  - Dealer: v6.1 supports "customized spot-color ink output mode, any channel can be set as a spot-color ink output channel" (subli-star). So name mapping may be configurable. UNVERIFIED.
- **Red preview.** ANECDOTAL (search summary of asktech.support): the image shows solid red in Maintop if the W1 channel was active or selected when saving. The red is a preview only; keep the composite selected before saving.
  - https://www.asktech.support/printers/rpuw2-having-issues-adding-spot-color-base-dtf.html
  - **HYPOTHESIS:** related to the spot's display colour (1077 colour data) or channel order.
- **Auto white from PNG/TIFF alpha in Maintop DTF.** **Not found** in any document. UNVERIFIED.
- **TIFF compression support, max image size, Maintop 7.x DTF.** **Not found.** UNVERIFIED. No official Maintop manual was found online. Ask the dealer for the PDF manual; free, no account.

## 5. SAi Flexi (FlexiPRINT DTF)

- **ANECDOTAL (dealer KB, step-by-step).** FlexiPRINT can generate white from PNG alpha:
  - Job Properties → Printer Options → White ink options = Substrate.
  - Transparency tab → Channel = Spot_White, White option = "Use transparency mask", tick "Use alpha channel data for white".
  - Check the result in Output Channel Preview.
  - https://help.amayauk.com/using-transparent-png-files-with-flexi-print
- Reseller copy: "transparent mask options handle white underflood for PNG and TIFF" (https://dtgpro.com/cicproduct/dtfpro-flexx-22).
- **No SAi document naming a "choke" option was found.** UNVERIFIED.
- One forum report of Flexi not picking up white from a PNG (no fix): https://www.signs101.com/threads/flexi-not-picking-up-white-on-png-files.171074

## 6. DTF prepress practice: choke, semi-transparency, halftone

- **CADlink Digital Factory (now Fiery), vendor page.** VERIFIED via search snippet; the page returned 403/redirect to fetch. URL: https://www.cadlink.com/?p=15468 → fiery.com.
  - Choke is set per job under Color Adjust → Underbase, or as a print-mode default (Processing options).
  - Recommended 2–3 px on colour substrates, up to 5 px on black. Above 5 px a stroke may appear; check head alignment instead.
  - A Queue Wizard "Set White Choke" prints test variations.
- **Caldera.** VERIFIED via search snippet (403 to fetch).
  - White can be added in the RIP as underlay (where there is colour), mask (where there is none) or flood.
  - "Smart Choke" removes white under areas with no colour to prevent halos.
  - https://helpdesk.caldera.com/hc/en-us/articles/15207936811921-How-to-create-a-white-underlay
  - https://helpdesk.caldera.com/hc/en-us/articles/29224655665553--Choke-Settings-and-Color-Management-in-DTF-Printing
- **HP (Onyx/Caldera naming).** Spot name for white differs per RIP: Onyx "Spot1", Caldera "White". Layer order does not set ink order; the RIP does. VERIFIED-ish via search snippet. https://lkc.hp.com/blog/hp-latex-white-ink-workflow-designing-adobe-photoshop
- **Photoshop-side choke.** ANECDOTAL (dtflinko): contract the white selection by 1–3 px; UV 2–3 px.
- **Semi-transparent pixels.** ANECDOTAL (print-shop blogs): RIPs put white under any partially transparent pixel, which produces haze or halos at soft edges and drop shadows.
  - Thresholds quoted vary (">0%" vs "20%"). The usual fix is to halftone soft edges or gradients into solid dots, or to use hard edges.
  - https://printedmint.com/blog/drop-shipping-business-tips-5/mastering-halftones-simulating-transparency-in-dtf-t-shirt-printing-985
  - https://dtfdallas.com/blogs/news/what-is-a-dtf-halftone
- **Not found:** NeoStampa, AcroRIP and Kothari docs on these specific points.
- **Conclusion:** choke, threshold and halftone are RIP-specific settings. With a pre-built W1, *our program* owns these decisions because Maintop then prints W1 as given. **HYPOTHESIS:** Maintop prints the W1 values as density, with no choke of its own.

---

## 7. Validation experiment

**Goal:** prove a Python W1 TIFF is (a) structurally equivalent to a Photoshop TIFF and (b) printed identically by Maintop.

### Step A: create references in Photoshop (operator, ~30 min)

1. Make a synthetic 1000×1000 px, 300 ppi test chart.
   - RGB art: solid squares, an anti-aliased circle, a soft drop shadow, text.
   - W1 spot: solidity 100%, named "W1".
   - Inside W1, put patches of known ink: 100, 75, 50, 25, 0%.
2. Save these variants:

   | Ref | Mode | Compression | Transparency | Layers |
   |---|---|---|---|---|
   | R1 | RGB/8 | none | flat, no transparency | — |
   | R2 | RGB/8 | LZW | — | — |
   | R3 | RGB/8 | ZIP | — | — |
   | R4 | RGB/8 | LZW | Save Transparency ON | — |
   | R5 | RGB/8 | LZW | — | Layers ON (adds 37724) |
   | R6 | CMYK/8 | LZW | — | — |
   | R7 | RGB/16 | LZW | — | — |
   | R8 | RGB/8 | LZW | — | channel named "w1" (lowercase) |
   | R9 | RGB/8 | LZW | — | W1 solidity 0% or different ink colour (shows what 1077 encodes) |

### Step B: structural diff (automated)

- **Tags:** dump all IFD tags with tifffile, `tiffinfo` and `exiftool -v3 -u`. Diff:
  - SPP, BitsPerSample, Photometric, ExtraSamples, PlanarConfig
  - Compression, Predictor, RowsPerStrip
  - X/YResolution and ResolutionUnit
  - ICC (34675), XMP (700), 34377, 37724
- **34377:** parse 8BIM blocks and list ID, name and length.
  - Hex-diff 1006, 1045, 1053 and 1077 between R1/R8/R9 and ours.
  - Pin down: per-name Pascal padding in 1006; trailing NUL in 1045; 1077 record count, colorSpace and colour values, opacity, kind (expect 2); whether 1053 is present.
  - Note which other resources Photoshop always writes (1005 ResolutionInfo, 1039 ICC flags, 1057 VersionInfo, etc.).
- **Samples:** read the W1 plane and check polarity on the 100/75/50/25/0% patches (expect 0/64/128/191/255 if inverted).
  - Check the RGB composite under fully covered areas.
  - Check R4's transparency sample (associated or premultiplied vs unassociated).

### Step C: generate Python candidates

- Build P1–P7 mirroring R1–R7 with tifffile, using the same pixel data loaded from R1.
- Ablations:
  - (a) no 34377
  - (b) 1006 only
  - (c) 1006 + 1045
  - (d) + 1077 kind 2
  - (e) + 1053
  - (f) ExtraSamples 2 instead of 0 (the libvips behaviour)
  - (g) inverted vs non-inverted W1
  - (h) planar vs contig
  - (i) BigTIFF
- Acceptance 1: Photoshop opens each P-file and shows a **Spot** channel named W1 with the right solidity and colour. A Photoshop "Save As" round-trip should reproduce our resources.

### Step D: RIP test (Maintop on the shop PC)

- Import Rx and Px pairs. Record:
  - Whether import succeeds per compression type.
  - Whether W1 is recognised; "w1" (R8) recognised or not.
  - Red-preview behaviour.
  - Output channel preview / white layer on screen.
- Print the pairs on film. Compare white density on the 25–100% patches, edge registration and halo.
- Acceptance 2: Px is indistinguishable from Rx (visual and densitometer if available).
- If Maintop can export a PRN or print file, hash-compare Rx vs Px output with the same settings. Identical PRN = strongest proof. Whether that export is possible is UNVERIFIED.
- Log Maintop and PrintExp version numbers (Help → About) for the record.

### Minimal test matrix

| Factor | Levels |
|---|---|
| Colour mode | RGB, CMYK |
| Bit depth | 8, 16 |
| Compression | none, LZW, ZIP |
| Transparency | off, on |
| Resource set | full Photoshop set, 1006-only, none |
| Polarity | inverted, normal |
| Name case | W1, w1 |

- Run the full set structurally (B and C).
- Run only R1/P1, R2/P2, R4/P4, R6/P6, R8 and the polarity and resource ablations on the RIP (D), to save film.

---

## Open questions (all UNVERIFIED)

1. Exact Photoshop TIFF resource set and 1006 padding.
2. Spot polarity in TIFF (anecdotally 0 = full ink).
3. Maintop: case sensitivity on the shop build; compression support; size limits; whether it reads 1077 kind at all or only the 1006/1045 name; behaviour with ExtraSamples = 2.
4. Maintop version installed (6.1 vs newer); PNG support; auto-white-from-alpha.
