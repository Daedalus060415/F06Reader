#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MSC/NX Nastran .f06 output reader - parsing core.

Design goals
------------
* Never let one unknown table kill the whole file: every parser is isolated.
* Keep the original line number of every extracted row so the GUI can jump
  back to the raw text.
* Understand the three common solution sequences (103 / 144 / 145), but still
  degrade gracefully for any other SOL.
"""

from __future__ import annotations

import bisect
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# number helpers
# ---------------------------------------------------------------------------
FLOAT = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[EeDd][-+]?\d+)?"
NUM_RE = re.compile(r"^" + FLOAT + r"$")
FLOAT_RE = re.compile(FLOAT)


def fnum(token: str) -> Optional[float]:
    """Fortran style float ('1.0D+03') -> python float, or None."""
    if token is None:
        return None
    token = token.strip()
    if not token or not NUM_RE.match(token):
        return None
    try:
        return float(token.replace("D", "E").replace("d", "e"))
    except ValueError:
        return None


def nums(text: str) -> List[float]:
    out = []
    for tok in text.split():
        v = fnum(tok)
        if v is not None:
            out.append(v)
    return out


def is_num(token: str) -> bool:
    return bool(NUM_RE.match(token.strip()))


def fmt_num(v: Any, sig: int = 6) -> str:
    """Human friendly numeric formatting used by the UI/CSV."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "NaN"
        if math.isinf(v):
            return "+Inf" if v > 0 else "-Inf"
        if v == 0.0:
            return "0"
        a = abs(v)
        if a < 1e-4 or a >= 1e7:
            return ("%." + str(max(1, sig - 1)) + "e") % v
        return ("%." + str(sig) + "g") % v
    return str(v)


# ---------------------------------------------------------------------------
# data model
# ---------------------------------------------------------------------------
@dataclass
class Message:
    severity: str          # FATAL / WARNING / INFO
    source: str            # USER / SYSTEM / ''
    code: str              # message number, e.g. 9050
    module: str            # e.g. IFP, DCMPD
    line: int              # 0-based source line
    text: str
    body: List[str] = field(default_factory=list)

    @property
    def line_no(self) -> int:
        return self.line + 1

    @property
    def summary(self) -> str:
        parts = [p for p in (self.source, self.severity, "MESSAGE") if p]
        head = " ".join(parts)
        if self.code:
            head += " " + self.code
        if self.module:
            head += " (" + self.module + ")"
        return head


@dataclass
class Section:
    kind: str
    title: str
    start: int
    end: int
    group: str = "other"   # key / detail / echo / other
    occurrences: List[int] = field(default_factory=list)
    pages: List[int] = field(default_factory=list)
    subcase: Optional[int] = None

    @property
    def line_no(self) -> int:
        return self.start + 1


@dataclass
class Table:
    key: str
    title: str
    columns: List[str]
    rows: List[List[Any]] = field(default_factory=list)
    lines: List[int] = field(default_factory=list)
    note: str = ""
    scientific: bool = False
    row_flags: List[bool] = field(default_factory=list)
    subcases: List[Optional[int]] = field(default_factory=list)

    def add(self, row: List[Any], line: int, subcase: Optional[int] = None) -> None:
        self.rows.append(row)
        self.lines.append(line)
        self.subcases.append(subcase)

    def filtered(self, subcase: Optional[int]) -> Optional["Table"]:
        if subcase is None:
            return self
        out = Table(self.key, self.title, list(self.columns),
                    note=self.note, scientific=self.scientific)
        for i, row in enumerate(self.rows):
            sc = self.subcases[i] if i < len(self.subcases) else None
            if sc is not None and sc != subcase:
                continue
            out.rows.append(row)
            out.lines.append(self.lines[i] if i < len(self.lines) else -1)
            out.subcases.append(sc)
            if i < len(self.row_flags):
                out.row_flags.append(self.row_flags[i])
        return out if out.rows else None

    def __len__(self) -> int:
        return len(self.rows)


@dataclass
class ModeShape:
    mode: int
    eigenvalue: Optional[float] = None
    cycles: Optional[float] = None
    rows: List[List[Any]] = field(default_factory=list)
    lines: List[int] = field(default_factory=list)
    max_translation: float = 0.0
    max_translation_grid: int = 0
    max_t3: float = 0.0
    max_t3_grid: int = 0
    max_r2: float = 0.0
    max_r2_grid: int = 0
    note: str = ""
    subcase: Optional[int] = None
    imag_rows: List[List[Any]] = field(default_factory=list)
    is_complex: bool = False
    velocity: Optional[float] = None


@dataclass
class FlutterRow:
    point: int
    mach: Optional[float]
    rho: Optional[float]
    k: Optional[float]
    inv_k: Optional[float]
    velocity: Optional[float]
    damping: Optional[float]
    frequency: Optional[float]
    real: Optional[float]
    imag: Optional[float]
    line: int


@dataclass
class FlutterPoint:
    point: int
    mach: Optional[float] = None
    rho: Optional[float] = None
    method: str = ""
    config: str = ""
    rows: List[FlutterRow] = field(default_factory=list)
    subcase: Optional[int] = None
    v_min: Optional[float] = None
    v_max: Optional[float] = None
    f_min: Optional[float] = None
    f_max: Optional[float] = None
    g_min: Optional[float] = None
    g_max: Optional[float] = None
    g_positive_max: Optional[float] = None
    v_flutter: Optional[float] = None
    f_flutter: Optional[float] = None
    note: str = ""


@dataclass
class DivergRoot:
    number: int
    q: Optional[float]
    real: Optional[float]
    imag: Optional[float]
    line: int


@dataclass
class DivergCase:
    mach: float
    method: str = ""
    roots: List[DivergRoot] = field(default_factory=list)
    line: int = 0

    @property
    def q_div(self) -> Optional[float]:
        values = [root.q for root in self.roots if root.q is not None]
        return min(values) if values else None


@dataclass
class FlutterModeIndex:
    """Lazy index of one SOL145 physical complex-eigenvector table."""
    index: int
    number: int
    start: int
    end: int
    real: Optional[float] = None
    imag: Optional[float] = None
    frequency: Optional[float] = None
    # Filled by annotate_flutter_mode_context() when the printed table order
    # can be matched to FLUTTER SUMMARY conditions / POINT branches.
    mach: Optional[float] = None
    velocity: Optional[float] = None
    point: Optional[int] = None
    damping: Optional[float] = None
    cached: Any = None


@dataclass
class F06Data:
    path: str = ""
    lines: List[str] = field(default_factory=list)
    encoding: str = "utf-8"
    size: int = 0
    title: str = ""
    subtitle: str = ""
    sol: Optional[int] = None
    analysis_label: str = ""
    pages: List[Tuple[int, int]] = field(default_factory=list)
    page_starts: List[int] = field(default_factory=list)
    messages: List[Message] = field(default_factory=list)
    sections: List[Section] = field(default_factory=list)
    end_of_job_line: Optional[int] = None
    status: str = "unknown"       # ok / warning / fatal / incomplete / unknown
    status_text: str = ""
    model_summary: List[Tuple[str, int]] = field(default_factory=list)
    eigenvalues: Optional[Table] = None
    modes: List[ModeShape] = field(default_factory=list)
    flutter_modes: List[FlutterModeIndex] = field(default_factory=list)
    flutter_points: List[FlutterPoint] = field(default_factory=list)
    flutter_roots: Optional[Table] = None
    trim: Optional[Table] = None
    wind: Dict[str, Any] = field(default_factory=dict)
    derivatives: Optional[Table] = None
    monitor: Optional[Table] = None
    integrated: Optional[Table] = None
    resultants: Dict[str, Table] = field(default_factory=dict)
    max_tables: Dict[str, Table] = field(default_factory=dict)
    displacement: Optional[Table] = None
    nonlinear: Optional[Table] = None
    nonlinear_info: Dict[str, Any] = field(default_factory=dict)
    beam_force: Optional[Table] = None
    beam_stress: Optional[Table] = None
    apres: Optional[Table] = None
    parse_errors: List[str] = field(default_factory=list)
    parse_seconds: float = 0.0
    max_info: Dict[str, Any] = field(default_factory=dict)
    subcases: List[int] = field(default_factory=list)
    subcase_markers: List[Tuple[int, int]] = field(default_factory=list)
    wind_by_subcase: Dict[Optional[int], Dict[str, Any]] = field(default_factory=dict)
    conditions: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    divergence: List[DivergCase] = field(default_factory=list)
    divergence_requested: bool = False
    # AERO bulk-data echo: ACSID / REFC / RHOREF (reference density used by SOL144)
    aero_ref: Dict[str, Any] = field(default_factory=dict)

    # -- convenience -------------------------------------------------------
    def subset(self, subcase: Optional[int]) -> "F06Data":
        """Return a shallow view of this file restricted to one SUBCASE.

        Unknown/common rows (no SUBCASE marker) stay visible in every view.
        The raw lines and messages are intentionally shared.
        """
        if subcase is None:
            return self
        import copy
        out = copy.copy(self)
        out.eigenvalues = self.eigenvalues.filtered(subcase) if self.eigenvalues else None
        out.modes = [m for m in self.modes if m.subcase in (None, subcase)]
        out.flutter_points = [p for p in self.flutter_points
                              if p.subcase in (None, subcase)]
        out.flutter_roots = (self.flutter_roots.filtered(subcase)
                             if self.flutter_roots else None)
        out.trim = self.trim.filtered(subcase) if self.trim else None
        out.derivatives = self.derivatives.filtered(subcase) if self.derivatives else None
        out.monitor = self.monitor.filtered(subcase) if self.monitor else None
        out.integrated = self.integrated.filtered(subcase) if self.integrated else None
        out.displacement = self.displacement.filtered(subcase) if self.displacement else None
        out.beam_force = self.beam_force.filtered(subcase) if self.beam_force else None
        out.beam_stress = self.beam_stress.filtered(subcase) if self.beam_stress else None
        out.apres = self.apres.filtered(subcase) if self.apres else None
        out.resultants = {k: v for k, v in
                          ((k, t.filtered(subcase)) for k, t in self.resultants.items())
                          if v is not None}
        out.max_tables = {k: v for k, v in
                          ((k, t.filtered(subcase)) for k, t in self.max_tables.items())
                          if v is not None}
        out.wind = self.wind_by_subcase.get(subcase, self.wind_by_subcase.get(None, {}))
        out.subcases = [subcase]
        out.max_info = _derive_max_info(out)
        return out
    def line_page(self, line: int) -> int:
        if not self.page_starts:
            return 0
        idx = bisect.bisect_right(self.page_starts, line) - 1
        if idx < 0:
            idx = 0
        return self.pages[idx][1]

    def section(self, kind: str) -> Optional[Section]:
        for s in self.sections:
            if s.kind == kind:
                return s
        return None

    def fatal_count(self) -> int:
        return sum(1 for m in self.messages if m.severity == "FATAL")

    def warning_count(self) -> int:
        return sum(1 for m in self.messages if m.severity == "WARNING")

    def info_count(self) -> int:
        return sum(1 for m in self.messages if m.severity == "INFO")


