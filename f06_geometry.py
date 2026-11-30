# -*- coding: utf-8 -*-
"""Small BDF geometry reader used by the mode-shape viewer.

The F06 file contains eigenvectors (when DISPLACEMENT(PRINT) is requested) but
no geometry.  This module reads just enough Bulk Data to draw the wireframe:
GRID, CBAR/CBEAM/CROD/CONROD, CQUAD4/CTRIA3 and CONM2.  It is deliberately not
a second BDF editor and does not try to rewrite cards.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass
class BdfGeometry:
    path: str = ""
    nodes: Dict[int, Tuple[float, float, float]] = field(default_factory=dict)
    beams: List[Tuple[int, str, int, int]] = field(default_factory=list)
    shells: List[Tuple[int, str, Tuple[int, ...]]] = field(default_factory=list)
    masses: List[int] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def bounds(self) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
        if not self.nodes:
            return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        xs = [p[0] for p in self.nodes.values()]
        ys = [p[1] for p in self.nodes.values()]
        zs = [p[2] for p in self.nodes.values()]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def diagonal(self) -> float:
        (x0, y0, z0), (x1, y1, z1) = self.bounds()
        return math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)

    def segments(self) -> List[Tuple[int, int]]:
        """Return unique node-pair segments for beams and shell edges."""
        seen = set()
        out: List[Tuple[int, int]] = []
        for _eid, _kind, ga, gb in self.beams:
            if ga not in self.nodes or gb not in self.nodes:
                continue
            key = (ga, gb) if ga <= gb else (gb, ga)
            if key in seen:
                continue
            seen.add(key)
            out.append((ga, gb))
        for _eid, _kind, gids in self.shells:
            clean = [g for g in gids if g in self.nodes]
            if len(clean) < 3:
                continue
            for i in range(len(clean)):
                ga, gb = clean[i], clean[(i + 1) % len(clean)]
                key = (ga, gb) if ga <= gb else (gb, ga)
                if key in seen:
                    continue
                seen.add(key)
                out.append((ga, gb))
        return out


def _fields(line: str) -> List[str]:
    """Split a BDF card line into fields (free field or fixed 8-character)."""
    body = line.split("$", 1)[0].rstrip()
    if not body.strip():
        return []
    if "," in body:
        return [x.strip() for x in body.split(",")]
    return [body[i:i + 8].strip() for i in range(0, len(body), 8)]


def _int(text: str) -> Optional[int]:
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return None


def _float(text: str, default: float = 0.0) -> float:
    try:
        return float(text.replace("D", "E").replace("d", "e"))
    except (TypeError, ValueError):
        return default


def _read_text(path: str) -> str:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return Path(path).read_text(encoding=encoding, errors="strict")
        except UnicodeDecodeError:
            continue
    return Path(path).read_text(encoding="utf-8", errors="replace")


def parse_bdf_geometry(path: str) -> BdfGeometry:
    """Parse the geometry cards needed to draw a mode shape."""
    path = os.path.abspath(os.fspath(path))
    geom = BdfGeometry(path=path)
    text = _read_text(path)
    lines = text.splitlines()
    started = False
    for raw in lines:
        body = raw.split("$", 1)[0]
        if not body.strip():
            continue
        up = body.lstrip().upper()
        if up.startswith("BEGIN BULK"):
            started = True
            continue
        if up.startswith("ENDDATA"):
            break
        if not started:
            # Some include fragments omit BEGIN BULK; accept card-looking lines.
            if not body[:8].strip().upper().startswith(("GRID", "CBAR", "CBEAM",
                                                        "CROD", "CONROD", "CQUAD4",
                                                        "CTRIA3", "CONM2")):
                continue
            started = True
        fields = _fields(body)
        if len(fields) < 2:
            continue
        name = fields[0].upper().rstrip("*")
        try:
            if name == "GRID" and len(fields) >= 6:
                gid = _int(fields[1])
                if gid is None:
                    continue
                cp = _int(fields[2]) or 0
                if cp:
                    geom.notes.append("GRID %d uses CP=%d; coordinates are shown as written" % (gid, cp))
                geom.nodes[gid] = (_float(fields[3]), _float(fields[4]), _float(fields[5]))
            elif name in ("CBAR", "CBEAM", "CROD") and len(fields) >= 5:
                eid, ga, gb = _int(fields[1]), _int(fields[3]), _int(fields[4])
                if None not in (eid, ga, gb):
                    geom.beams.append((eid, name, ga, gb))
            elif name == "CONROD" and len(fields) >= 5:
                eid, ga, gb = _int(fields[1]), _int(fields[3]), _int(fields[4])
                if None not in (eid, ga, gb):
                    geom.beams.append((eid, name, ga, gb))
            elif name == "CQUAD4" and len(fields) >= 7:
                eid = _int(fields[1])
                gids = tuple(_int(x) for x in fields[3:7])
                if eid is not None and all(g is not None for g in gids):
                    geom.shells.append((eid, name, gids))
            elif name == "CTRIA3" and len(fields) >= 6:
                eid = _int(fields[1])
                gids = tuple(_int(x) for x in fields[3:6])
                if eid is not None and all(g is not None for g in gids):
                    geom.shells.append((eid, name, gids))
            elif name == "CONM2" and len(fields) >= 2:
                gid = _int(fields[1])
                if gid is not None:
                    geom.masses.append(gid)
        except (IndexError, ValueError):
            continue
    if not geom.nodes:
        geom.notes.append("No GRID cards found")
    if not geom.beams and not geom.shells:
        geom.notes.append("No drawable CBAR/CBEAM/CQUAD4/CTRIA3 elements found")
    return geom


def find_bdf_for_f06(f06_path: str) -> Optional[str]:
    """Guess the BDF next to an F06, including exported ``*_sol_103`` names."""
    if not f06_path:
        return None
    p = Path(f06_path)
    if not p.exists():
        return None
    candidates: List[Path] = []
    for suffix in (".bdf", ".dat", ".nas"):
        candidates.append(p.with_suffix(suffix))
    base = p.stem
    if "_sol_" in base.lower():
        candidates.append(p.parent / (base.split("_sol_", 1)[0] + ".bdf"))
    candidates.append(p.parent / (base + ".bdf"))
    for cand in candidates:
        if cand.is_file():
            return str(cand.resolve())
    # Case-insensitive fallback for paths copied from another machine.
    want = {c.name.lower() for c in candidates}
    try:
        for cand in p.parent.iterdir():
            if cand.is_file() and cand.name.lower() in want:
                return str(cand.resolve())
    except OSError:
        pass
    return None


def mode_components(mode) -> Dict[str, float]:
    """Return RMS values of T1..R3 over the grids in one parsed mode."""
    sums = [0.0] * 6
    count = 0
    for row in getattr(mode, "rows", []):
        if len(row) < 8:
            continue
        vals = row[2:8]
        for i in range(6):
            try:
                v = float(vals[i])
            except (TypeError, ValueError):
                v = 0.0
            sums[i] += v * v
        count += 1
    if not count:
        return {"T1": 0.0, "T2": 0.0, "T3": 0.0, "R1": 0.0, "R2": 0.0, "R3": 0.0}
    return {k: math.sqrt(v / count) for k, v in zip(("T1", "T2", "T3", "R1", "R2", "R3"), sums)}


def component_summary(mode, limit: int = 3) -> str:
    vals = mode_components(mode)
    total = sum(v * v for v in vals.values())
    if total <= 0.0:
        return ""
    parts = sorted(vals.items(), key=lambda kv: kv[1] ** 2, reverse=True)[:limit]
    return " · ".join("%s %.0f%%" % (k, 100.0 * v * v / total) for k, v in parts if v > 0)


def deformation_scale(geometry: BdfGeometry, max_translation: float, fraction: float = 0.08) -> float:
    """Scale eigenvector translations to a visible fraction of the model size."""
    diag = geometry.diagonal()
    if diag <= 0.0 or max_translation <= 0.0:
        return 1.0
    return max(1e-12, min(1e12, fraction * diag / max_translation))
