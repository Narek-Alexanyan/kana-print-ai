"""Module boundaries (docs/ARCHITECTURE.md §2). Parsed statically, so a forbidden import fails even if unused."""

from __future__ import annotations

import ast
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "src" / "kana_engine"

# area -> areas it must never import
FORBIDDEN = {
    "core": {"adapters", "matte", "prepress", "qa", "tiff", "lab", "cli"},
    "adapters": {"matte", "prepress", "qa", "tiff", "lab", "cli"},
    "matte": {"prepress", "qa", "tiff", "lab", "cli"},
    "prepress": {"adapters", "matte", "qa", "tiff", "lab", "cli"},
    "qa": {"adapters", "matte", "prepress", "tiff", "lab", "cli"},
    "tiff": {"adapters", "qa", "lab", "cli"},
    "lab": {"cli"},
    # the fidelity guard judges any method's result, so it may not depend on any method (ADR-17, T-411)
    "guard": {"adapters", "matte", "prepress", "qa", "tiff", "lab", "cli"},
    # J1 bad-PNG repair is a self-contained product step (T-413)
    "repair": {"adapters", "matte", "prepress", "qa", "tiff", "lab", "cli"},
    # deterministic extraction (R2) is a method: no other method, no guard (it is judged from outside), no lab
    "extract": {"adapters", "matte", "prepress", "qa", "tiff", "lab", "cli", "guard"},
    # J3a flat-art restoration is a self-contained product step (T-414)
    "restore": {"adapters", "matte", "prepress", "qa", "tiff", "lab", "cli"},
    "vector": {"adapters", "matte", "prepress", "qa", "tiff", "lab", "cli"},
    # the demo pipeline orchestrates product steps; the lab, CLI and API stay outside it (T-415, ADR-18)
    "pipeline": {"lab", "cli", "api"},
    "api": {"lab", "cli"},
}

# only the API (and the CLI) may use the pipeline; nothing in the engine may import the API
NOT_IMPORTED_BY_OTHERS = {"api": {"api"}, "pipeline": {"api", "cli", "pipeline"}}


def _area(path: Path) -> str:
    rel = path.relative_to(PKG)
    return rel.parts[0].removesuffix(".py") if len(rel.parts) > 1 or rel.stem != "__init__" else "root"


def _imported_areas(path: Path) -> set[str]:
    areas = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names = []
        if isinstance(node, ast.ImportFrom):
            if node.level:
                raise AssertionError(f"{path.relative_to(PKG)}: use absolute kana_engine imports")
            names = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
        elif isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        for n in names:
            parts = n.split(".")
            if parts[0] == "kana_engine" and len(parts) > 1:
                areas.add(parts[1])
    return areas


def test_import_boundaries():
    violations = []
    for path in PKG.rglob("*.py"):
        area = _area(path)
        forbidden = FORBIDDEN.get(area, set()) | {t for t, ok in NOT_IMPORTED_BY_OTHERS.items() if area not in ok}
        bad = _imported_areas(path) & forbidden
        if bad:
            violations.append(f"{path.relative_to(PKG)} ({area}) imports {sorted(bad)}")
    assert not violations, "\n".join(violations)


def test_engine_imports_without_lab_or_torch():
    """The product path (what a future SaaS worker uses) must not need the lab or torch."""
    import subprocess
    import sys

    code = (
        "import sys, kana_engine.tiff.make, kana_engine.prepress, kana_engine.qa, kana_engine.matte; "
        "import kana_engine.guard, kana_engine.repair, kana_engine.extract, kana_engine.restore; "
        "bad = [m for m in sys.modules if m.startswith('kana_engine.lab') or m == 'torch']; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