# ---------------------------------------------------------------------------
# page / section / message scanning
# ---------------------------------------------------------------------------
PAGE_RE = re.compile(r"\bPAGE\s+(\d+)\s*$", re.I)

SECTION_DEFS: List[Tuple[str, str, str, str]] = [
    # kind, normalized needle, chinese title, group
    ("nonlinear_summary", "NONLINEARSTATICANALYSIS", "非线性静力 (NONLINEAR STATIC)", "key"),
    ("nonlinear_summary", "NONLINEARITERATIONMODULEOUTPUT", "非线性迭代 (ITERATION MODULE)", "key"),
    ("nonlinear_loadstep", "LOADSTEP", "载荷步 / LOAD STEP", "detail"),
    ("flutter_summary", "FLUTTERSUMMARY", "颤振汇总 (FLUTTER SUMMARY)", "key"),
    ("flutter_real_roots", "LESSCRITICALREALROOTS", "非临界实根 (LESS CRITICAL REAL ROOTS)", "detail"),
    ("real_eigenvalues", "REALEIGENVALUES", "实特征值 / 模态频率", "key"),
    ("eigenvector", "REALEIGENVECTORNO", "模态振型 (REAL EIGENVECTOR)", "key"),
    ("eigenvector", "COMPLEXEIGENVECTORNO", "复模态振型 (COMPLEX EIGENVECTOR)", "key"),
    ("eigen_summary", "EIGENVALUEANALYSISSUMMARY", "特征值求解摘要", "detail"),
    ("derivatives", "NONDIMENSIONALSTABILITYANDCONTROLDERIVATIVECOEFFICIENTS",
     "无量纲稳定性与操纵导数系数", "key"),
    ("trim_vars", "AEROELASTICTRIMVARIABLES", "配平变量 (TRIM VARIABLES)", "key"),
    ("wind_axes", "TRANSFORMATIONFROMREFERENCETOWINDAXES", "风轴变换 / 迎角", "key"),
    ("struct_monitor", "STRUCTURALMONITORPOINTTOTALVEHICLECOEFFICIENTS",
     "结构监控点总体系数", "key"),
    ("aero_monitor", "AERODYNAMICMONITORPOINTTOTALVEHICLECOEFFICIENTS",
     "气动监控点总体系数", "key"),
    ("struct_integrated", "STRUCTURALMONITORPOINTINTEGRATEDLOADS",
     "结构监控点积分载荷", "key"),
    ("aero_integrated", "AERODYNAMICMONITORPOINTINTEGRATEDLOADS",
     "气动监控点积分载荷", "key"),
    ("trimmed_oload", "TRIMMEDOLOADRESULTANT", "配平后 OLOAD 合力", "key"),
    ("oload", "OLOADRESULTANT", "OLOAD 合力", "detail"),
    ("spcforce", "SPCFORCERESULTANT", "SPCFORCE 合力", "detail"),
    ("max_spc", "MAXIMUMSPCFORCES", "最大 SPCFORCE", "detail"),
    ("max_disp", "MAXIMUMDISPLACEMENTS", "最大位移", "detail"),
    ("max_applied", "MAXIMUMAPPLIEDLOADS", "最大外加载荷", "detail"),
    ("disp", "DISPLACEMENTVECTOR", "位移向量", "detail"),
    ("load", "LOADVECTOR", "载荷向量 (OLOAD)", "detail"),
    ("spc", "FORCESOFSINGLEPOINTCONSTRAINT", "单点约束力 (SPCFORCE)", "detail"),
    ("beam_force", "FORCESINBEAMELEMENTS", "梁单元内力", "detail"),
    ("beam_stress", "STRESSESINBEAMELEMENTS", "梁单元应力", "detail"),
    ("apres", "AERODYNAMICPRESSURESONTHEAERODYNAMICELEMENTS", "气动单元压力", "detail"),
    ("model_summary", "MODELSUMMARY", "模型摘要", "key"),
    ("case_control", "CASECONTROLECHO", "Case Control 回显", "echo"),
    ("exec_control", "EXECUTIVECONTROLECHO", "Executive Control 回显", "echo"),
    ("sys_echo", "SYSTEMPARAMETERECHO", "文件/系统参数回显", "echo"),
    ("analysis_summary", "ANALYSISSUMMARYTABLE", "分析摘要表", "other"),
]

# order matters: longer / more specific needles first
SECTION_LOOKUP = [(kind, needle, title, group)
                  for kind, needle, title, group in SECTION_DEFS]
SECTION_LOOKUP.sort(key=lambda t: len(t[1]), reverse=True)

TITLE_HINT_RE = re.compile(
    r"(SUMMARY|RESULT|OUTPUT|EIGEN|FORCE|STRESS|DISPLACEMENT|LOAD|FLUTTER|"
    r"TRIM|MONITOR|ANALYSIS|MASS|PARTICIPATION|VECTOR|TABLE)", re.I)
LETTER_SPACED_RE = re.compile(r"(?:(?<![A-Za-z])[A-Z](?![A-Za-z])\s+){3,}")


