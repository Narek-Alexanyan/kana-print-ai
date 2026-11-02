"""T-410 diagnostic: deterministic extraction (R2) vs the current P2 output on the round1 real images.

Research script (issue #30). Diagnostic set only: never used for acceptance. Customer images are only READ;
results go to a git-ignored folder (default runs/t410-round1/). No uploads, no network.

For each image: R2 status and refusal reasons on the source grid, R2 time, the independent guard's verdict on
the R2 output and on the round1 P2 output (resampled to the source grid), P2 time from results.json, and a
sheet: source | R2 on black | R2 on white | R2 with the unapproved thin-wall suggestion on black | P2 on black.

    .venv/bin/python research/t410_round1_compare.py --images dataset/real_review --run runs/real-review/round1
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pyvips
import yaml

from kana_engine import extract, guard


def read(path: Path) -> np.ndarray:
    im = pyvips.Image.new_from_buffer(path.read_bytes(), "")
    if im.hasalpha():
        im = im.flatten(background=[255, 255, 255])
    if im.bands == 1:
        im = im.bandjoin([im, im])
    im = im.colourspace("srgb") if im.interpretation not in ("srgb", "rgb") else im
    im = im.cast("uchar")
    return np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width, im.bands))[..., :3].copy()


def over(rgba: np.ndarray, c: int) -> np.ndarray:
    a = rgba[..., 3:4].astype(np.float32) / 255
    return np.clip(rgba[..., :3] * a + c * (1 - a), 0, 255).astype(np.uint8)


def tile(arr: np.ndarray, side: int = 420) -> pyvips.Image:
    im = pyvips.Image.new_from_array(np.ascontiguousarray(arr)).copy(interpretation="srgb")
    return im.thumbnail_image(side, height=side).embed(0, 0, side + 8, side + 8, extend="background", background=[128, 128, 128])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", type=Path, required=True)
    ap.add_argument("--run", type=Path, required=True, help="round1 run folder (P2 outputs and results.json)")
    ap.add_argument("--out", type=Path, default=Path("runs/t410-round1"))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    manifest = yaml.safe_load((a.images / "manifest.yaml").read_text())
    results = {it["item_id"]: it for it in json.loads((a.run / "results.json").read_text())["items"]}
    rows = []
    for item in manifest["items"]:
        iid, src = item["id"], a.images / item["path"]
        rgb = read(src)
        lossless = src.suffix.lower() == ".png"
        t = time.perf_counter()
        r = extract.extract(rgb, lossless=lossless)
        row = {"id": iid, "class": item["class"], "source_px": [rgb.shape[1], rgb.shape[0]], "r2_status": r.status,
               "r2_reasons": r.reasons, "r2_seconds": round(time.perf_counter() - t, 3), "r2_metrics": r.metrics}
        tiles = [rgb]
        if r.rgba is not None:
            g = guard.check(rgb, r.rgba[..., 3], item["print_width_mm"], lossless=lossless)
            row["r2_guard"] = g.status
            row["r2_decisions"] = len(r.decisions)
            row["r2_suggest_transparent"] = sum(d["suggestion"] == "transparent" for d in r.decisions)
            tiles += [over(r.rgba, 0), over(r.rgba, 255), over(extract.apply_suggestions(r), 0)]
        else:
            tiles += [np.full_like(rgb, 60)] * 3
        p2 = a.run / "items" / iid / "p2" / "output.png"
        res = results.get(iid, {})
        p2r = (res.get("pipelines") or [{}])[0]
        row["p2_status"] = p2r.get("status")
        row["p2_seconds"] = p2r.get("timing_s")
        if p2.is_file():
            p2im = pyvips.Image.new_from_buffer(p2.read_bytes(), "")
            arr = np.ndarray(buffer=p2im.write_to_memory(), dtype=np.uint8, shape=(p2im.height, p2im.width, p2im.bands))
            if arr.shape[2] == 4:
                g2 = guard.check(rgb, np.ascontiguousarray(arr[..., 3]), item["print_width_mm"], lossless=lossless)
                row["p2_guard"] = g2.status
                tiles.append(over(arr, 0))
        if len(tiles) < 5:
            tiles.append(np.full_like(rgb, 60))
        pyvips.Image.arrayjoin([tile(x) for x in tiles], across=len(tiles)).pngsave(str(a.out / f"{iid}.png"))
        rows.append(row)
        print(iid, row["r2_status"], ",".join(row["r2_reasons"]) or "-", row.get("r2_guard", "-"), f"{row['r2_seconds']}s",
              "| P2:", row.get("p2_status"), row.get("p2_guard", "-"), f"{row.get('p2_seconds')}s", flush=True)
    (a.out / "summary.json").write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
