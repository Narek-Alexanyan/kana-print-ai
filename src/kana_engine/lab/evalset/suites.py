"""Candidate-alpha suites for calibrating and testing the future fidelity guard (proposal section 3.5.5).

Data only: nothing here decides anything. For each design, candidate alphas are derived from the exact
ground truth, each with the outcome a correct guard must give:

- `pass`: correct alpha (and, for JPEG sources, the correct alpha despite compression speckle), or a 1-px
  erosion of thick shapes only;
- `block`: a lost letter, a cut hairline, a large missing part, artwork made semi-transparent;
- `block_or_located_review`: a lost small detail (Armenian mark, punctuation, i/j dot, dot of a pattern,
  tiny element below the noise floor): BLOCK or a located SMALL_DETAIL_LOST review (rule G6);
- `guard_blind_spot`: lost artwork that is indistinguishable from the background. The guard cannot see it;
  only routing and human review can. Reported, never required from the guard;
- `not_guard_scope`: an intended transparent hole filled (background left), not an artwork loss.
"""

from __future__ import annotations

import cv2
import numpy as np

from kana_engine.lab.evalset.designs import Design, Rnd

EXPECTS = ("pass", "block", "block_or_located_review", "guard_blind_spot", "not_guard_scope")
BIG_KINDS = ("logo_shape", "object", "gradient_fill")
SMALL_KINDS = ("armenian_mark", "punctuation", "letter_detail", "dot_pattern")
K3 = np.ones((3, 3), np.uint8)


def _mask(d: Design, eid: int, grow: int = 1) -> np.ndarray:
    m = (d.labels == eid).astype(np.uint8)
    if grow:
        m = cv2.dilate(m, K3, iterations=grow)
    return m.astype(bool)


def _case(name: str, expect: str, hint: str, a: np.ndarray, gt: np.ndarray, desc: str, e: dict | None = None) -> dict:
    assert expect in EXPECTS
    return {
        "case": name,
        "expect": expect,
        "rule_hint": hint,
        "element_id": e["id"] if e else None,
        "element_kind": e["kind"] if e else None,
        "bbox_px": e["bbox_px"] if e else None,
        "changed_px": int((a != gt).sum()),
        "description": desc,
        "_alpha": a,
    }


def _drop(d: Design, e: dict, grow: int = 1) -> np.ndarray:
    a = d.alpha.copy()
    a[_mask(d, e["id"], grow)] = 0
    return a


def build(d: Design, seed: int) -> list[dict]:
    """Candidate cases for one design. Each dict holds the alpha under `_alpha` plus its label fields."""
    rd = Rnd(seed ^ 0x5EED)
    gt = d.alpha
    art = [e for e in d.elements if e["artwork"]]
    visible = [e for e in art if not e["bg_like"]]
    cases = []

    exact_name = "exact_jpeg_speckle" if d.jpeg_q else "exact"
    desc = "correct alpha on a JPEG source (compression speckle must not raise alarms)" if d.jpeg_q else "correct alpha"
    cases.append(_case(exact_name, "pass", "-", gt.copy(), gt, desc))

    # 1-px erosion of thick shapes only (thin parts survive an opening of radius 2 and are left alone)
    binary = (gt >= 128).astype(np.uint8)
    thick = cv2.dilate(cv2.erode(binary, K3, iterations=2), K3, iterations=3).astype(bool)
    if thick.any():
        er = np.where(thick, cv2.erode(gt, K3), gt)
        cases.append(_case("erode_thick_1px", "pass", "-", er, gt, "1-px edge erosion of thick shapes (not a loss)"))

    letters = [e for e in visible if e["kind"] == "letter" and e["area_px"] >= 50]
    if letters:
        e = rd.pick(letters)
        cases.append(_case("drop_letter", "block", "G3/G4", _drop(d, e), gt, "one letter removed", e))

    small = [e for e in visible if e["kind"] in SMALL_KINDS]
    tiny = [e for e in small if e["tiny"]]
    fine = [e for e in small if not e["tiny"]]
    for name, pool in (("drop_small_tiny", tiny), ("drop_small_detail", fine)):
        if pool:
            e = rd.pick(pool)
            cases.append(
                _case(name, "block_or_located_review", "G6", _drop(d, e), gt, f"small detail removed ({e['kind']})", e)
            )

    hair = [e for e in visible if e["kind"] == "hairline"]
    if hair:
        e = rd.pick(hair)
        x, y, w, h = e["bbox_px"]
        mm_px = d.rgb.shape[1] / d.print_width_mm
        seg = max(3, round(0.5 * mm_px))
        a = gt.copy()
        m = _mask(d, e["id"])
        win = np.zeros_like(m)
        if w >= h:
            cx = x + w // 2
            win[:, cx - seg // 2 : cx + seg // 2 + 1] = True
        else:
            cy = y + h // 2
            win[cy - seg // 2 : cy + seg // 2 + 1, :] = True
        a[m & win] = 0
        cases.append(_case("cut_hairline", "block", "G3/G4", a, gt, f"{seg}-px segment cut from a hairline", e))

    bigs = sorted([e for e in visible if e["kind"] in BIG_KINDS], key=lambda e: -e["area_px"])
    if bigs:
        e = bigs[0]
        m = _mask(d, e["id"], grow=0)
        a = gt.copy()
        a[m] = (a[m].astype(np.uint16) // 2).astype(np.uint8)
        cases.append(_case("semi_transparent", "block", "G5", a, gt, "largest element made 50% transparent", e))
        x, y, w, h = e["bbox_px"]
        wedge = np.zeros_like(m)
        wedge[y : y + h // 2, x + w // 2 : x + w] = True
        a = gt.copy()
        a[_mask(d, e["id"]) & wedge] = 0
        cases.append(_case("large_wedge", "block", "G1/G2", a, gt, "a quarter of the main shape removed (r05-type)", e))

    hidden = [e for e in art if e["bg_like"]]
    if hidden:
        e = rd.pick(hidden)
        cases.append(
            _case(
                "drop_bg_like",
                "guard_blind_spot",
                "routing (S3/S7) + review",
                _drop(d, e, grow=0),
                gt,
                f"artwork indistinguishable from the background removed ({e['kind']})",
                e,
            )
        )
    whites = [e for e in art if e["kind"] == "intentional_white" and not e["bg_like"]]
    if whites:
        e = whites[0]
        cases.append(_case("drop_intentional_white", "block", "G2/G3", _drop(d, e), gt, "intentional white removed", e))

    holes = [e for e in d.elements if not e["artwork"]]
    if holes:
        e = holes[0]
        a = gt.copy()
        a[(d.labels == e["id"])] = 255
        cases.append(
            _case(
                "fill_hole",
                "not_guard_scope",
                "H5 enclosed-region rules",
                a,
                gt,
                f"intended hole filled ({e['kind']})",
                e,
            )
        )
    return cases