def norm(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def is_page_header(line: str) -> bool:
    if len(line) < 40:
        return False
    if not PAGE_RE.search(line):
        return False
    up = line.upper()
    return ("NASTRAN" in up) or line.lstrip()[:1] in "01"


def _detect_pages(lines: List[str]) -> Tuple[List[Tuple[int, int]], List[int]]:
    pages = []
    for i, ln in enumerate(lines):
        if "PAGE" not in ln.upper():
            continue
        if is_page_header(ln):
            m = PAGE_RE.search(ln)
            if m:
                pages.append((i, int(m.group(1))))
    starts = [p[0] for p in pages]
    return pages, starts


def _detect_meta(lines: List[str]) -> Tuple[str, str, Optional[int]]:
    title = subtitle = ""
    sol = None
    # The news/release-notes block at the beginning mentions many SOL numbers
    # (e.g. "SOL 108 support added"), so only trust the executive-control echo.
    first_page = 0
    for i, ln in enumerate(lines[:5000]):
        if is_page_header(ln):
            first_page = i
            break
    search_start = first_page
    for i in range(first_page, min(len(lines), first_page + 4000)):
        if "EXECUTIVECONTROLECHO" in norm(lines[i]):
            search_start = i
            break
    for i in range(search_start, len(lines)):
        ln = lines[i]
        if not title:
            m = re.search(r"\bTITLE\s*=\s*(.+)$", ln)
            if m:
                title = m.group(1).strip()
        if not subtitle:
            m = re.search(r"\bSUBTITLE\s*=\s*(.+)$", ln)
            if m:
                subtitle = m.group(1).strip()
        if sol is None:
            m = re.search(r"\bSOL\s+(\d+)\b", ln)
            if m:
                sol = int(m.group(1))
        if "BEGIN BULK" in ln.upper():
            # title/subtitle already seen in case control; SOL too
            break
    return title, subtitle, sol


SUBCASE_MARK_RE = re.compile(r"^\s*(?:0\s+)?(?:.*?\s)?SUBCASE\s+(\d+)\s*$", re.I)


def _subcase_number(line: str) -> Optional[int]:
    """Recognize Nastran's page-header SUBCASE marker.

    Result-page markers are usually ``0 <spaces> SUBCASE 1``.  Case Control
    echo lines such as ``2      SUBCASE 1`` are table rows, not result markers,
    so only a leading 0 (or a bare SUBCASE line) is accepted.
    """
    st = line.strip()
    if not st:
        return None
    if not (st.upper().startswith("SUBCASE") or re.match(r"^0\s", st)):
        return None
    m = re.search(r"\bSUBCASE\s+(\d+)\b", st, re.I)
    return int(m.group(1)) if m else None


def _detect_subcase_markers(lines: List[str]) -> List[Tuple[int, int]]:
    out = []
    for i, ln in enumerate(lines):
        if "SUBCASE" not in ln.upper():
            continue
        n = _subcase_number(ln)
        if n is not None:
            out.append((i, n))
    return out


def _subcase_for_line(data: "F06Data", line: int) -> Optional[int]:
    markers = getattr(data, "subcase_markers", [])
    pos = bisect.bisect_right([x[0] for x in markers], line) - 1
    return markers[pos][1] if pos >= 0 else None


def _detect_sections(lines: List[str], markers: Optional[List[Tuple[int, int]]] = None) -> List[Section]:
    markers = markers if markers is not None else _detect_subcase_markers(lines)
    marker_lines = [x[0] for x in markers]
    sections: List[Section] = []
    for i, ln in enumerate(lines):
        st = ln.lstrip()
        if not st:
            continue
        first = st[0]
        if first == "0":
            # "0                    FLUTTER SUMMARY" is a title, but
            # "0   1001  G ..." is eigenvector data.
            rest = st[1:].lstrip()
            if not rest or not rest[0].isalpha():
                continue
        elif not first.isalpha():
            continue
        if is_page_header(ln):
            continue
        n = norm(ln)
        if len(n) < 6 or len(ln) > 180:
            continue
        hit = None
        for kind, needle, title, group in SECTION_LOOKUP:
            if needle in n:
                hit = (kind, title, group)
                break
        if hit is None:
            # Deliberately no heuristic here.  A loose "title-like" heuristic
            # cut real tables apart (every explanatory line looked like a new
            # section).  Unknown SOLs still get the generic sections, messages
            # and the full raw text.
            continue
        kind, title, group = hit
        pos = bisect.bisect_right(marker_lines, i) - 1
        subcase = markers[pos][1] if pos >= 0 else None
        if sections and sections[-1].kind == kind and sections[-1].subcase == subcase:
            sections[-1].end = i
            # occurrences are appended in increasing line order; no membership scan
            sections[-1].occurrences.append(i)
        else:
            sections.append(Section(kind=kind, title=title, start=i, end=i,
                                    group=group, occurrences=[i], subcase=subcase))
    # close sections
    for idx, s in enumerate(sections):
        if idx + 1 < len(sections):
            s.end = sections[idx + 1].start - 1
        else:
            s.end = len(lines) - 1
    return sections


def _pretty_title(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    # collapse letter spacing: "F L U T T E R  S U M M A R Y" -> "FLUTTER SUMMARY"
    tokens = t.split()
    if tokens and sum(1 for x in tokens if len(x) == 1) >= max(3, len(tokens) // 2):
        out = []
        for tok in tokens:
            if len(tok) == 1:
                out.append(tok)
            else:
                out.append(" " + tok + " ")
        t = re.sub(r"\s+", " ", "".join(out)).strip()
    return t[:90]


MSG_RE = re.compile(
    r"^\s*(?:\*{3}|\^{3})?\s*(USER|SYSTEM)?\s*"
    r"(FATAL|WARNING|INFORMATION|INFO)\s*MESSAGE\s*(\d+)?\s*(?:\(([^)]*)\))?",
    re.I)
FATAL_LINE_RE = re.compile(r"^\s*(?:\*{3}\s*)?(?:USER\s+|SYSTEM\s+)?FATAL(?:\s+ERROR|\s+MESSAGE)?\b", re.I)


def _detect_messages(lines: List[str]) -> List[Message]:
    msgs: List[Message] = []
    n = len(lines)
    for i, ln in enumerate(lines):
        up = ln.upper()
        if "MESSAGE" not in up and "FATAL" not in up:
            continue
        if is_page_header(ln):
            continue
        m = MSG_RE.match(ln)
        if not m:
            if FATAL_LINE_RE.match(ln) and "MESSAGE" not in ln.upper():
                msgs.append(Message("FATAL", "", "", "", i, ln.strip(), []))
            continue
        source = (m.group(1) or "").upper()
        sev = m.group(2).upper()
        if sev.startswith("INFO"):
            sev = "INFO"
        code = m.group(3) or ""
        module = (m.group(4) or "").strip()
        body: List[str] = []
        j = i + 1
        while j < n and j < i + 40:
            s = lines[j]
            if MSG_RE.match(s) or is_page_header(s):
                break
            if not s.strip():
                break
            body.append(s.strip())
            j += 1
        msgs.append(Message(sev, source, code, module, i, ln.strip(), body))
    return msgs


# ---------------------------------------------------------------------------
# generic table helpers
# ---------------------------------------------------------------------------
def _iter_section(data: F06Data, kind: str):
    for s in data.sections:
        if s.kind == kind:
            yield s


def _section_bounds(s: Section, n: int) -> Tuple[int, int]:
    return max(0, s.start), min(n - 1, s.end)


def _is_chrome(line: str) -> bool:
    if not line.strip():
        return True
    if is_page_header(line):
        return True
    st = line.strip()
    if st.startswith("0") and "SUBCASE" in st.upper():
        return True
    if st.startswith("0") and len(st) < 20:
        return True
    return False


def parse_real_eigenvalues(data: F06Data) -> Optional[Table]:
    t = Table("eigenvalues", "实特征值与模态频率",
              ["模态号", "提取序号", "特征值", "圆频率 ω (rad/s)", "频率 f (Hz)",
               "广义质量", "广义刚度", "模态类型"])
    by_mode: Dict[Tuple[Optional[int], int], Tuple[List[Any], int]] = {}
    for s in _iter_section(data, "real_eigenvalues"):
        a, b = _section_bounds(s, len(data.lines))
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln) or not ln.strip():
                continue
            toks = ln.split()
            if len(toks) < 7 or not toks[0].isdigit() or not toks[1].isdigit():
                continue
            if not all(is_num(x) for x in toks[2:7]):
                continue
            try:
                mode = int(toks[0])
                order = int(toks[1])
                vals = [fnum(x) for x in toks[2:7]]
                f = vals[2] or 0.0
                typ = "刚体/零频" if abs(f) < 1e-6 else "弹性"
                by_mode[(s.subcase, mode)] = ([mode, order] + vals + [typ], i)
            except Exception:
                continue
    for key in sorted(by_mode, key=lambda k: (k[0] or 0, k[1])):
        row, line = by_mode[key]
        t.add(row, line, key[0])
    if not t.rows:
        return None
    return t


def index_flutter_modes(data: F06Data) -> List[FlutterModeIndex]:
    """Index SOL145 complex eigenvector listings without reading their rows.

    A flutter run can print thousands of physical eigenvectors, and Nastran
    repeats the same ``COMPLEX EIGENVECTOR NO. n`` banner on every page.  An
    earlier version treated every page as a separate table, so a 700-GRID mode
    appeared as dozens of 16-row entries and the 3D view showed only the first
    page.  Here consecutive banners with the same mode number and eigenvalue
    are merged into one listing; the rows are parsed only on demand.
    """
    lines = data.lines
    n = len(lines)
    hits: List[Tuple[int, int, Optional[float], Optional[float], Optional[float]]] = []
    for i, ln in enumerate(lines):
        up = ln.upper()
        if "EIGENVECTOR" not in up and "E I G E N V E C T O R" not in up:
            continue
        if "COMPLEX" not in up and "C O M P L E X" not in up:
            continue
        m = re.search(r"N\s*O\s*\.?\s*(\d+)\s*$", ln)
        if not m:
            continue
        real = imag = velocity = None
        for j in range(max(0, i - 6), i):
            mm = re.search(
                r"COMPLEX\s+EIGENVALUE\s*=\s*(" + FLOAT + r")\s*,\s*(" + FLOAT + r")",
                lines[j], re.I)
            if mm:
                real, imag = fnum(mm.group(1)), fnum(mm.group(2))
            mv = re.search(r"VELOCITY\s*=\s*(" + FLOAT + r")", lines[j], re.I)
            if mv:
                velocity = fnum(mv.group(1))
        hits.append((i, int(m.group(1)), real, imag, velocity))
    # Collapse the repeated page banners of one listing.  Include the
    # eigenvalue in the key so a repeated table number in a later condition is
    # not silently merged with an earlier one.  The velocity is not part of the
    # key: later pages may omit the VELOCITY line, and the value is re-derived
    # from the FLUTTER SUMMARY rows afterwards anyway.
    groups: List[Tuple[int, int, Optional[float], Optional[float], Optional[float]]] = []
    last_key: Optional[Tuple[int, Optional[float], Optional[float]]] = None
    for start, number, real, imag, velocity in hits:
        key = (number, real, imag)
        if key != last_key:
            groups.append((start, number, real, imag, velocity))
            last_key = key
    out: List[FlutterModeIndex] = []
    for k, (start, number, real, imag, velocity) in enumerate(groups):
        end = (groups[k + 1][0] - 1) if k + 1 < len(groups) else (n - 1)
        frequency = abs(imag) / (2.0 * math.pi) if imag is not None else None
        out.append(FlutterModeIndex(index=len(out) + 1, number=number,
                                    start=start, end=end,
                                    real=real, imag=imag, frequency=frequency,
                                    velocity=velocity))
    return out


def parse_mode_block(data: F06Data, entry: FlutterModeIndex) -> ModeShape:
    """Parse one indexed complex-eigenvector listing, across all its pages."""
    if getattr(entry, "cached", None) is not None:
        return entry.cached
    lines = data.lines
    mode = ModeShape(mode=entry.number, cycles=entry.frequency,
                     is_complex=True, subcase=1)
    imag: Dict[int, List[Any]] = {}
    seen: set = set()
    pending: Optional[int] = None
    for i in range(entry.start, min(entry.end + 1, len(lines))):
        ln = lines[i]
        if is_page_header(ln) or not ln.strip():
            continue
        toks = ln.split()
        if (toks and toks[0] == "0" and len(toks) >= 9
                and toks[1].isdigit() and toks[2] in ("G", "R", "S")):
            toks = toks[1:]
        if pending is not None and len(toks) == 6 and all(is_num(x) for x in toks):
            imag[pending] = [fnum(x) for x in toks]
            pending = None
            continue
        if len(toks) < 8 or not toks[0].isdigit() or toks[1] not in ("G", "R", "S"):
            continue
        if not all(is_num(x) for x in toks[2:8]):
            continue
        gid = int(toks[0])
        if gid in seen:
            continue
        seen.add(gid)
        vals = [fnum(x) for x in toks[2:8]]
        mode.rows.append([gid, toks[1]] + vals)
        mode.lines.append(i)
        if len(toks) >= 14 and all(is_num(x) for x in toks[8:14]):
            imag[gid] = [fnum(x) for x in toks[8:14]]
            pending = None
        else:
            pending = gid
    for gid, vals in imag.items():
        mode.imag_rows.append([gid, "G"] + vals)
    # magnitude-based maxima for auto scaling / info
    iby = {int(r[0]): r[2:8] for r in mode.imag_rows}
    for row in mode.rows:
        gid = int(row[0])
        im = iby.get(gid, [0.0] * 6)
        mag = [math.hypot(row[2 + k] or 0.0, im[k] or 0.0) for k in range(6)]
        trans = math.sqrt(sum(v * v for v in mag[:3]))
        if trans > mode.max_translation:
            mode.max_translation = trans
            mode.max_translation_grid = gid
    entry.cached = mode
    return mode


def parse_modes(data: F06Data) -> List[ModeShape]:
    """Parse REAL/COMPLEX EIGENVECTOR blocks.

    Nastran repeats the ``REAL EIGENVECTOR NO. n`` banner on *every page* of a
    long mode-shape listing.  The old per-occurrence split therefore produced
    one truncated "mode" per page.  We group banners by mode number and use the
    first banner of the next mode as the end boundary.

    SOL145 flutter eigenvectors are complex.  MSC prints the real part on the
    grid row and the imaginary part either as a continuation row (six numbers,
    no GRID) or as six extra columns; both layouts are accepted here.
    """
    n = len(data.lines)
    headings: List[Tuple[int, int, Optional[float], Optional[float],
                         Optional[int], bool, Optional[float]]] = []
    for i, ln in enumerate(data.lines):
        up = ln.upper()
        if "EIGEN" not in up and "E I G E N" not in up:
            continue
        if ("COMPLEX" in up or "C O M P L E X" in up) and len(getattr(data, "flutter_modes", [])) > 200:
            continue
        nline = norm(ln)
        if "EIGENVECTOR" not in nline:
            continue
        # letter-spaced banner: "R E A L  E I G E N V E C T O R  N O .  3"
        m = re.search(r"N\s*O\s*\.?\s*(\d+)\s*$", ln)
        if not m:
            continue
        mode = int(m.group(1))
        is_complex = "COMPLEX" in nline
        eig = cyc = None
        velocity = None
        # EIGENVALUE is on the line before the banner, CYCLES is on the banner
        # line itself (before the letter-spaced "REAL EIGENVECTOR NO.").
        for j in range(max(0, i - 12), i + 1):
            s2 = data.lines[j]
            mm = re.search(r"EIGENVALUE\s*=\s*(" + FLOAT + r")", s2)
            if mm:
                eig = fnum(mm.group(1))
            mm = re.search(r"CYCLES\s*=\s*(" + FLOAT + r")", s2)
            if mm:
                cyc = fnum(mm.group(1))
            mm = re.search(r"VELOCITY\s*=\s*(" + FLOAT + r")", s2, re.I)
            if mm:
                velocity = fnum(mm.group(1))
        headings.append((i, mode, eig, cyc, _subcase_for_line(data, i),
                         is_complex, velocity))
    if not headings:
        return []

    # first banner of each (subcase, mode), in file order
    first: Dict[Tuple[Optional[int], int],
                Tuple[int, Optional[float], Optional[float], bool, Optional[float]]] = {}
    for i, mode, eig, cyc, subcase, is_complex, velocity in headings:
        key = (subcase, mode)
        if key not in first:
            first[key] = (i, eig, cyc, is_complex, velocity)
    ordered = sorted(first, key=lambda k: first[k][0])
    mode_starts = [first[k][0] for k in ordered]

    # next non-eigenvector section after the end of the listing
    last_heading = max(h[0] for h in headings)
    tail_end = n - 1
    for s in data.sections:
        if s.kind != "eigenvector" and s.start > last_heading:
            tail_end = s.start - 1
            break

    modes: List[ModeShape] = []
    for idx, key in enumerate(ordered):
        subcase, mode = key
        start, eig, cyc, is_complex, velocity = first[key]
        end = (mode_starts[idx + 1] - 1) if idx + 1 < len(mode_starts) else tail_end
        ms = ModeShape(mode=mode, eigenvalue=eig, cycles=cyc, subcase=subcase,
                       is_complex=is_complex, velocity=velocity)
        seen: Dict[int, int] = {}
        imag_seen: Dict[int, int] = {}
        pending_imag_gid: Optional[int] = None
        for i in range(start, min(end + 1, n)):
            s2 = data.lines[i]
            if is_page_header(s2) or not s2.strip():
                continue
            toks = s2.split()
            # imaginary continuation row: six numbers, no GRID/TYPE
            if (pending_imag_gid is not None and len(toks) == 6
                    and all(is_num(x) for x in toks)):
                ms.imag_rows.append([pending_imag_gid, "G"] +
                                    [fnum(x) for x in toks])
                pending_imag_gid = None
                continue
            if len(toks) < 8:
                continue
            if not toks[0].isdigit() or toks[1] not in ("G", "R", "S"):
                continue
            # 12 numeric columns after GRID/TYPE: real 6 + imaginary 6
            if len(toks) >= 14 and all(is_num(x) for x in toks[2:14]):
                gid = int(toks[0])
                if gid in seen:
                    continue
                seen[gid] = i
                ms.is_complex = True
                ms.rows.append([gid, toks[1]] + [fnum(x) for x in toks[2:8]])
                ms.imag_rows.append([gid, toks[1]] + [fnum(x) for x in toks[8:14]])
                ms.lines.append(i)
                continue
            if not all(is_num(x) for x in toks[2:8]):
                continue
            gid = int(toks[0])
            vals = [fnum(x) for x in toks[2:8]]
            # keep one row per grid; repeated page banners never repeat data,
            # but this makes the parser robust against page overlap
            if gid in seen:
                # A complex listing that repeats the GRID on the imaginary row.
                if ms.is_complex and gid not in imag_seen:
                    ms.imag_rows.append([gid, toks[1]] + vals)
                    imag_seen[gid] = i
                continue
            seen[gid] = i
            ms.rows.append([gid, toks[1]] + vals)
            ms.lines.append(i)
            if ms.is_complex:
                pending_imag_gid = gid
            trans = math.sqrt(sum((v or 0.0) ** 2 for v in vals[:3]))
            if trans > ms.max_translation:
                ms.max_translation = trans
                ms.max_translation_grid = gid
            if abs(vals[2] or 0.0) > abs(ms.max_t3):
                ms.max_t3 = vals[2] or 0.0
                ms.max_t3_grid = gid
            if abs(vals[4] or 0.0) > abs(ms.max_r2):
                ms.max_r2 = vals[4] or 0.0
                ms.max_r2_grid = gid
        if ms.is_complex and ms.imag_rows:
            imag = {int(row[0]): row[2:8] for row in ms.imag_rows}
            ms.max_translation = 0.0
            ms.max_t3 = 0.0
            ms.max_r2 = 0.0
            for row in ms.rows:
                gid = int(row[0])
                im = imag.get(gid, [0.0] * 6)
                mag = [math.hypot(row[2 + k] or 0.0, im[k] or 0.0) for k in range(6)]
                trans = math.sqrt(sum(v * v for v in mag[:3]))
                if trans > ms.max_translation:
                    ms.max_translation = trans
                    ms.max_translation_grid = gid
                if mag[2] > abs(ms.max_t3):
                    ms.max_t3 = mag[2]
                    ms.max_t3_grid = gid
                if mag[4] > abs(ms.max_r2):
                    ms.max_r2 = mag[4]
                    ms.max_r2_grid = gid
        if ms.rows:
            modes.append(ms)
    modes.sort(key=lambda x: ((x.subcase or 0), x.mode))
    return modes


def mode_component_rows(mode: "ModeShape", component: str = "real") -> List[List[Any]]:
    """Return rows in F06 layout for one complex component.

    ``real`` keeps the printed real part, ``imag`` uses the imaginary part,
    ``mag`` is the per-DOF magnitude.  Real modes ignore the choice.
    """
    if not getattr(mode, "is_complex", False) or not mode.imag_rows:
        return [list(row) for row in mode.rows]
    imag = {int(row[0]): row[2:8] for row in mode.imag_rows}
    out: List[List[Any]] = []
    for row in mode.rows:
        gid = int(row[0])
        real = [float(v or 0.0) for v in row[2:8]]
        im = [float(v or 0.0) for v in imag.get(gid, [0.0] * 6)]
        if component == "imag":
            vals = im
        elif component == "mag":
            vals = [math.hypot(real[k], im[k]) for k in range(6)]
        else:
            vals = real
        out.append([gid, row[1]] + vals)
    return out


def parse_flutter(data: F06Data) -> List[FlutterPoint]:
    points: List[FlutterPoint] = []
    n = len(data.lines)
    for s in _iter_section(data, "flutter_summary"):
        a, b = _section_bounds(s, n)
        cur: Optional[FlutterPoint] = None
        seen: set = set()
        configuration = ""
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln) or not ln.strip():
                continue
            # A binary data-block message can follow the last POINT and its
            # integer fields look like a valid 7-column flutter row.
            if "USER INFORMATION MESSAGE" in ln or ln.lstrip().startswith("***"):
                cur = None
                continue
            m = re.search(
                r"POINT\s*=\s*(\d+).*?MACH\s+NUMBER\s*=\s*(" + FLOAT + r")"
                r".*?DENSITY\s+RATIO\s*=\s*(" + FLOAT + r")"
                r"(?:.*?METHOD\s*=\s*(\w+))?", ln, re.I)
            if m:
                cur = FlutterPoint(point=int(m.group(1)),
                                   mach=fnum(m.group(2)),
                                   rho=fnum(m.group(3)),
                                   method=(m.group(4) or "").upper(),
                                   subcase=s.subcase, config=configuration)
                points.append(cur)
                seen = set()
                continue
            # PKNL/PKNLS print one POINT per loop, with density/Mach/velocity
            # repeated inside the table instead of a POINT/MACH/DENSITY header:
            #   POINT = 1  METHOD = PKNL
            #   KFREQ 1./KFREQ DENSITY MACH NO. VELOCITY DAMPING FREQUENCY Re Im
            m = re.search(r"POINT\s*=\s*(\d+).*?METHOD\s*=\s*(\w+)", ln, re.I)
            if m and "MACH NUMBER" not in ln.upper():
                cur = FlutterPoint(point=int(m.group(1)), mach=None, rho=None,
                                   method=(m.group(2) or "").upper(),
                                   subcase=s.subcase, config=configuration)
                points.append(cur)
                seen = set()
                continue
            m = re.search(r"CONFIGURATION\s*=\s*(\S+)", ln)
            if m:
                configuration = m.group(1)
                if cur is not None and not cur.config:cur.config=configuration
                continue
            if cur is None:
                continue
            toks = ln.split()
            # PKNL/PKNLS summary rows have 9 columns:
            # k, 1/k, density, Mach, V, g, f, Re, Im
            if len(toks) == 9 and all(is_num(x) for x in toks):
                vals = [fnum(x) for x in toks]
                key = (round(vals[2], 9), round(vals[3], 9),
                       round(vals[4], 9), round(vals[5], 9), round(vals[6], 9))
                if key in seen:
                    continue
                seen.add(key)
                cur.rows.append(FlutterRow(cur.point, vals[3], vals[2],
                                           vals[0], vals[1], vals[4], vals[5],
                                           vals[6], vals[7], vals[8], i))
                if cur.mach is None:
                    cur.mach = vals[3]
                if cur.rho is None:
                    cur.rho = vals[2]
            # 7 numeric columns: k, 1/k, V, g, f, real, imag
            elif len(toks) == 7 and all(is_num(x) for x in toks):
                vals = [fnum(x) for x in toks]
                key = (round(vals[2], 9), round(vals[3], 9), round(vals[4], 9))
                if key in seen:
                    continue
                seen.add(key)
                cur.rows.append(FlutterRow(cur.point, cur.mach, cur.rho,
                                           vals[0], vals[1], vals[2], vals[3],
                                           vals[4], vals[5], vals[6], i))
            elif len(toks) == 6 and all(is_num(x) for x in toks):
                vals = [fnum(x) for x in toks]
                key = (round(vals[1], 9), round(vals[2], 9), round(vals[3], 9))
                if key in seen:
                    continue
                seen.add(key)
                cur.rows.append(FlutterRow(cur.point, cur.mach, cur.rho,
                                           vals[0], None, vals[1], vals[2],
                                           vals[3], vals[4], vals[5], i))
    # derive per-point metrics
    for p in points:
        rows = [r for r in p.rows if r.velocity is not None]
        rows.sort(key=lambda r: r.velocity)
        if not rows:
            continue
        p.v_min = min(r.velocity for r in rows)
        p.v_max = max(r.velocity for r in rows)
        fs = [r.frequency for r in rows if r.frequency and r.frequency > 1e-6]
        if fs:
            p.f_min, p.f_max = min(fs), max(fs)
        gs = [r.damping for r in rows if r.damping is not None]
        if gs:
            p.g_min, p.g_max = min(gs), max(gs)
            pos = [g for g in gs if g > 0]
            if pos:
                p.g_positive_max = max(pos)
        # flutter: first meaningful positive damping at a non-zero frequency
        for j, r in enumerate(rows):
            if r.damping is None or r.frequency is None:
                continue
            if r.frequency <= 1e-6:
                continue
            prev = rows[j - 1].damping if j > 0 else None
            if r.damping > 1e-3 and (prev is None or prev <= 0):
                p.v_flutter = r.velocity
                p.f_flutter = r.frequency
                break
        if p.v_flutter is None and p.g_positive_max and p.g_positive_max > 1e-3:
            # no clean crossing found, still flag the positive-damping sample
            cand = [r for r in rows if r.damping is not None and r.damping > 1e-3 and r.frequency is not None and r.frequency > 1e-6]
            if cand:
                p.v_flutter = cand[0].velocity
                p.f_flutter = cand[0].frequency
                p.note = "正阻尼但未见0→正的连续穿越"
        if p.f_min is None:
            p.note = (p.note + " " if p.note else "") + "无非零频率(刚体分支)"
    points.sort(key=lambda x: x.point)
    return points


_MACH_CASE = re.compile(r"MACH\s+NUMBER\s*=\s*(" + FLOAT + r")(?:\s+METHOD\s*=\s*(.+))?", re.I)


def parse_aero_ref(lines: List[str]) -> Dict[str, Any]:
    """Read ACSID / REFC / RHOREF from the AERO bulk-data echo in the F06.

    The divergence dynamic pressure is computed with this RHOREF, so the
    divergence velocity must use the same density: V = sqrt(2q/rho_ref).
    """
    for line in lines:
        if "AERO" not in line or "AEROS" in line:
            continue
        tokens = line.split()
        try:
            start = tokens.index("AERO")
        except ValueError:
            continue
        rest = tokens[start + 1:]
        if len(rest) < 3:
            continue
        try:
            return {"acsid": int(float(rest[0])), "refc": float(rest[1]),
                    "rhoref": float(rest[2])}
        except ValueError:
            continue
    return {}


def parse_divergence(data: F06Data) -> List[DivergCase]:
    """Parse SOL144 DIVERGENCE SUMMARY tables (one table per Mach).

    Each table starts with ``MACH NUMBER = ... METHOD = ...`` and prints
    ``ROOT / DIVERGENCE DYNAMIC PRESSURE / REAL / IMAGINARY`` rows.  The same
    ``MACH NUMBER`` marker also exists in SOL145 flutter tables, so a table is
    accepted only when the DIVERGENCE header follows within a few lines.
    """
    lines = data.lines
    total = len(lines)
    out: List[DivergCase] = []
    seen: Dict[Tuple[float, str], DivergCase] = {}
    index = 0
    while index < total:
        match = _MACH_CASE.search(lines[index])
        if not match:
            index += 1
            continue
        window = "\n".join(lines[index:index + 12]).upper()
        if "DIVERGENCE" not in window:
            index += 1
            continue
        mach = fnum(match.group(1))
        method = (match.group(2) or "").strip()
        key = (round(mach, 9), method)
        case = seen.get(key)
        if case is None:
            case = DivergCase(mach=mach, method=method, line=index)
            seen[key] = case
            out.append(case)
        cursor = index + 1
        steps = 0
        while cursor < total and steps < 4000:
            line = lines[cursor]
            upper = line.upper()
            if _MACH_CASE.search(line):
                break
            if "USER INFORMATION" in upper or upper.lstrip().startswith("***"):
                break
            if "DIVERGENCE" in upper and "SUMMARY" in upper:
                break
            tokens = line.split()
            if len(tokens) == 4 and all(is_num(token) for token in tokens):
                try:
                    number = int(tokens[0])
                except (TypeError, ValueError):
                    number = None
                if number is not None and 1 <= number <= 100000:
                    if not any(root.number == number for root in case.roots):
                        case.roots.append(DivergRoot(
                            number, fnum(tokens[1]), fnum(tokens[2]),
                            fnum(tokens[3]), cursor))
            cursor += 1
            steps += 1
        index = cursor if cursor > index else index + 1
    return [case for case in out if case.roots]


def divergence_requested(data: F06Data) -> bool:
    """Cheap detection: Case Control asks for DIVERG or the model echoes it."""
    for section in data.sections:
        if section.kind in ("case_control", "exec_control"):
            for line in data.lines[section.start:section.end + 1]:
                if re.search(r"\bDIVERG\s*=", line, re.I):
                    return True
    # Case Control is always near the top; bound the fallback scan for files
    # whose section markers were not recognised.
    for line in data.lines[:5000]:
        if re.search(r"\bDIVERG\s*=", line, re.I):
            return True
    return any(str(name).upper() == "DIVERG" for name, _count in data.model_summary)


def annotate_flutter_mode_context(data: F06Data) -> int:
    """Attach Mach / velocity / POINT / g to indexed complex eigenvector tables.

    The listing banner does not repeat Mach/velocity, but it does print the
    complex eigenvalue, and the FLUTTER SUMMARY rows carry the same pair plus
    MACH, VELOCITY, POINT and g.  Matching those pairs is exact enough to
    ignore print order and table counts; a run may print branches that have no
    summary row at one condition, which used to disable the whole mapping.
    """
    entries = getattr(data, "flutter_modes", None) or []
    points = getattr(data, "flutter_points", None) or []
    if not entries or not points:
        return 0
    rows: List[Tuple[FlutterPoint, Any]] = []
    machs_at: Dict[float, set] = {}
    for point in points:
        for row in point.rows:
            if row.imag is not None:
                rows.append((point, row))
            if row.velocity is not None and point.mach is not None:
                key = round(float(row.velocity), 6)
                machs_at.setdefault(key, set()).add(point.mach)
    if not rows:
        return 0
    # Search only rows with a nearby imaginary part: a large run has thousands
    # of summary rows per condition.
    rows.sort(key=lambda item: item[1].imag)
    imags = [item[1].imag for item in rows]

    velocities: List[Optional[float]] = []
    used: set = set()
    assigned = 0
    for entry in entries:
        best_velocity = None
        best_point = None
        best_row = None
        best_distance = None
        scale = max(1.0, abs(entry.imag or 0.0))
        tolerance = scale * 0.01
        if entry.imag is None:
            candidates = rows
        else:
            low = bisect.bisect_left(imags, entry.imag - tolerance)
            high = bisect.bisect_right(imags, entry.imag + tolerance)
            candidates = rows[low:high]
        for point, row in candidates:
            distance = ((row.real or 0.0) - (entry.real or 0.0)) ** 2 + \
                       ((row.imag or 0.0) - (entry.imag or 0.0)) ** 2
            if best_distance is None or distance < best_distance:
                best_distance = distance
                best_point, best_row = point, row
        key = (best_point.point if best_point else None,
               round(float(best_row.velocity), 6) if best_row and best_row.velocity is not None else None)
        if (best_row is not None and math.sqrt(best_distance) <= tolerance
                and key not in used):
            used.add(key)
            entry.point = best_point.point
            entry.damping = best_row.damping
            entry.mach = best_point.mach if best_point.mach is not None else (
                next(iter(machs_at.get(round(float(best_row.velocity), 6), set())), None)
                if best_row.velocity is not None else None)
            best_velocity = best_row.velocity
            assigned += 1
        velocities.append(best_velocity)

    # Listings are printed in ascending velocity blocks, so a table without a
    # summary row belongs to the block of the listing just before it.
    for index, entry in enumerate(entries):
        if velocities[index] is not None:
            continue
        previous = next((velocities[j] for j in range(index - 1, -1, -1)
                         if velocities[j] is not None), None)
        following = next((velocities[j] for j in range(index + 1, len(velocities))
                          if velocities[j] is not None), None)
        if previous is not None and (following is None or following >= previous):
            velocities[index] = previous
        elif following is not None:
            velocities[index] = following

    for entry, velocity in zip(entries, velocities):
        entry.velocity = velocity
        if velocity is not None and entry.mach is None:
            values = machs_at.get(round(float(velocity), 6)) or set()
            entry.mach = next(iter(values)) if len(values) == 1 else None

    labelled = sum(1 for entry in entries
                   if entry.velocity is not None or entry.point is not None)
    if assigned == 0 or labelled < len(entries) * 0.5:
        for entry in entries:
            entry.mach = entry.velocity = entry.point = entry.damping = None
        return 0
    return assigned


def fp_num(v: Optional[float], sig: int = 3) -> str:
    if v is None:
        return "-"
    return ("%." + str(sig) + "g") % v


def flutter_summary_table(points: List[FlutterPoint]) -> Table:
    """Compact overview table.

    Kept deliberately to nine columns so that it fits a normal screen and can
    be used as a paper/report figure.  METHOD / NOTE remain available in the
    raw FLUTTER SUMMARY section and in the exported row-level data.
    """
    t = Table("flutter_points", "颤振汇总 (FLUTTER SUMMARY)",
              ["POINT", "M / ρ", "频率范围", "速度范围",
               "g_min", "g_max", "正g采样速度 V*", "样点频率 f*"])
    for p in points:
        fr = ""
        if p.f_min is not None and p.f_max is not None:
            fr = "%.3f ~ %.3f" % (p.f_min, p.f_max)
        vr = ""
        if p.v_min is not None and p.v_max is not None:
            vr = "%.0f ~ %.0f" % (p.v_min, p.v_max)
        mr = ""
        if p.mach is not None or p.rho is not None:
            mr = "%s / %s" % (fp_num(p.mach, 3), fp_num(p.rho, 3))
        t.add([p.point, mr, fr, vr, p.g_min, p.g_max,
               p.v_flutter if p.v_flutter is not None else "",
               p.f_flutter if p.f_flutter is not None else ""],
              p.rows[0].line if p.rows else 0, p.subcase)
    methods = sorted(set(p.method for p in points if p.method))
    if methods:
        t.note = "METHOD: " + " / ".join(methods)
    t.note += "；V* / f* 为正 g 采样点提示，不是插值颤振边界。工况组和分支连续性须另行核对。"
    return t


def parse_flutter_roots(data: F06Data) -> Optional[Table]:
    t = Table("flutter_roots", "非临界实根 (LESS CRITICAL REAL ROOTS)",
              ["LOOP", "Mach", "速度 m/s", "密度", "KFREQ", "阻尼 g",
               "复特征值实部", "复特征值虚部"])
    n = len(data.lines)
    for s in _iter_section(data, "flutter_real_roots"):
        a, b = _section_bounds(s, n)
        loop = mach = vel = rho = None
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln) or not ln.strip():
                continue
            m = re.search(r"LOOP\s+(\d+)\s+MACH\s+VELOCITY\s+DENSITY", ln)
            if m:
                loop = int(m.group(1))
                # values are usually on the next non-empty line
                for j in range(i + 1, min(i + 4, b + 1)):
                    vv = nums(data.lines[j])
                    if len(vv) >= 3:
                        mach, vel, rho = vv[0], vv[1], vv[2]
                        break
                continue
            if loop is None:
                continue
            toks = ln.split()
            if len(toks) >= 4 and all(is_num(x) for x in toks[:4]):
                vals = [fnum(x) for x in toks[:4]]
                t.add([loop, mach, vel, rho] + vals, i, s.subcase)
    return t if t.rows else None


