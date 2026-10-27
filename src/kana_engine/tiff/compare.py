"""Structural comparison of two inspection reports (ours vs a Photoshop reference)."""

from __future__ import annotations

# Tags that legitimately differ per file or that we deliberately do not write.
IGNORED_TAGS = {"273", "279", "256", "257", "278", "305", "306", "700", "34665", "37724"}
# Resources compared byte-for-byte when present in both; IDs inside 1053/1067 are per-document.
NAMING_RESOURCES = {1006, 1045, 1077}


def signature(rep: dict) -> dict:
    lay = rep["layout"]
    res = {r["id"]: r for r in rep["resources"]}
    ids = res.get(1053, {}).get("decoded") or []
    alt = res.get(1067, {}).get("decoded") or []
    return {
        "byteorder": lay["byteorder"],
        "bigtiff": lay["bigtiff"],
        "photometric": lay["photometric"],
        "samples_per_pixel": lay["samples_per_pixel"],
        "bits_per_sample": lay["bits_per_sample"],
        "extra_samples": lay["extra_samples"],
        "planar": lay["planar"],
        "compression": lay["compression"],
        "dpi": lay["dpi"],
        "channels": [(c["role"], c["name"], c.get("display_kind")) for c in rep["channels"]],
        "naming_resources": {i: res[i]["decoded"] for i in sorted(NAMING_RESOURCES) if i in res},
        "alpha_id_count": len(ids),
        "alt_spot_ids_match_alpha_ids": all(a["channel_id"] in ids for a in alt) if alt else None,
        "alt_spot_colors": [(a["color_space"], tuple(a["color"])) for a in alt],
        "icc": (rep["icc"] or {}).get("sha256"),
        "spot_polarity": [s["polarity"] for s in rep.get("pixels", {}).get("spots", [])],
        "tags_present": sorted(k for k in rep["tags"] if k not in IGNORED_TAGS),
    }


def compare(ours: dict, ref: dict) -> list[dict]:
    """Differences that could matter to a RIP. Empty list = structurally equivalent."""
    a, b = signature(ours), signature(ref)
    diffs = []
    for k in b:
        if a.get(k) != b[k]:
            diffs.append({"field": k, "ours": a.get(k), "reference": b[k]})
    extra_res = sorted({r["id"] for r in ours["resources"]} - {r["id"] for r in ref["resources"]})
    missing_res = sorted({r["id"] for r in ref["resources"]} - {r["id"] for r in ours["resources"]})
    if extra_res:
        diffs.append({"field": "resources_only_in_ours", "ours": extra_res, "reference": []})
    if missing_res:
        diffs.append(
            {
                "field": "resources_only_in_reference",
                "ours": [],
                "reference": missing_res,
                "severity": "info",
                "note": "non-naming Photoshop UI resources; RIP relevance unknown until the Maintop test",
            }
        )
    return diffs


def equivalent(diffs: list[dict]) -> bool:
    """True when only informational differences remain."""
    return all(d.get("severity") == "info" for d in diffs)
