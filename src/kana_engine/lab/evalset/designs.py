"""Synthetic evaluation designs with exact ground-truth alpha and per-element annotations.

Each recipe draws artwork layers on a known background. The source image is the exact composite of the
artwork over the background, so the ground-truth alpha is known for every pixel, including anti-aliased
edges, glows and shadows. Every artwork element (letters, Armenian marks, punctuation, dots, hairlines,
intentional white, black-on-black details) and every intended transparent hole is labelled, with
`bg_like` = its colour is within 24 levels of the background (the fidelity guard's blind spot).

Categories (proposal section 6.2): flat_logo, black_on_black, white_on_white, enclosed_holes, fine_text,
photo_complex, soft_edges, jpeg.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from kana_engine.lab.evalset import render as r

CATEGORIES = (
    "flat_logo",
    "black_on_black",
    "white_on_white",
    "enclosed_holes",
    "fine_text",
    "photo_complex",
    "soft_edges",
    "jpeg",
)
BG_LIKE_MAX = 24  # max-channel colour distance at or below which an element is indistinguishable from the bg
TINY_AREA_PX = 4  # guard noise-floor definitions (proposal section 3.5.2), recorded per element
TINY_MM = 0.2
FINE_MM = 0.5

BG_LIGHT = [(255, 255, 255), (252, 252, 250), (246, 244, 238)]
BG_COLOURED = [(250, 220, 60), (40, 90, 200), (226, 234, 240), (20, 120, 90)]
ART = [(220, 20, 30), (20, 40, 120), (232, 93, 4), (30, 140, 60), (120, 30, 140), (15, 15, 15), (250, 200, 0)]
WHITE = (255, 255, 255)


@dataclass(frozen=True)
class Vocab:
    armenian: tuple[str, ...]
    latin: tuple[str, ...]  # include i/j so dots appear
    marks: tuple[str, ...] = ("՛", "՜", "՞", "։", "՝")  # Armenian emphasis, exclamation, question, full stop, comma
    punct: tuple[str, ...] = (".", ",", ";", ":")


@dataclass
class Design:
    category: str
    recipe: str
    rgb: np.ndarray  # HxWx3 uint8 source (opaque)
    alpha: np.ndarray  # HxW uint8 exact ground-truth alpha
    labels: np.ndarray  # HxW uint16 element ids (0 = none)
    elements: list[dict]
    background: dict
    item_class: str
    flat_uniform_bg: bool  # label fixed before any run: counts toward the H10 "flat artwork" subset
    flat_reason: str
    print_width_mm: float
    jpeg_q: int | None = None
    notes: list[str] = field(default_factory=list)
    # exact layers for the bad-PNG sets (T-413): premultiplied artwork colour and the background image.
    # Not written to any file of the T-408 sets, so their locks are unaffected.
    premult: np.ndarray | None = None  # HxWx3 float64
    bg_image: np.ndarray | None = None  # HxWx3 float64


def _dist(c: tuple[int, int, int] | None, bg: tuple[int, int, int] | None) -> int | None:
    if c is None or bg is None:
        return None
    return int(max(abs(int(a) - int(b)) for a, b in zip(c, bg, strict=True)))


class Elements:
    """Registry of labelled elements; later elements overwrite earlier labels where they overlap."""

    def __init__(self, h: int, w: int, bg: tuple[int, int, int] | None):
        self.h, self.w, self.bg = h, w, bg
        self.labels = np.zeros((h, w), np.uint16)
        self.items: list[dict] = []

    def add(
        self,
        cov: np.ndarray,
        kind: str,
        colour: tuple[int, int, int] | None,
        *,
        artwork: bool = True,
        thr: float = 0.5,
        mask: np.ndarray | None = None,
    ) -> int:
        m = mask if mask is not None else cov >= thr
        if not m.any():
            m = cov > 0.02
            if not m.any():
                return 0
        eid = len(self.items) + 1
        self.labels[m] = eid
        ys, xs = np.nonzero(m)
        d = _dist(colour, self.bg)
        self.items.append(
            {
                "id": eid,
                "kind": kind,
                "artwork": artwork,
                "colour": list(colour) if colour is not None else None,
                "bbox_px": [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
                "area_px": int(m.sum()),
                "colour_distance_to_bg": d,
                "bg_like": bool(d is not None and d <= BG_LIKE_MAX),
            }
        )
        return eid

    def add_text(self, cov: np.ndarray, colour: tuple[int, int, int], body: str, detail: str) -> None:
        """One element per connected glyph part. Parts much smaller than the typical part (i/j dots,
        detached strokes) get the `detail` kind; all parts of a mark or punctuation piece use `body`."""
        m = (cov > 0.02).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
        if n <= 1:
            return
        areas = st[1:, cv2.CC_STAT_AREA]
        med = float(np.median(areas))
        for i in range(1, n):
            kind = detail if (body == "letter" and st[i, cv2.CC_STAT_AREA] < 0.25 * med) else body
            self.add(cov, kind, colour, mask=lab == i)


class Rnd:
    def __init__(self, seed: int):
        self.g = np.random.default_rng(seed)

    def pick(self, seq):
        return seq[int(self.g.integers(len(seq)))]

    def ri(self, lo: int, hi: int) -> int:
        return int(self.g.integers(lo, hi + 1))

    def uni(self, lo: float, hi: float) -> float:
        return float(self.g.uniform(lo, hi))

    def contrasting(self, bg: tuple[int, int, int]) -> tuple[int, int, int]:
        ok = [c for c in ART if _dist(c, bg) is not None and (_dist(c, bg) or 0) > 110]
        return self.pick(ok)


def _canvas(rd: Rnd) -> tuple[int, int, float]:
    return 2 * rd.ri(450, 700), 2 * rd.ri(450, 700), float(rd.pick([120, 200, 280]))


def _put_text(
    st: r.Stack,
    el: Elements,
    s: str,
    px: int,
    x: int,
    y: int,
    colour,
    body: str = "letter",
    detail: str = "letter_detail",
) -> tuple[int, int]:
    m = r.text(s, px)
    cov = r.place(st.h, st.w, m, x, y)
    st.over(cov, colour)
    el.add_text(cov, colour, body, detail)
    return m.shape[1], m.shape[0]


def _caption(st: r.Stack, el: Elements, rd: Rnd, v: Vocab, x: int, y: int, px: int, colour) -> None:
    """A small word followed by an Armenian mark and a Latin word with punctuation (separate pieces)."""
    w, _ = _put_text(st, el, rd.pick(v.armenian), px, x, y, colour)
    x += w + 2
    w, _ = _put_text(st, el, rd.pick(v.marks), px, x, y, colour, body="armenian_mark")
    x += w + px // 2
    w, _ = _put_text(st, el, rd.pick(v.latin), px, x, y, colour)
    x += w + 1
    _put_text(st, el, rd.pick(v.punct), px, x, y, colour, body="punctuation")


def _finish(st: r.Stack, el: Elements, bg, **kw) -> Design:
    rgb = st.compose(bg)
    background = {"kind": "uniform", "rgb": list(bg)} if np.asarray(bg).ndim == 1 else {"kind": "textured"}
    bg_image = np.broadcast_to(np.asarray(bg, np.float64), (st.h, st.w, 3)).copy()
    return Design(
        rgb=rgb,
        alpha=st.alpha8(),
        labels=el.labels,
        elements=el.items,
        background=background,
        premult=st.p.copy(),
        bg_image=bg_image,
        **kw,
    )


# ---------------------------------------------------------------------------------------------------------
# recipes


def flat_logo(rd: Rnd, v: Vocab) -> Design:
    w, h, pw = _canvas(rd)
    bg = rd.pick(BG_LIGHT + BG_COLOURED)
    st, el = r.Stack(h, w), Elements(h, w, bg)
    col = rd.contrasting(bg)
    s = min(w, h)
    cx, cy, rad = w / 2, h * 0.45, s * 0.34
    kind = rd.pick(["disc", "rounded", "star"])
    if kind == "disc":
        cov = r.disc(h, w, cx, cy, rad)
    elif kind == "rounded":
        cov = r.rounded_rect(h, w, cx - rad, cy - rad * 0.8, cx + rad, cy + rad * 0.8, rad * 0.2)
    else:
        cov = r.star(h, w, cx, cy, rad, rad * 0.55, rd.ri(5, 8), rd.uni(0, 1))
    st.over(cov, col)
    el.add(cov, "logo_shape", col)
    inner = WHITE if sum(col) < 450 else (20, 20, 20)
    px = int(s * 0.085)
    word = rd.pick(v.armenian)
    tw = r.text(word, px).shape[1]
    _put_text(st, el, word, px, int(cx - tw / 2), int(cy - px * 0.9), inner)
    lat = rd.pick(v.latin)
    lw = r.text(lat, px // 2).shape[1]
    _put_text(st, el, lat, px // 2, int(cx - lw / 2), int(cy + px * 0.4), inner)
    _caption(st, el, rd, v, int(w * 0.12), int(h * 0.86), rd.ri(12, 18), col)
    return _finish(
        st,
        el,
        bg,
        category="flat_logo",
        recipe=f"flat_logo/{kind}",
        item_class="C1",
        flat_uniform_bg=True,
        flat_reason="flat artwork on a uniform background",
        print_width_mm=pw,
    )


def black_on_black(rd: Rnd, v: Vocab) -> Design:
    w, h, pw = _canvas(rd)
    bg = rd.pick([(0, 0, 0), (5, 5, 5)])
    st, el = r.Stack(h, w), Elements(h, w, bg)
    g = rd.ri(45, 70)
    grey = (g, g, g)
    x0, y0, x1, y1 = w * 0.2, h * 0.25, w * 0.8, h * 0.75
    cov = r.rounded_rect(h, w, x0, y0, x1, y1, min(w, h) * 0.04)
    st.over(cov, grey)
    el.add(cov, "logo_shape", grey)
    stripe_w = rd.uni(3, 8)
    stripes = np.zeros((h, w))
    for i in range(6):  # intentional black stripes inside the shape: same colour as the background
        xs = x0 + (x1 - x0) * (i + 1) / 7
        c = r.line(h, w, (xs, y0 + 20), (xs + 30, y1 - 20), stripe_w)
        stripes = np.maximum(stripes, c)
        el.add(c, "black_detail", bg)
    st.over(stripes, bg)
    near_black = (22, 22, 22)
    _put_text(st, el, rd.pick(v.armenian), int(min(w, h) * 0.07), int(w * 0.25), int(h * 0.08), near_black)
    _caption(st, el, rd, v, int(x0 + 30), int(y1 - 60), rd.ri(12, 18), WHITE)
    ring = r.ring(h, w, w * 0.5, h * 0.5, min(w, h) * 0.1, min(w, h) * 0.1 - 3)
    st.over(ring, (35, 35, 35))
    el.add(ring, "near_black_line", (35, 35, 35))
    return _finish(
        st,
        el,
        bg,
        category="black_on_black",
        recipe="black_on_black",
        item_class="C2",
        flat_uniform_bg=False,
        flat_reason="artwork in or near the background colour (routing to manual expected)",
        print_width_mm=pw,
    )


def white_on_white(rd: Rnd, v: Vocab) -> Design:
    w, h, pw = _canvas(rd)
    bg = WHITE
    st, el = r.Stack(h, w), Elements(h, w, bg)
    col = rd.pick([c for c in ART if sum(c) < 450])
    cx, cy, rad = w * 0.5, h * 0.5, min(w, h) * 0.3
    cov = r.disc(h, w, cx, cy, rad)
    st.over(cov, col)
    el.add(cov, "logo_shape", col)
    px = int(min(w, h) * 0.08)
    word = rd.pick(v.armenian)
    tw = r.text(word, px).shape[1]
    _put_text(st, el, word, px, int(cx - tw / 2), int(cy - px / 2), WHITE, body="letter", detail="letter_detail")
    star = r.star(h, w, cx + rad * 0.95, cy - rad * 0.75, rad * 0.3, rad * 0.14, 5)  # crosses the disc edge
    st.over(star, WHITE)
    el.add(star, "white_touching_exterior", WHITE)
    light = (238, 238, 238)
    _caption(st, el, rd, v, int(w * 0.1), int(h * 0.88), rd.ri(14, 20), light)
    return _finish(
        st,
        el,
        bg,
        category="white_on_white",
        recipe="white_on_white",
        item_class="C1",
        flat_uniform_bg=False,
        flat_reason="background-coloured artwork touches the exterior (routing to manual expected)",
        print_width_mm=pw,
    )


def _counters(el: Elements, cov: np.ndarray) -> None:
    """Label enclosed counters of glyphs (intended transparent) as non-artwork holes."""
    ink = (cov >= 0.5).astype(np.uint8)
    n, lab = cv2.connectedComponents(1 - ink, connectivity=4)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])).tolist())
    for i in range(1, n):
        if i not in border:
            el.add(cov, "letter_counter", None, artwork=False, mask=lab == i)


def enclosed_holes(rd: Rnd, v: Vocab) -> Design:
    w, h, pw = _canvas(rd)
    bg = rd.pick(BG_LIGHT + BG_COLOURED[:2])
    st, el = r.Stack(h, w), Elements(h, w, bg)
    s = min(w, h)
    c1, c2, c3 = rd.contrasting(bg), rd.contrasting(bg), rd.contrasting(bg)
    ring = r.ring(h, w, w * 0.27, h * 0.3, s * 0.16, s * 0.09)
    st.over(ring, c1)
    el.add(ring, "logo_shape", c1)
    el.add(r.disc(h, w, w * 0.27, h * 0.3, s * 0.09), "transparent_hole", None, artwork=False)
    d = r.disc(h, w, w * 0.73, h * 0.3, s * 0.16)
    st.over(d, c2)
    el.add(d, "logo_shape", c2)
    fill = r.disc(h, w, w * 0.73, h * 0.3, s * 0.08)
    st.over(fill, WHITE)  # intentional white: opaque in the ground truth even when the background is white
    el.add(fill, "intentional_white", WHITE)
    sq = r.rect(h, w, w * 0.12, h * 0.55, w * 0.42, h * 0.9)
    st.over(sq, c3)
    el.add(sq, "logo_shape", c3)
    cut = r.star(h, w, w * 0.27, h * 0.725, s * 0.1, s * 0.045, 5, rd.uni(0, 1))
    st.cut(cut)
    el.add(cut, "transparent_hole", None, artwork=False)
    glyphs = rd.pick(["ՕԱ", "ՈՔ", "OQ", "ԹՓ"])
    px = int(s * 0.22)
    m = r.text(glyphs, px)
    gcov = r.place(h, w, m, int(w * 0.52), int(h * 0.58))
    st.over(gcov, c1)
    el.add_text(gcov, c1, "letter", "letter_detail")
    _counters(el, gcov)
    return _finish(
        st,
        el,
        bg,
        category="enclosed_holes",
        recipe=f"enclosed_holes/{glyphs}",
        item_class="C1",
        flat_uniform_bg=True,
        flat_reason="flat artwork on a uniform background (enclosed regions to decide)",
        print_width_mm=pw,
    )


def fine_text(rd: Rnd, v: Vocab) -> Design:
    w, h, pw = _canvas(rd)
    bg = rd.pick(BG_LIGHT + BG_COLOURED[2:3])
    st, el = r.Stack(h, w), Elements(h, w, bg)
    col = rd.pick([(15, 15, 15), (20, 40, 120), (220, 20, 30)])
    y = int(h * 0.06)
    for px in (9, 11, 13, 16, 20, 26):
        x = int(w * 0.05)
        for _ in range(5):
            if x > w * 0.8:
                break
            word = rd.pick(v.armenian if rd.ri(0, 1) else v.latin)
            tw, _ = _put_text(st, el, word, px, x, y, col)
            x += tw + 1
            if rd.ri(0, 1):
                tw, _ = _put_text(st, el, rd.pick(v.marks), px, x, y, col, body="armenian_mark")
            else:
                tw, _ = _put_text(st, el, rd.pick(v.punct), px, x, y, col, body="punctuation")
            x += tw + px // 2
        y += int(px * 2.2)
    y += 20
    for width in (0.5, 1.0, 1.5):  # hairlines
        c = r.line(h, w, (w * 0.06, y), (w * 0.9, y), width)
        st.over(c, col)
        el.add(c, "hairline", col, thr=0.1)
        y += 18
    c = r.line(h, w, (w * 0.06, y), (w * 0.6, y + 120), 1.0)
    st.over(c, col)
    el.add(c, "hairline", col, thr=0.1)
    y += 150
    dots = np.zeros((h, w))
    for i, rad in enumerate((0.6, 1.0, 1.5)):  # dotted patterns
        gap = 7 + 2 * i
        xf = w * 0.06
        while xf < w * 0.45:
            c = r.disc(h, w, xf, y, rad)
            dots = np.maximum(dots, c)
            el.add(c, "dot_pattern", col, thr=0.1)
            xf += gap
        y += 14
    st.over(dots, col)
    box = r.rect(h, w, w * 0.05, y + 10, w * 0.6, y + 70) - r.rect(h, w, w * 0.05 + 1, y + 11, w * 0.6 - 1, y + 69)
    box = np.clip(box, 0, 1)
    st.over(box, col)
    el.add(box, "hairline", col, thr=0.1)
    return _finish(
        st,
        el,
        bg,
        category="fine_text",
        recipe="fine_text",
        item_class="C3",
        flat_uniform_bg=True,
        flat_reason="flat artwork on a uniform background",
        print_width_mm=pw,
    )


def photo_complex(rd: Rnd, v: Vocab) -> Design:
    w, h, pw = _canvas(rd)
    n1 = r.value_noise(rd.g, h, w, 6).astype(np.int32)
    n2 = r.value_noise(rd.g, h, w, 28).astype(np.int32)
    yy = (np.arange(h, dtype=np.int32)[:, None] * 120 // h)[..., None]
    bg = np.clip((n1 * 3 + n2) // 4 + yy - 60, 0, 255).astype(np.float64)
    st, el = r.Stack(h, w), Elements(h, w, None)
    items = []
    for _ in range(rd.ri(3, 5)):
        items.append(
            (w * rd.uni(0.35, 0.65), h * rd.uni(0.35, 0.65), w * rd.uni(0.1, 0.2), h * rd.uni(0.1, 0.2), rd.uni(0, 180))
        )
    blob = r.ellipses(h, w, items)
    tex = r.value_noise(rd.g, h, w, 12).astype(np.float64)
    base = np.asarray(rd.pick(ART), np.float64)
    fill = np.clip(base * 0.6 + tex * 0.4, 0, 255)
    st.over(blob, fill)
    el.add(blob, "object", None)
    _put_text(st, el, rd.pick(v.latin), int(min(w, h) * 0.06), int(w * 0.4), int(h * 0.47), WHITE)
    return _finish(
        st,
        el,
        bg,
        category="photo_complex",
        recipe="photo_complex",
        item_class="C5",
        flat_uniform_bg=False,
        flat_reason="textured, photo-like background",
        print_width_mm=pw,
    )


def soft_edges(rd: Rnd, v: Vocab) -> Design:
    w, h, pw = _canvas(rd)
    bg = rd.pick([*BG_LIGHT[:2], (0, 0, 0), BG_COLOURED[1]])
    st, el = r.Stack(h, w), Elements(h, w, bg)
    s = min(w, h)
    cx, cy, rad = w * 0.45, h * 0.45, s * 0.22
    shadow = r.blur(r.disc(h, w, cx + 14, cy + 14, rad), max(2, s // 120))
    st.over(shadow, (0, 0, 0), 0.5)
    el.add(shadow, "shadow", (0, 0, 0), thr=0.05)
    glow = r.blur(r.disc(h, w, cx, cy, rad * 1.18), max(3, s // 60))
    gcol = (255, 230, 80)
    st.over(glow, gcol, 0.7)
    el.add(glow, "glow", gcol, thr=0.05)
    c1, c2 = np.asarray(rd.pick(ART), np.float64), np.asarray(rd.pick(ART), np.float64)
    t = np.linspace(0.0, 1.0, w)[None, :, None]
    grad = c1 * (1 - t) + c2 * t
    shape = r.disc(h, w, cx, cy, rad)
    st.over(shape, np.broadcast_to(grad, (h, w, 3)))
    el.add(shape, "gradient_fill", None)
    feather = r.blur(r.disc(h, w, w * 0.8, h * 0.78, s * 0.09), max(2, s // 100))
    fcol = rd.contrasting(bg if isinstance(bg, tuple) else WHITE)
    st.over(feather, fcol)
    el.add(feather, "feathered_edge", fcol, thr=0.05)
    return _finish(
        st,
        el,
        bg,
        category="soft_edges",
        recipe="soft_edges",
        item_class="C5",
        flat_uniform_bg=False,
        flat_reason="soft edges, glow and shadow by design",
        print_width_mm=pw,
    )


RECIPES = {
    "flat_logo": flat_logo,
    "black_on_black": black_on_black,
    "white_on_white": white_on_white,
    "enclosed_holes": enclosed_holes,
    "fine_text": fine_text,
    "photo_complex": photo_complex,
    "soft_edges": soft_edges,
}
JPEG_BASES = ("flat_logo", "enclosed_holes", "fine_text")
JPEG_FLAT_MIN_Q = 85  # JPEG items at or above this quality still count as "flat artwork" for H10


def make(category: str, seed: int, vocab: Vocab, jpeg: tuple[str, int] | None = None) -> Design:
    rd = Rnd(seed)
    if category == "jpeg":
        assert jpeg is not None
        base, q = jpeg
        d = RECIPES[base](rd, vocab)
        d.category, d.recipe, d.jpeg_q = "jpeg", f"jpeg/{d.recipe}", q
        if q < JPEG_FLAT_MIN_Q:
            d.flat_uniform_bg, d.flat_reason = False, f"heavy JPEG compression (q{q})"
        return d
    return RECIPES[category](rd, vocab)


def element_sizes(d: Design) -> None:
    """Add printed sizes and noise-floor classes to every element (needs print width)."""
    mm_per_px = d.print_width_mm / d.rgb.shape[1]
    for e in d.elements:
        bw, bh = e["bbox_px"][2], e["bbox_px"][3]
        big = max(bw, bh) * mm_per_px
        e["bbox_mm"] = [round(bw * mm_per_px, 3), round(bh * mm_per_px, 3)]
        e["tiny"] = bool(e["area_px"] < TINY_AREA_PX or big < TINY_MM)
        e["fine"] = bool(big < FINE_MM)