def parse_trim(data: F06Data) -> Optional[Table]:
    t = Table("trim", "配平变量 (AEROELASTIC TRIM VARIABLES)",
              ["ID", "变量", "类型", "配平状态", "数值", "单位", "角度 (deg)"])
    n = len(data.lines)
    pat = re.compile(
        r"^\s*(?:(\d+)\s+)?(\S+)\s{2,}(RIGID BODY|CONTROL SURFACE)\s{2,}"
        r"(FREE|FIXED)\s+(" + FLOAT + r")\s*(\S*)\s*$")
    for s in _iter_section(data, "trim_vars"):
        a, b = _section_bounds(s, n)
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln):
                continue
            m = pat.match(ln)
            if not m:
                continue
            val = fnum(m.group(5))
            unit = m.group(6) or ""
            deg: Any = ""
            if unit.upper().startswith("RAD") and val is not None:
                deg = math.degrees(val)
            t.add([int(m.group(1)) if m.group(1) else "", m.group(2),
                   m.group(3), m.group(4), val, unit, deg], i, s.subcase)
    return t if t.rows else None


def parse_wind(data: F06Data) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    by_subcase: Dict[Optional[int], Dict[str, Any]] = {}
    for s in _iter_section(data, "wind_axes"):
        local = by_subcase.setdefault(s.subcase, {})
        a, b = _section_bounds(s, len(data.lines))
        for i in range(a, b + 1):
            ln = data.lines[i]
            m = re.search(
                r"ANGLE\s+OF\s+ATTACK\s*=\s*(" + FLOAT + r")\s*RADIANS"
                r"\s*\(\s*(" + FLOAT + r")\s*DEGREES\)", ln, re.I)
            if m:
                local["aoa"] = (fnum(m.group(1)), fnum(m.group(2)))
            m = re.search(
                r"ANGLE\s+OF\s+SIDESLIP\s*=\s*(" + FLOAT + r")\s*RADIANS"
                r"\s*\(\s*(" + FLOAT + r")\s*DEGREES\)", ln, re.I)
            if m:
                local["sideslip"] = (fnum(m.group(1)), fnum(m.group(2)))
        out.update(local)
    data.wind_by_subcase = by_subcase
    return out


def parse_conditions(data: F06Data) -> Dict[int, Dict[str, Any]]:
    """Per-SUBCASE flight condition: Mach, dynamic pressure, speed, alpha.

    SOL144 prints ``MACH = ... Q = ...`` next to each subcase's aero tables and
    ``ANGLEA`` in the trim table; some decks also print ``V = ... m/s``.
    """
    out: Dict[int, Dict[str, Any]] = {}
    lines = data.lines
    markers = sorted((line, sid) for line, sid in
                     (getattr(data, "subcase_markers", []) or []) if sid is not None)
    for index, (line, sid) in enumerate(markers):
        # Look *forward* from this subcase's heading: the page header repeats the
        # PREVIOUS case's MACH/Q just above it, so a symmetric window would pick
        # the wrong condition at every Mach change (the label then lies).
        stop = markers[index + 1][0] if index + 1 < len(markers) else len(lines)
        block = " ".join(lines[line:max(line + 1, stop)])
        earlier = " ".join(lines[max(0, line - 40):line])
        item = out.setdefault(sid, {})
        for key, pattern in (("mach", r"\bMACH\s*=\s*(" + FLOAT + r")"),
                             ("q", r"\bQ\s*=\s*(" + FLOAT + r")"),
                             ("v", r"\bV\s*=\s*(" + FLOAT + r")\s*M\s*/\s*S")):
            if key in item:
                continue
            # Headings whose page carries no aero table keep the nearest earlier
            # values, so a condition is never lost.
            match = re.search(pattern, block, re.I) or re.search(pattern, earlier, re.I)
            if match:
                item[key] = fnum(match.group(1))
    trim = getattr(data, "trim", None)
    if trim:
        for row, sid in zip(trim.rows, trim.subcases):
            if sid is None or len(row) < 7:
                continue
            if str(row[1]).strip().upper() != "ANGLEA":
                continue
            item = out.setdefault(sid, {})
            if "alpha" not in item:
                try:
                    item["alpha"] = float(row[6])
                except (TypeError, ValueError):
                    pass
    for sid, info in (getattr(data, "wind_by_subcase", {}) or {}).items():
        if sid is None or not info:
            continue
        item = out.setdefault(sid, {})
        aoa = info.get("aoa")
        if aoa and "alpha" not in item:
            try:
                item["alpha"] = float(aoa[1])
            except (TypeError, ValueError):
                pass
    return {sid: item for sid, item in out.items() if item}


def condition_text(data: F06Data, sid: Optional[int], compact: bool = False) -> str:
    """Readable condition line for the subcase selector and status bar."""
    item = (getattr(data, "conditions", {}) or {}).get(sid or -1, {}) if sid is not None else {}
    parts = []
    if "mach" in item:
        parts.append("M=%s" % fmt_num(item["mach"], 3))
    if "v" in item:
        parts.append("V=%s m/s" % fmt_num(item["v"], 4))
    if "q" in item:
        parts.append("q=%s Pa" % fmt_num(item["q"], 5))
    if "alpha" in item:
        parts.append("α=%s°" % fmt_num(item["alpha"], 3))
    if compact:
        return " ".join(parts)
    return " · ".join(parts)


def parse_derivatives(data: F06Data) -> Optional[Table]:
    t = Table("derivatives", "无量纲稳定性与操纵导数系数",
              ["变量", "系数", "刚性-未样条", "刚性-样条", "弹性-约束",
               "弹性-自由", "惯性-约束", "惯性-自由"])
    n = len(data.lines)
    for s in _iter_section(data, "derivatives"):
        a, b = _section_bounds(s, n)
        cur_var = ""
        started = False
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln):
                continue
            up = ln.upper()
            if "TRIM VARIABLE" in up and "COEFFICIENT" in up:
                started = True
                continue
            if not started:
                continue
            if not ln.strip():
                continue
            # variable name in cols 4..19, coefficient 20..31
            var = ln[4:20].strip() if len(ln) > 4 else ""
            coef = ln[20:32].strip() if len(ln) > 20 else ""
            if coef not in ("CX", "CY", "CZ", "CMX", "CMY", "CMZ"):
                toks = ln.split()
                if len(toks) >= 2 and toks[0] in ("CX", "CY", "CZ", "CMX", "CMY", "CMZ"):
                    coef = toks[0]
                    var = ""
                else:
                    continue
            if var:
                cur_var = var
            vals = ln[32:].split() if len(ln) > 32 else []
            if len(vals) < 6:
                continue
            vals = vals[:6]
            row = [cur_var if var else cur_var, coef]
            for v in vals:
                row.append(fnum(v) if is_num(v) else v)
            t.add(row, i, s.subcase)
    return t if t.rows else None


def parse_monitor(data: F06Data) -> Optional[Table]:
    t = Table("monitor", "监控点总体系数与平衡项",
              ["表", "坐标系", "分量", "刚性气动", "弹性约束增量", "惯性",
               "刚性施加", "约束施加增量", "平衡"])
    n = len(data.lines)
    for kind, label in (("struct_monitor", "结构"), ("aero_monitor", "气动")):
        for s in _iter_section(data, kind):
            a, b = _section_bounds(s, n)
            for i in range(a, b + 1):
                ln = data.lines[i]
                if is_page_header(ln):
                    continue
                m = re.match(r"^\s*(BODY|WIND)\s+(\S+)\s+(.+?)\s*$", ln)
                if not m:
                    continue
                vals = m.group(3).split()
                if len(vals) < 6:
                    continue
                vals = vals[:6]
                row = [label, m.group(1), m.group(2)]
                for v in vals:
                    row.append(fnum(v) if is_num(v) else v)
                t.add(row, i, s.subcase)
    return t if t.rows else None


def parse_integrated(data: F06Data) -> Optional[Table]:
    t = Table("integrated", "监控点积分载荷",
              ["监控点", "坐标系/标签", "分量", "刚性气动", "弹性约束",
               "刚性施加", "约束施加"])
    n = len(data.lines)
    for kind, label in (("struct_integrated", "结构"), ("aero_integrated", "气动")):
        for s in _iter_section(data, kind):
            a, b = _section_bounds(s, n)
            mon = ""
            mon_label = label
            for i in range(a, b + 1):
                ln = data.lines[i]
                if is_page_header(ln):
                    continue
                m = re.search(r"MONITOR\s+POINT\s+NAME\s*=\s*(\S+)", ln)
                if m:
                    mon = m.group(1)
                    continue
                m = re.search(r"LABEL\s*=\s*(.+?)\s*$", ln)
                if m and mon:
                    mon_label = m.group(1).strip()
                    continue
                m = re.match(r"^\s*(CX|CY|CZ|CMX|CMY|CMZ)\s+(.+)$", ln)
                if not m:
                    continue
                vals = m.group(2).split()
                vals = [fnum(v) if is_num(v) else v for v in vals[:4]]
                while len(vals) < 4:
                    vals.append("")
                t.add([mon, label + " / " + mon_label, m.group(1)] + vals, i, s.subcase)
    return t if t.rows else None


def parse_resultants(data: F06Data) -> Dict[str, Table]:
    """OLOAD / SPCFORCE / TRIMMED OLOAD total forces."""
    out: Dict[str, Table] = {}
    n = len(data.lines)
    for kind, title in (("oload", "OLOAD 合力与力矩"),
                        ("trimmed_oload", "配平后 OLOAD 合力与力矩"),
                        ("spcforce", "SPCFORCE 合力与力矩")):
        t = Table(kind, title, ["ID", "T1", "T2", "T3", "R1", "R2", "R3"])
        for s in _iter_section(data, kind):
            a, b = _section_bounds(s, n)
            cur_id = ""
            for i in range(a, b + 1):
                ln = data.lines[i]
                if is_page_header(ln):
                    continue
                m = re.match(r"^\s*0\s+(\d+)\s+(?:FX|FY|FZ|MX|MY|MZ)\b", ln)
                if m:
                    cur_id = int(m.group(1))
                    continue
                m = re.search(r"\bTOTALS\s+(.+)$", ln)
                if m:
                    vals = nums(m.group(1))
                    if len(vals) >= 6:
                        t.add([cur_id] + vals[:6], i, s.subcase)
                if kind == "trimmed_oload":
                    m = re.match(r"^\s*0\s+(\d+)\s+(.+)$", ln)
                    if m and not m.group(1) is None:
                        vals = nums(m.group(2))
                        if len(vals) >= 6:
                            t.add([int(m.group(1))] + vals[:6], i, s.subcase)
        if t.rows:
            out[kind] = t
    return out


def parse_max_tables(data: F06Data) -> Dict[str, Table]:
    out: Dict[str, Table] = {}
    n = len(data.lines)
    for kind, title in (("max_spc", "最大 SPCFORCE"),
                        ("max_disp", "最大位移"),
                        ("max_applied", "最大外加载荷")):
        t = Table(kind, title, ["ID", "T1", "T2", "T3", "R1", "R2", "R3"])
        for s in _iter_section(data, kind):
            a, b = _section_bounds(s, n)
            for i in range(a, b + 1):
                ln = data.lines[i]
                if is_page_header(ln):
                    continue
                m = re.match(r"^\s*0\s+(\d+)\s+(.+)$", ln)
                if not m:
                    continue
                vals = nums(m.group(2))
                if len(vals) >= 6:
                    t.add([int(m.group(1))] + vals[:6], i, s.subcase)
        if t.rows:
            out[kind] = t
    return out


def _parse_vector_table(data: F06Data, kind: str, key: str, title: str) -> Optional[Table]:
    t = Table(key, title, ["节点", "类型", "T1", "T2", "T3", "R1", "R2", "R3"])
    n = len(data.lines)
    for s in _iter_section(data, kind):
        a, b = _section_bounds(s, n)
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln) or not ln.strip():
                continue
            toks = ln.split()
            if len(toks) < 8:
                continue
            if not toks[0].isdigit() or toks[1] not in ("G", "R", "S"):
                continue
            if not all(is_num(x) for x in toks[2:8]):
                continue
            vals = [fnum(x) for x in toks[2:8]]
            t.add([int(toks[0]), toks[1]] + vals, i, s.subcase)
    return t if t.rows else None


def parse_displacement(data: F06Data) -> Optional[Table]:
    return _parse_vector_table(data, "disp", "displacement", "位移向量")


def parse_apres(data: F06Data) -> Optional[Table]:
    t = Table("apres", "气动单元压力",
              ["单元/箱号", "标签", "Cp", "压力"])
    n = len(data.lines)
    for s in _iter_section(data, "apres"):
        a, b = _section_bounds(s, n)
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln):
                continue
            m = re.match(r"^\s*(\d+)\s+(\S+)\s+(" + FLOAT + r")\s+(" + FLOAT + r")\s*$", ln)
            if m:
                t.add([int(m.group(1)), m.group(2), fnum(m.group(3)), fnum(m.group(4))], i, s.subcase)
    return t if t.rows else None


def parse_beam(data: F06Data, kind: str, key: str, title: str,
               columns: List[str], nvals: int) -> Optional[Table]:
    t = Table(key, title, ["单元", "节点", "STAT/DIST"] + columns)
    n = len(data.lines)
    for s in _iter_section(data, kind):
        a, b = _section_bounds(s, n)
        cur = ""
        for i in range(a, b + 1):
            ln = data.lines[i]
            if is_page_header(ln):
                continue
            m = re.match(r"^\s*0\s+(\d+)\s*$", ln)
            if m:
                cur = int(m.group(1))
                continue
            if cur == "":
                continue
            toks = ln.split()
            # tokens: grid, dist, then nvals-1 response values
            if len(toks) < 1 + nvals:
                continue
            if not toks[0].isdigit() or not is_num(toks[1]):
                continue
            # toks[1] is STAT/DIST, toks[2:] are the response values
            vals = [fnum(x) for x in toks[1:1 + nvals]]
            if len(vals) != nvals or any(v is None for v in vals):
                continue
            t.add([cur, int(toks[0]), vals[0]] + vals[1:], i, s.subcase)
    return t if t.rows else None


def parse_model_summary(data: F06Data) -> List[Tuple[str, int]]:
    out: List[Tuple[str, int]] = []
    n = len(data.lines)
    for s in _iter_section(data, "model_summary"):
        a, b = _section_bounds(s, n)
        for i in range(a, min(b, a + 400) + 1):
            ln = data.lines[i]
            if "ENTRY NAME" in ln.upper() or "NUMBER OF ENTRIES" in ln.upper():
                continue
            m = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s+(\d+)\s*$", ln)
            if m:
                out.append((m.group(1), int(m.group(2))))
    return out


# ---------------------------------------------------------------------------
# main entry
# ---------------------------------------------------------------------------
NONLINEAR_BANNER_RE = re.compile(
    r"SUBID\s+(\d+)\s+LOOPID\s+(\d+)\s+LOAD\s+STEP\s+([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)"
    r"\s+LOAD\s+FACTOR\s+([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)")
NONLINEAR_LOADFACTOR_RE = re.compile(r"LOAD\s+FACTOR\s+([-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?)")
NONLINEAR_ITER_RE = re.compile(r"\bITER(?:ATION|S)?\b\s*[=:]?\s*(\d+)", re.I)
NONLINEAR_ITER_ROW_RE = re.compile(
    r"^\s*(\d+)\s+[-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?\s+[-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?\s+"
    r"[-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?\s+[-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?")
NONLINEAR_BAD_RE = re.compile(
    r"(NO|NOT)\s+CONVERG|\bDIVERG(?:ED|ENCE)\b|FAIL(?:ED)?\s+TO\s+CONVERGE|"
    r"NONCONVERGENCE|TOO\s+MANY\s+ITERATIONS", re.I)
NONLINEAR_SUBCASE_RE = re.compile(r"SUBCASE\s+(\d+)")


def parse_nonlinear(data: "F06Data") -> Optional[Table]:
    """Summarise SOL 106 increments, iterations and convergence problems.

    MSC Nastran prints one block per increment::

        SUBCASE        1
        ITERATION TIME ...        LOAD FACTOR   0.1000000
        - - - CONVERGENCE  FACTORS - - -
        0ITERATION  EUI  EPI  EWI  ...
                 1  1.0E+00 ...

    The increment is identified by ``LOAD FACTOR``; iteration rows are counted
    only inside a ``NON-LINEAR ITERATION MODULE OUTPUT`` block so displacement
    or stress tables cannot be mistaken for iterations.  Older/custom formats
    that use a ``LOAD STEP n`` banner are still accepted.
    """
    steps: Dict[Tuple[Optional[int], int], Dict[str, Any]] = {}
    by_factor: Dict[Tuple[Optional[int], int], Dict[str, Any]] = {}
    current = None
    subcase = None
    in_iter = False
    for i, ln in enumerate(data.lines):
        n = norm(ln)
        if "NONLINEARITERATIONMODULEOUTPUT" in n:
            in_iter = True
            continue
        if ("DISPLACEMENTVECTOR" in n or "STRESS" in n or "OLOADRESULTANT" in n
                or "EIGENVALUE" in n):
            in_iter = False
        m = NONLINEAR_SUBCASE_RE.search(ln)
        if m and len(ln) < 130:
            subcase = int(m.group(1))
        m = NONLINEAR_BANNER_RE.search(ln)
        if m:
            subcase = int(m.group(1))
            loop = int(m.group(2))
            try:
                factor = float(m.group(4).replace("D", "E").replace("d", "e"))
            except ValueError:
                factor = 0.0
            fkey = (subcase, int(round(factor * 1e6)))
            if fkey in by_factor:
                current = by_factor[fkey]
                if current["loop"] != loop:
                    steps.pop((subcase, current["loop"]), None)
                current["loop"] = loop
                current["line"] = i + 1
                steps[(subcase, loop)] = current
                continue
            current = {"factor": factor, "loop": loop, "sub": subcase,
                       "line": i + 1, "iter": 0, "bad": []}
            steps[(subcase, loop)] = current
            by_factor[fkey] = current
            continue
        m = NONLINEAR_LOADFACTOR_RE.search(ln)
        if m and ("ITERATIONTIME" in n or in_iter):
            try:
                factor = float(m.group(1).replace("D", "E").replace("d", "e"))
            except ValueError:
                factor = 0.0
            fkey = (subcase, int(round(factor * 1e6)))
            if fkey in by_factor:
                current = by_factor[fkey]
                current["line"] = i + 1
            else:
                loop = int(round(factor * 1000))
                key = (subcase, loop)
                if key not in steps:
                    steps[key] = {"factor": factor, "loop": loop, "sub": subcase,
                                  "line": i + 1, "iter": 0, "bad": []}
                current = steps[key]
                by_factor[fkey] = current
                current["line"] = i + 1
            continue
        if current is None:
            continue
        if in_iter:
            row = NONLINEAR_ITER_ROW_RE.match(ln)
            if row:
                current["iter"] = max(current["iter"], int(row.group(1)))
        if NONLINEAR_BAD_RE.search(ln):
            text = re.sub(r"^\s*[0-9]*\s+", "", ln).strip()[:70]
            if text not in current["bad"]:
                current["bad"].append(text)
    if not steps:
        return None
    ordered = sorted(steps.values(), key=lambda s: ((s["sub"] is None), s["sub"] or 0,
                                                    s["loop"]))
    table = Table("nonlinear", "非线性静力：增量 / 迭代 / 收敛",
                  ["载荷步", "载荷因子", "SUBCASE", "最大迭代", "收敛提示", "行号"])
    bad_total = 0
    max_iter = 0
    for step in ordered:
        bad_total += len(step["bad"])
        max_iter = max(max_iter, step["iter"])
        table.add([step["loop"], "%.4f" % step["factor"],
                   step["sub"] if step["sub"] is not None else "-",
                   step["iter"] or "-",
                   step["bad"][0] if step["bad"] else "未发现收敛警告",
                   step["line"]], step["line"], step["sub"])
    data.nonlinear_info = {"steps": len(ordered), "max_iter": max_iter,
                           "bad": bad_total,
                           "subcases": sorted({s["sub"] for s in ordered
                                               if s["sub"] is not None})}
    return table


def read_f06(path: str) -> Tuple[List[str], str, int]:
    with open(path, "rb") as fh:
        raw = fh.read()
    size = len(raw)
    enc = "utf-8"
    text = None
    for candidate in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            text = raw.decode(candidate)
            enc = candidate
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("latin-1", errors="replace")
        enc = "latin-1"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    lines = [ln.rstrip() for ln in lines]
    return lines, enc, size


def parse_f06(path: str) -> F06Data:
    import time
    t0 = time.time()
    data = F06Data(path=path)
    data.lines, data.encoding, data.size = read_f06(path)
    data.title, data.subtitle, data.sol = _detect_meta(data.lines)
    data.pages, data.page_starts = _detect_pages(data.lines)
    markers = _detect_subcase_markers(data.lines)
    data.subcase_markers = markers
    data.subcases = sorted({n for _, n in markers})
    data.sections = _detect_sections(data.lines, markers)
    data.messages = _detect_messages(data.lines)

    label = {
        103: "SOL 103 正态模态",
        106: "SOL 106 非线性静力",
        144: "SOL 144 静气动弹性配平",
        145: "SOL 145 颤振",
    }.get(data.sol or -1, ("SOL %s" % data.sol) if data.sol else "未知求解序列")
    data.analysis_label = label

    # job status
    for i, ln in enumerate(data.lines):
        if "END OF JOB" in ln.upper():
            data.end_of_job_line = i
    fatal = data.fatal_count()
    warn = data.warning_count()
    if fatal:
        data.status = "fatal"
        data.status_text = "%d 条 FATAL" % fatal
        if data.end_of_job_line is not None:
            data.status_text += "（文件仍有 END OF JOB）"
        else:
            data.status_text += "，且未出现 END OF JOB（输出在错误后中断）"
    elif data.end_of_job_line is None:
        data.status = "incomplete"
        data.status_text = "未出现 END OF JOB，文件可能被截断"
    elif warn:
        data.status = "warning"
        data.status_text = "正常结束，但有 %d 条警告" % warn
    else:
        data.status = "ok"
        data.status_text = "正常结束（END OF JOB）"

    # isolated parsers
    def safe(name, fn, *args):
        try:
            return fn(data, *args)
        except Exception as exc:  # noqa: BLE001
            data.parse_errors.append("%s: %s" % (name, exc))
            return None

    data.model_summary = parse_model_summary(data) or []
    data.aero_ref = parse_aero_ref(data.lines)
    data.divergence_requested = divergence_requested(data)
    if data.divergence_requested:
        data.divergence = safe("divergence", parse_divergence) or []
    data.flutter_modes = safe("flutter_modes", index_flutter_modes) or []
    data.eigenvalues = safe("eigenvalues", parse_real_eigenvalues)
    data.modes = safe("modes", parse_modes) or []
    data.flutter_points = safe("flutter", parse_flutter) or []
    try:
        annotate_flutter_mode_context(data)
    except Exception as exc:  # noqa: BLE001
        data.parse_errors.append("flutter_mode_context: %s" % exc)
    data.flutter_roots = safe("flutter_roots", parse_flutter_roots)
    data.trim = safe("trim", parse_trim)
    data.wind = parse_wind(data) or {}
    data.conditions = parse_conditions(data)
    data.derivatives = safe("derivatives", parse_derivatives)
    data.monitor = safe("monitor", parse_monitor)
    data.integrated = safe("integrated", parse_integrated)
    data.resultants = parse_resultants(data) or {}
    data.max_tables = parse_max_tables(data) or {}
    data.displacement = safe("displacement", parse_displacement)
    data.beam_force = safe("beam_force", parse_beam, "beam_force", "beam_force",
                           "梁单元内力（CBEAM）",
                           ["M1", "M2", "V1", "V2", "轴力", "扭矩", "翘曲扭矩"], 8)
    data.beam_stress = safe("beam_stress", parse_beam, "beam_stress", "beam_stress",
                            "梁单元应力（CBEAM）",
                            ["SXC", "SXD", "SXE", "SXF", "S-MAX", "S-MIN"], 7)
    data.apres = safe("apres", parse_apres)
    data.nonlinear = safe("nonlinear", parse_nonlinear)

    data.max_info = _derive_max_info(data)
    data.parse_seconds = time.time() - t0
    return data


def _derive_max_info(data: F06Data) -> Dict[str, Any]:
    info: Dict[str, Any] = {}
    # maximum displacement from the displacement vector
    if data.displacement and data.displacement.rows:
        best_t = (0.0, 0)
        best_t3 = (0.0, 0)
        best_r2 = (0.0, 0)
        for row, line in zip(data.displacement.rows, data.displacement.lines):
            gid = row[0]
            vals = row[2:8]
            trans = math.sqrt(sum((v or 0.0) ** 2 for v in vals[:3]))
            if trans > best_t[0]:
                best_t = (trans, gid)
            if abs(vals[2] or 0.0) > abs(best_t3[0]):
                best_t3 = (vals[2] or 0.0, gid)
            if abs(vals[4] or 0.0) > abs(best_r2[0]):
                best_r2 = (vals[4] or 0.0, gid)
        info["max_translation"] = best_t[0]
        info["max_translation_grid"] = best_t[1]
        info["max_t3"] = best_t3[0]
        info["max_t3_grid"] = best_t3[1]
        info["max_r2"] = best_r2[0]
        info["max_r2_grid"] = best_r2[1]
    # beam extremes
    if data.beam_force and data.beam_force.rows:
        try:
            m1 = max(data.beam_force.rows, key=lambda r: abs(r[3] or 0.0))
            tq = max(data.beam_force.rows, key=lambda r: abs(r[8] or 0.0))
            info["max_m1"] = (m1[3], m1[0], m1[1])
            info["max_torque"] = (tq[8], tq[0], tq[1])
        except Exception:
            pass
    # modal frequency stats
    if data.eigenvalues:
        fs = []
        rigid = 0
        for r in data.eigenvalues.rows:
            f = r[4]
            if f is None:
                continue
            if abs(f) < 1e-6:
                rigid += 1
            else:
                fs.append(f)
        info["mode_count"] = len(data.eigenvalues.rows)
        info["rigid_count"] = rigid
        if fs:
            info["f_min"] = min(fs)
            info["f_max"] = max(fs)
    # monitor coefficient lookup (CL/CD/CM-PITCH)
    if data.monitor:
        for r in data.monitor.rows:
            if r[0] == "结构" and r[2] in ("CL", "CD", "CM-PITCH", "CMY"):
                info.setdefault("coeff", {})[r[2]] = r[8]
    # flutter stats
    if data.flutter_points:
        vs = [p.v_max for p in data.flutter_points if p.v_max is not None]
        info["flutter_point_count"] = len(data.flutter_points)
        if vs:
            info["flutter_v_max"] = max(vs)
        gs = [p.g_min for p in data.flutter_points if p.g_min is not None]
        if gs:
            info["flutter_g_min"] = min(gs)
        cand = [p for p in data.flutter_points if p.v_flutter is not None]
        if cand:
            p = min(cand, key=lambda x: x.v_flutter or 1e30)
            info["flutter_first"] = (p.point, p.v_flutter, p.f_flutter)
    # trim angle
    if data.trim:
        for r in data.trim.rows:
            if r[1] == "ANGLEA" and r[6] != "":
                info["aoa_deg"] = r[6]
    return info


# ---------------------------------------------------------------------------
# CLI for quick checks
# ---------------------------------------------------------------------------
def dump_summary(path: str) -> None:
    d = parse_f06(path)
    print("file      :", os.path.basename(path))
    print("size      :", d.size, "bytes,", len(d.lines), "lines,", d.encoding)
    print("sol       :", d.sol)
    print("title     :", d.title)
    print("subtitle  :", d.subtitle)
    print("status    :", d.status, "| end_of_job =", d.end_of_job_line is not None)
    print("messages  : fatal=%d warning=%d info=%d" %
          (d.fatal_count(), d.warning_count(), d.info_count()))
    print("sections  :", len(d.sections))
    print("model     :", d.model_summary[:8])
    if d.eigenvalues:
        print("modes     :", len(d.eigenvalues.rows),
              "rows; cycles range =",
              d.max_info.get("f_min"), "..", d.max_info.get("f_max"), "Hz")
    if d.modes:
        print("mode vecs :", len(d.modes), "points/mode", len(d.modes[0].rows))
    if d.flutter_points:
        print("flutter   :", len(d.flutter_points), "points")
        for p in d.flutter_points[:4]:
            print("   point %d M=%s rho=%s f=%s..%s V=%s..%s gmin=%s gmax=%s Vf=%s" %
                  (p.point, p.mach, p.rho, p.f_min, p.f_max, p.v_min, p.v_max,
                   p.g_min, p.g_max, p.v_flutter))
    for name in ("trim", "derivatives", "monitor", "integrated", "displacement",
                 "beam_force", "beam_stress", "apres"):
        t = getattr(d, name)
        if t:
            print("%-12s: %d rows" % (name, len(t.rows)))
    print("resultants:", {k: len(v.rows) for k, v in d.resultants.items()})
    print("max tables:", {k: len(v.rows) for k, v in d.max_tables.items()})
    print("max info  :", d.max_info)
    if d.parse_errors:
        print("parse errs:", d.parse_errors)


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        dump_summary(p)
        print("-" * 70)
