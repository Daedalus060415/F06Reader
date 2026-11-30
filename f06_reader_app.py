#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F06 Reader - a GUI reader for MSC/NX Nastran .f06 output files.

Run:  python f06_reader_app.py [file.f06]
"""

from __future__ import annotations

import csv
import importlib.util
import math
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

# parser is in the same folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import f06_parser as fp  # noqa: E402
import f06_i18n as i18n  # noqa: E402

# ---------------------------------------------------------------------------
# palette / fonts
# ---------------------------------------------------------------------------
BG = "#f4f6f9"
CARD = "#ffffff"
HEADER = "#0f2742"
HEADER_2 = "#153454"
TEXT = "#0f172a"
MUTED = "#64748b"
BORDER = "#e2e8f0"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
GREEN = "#059669"
GREEN_BG = "#dcfce7"
AMBER = "#b45309"
AMBER_BG = "#fef3c7"
RED = "#b91c1c"
RED_BG = "#fee2e2"
BLUE_BG = "#dbeafe"
ROW_ALT = "#f8fafc"
SELECT_BG = "#dbeafe"

UI_FONT = ("Microsoft YaHei UI", 11)
UI_FONT_SM = ("Microsoft YaHei UI", 10)
UI_FONT_B = ("Microsoft YaHei UI", 11, "bold")
TITLE_FONT = ("Microsoft YaHei UI", 16, "bold")
MONO_FONT = ("Consolas", 11)
MONO_FONT_SM = ("Consolas", 10)
HAS_MPL = importlib.util.find_spec("matplotlib") is not None


def font_ok(font_name: str) -> bool:
    try:
        import tkinter.font as tkfont
        return font_name in tkfont.families()
    except Exception:
        return False


def setup_matplotlib() -> None:
    """Use a Chinese-capable font for embedded charts."""
    import matplotlib
    from matplotlib import font_manager
    win = os.environ.get("WINDIR", r"C:\Windows")
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
        path = os.path.join(win, "Fonts", name)
        if os.path.exists(path):
            try:
                font_manager.fontManager.addfont(path)
            except Exception:
                pass
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = [
        "Microsoft YaHei", "SimHei", "SimSun", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def human_size(n: int) -> str:
    if n < 1024:
        return "%d B" % n
    if n < 1024 * 1024:
        return "%.1f KB" % (n / 1024.0)
    return "%.2f MB" % (n / 1024.0 / 1024.0)


def short_path(path: str, n: int = 70) -> str:
    if len(path) <= n:
        return path
    return path[:12] + " ... " + path[-(n - 18):]


def safe_text(s: Any) -> str:
    if s is None:
        return ""
    if isinstance(s, float):
        return fp.fmt_num(s)
    return str(s)


def sci_text(s: Any, decimals: int = 4) -> str:
    """Fixed scientific notation for eigenvector components."""
    if s is None:
        return ""
    if isinstance(s, float):
        return ("%." + str(decimals) + "e") % s
    return str(s)


def csv_cell(v: Any, scientific: bool = False) -> str:
    if isinstance(v, float):
        return sci_text(v) if scientific else fp.fmt_num(v, 10)
    return "" if v is None else str(v)


def disp_width(s: Any) -> int:
    """Approximate display width in 'characters' (CJK counts as 2)."""
    w = 0
    for ch in str(s):
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


# Table alignment is display-only and is determined from the complete table,
# never from a filtered/sorted slice. The same rules apply to overview previews.
_CENTER_COLUMNS = {
    'id', 'point', 'loop', 'mode', 'mode number', 'extract. order', 'grid',
    'element', 'element/box', 'element/box id', 'type', 'trim status', 'axis',
    'component', 'code', 'line', 'severity',
    '模态', '模态号', '提取序号', '节点', '单元', '单元/箱号', '类型', '模态类型',
    '配平状态', '坐标系', '分量', '编号', '行号', '级别',
}
_MEASURE_COLUMNS = {
    'm / ρ', '频率范围', '速度范围', '颤振速度 vf', '颤振频率', '数值', '角度 (deg)',
    'elastic frequency range', 'velocity range', 'flutter speed vf', 'flutter freq.',
    'value', 'angle (deg)', 'g_min', 'g_max', 'freq range', 'vel range', 'f(vf)', 'vf',
}
_TEXT_COLUMNS = {'变量','系数','单位','标签','表','监控点','坐标系/标签',
                 'variable','coefficient','unit','units','label','table','monitor point','axis/label','axis / label'}
_NUMBER_CELL = re.compile(r'^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[EeDd]?[+-]?[0-9]+)?$')

def table_column_anchor(table, index):
    """Left-align prose, center identifiers/categories, right-align measurements."""
    header=str(table.columns[index]).strip().casefold()
    if header in _CENTER_COLUMNS:return 'center'
    if header in _MEASURE_COLUMNS:return 'e'
    if header in _TEXT_COLUMNS:return 'w'
    values=[row[index] for row in table.rows if index<len(row)]
    populated=[value for value in values if value is not None and str(value).strip() not in ('','-','--','—')]
    if populated:
        def numeric(value):
            if isinstance(value,(int,float)) and not isinstance(value,bool):return True
            if isinstance(value,str):
                parts=re.split(r'\s*[~～]\s*',value.strip())
                return all(_NUMBER_CELL.fullmatch(part) for part in parts)
            return False
        if all(numeric(value) for value in populated):return 'e'
    return 'w'


class ScrollFrame(ttk.Frame):
    """A vertically scrollable frame."""

    def __init__(self, master, bg: str = BG, **kw):
        super().__init__(master, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _on_inner(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._win, width=event.width)

    def _wheel(self, event):
        if self.canvas.winfo_exists():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def reset(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)


def card(master, title: str = "", bg: str = CARD, pad: int = 14) -> tk.Frame:
    outer = tk.Frame(master, bg=bg, highlightbackground=BORDER, highlightthickness=1)
    inner = tk.Frame(outer, bg=bg, padx=pad, pady=pad)
    inner.pack(fill="both", expand=True)
    if title:
        tk.Label(inner, text=title, bg=bg, fg=TEXT, font=UI_FONT_B,
                 anchor="w").pack(fill="x", pady=(0, 8))
    return outer, inner


# ---------------------------------------------------------------------------
# table view
# ---------------------------------------------------------------------------
class TableView(ttk.Frame):
    MAX_ROWS = 6000

    def __init__(self, master, app):
        super().__init__(master, style="Content.TFrame")
        self.app = app
        self.table: Optional[fp.Table] = None
        self.view_rows: List[List[Any]] = []
        self.view_lines: List[int] = []
        self.view_flags: List[bool] = []
        self.table_flags: List[bool] = []
        self._sort_col = None
        self._sort_rev = False
        self._filter_after = None
        self._destroyed = False

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=18, pady=(14, 6))
        self.title_lbl = tk.Label(head, text="", bg=BG, fg=TEXT, font=TITLE_FONT, anchor="w")
        self.title_lbl.pack(side="left")
        self.note_lbl = tk.Label(head, text="", bg=BG, fg=MUTED, font=UI_FONT_SM, anchor="w")
        self.note_lbl.pack(side="left", padx=(12, 0), pady=(6, 0))

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=18, pady=(0, 6))
        tk.Label(bar, text="筛选:", bg=BG, fg=MUTED, font=UI_FONT_SM).pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_entry = ttk.Entry(bar, textvariable=self.filter_var, width=20)
        self.filter_entry.pack(side="left", padx=(6, 6))
        self.filter_var.trace_add("write", lambda *a: self._schedule_filter())
        ttk.Button(bar, text="清空", command=lambda: self.filter_var.set("")).pack(side="left")
        self.extra = tk.Frame(bar, bg=BG)
        self.extra.pack(side="left", padx=(12, 0))
        ttk.Button(bar, text="复制", command=self.copy_rows).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="导出CSV", command=self.export_csv).pack(side="right")

        body = tk.Frame(self, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        self.tree = ttk.Treeview(body, show="headings", selectmode="browse")
        self.vsb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.hsb = ttk.Scrollbar(body, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=self.vsb.set, xscrollcommand=self.hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.hsb.grid(row=1, column=0, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.tree.tag_configure("odd", background=ROW_ALT)
        self.tree.tag_configure("neg", foreground=RED)
        self.tree.tag_configure("warn", background="#fff7ed")
        self.tree.tag_configure("pos", foreground=GREEN)
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Return>", self._on_double)

        self.footer = tk.Label(self, text="", bg=BG, fg=MUTED, font=UI_FONT_SM, anchor="w")
        self.footer.pack(fill="x", padx=18, pady=(0, 8))

    # -- public ------------------------------------------------------------
    def show(self, table: fp.Table, note: str = "", keep_extra: bool = False):
        table = i18n.localize_table(table)
        self.table = table
        self._sort_col = None
        self._sort_rev = False
        if not keep_extra:
            for w in self.extra.winfo_children():
                w.destroy()
        self.filter_var.set("")
        self.title_lbl.configure(text=table.title)
        self.note_lbl.configure(text=note or table.note)
        self.view_rows = list(table.rows)
        self.view_lines = list(table.lines)
        self.view_flags = list(table.row_flags)
        if len(self.view_flags) < len(self.view_rows):
            self.view_flags += [""] * (len(self.view_rows) - len(self.view_flags))
        self.table_flags = list(self.view_flags)
        self._rebuild()

    # -- internals ---------------------------------------------------------
    def _schedule_filter(self):
        if self._filter_after:
            self.after_cancel(self._filter_after)
        self._filter_after = self.after(180, self._apply_filter)

    def _apply_filter(self):
        self._filter_after = None
        if self._destroyed or not self.table:
            return
        q = self.filter_var.get().strip().lower()
        rows, lines, flags = [], [], []
        for idx, (r, ln) in enumerate(zip(self.table.rows, self.table.lines)):
            if not q or any(q in self._cell_text(v).lower() for v in r):
                rows.append(r)
                lines.append(ln)
                flags.append(self.table_flags[idx] if idx < len(self.table_flags) else False)
        self.view_rows, self.view_lines, self.view_flags = rows, lines, flags
        self._rebuild()

    def _cell_text(self, value: Any) -> str:
        if self.table is not None and self.table.scientific and isinstance(value, float):
            return sci_text(value)
        return safe_text(value)

    def _rebuild(self):
        if not self.table:
            return
        cols = self.table.columns
        self.tree.delete(*self.tree.get_children())
        # column widths (CJK-aware, otherwise Chinese headers get clipped)
        widths = []
        for ci, col in enumerate(cols):
            mx = disp_width(col) + 1
            for r in self.view_rows[:400]:
                if ci < len(r):
                    mx = max(mx, disp_width(self._cell_text(r[ci])))
            cap = 130 if len(cols) >= 8 else 420
            widths.append(max(96, min(cap, mx * 10 + 30)))
        # compact overview tables get explicit widths so the printed values
        # (especially "55.544 ~ 209.691") are not clipped
        if self.table.key == "flutter_points" and len(widths) >= 8:
            widths = [80, 100, 190, 130, 140, 140, 130, 120]
        self.tree.configure(columns=[("c%d" % i) for i in range(len(cols))])
        for i, col in enumerate(cols):
            anchor = table_column_anchor(self.table,i)
            self.tree.heading("c%d" % i, text=str(col), anchor=anchor,
                              command=lambda c=i: self._sort_by(c))
            self.tree.column("c%d" % i, width=widths[i], minwidth=60,
                             anchor=anchor, stretch=False)
        limit = min(len(self.view_rows), self.MAX_ROWS)
        for ridx in range(limit):
            row = self.view_rows[ridx]
            vals = [self._cell_text(v) for v in row]
            tags = []
            if ridx % 2 == 1:
                tags.append("odd")
            if ridx < len(self.view_flags) and self.view_flags[ridx]:
                tags.append(self.view_flags[ridx])
            # colour obvious negative damping / positive flutter rows
            for v in row:
                if isinstance(v, float) and v < -1e-3 and "g" in str(cols[2] if len(cols) > 2 else "").lower():
                    pass
            self.tree.insert("", "end", iid=str(ridx), values=vals, tags=tags)
        shown = limit
        total = len(self.table.rows)
        filtered = len(self.view_rows)
        if filtered != total:
            count_text = i18n.L("筛选 %d / %d 行", "Filtered %d / %d rows") % (filtered, total)
        else:
            count_text = i18n.L("%d 行", "%d rows") % total
        extra = ""
        if filtered > limit:
            extra = i18n.L("（为性能只显示前 %d 行；请用筛选缩小范围）",
                           " (first %d rows only; narrow with the filter)") % limit
        self.footer.configure(
            text=count_text + i18n.L(" · 双击行可跳到 f06 原文对应行",
                                     " · double-click a row to locate it in the raw file") + extra)
        i18n.translate_widgets(self)

    def _is_numeric_col(self, ci: int) -> bool:
        if not self.view_rows:
            return False
        vals = [r[ci] for r in self.view_rows[:30] if ci < len(r)]
        nums = [v for v in vals if isinstance(v, (int, float))]
        return len(nums) >= max(1, len(vals) // 2)

    def _sort_by(self, col: int):
        if not self.table:
            return
        if self._sort_col == col:
            self._sort_rev = not self._sort_rev
        else:
            self._sort_col, self._sort_rev = col, False

        def key(pair):
            v = pair[0][col] if col < len(pair[0]) else ""
            if isinstance(v, (int, float)):
                return (0, float(v))
            return (1, safe_text(v).lower())

        pairs = list(zip(self.view_rows, self.view_lines, self.view_flags))
        pairs.sort(key=lambda p: key((p[0], p[1])), reverse=self._sort_rev)
        self.view_rows = [p[0] for p in pairs]
        self.view_lines = [p[1] for p in pairs]
        self.view_flags = [p[2] for p in pairs]
        self._rebuild()

    def _selected_row(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            return int(sel[0])
        except ValueError:
            return None

    def _on_double(self, _event=None):
        ridx = self._selected_row()
        if ridx is None or ridx >= len(self.view_lines):
            return
        line = self.view_lines[ridx]
        if line >= 0:
            self.app.open_raw(line, i18n.L("表: %s", "Table: %s")
                          % (self.table.title if self.table else ""))

    def destroy(self):
        self._destroyed = True
        if self._filter_after:
            try:
                self.after_cancel(self._filter_after)
            except Exception:
                pass
            self._filter_after = None
        super().destroy()

    def copy_rows(self):
        if not self.table:
            return
        rows = []
        rows.append("\t".join(str(c) for c in self.table.columns))
        for r in self.view_rows:
            rows.append("\t".join(self._cell_text(v) for v in r))
        self.clipboard_clear()
        self.clipboard_append("\n".join(rows))
        self.app.set_status(i18n.L("已复制 %d 行到剪贴板", "Copied %d rows to clipboard")
                            % len(self.view_rows))

    def export_csv(self):
        if not self.table:
            return
        path = filedialog.asksaveasfilename(
            title="导出 CSV", defaultextension=".csv",
            initialfile=re.sub(r"[^\w\-]+", "_", self.table.key) + ".csv",
            filetypes=[("CSV", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(self.table.columns + [i18n.L("源行号", "SOURCE LINE")])
                for r, ln in zip(self.view_rows, self.view_lines):
                    w.writerow([csv_cell(v, getattr(self.table, "scientific", False))
                                for v in r] + [ln + 1 if ln >= 0 else ""])
            self.app.set_status(i18n.L("已导出: ", "Exported: ") + path)
        except Exception as exc:
            messagebox.showerror(i18n.L("导出失败", "Export failed"), str(exc))


# ---------------------------------------------------------------------------
# chart view
# ---------------------------------------------------------------------------
class ChartView(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, style="Content.TFrame")
        self.app = app
        self.fig = None
        self.canvas = None
        self.kind = ""
        self.mode_var = tk.StringVar()
        self.include_rigid = tk.BooleanVar(value=True)
        self.log_x = tk.BooleanVar(value=False)
        self.root_plane = tk.StringVar(value="complex")
        self.root_branch = tk.StringVar(value="ALL")
        self.flutter_branch = tk.StringVar(value="ALL")
        # View-owned widgets packed outside plot_holder (e.g. the divergence
        # explanation rows) are destroyed together with the plot.
        self._extra_widgets = []

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=18, pady=(14, 4))
        self.title_lbl = tk.Label(head, text="", bg=BG, fg=TEXT, font=TITLE_FONT, anchor="w")
        self.title_lbl.pack(side="left")
        self.ctrl = tk.Frame(self, bg=BG)
        self.ctrl.pack(fill="x", padx=18, pady=(0, 4))
        self.save_btn = ttk.Button(self.ctrl, text=i18n.L("保存图片", "Save figure"),
                                   command=self.save_png)
        self.save_btn.pack(side="right")

        self.plot_holder = tk.Frame(self, bg=CARD, highlightbackground=BORDER,
                                    highlightthickness=1)
        self.plot_holder.pack(fill="both", expand=True, padx=18, pady=(0, 10))

    def _clear_ctrl(self):
        for w in self.ctrl.winfo_children():
            if w is not self.save_btn:
                w.destroy()

    def destroy(self):
        self._clear_plot()
        super().destroy()

    def _clear_plot(self):
        for widget in getattr(self, "_extra_widgets", []):
            try:
                widget.destroy()
            except tk.TclError:
                pass
        self._extra_widgets = []
        dashboard=getattr(self,'_flutter_dashboard',None)
        if dashboard is not None:dashboard.close();self._flutter_dashboard=None
        if self.canvas is not None:
            idle=getattr(self.canvas,'_idle_draw_id',None)
            if idle:
                try:self.canvas.get_tk_widget().after_cancel(idle)
                except tk.TclError:pass
            self.canvas.get_tk_widget().destroy()
            self.canvas = None
        for w in self.plot_holder.winfo_children():
            w.destroy()
        if self.fig is not None:
            try:
                import matplotlib.pyplot as plt
                plt.close(self.fig)
            except Exception:
                pass
            self.fig = None

    def _new_fig(self, w=10.0, h=5.8):
        import matplotlib
        matplotlib.use("TkAgg")
        setup_matplotlib()
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        self.fig = Figure(figsize=(w, h), dpi=100, facecolor=CARD)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.plot_holder)
        NavigationToolbar2Tk(self.canvas,self.plot_holder)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        return self.fig

    @staticmethod
    def _style_axes(ax):
        ax.set_facecolor("white")
        ax.grid(True, color="#e5eaf1", linewidth=0.8)
        for sp in ax.spines.values():
            sp.set_color("#cbd5e1")
        ax.tick_params(colors="#475569", labelsize=8)

    @staticmethod
    def _branch_label(point):
        return ('SUBCASE %s / '%point.subcase if point.subcase is not None else '')+'POINT %s'%point.point

    # -- flutter -----------------------------------------------------------
    def show_flutter(self, data: fp.F06Data):
        from f06_flutter_plot import show
        show(self,data,'flutter')

    def show_root_locus(self, data: fp.F06Data):
        from f06_flutter_plot import show
        show(self,data,'root_locus')

    def show_static_sweep(self, data: fp.F06Data):
        from f06_static_sweep_plot import show
        show(self, data)

    def show_divergence(self, data: fp.F06Data):
        from f06_divergence_view import show
        show(self, data)

    # -- eigen frequencies -------------------------------------------------
    def show_eigen(self, data: fp.F06Data):
        self.kind = "eigen"
        self._clear_ctrl()
        self._clear_plot()
        self.title_lbl.configure(text=i18n.L("模态频率分布", "Modal frequency distribution"))
        if not data.eigenvalues or not data.eigenvalues.rows:
            self._empty(i18n.L("未解析到 REAL EIGENVALUES", "No REAL EIGENVALUES found"))
            return
        rows = data.eigenvalues.rows[:60]
        modes = [int(r[0]) for r in rows]
        freqs = [float(r[4] or 0.0) for r in rows]
        cols = ["#94a3b8" if abs(f) < 1e-6 else "#2563eb" for f in freqs]
        fig = self._new_fig(10.8, 5.6)
        ax = fig.add_subplot(111)
        ax.bar(modes, freqs, color=cols, width=0.7, edgecolor="white", linewidth=0.4)
        ax.set_xlabel(i18n.L("模态号", "Mode number"), fontsize=11)
        ax.set_ylabel(i18n.L("频率 Hz", "Frequency (Hz)"), fontsize=11)
        ax.set_title(i18n.L("模态频率（灰色=刚体/零频，蓝色=弹性）",
                            "Modal frequencies (grey = rigid/zero, blue = elastic)"),
                     fontsize=12)
        self._style_axes(ax)
        if len(modes) <= 40:
            ax.set_xticks(modes)
            ax.set_xticklabels([str(m) for m in modes], fontsize=9)
        step = max(1, len(modes) // 20)
        for x, y in zip(modes, freqs):
            if y > 0 and (x % step == 0 or x == modes[-1]):
                ax.annotate("%.3g" % y, (x, y), textcoords="offset points",
                            xytext=(0, 3), ha="center", fontsize=8, color="#475569")
        fig.subplots_adjust(left=0.08, right=0.98, top=0.90, bottom=0.12)
        self.canvas.draw()

    # -- mode shape --------------------------------------------------------
    def show_mode_shape(self, data: fp.F06Data, start_mode: int = 0):
        self.kind = "mode"
        self._clear_ctrl()
        self._clear_plot()
        self.title_lbl.configure(text=i18n.L("模态振型", "Mode shape (REAL EIGENVECTOR)"))
        if not data.modes:
            self._empty(i18n.L("未解析到 REAL EIGENVECTOR", "No REAL EIGENVECTOR found"))
            return
        labels = ["%d  (%.4g Hz)" % (m.mode, m.cycles or 0.0) for m in data.modes]
        cb = ttk.Combobox(self.ctrl, values=labels, state="readonly", width=18)
        cb.pack(side="left")
        start_mode = max(0, min(start_mode, len(data.modes) - 1))
        cb.current(start_mode)
        ttk.Label(self.ctrl, text=i18n.L(
            "横轴=节点号；T3 与合成平动幅值",
            "x-axis = file order; T3 and resultant translation"),
            background=BG, foreground=MUTED, font=UI_FONT_SM).pack(side="left", padx=(10, 0))

        def draw(_event=None):
            idx = cb.current() if cb.current() >= 0 else 0
            m = data.modes[idx]
            self._clear_plot()
            fig = self._new_fig(10.8, 5.8)
            ax = fig.add_subplot(111)
            xs = list(range(len(m.rows)))
            t3 = [r[4] or 0.0 for r in m.rows]
            mag = [(sum((v or 0.0) ** 2 for v in r[2:5])) ** 0.5 for r in m.rows]
            ax.plot(xs, t3, "-", lw=1.1, color="#2563eb", label="T3")
            ax.plot(xs, mag, "-", lw=1.0, color="#dc2626", alpha=0.8, label="|T| 合成")
            ax.axhline(0, color="#334155", lw=0.8)
            ax.set_xlabel(i18n.L("节点序号（按文件顺序；不是 GRID ID）",
                                 "Grid sequence in file (not GRID ID)"), fontsize=11)
            ax.set_ylabel(i18n.L("幅值（模型单位）", "Amplitude (model units)"), fontsize=11)
            ax.set_title(i18n.L(
                "模态 %d   f=%.6g Hz   max|T|=%.4g @ GRID %d   max|T3|=%.4g @ GRID %d",
                "Mode %d   f=%.6g Hz   max|T|=%.4g @ GRID %d   max|T3|=%.4g @ GRID %d")
                % (m.mode, m.cycles or 0.0, m.max_translation,
                   m.max_translation_grid, abs(m.max_t3), m.max_t3_grid), fontsize=12)
            ax.legend(fontsize=10, frameon=False)
            self._style_axes(ax)
            fig.subplots_adjust(left=0.08, right=0.98, top=0.90, bottom=0.12)
            self.canvas.draw()
            i18n.translate_widgets(self)

        cb.bind("<<ComboboxSelected>>", draw)
        draw()

    def _empty(self, msg: str):
        tk.Label(self.plot_holder, text=msg, bg=CARD, fg=MUTED,
                 font=UI_FONT).pack(expand=True)

    def save_png(self):
        if not self.fig:
            return
        path = filedialog.asksaveasfilename(
            title="保存图片", defaultextension=".png",
            initialfile="f06_%s.png" % (self.kind or "chart"),
            filetypes=[("PNG", "*.png"), ("PDF", "*.pdf"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.fig.savefig(path, dpi=150)
            self.app.set_status(i18n.L("已保存图片: ", "Figure saved: ") + path)
        except Exception as exc:
            messagebox.showerror(i18n.L("保存失败", "Save failed"), str(exc))


# ---------------------------------------------------------------------------
# raw text view
# ---------------------------------------------------------------------------
class RawView(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, style="Content.TFrame")
        self.app = app
        self.data: Optional[fp.F06Data] = None
        self._query = ""
        self._loaded = False

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=18, pady=(14, 4))
        self.title_lbl = tk.Label(head, text="原始文件", bg=BG, fg=TEXT,
                                  font=TITLE_FONT, anchor="w")
        self.title_lbl.pack(side="left")
        self.note_lbl = tk.Label(head, text="", bg=BG, fg=MUTED,
                                 font=UI_FONT_SM, anchor="w")
        self.note_lbl.pack(side="left", padx=(12, 0), pady=(6, 0))

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=18, pady=(0, 6))
        ttk.Label(bar, text=i18n.L("跳转至行:", "Go to line:"), background=BG,
                  foreground=MUTED, font=UI_FONT_SM).pack(side="left")
        self.goto_var = tk.StringVar()
        ent = ttk.Entry(bar, textvariable=self.goto_var, width=9)
        ent.pack(side="left", padx=(5, 4))
        ent.bind("<Return>", lambda e: self._goto_entry())
        ttk.Button(bar, text="跳转", command=self._goto_entry).pack(side="left")
        ttk.Button(bar, text="跳到首个结果", command=self.goto_first_result).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="文件开头", command=lambda: self.jump(0)).pack(side="left", padx=(4, 0))
        self.hide_pages = tk.BooleanVar(value=False)
        # kept simple: page headers are visual only, not removed

        body = tk.Frame(self, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        self.gutter = tk.Text(body, width=7, padx=4, pady=6, bd=0, relief="flat",
                              bg="#f1f5f9", fg="#94a3b8", font=MONO_FONT_SM,
                              state="disabled", takefocus=0, cursor="arrow")
        self.gutter.grid(row=0, column=0, sticky="ns")
        self.text = tk.Text(body, wrap="none", bd=0, relief="flat", bg="white",
                            fg="#1e293b", font=MONO_FONT, padx=8, pady=6,
                            insertwidth=1, selectbackground="#bfdbfe")
        self.vsb = ttk.Scrollbar(body, orient="vertical", command=self._yview)
        self.hsb = ttk.Scrollbar(body, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=self.vsb.set, xscrollcommand=self.hsb.set)
        self.text.grid(row=0, column=1, sticky="nsew")
        self.vsb.grid(row=0, column=2, sticky="ns")
        self.hsb.grid(row=1, column=1, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        self.text.bind("<MouseWheel>", self._wheel)
        self.gutter.bind("<MouseWheel>", self._wheel)
        self._configure_tags()

    def _configure_tags(self):
        self.text.tag_configure("page", background="#eef2f7", foreground="#94a3b8")
        self.text.tag_configure("fatal", background=RED_BG, foreground=RED)
        self.text.tag_configure("warning", background=AMBER_BG, foreground=AMBER)
        self.text.tag_configure("info", foreground="#475569")
        self.text.tag_configure("section", foreground="#1d4ed8",
                                font=("Consolas", 10, "bold"))
        self.text.tag_configure("endjob", background=GREEN_BG, foreground="#166534")
        self.text.tag_configure("hit", background="#fde68a")
        self.text.tag_configure("current", background="#bfdbfe")
        self.gutter.tag_configure("fatal", foreground=RED)
        self.gutter.tag_configure("warning", foreground=AMBER)

    def load(self, data: fp.F06Data):
        self.data = data
        self._loaded = False
        self.text.configure(state="normal")
        self.gutter.configure(state="normal")
        self.text.delete("1.0", "end")
        self.gutter.delete("1.0", "end")
        n = len(data.lines)
        # one big insert is much faster than per-line inserts
        self.text.insert("1.0", "\n".join(data.lines))
        self.gutter.insert("1.0", "\n".join(str(i + 1) for i in range(n)))
        self.gutter.tag_add("right", "1.0", "end")
        self.gutter.tag_configure("right", justify="right")
        # page headers
        for start, _page in data.pages:
            self.text.tag_add("page", "%d.0" % (start + 1), "%d.0" % (start + 2))
        # messages
        for m in data.messages:
            tag = {"FATAL": "fatal", "WARNING": "warning"}.get(m.severity, "info")
            self.text.tag_add(tag, "%d.0" % (m.line + 1), "%d.0" % (m.line + 2))
            if m.body:
                self.text.tag_add(tag, "%d.0" % (m.line + 2),
                                  "%d.0" % min(n, m.line + 2 + len(m.body)))
            self.gutter.tag_add(tag, "%d.0" % (m.line + 1), "%d.0" % (m.line + 2))
        # section titles
        for s in data.sections:
            if s.kind in ("sys_echo", "exec_control"):
                continue
            self.text.tag_add("section", "%d.0" % (s.start + 1), "%d.0" % (s.start + 2))
        if data.end_of_job_line is not None:
            ln = data.end_of_job_line + 1
            self.text.tag_add("endjob", "%d.0" % ln, "%d.0" % (ln + 1))
        self.text.configure(state="disabled")
        self.gutter.configure(state="disabled")
        self._loaded = True
        self.title_lbl.configure(text=i18n.L("原始文件", "Raw file"))
        self.note_lbl.configure(text=i18n.L(
            "%d 行 · 灰色为页眉，红/黄为消息，蓝色为结果段标题",
            "%d lines · grey = page header, red/yellow = message, blue = section title") % n)
        self.text.yview_moveto(0)
        self.gutter.yview_moveto(0)
        i18n.translate_widgets(self)

    def _yview(self, *args):
        self.text.yview(*args)
        self.gutter.yview(*args)

    def _wheel(self, event):
        delta = -3 if event.delta > 0 else 3
        self.text.yview_scroll(delta, "units")
        self.gutter.yview_moveto(self.text.yview()[0])
        return "break"

    def _goto_entry(self):
        try:
            line = int(self.goto_var.get().strip()) - 1
        except ValueError:
            self.app.set_status(i18n.L("请输入行号（整数）", "Enter an integer line number"))
            return
        self.jump(line)

    def goto_first_result(self):
        if not self.data:
            return
        for kind in ("model_summary", "real_eigenvalues", "trim_vars",
                     "flutter_summary", "derivatives"):
            s = self.data.section(kind)
            if s:
                self.jump(s.start)
                return
        for s in self.data.sections:
            if s.group in ("key", "detail"):
                self.jump(s.start)
                return
        self.jump(0)

    def jump(self, line: int, query: str = "", title: str = ""):
        if not self.data:
            return
        n = len(self.data.lines)
        line = max(0, min(n - 1, int(line)))
        self.text.tag_remove("current", "1.0", "end")
        self.text.tag_add("current", "%d.0" % (line + 1), "%d.0" % (line + 2))
        self.text.see("%d.0" % (line + 1))
        # place the target line around 1/4 from the top
        self.text.yview_moveto(max(0.0, (line - 6.0) / max(1, n)))
        self.gutter.yview_moveto(self.text.yview()[0])
        if query:
            self.highlight(query)
        if title:
            self.title_lbl.configure(text=i18n.L("原始文件 · ", "Raw file · ") + title)
        page = self.data.line_page(line)
        self.app.set_status(i18n.L("跳到第 %d 行 / %d 行%s", "Line %d of %d%s") %
                            (line + 1, n, ("  · PAGE %d" % page) if page else ""))

    def highlight(self, query: str, limit: int = 800):
        self.text.tag_remove("hit", "1.0", "end")
        if not query or not self.data:
            return
        q = query.lower()
        count = 0
        for i, ln in enumerate(self.data.lines):
            if q in ln.lower():
                self.text.tag_add("hit", "%d.0" % (i + 1), "%d.0" % (i + 2))
                count += 1
                if count >= limit:
                    break
        self._query = query


# ---------------------------------------------------------------------------
# messages view
# ---------------------------------------------------------------------------
class MessagesView(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, style="Content.TFrame")
        self.app = app
        self.data: Optional[fp.F06Data] = None
        self.msgs: List[fp.Message] = []
        self.sev = tk.StringVar(value="IMPORTANT")

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=18, pady=(14, 4))
        self.title_lbl = tk.Label(head, text="错误与警告", bg=BG, fg=TEXT,
                                  font=TITLE_FONT, anchor="w")
        self.title_lbl.pack(side="left")
        self.summary_lbl = tk.Label(head, text="", bg=BG, fg=MUTED,
                                    font=UI_FONT_SM, anchor="w")
        self.summary_lbl.pack(side="left", padx=(12, 0), pady=(6, 0))

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=18, pady=(0, 6))
        for text, val in (("错误 + 警告", "IMPORTANT"), ("全部", "ALL"),
                          ("仅错误", "FATAL"), ("仅警告", "WARNING"),
                          ("信息", "INFO")):
            ttk.Radiobutton(bar, text=text, value=val, variable=self.sev,
                            command=self.rebuild).pack(side="left", padx=(0, 10))
        ttk.Button(bar, text="解释当前消息 / 官方来源",
                   command=lambda: self.app.show_fatal_lookup(self._selected())).pack(side="right", padx=5)
        ttk.Button(bar, text=i18n.L("定位最后一条 FATAL", "Go to last FATAL"),
                   command=self.goto_last_fatal).pack(side="right")

        body = tk.Frame(self, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 6))
        cols = ("sev", "code", "module", "line", "text")
        self.tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="browse")
        heads = {"sev": i18n.L("级别", "Severity"),
                 "code": i18n.L("编号", "Code"),
                 "module": i18n.L("模块", "Module"),
                 "line": i18n.L("行号", "Line"),
                 "text": i18n.L("消息内容", "Message")}
        widths = {"sev": (90 if i18n.LANG == "en" else 70), "code": 65,
                  "module": 90, "line": 65, "text": 760}
        for c in cols:
            anchor='center' if c in ('sev','code','line') else 'w'
            self.tree.heading(c, text=heads[c], anchor=anchor)
            self.tree.column(c, width=widths[c], anchor=anchor, stretch=(c == "text"))
        vsb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(body, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.tree.tag_configure("FATAL", background=RED_BG, foreground=RED)
        self.tree.tag_configure("WARNING", background=AMBER_BG, foreground=AMBER)
        self.tree.tag_configure("INFO", foreground="#475569")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_double)

        detail_box = tk.Frame(self, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        detail_box.pack(fill="both", expand=False, padx=18, pady=(0, 10))
        tk.Label(detail_box, text="消息详情", bg=CARD, fg=TEXT, font=UI_FONT_B,
                 anchor="w").pack(fill="x", padx=12, pady=(8, 2))
        self.detail = tk.Text(detail_box, height=8, wrap="word", bd=0, relief="flat",
                              bg="#fbfdff", fg=TEXT, font=MONO_FONT_SM, padx=10, pady=6)
        self.detail.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.detail.configure(state="disabled")

    def load(self, data: fp.F06Data):
        self.data = data
        self.rebuild()

    def rebuild(self):
        if not self.data:
            return
        sev = self.sev.get()
        if sev == "IMPORTANT":
            self.msgs = [m for m in self.data.messages
                         if m.severity in ("FATAL", "WARNING")]
        elif sev == "ALL":
            self.msgs = list(self.data.messages)
        else:
            self.msgs = [m for m in self.data.messages if m.severity == sev]
        label = {"FATAL": i18n.L("错误", "FATAL"),
                 "WARNING": i18n.L("警告", "WARNING"),
                 "INFO": i18n.L("信息", "INFO")}
        self.msgs.sort(key=lambda m: ({"FATAL": 0, "WARNING": 1, "INFO": 2}.get(m.severity, 9),
                                      m.line))
        self.tree.delete(*self.tree.get_children())
        for i, m in enumerate(self.msgs):
            text = m.text
            if m.body:
                text += "  |  " + m.body[0][:180]
            self.tree.insert("", "end", iid=str(i), tags=(m.severity,),
                             values=(label.get(m.severity, m.severity),
                                     m.code or "-", m.module or "-",
                                     m.line_no, text))
        d = self.data
        self.summary_lbl.configure(
            text=i18n.L("FATAL %d · WARNING %d · INFO %d   （当前显示 %d 条）",
                        "FATAL %d · WARNING %d · INFO %d   (showing %d)") %
                 (d.fatal_count(), d.warning_count(), d.info_count(), len(self.msgs)))
        if self.msgs:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self._on_select()
        elif sev == "IMPORTANT":
            self._set_detail(i18n.L(
                "没有 FATAL / WARNING。\n\n可切换到“全部”或“信息”查看 %d 条 INFORMATION 消息。"
                % d.info_count(),
                "No FATAL / WARNING messages.\n\nSwitch to “All” or “Information” to view "
                "%d INFORMATION messages." % d.info_count()))
        else:
            self._set_detail(i18n.L("当前筛选条件下没有消息。",
                                    "No messages under the current filter."))
        i18n.translate_widgets(self)

    def _selected(self) -> Optional[fp.Message]:
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            return self.msgs[int(sel[0])]
        except (ValueError, IndexError):
            return None

    def _on_select(self, _event=None):
        m = self._selected()
        if not m:
            return
        lines = [m.text]
        if m.body:
            lines += [""] + m.body
        from f06_fatal_help import explain
        if m.severity in ('FATAL', 'WARNING'):
            lines += ["", "── F06 Reader 速查（原文保留在上方）──", explain(m)]
        self._set_detail("\n".join(lines))

    def _set_detail(self, text: str):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def _on_double(self, _event=None):
        m = self._selected()
        if m:
            self.app.open_raw(m.line, i18n.L("消息 %s", "message %s") % m.summary)

    def goto_last_fatal(self):
        if not self.data:
            return
        fatals = [m for m in self.data.messages if m.severity == "FATAL"]
        if not fatals:
            self.app.set_status(i18n.L("没有 FATAL 消息", "No FATAL message"))
            return
        m = fatals[-1]
        self.app.open_raw(m.line, i18n.L("最后一个 FATAL", "last FATAL"))


# ---------------------------------------------------------------------------
# overview
# ---------------------------------------------------------------------------
class OverviewView(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, style="Content.TFrame")
        self.app = app
        self.scroll = ScrollFrame(self, bg=BG)
        self.scroll.pack(fill="both", expand=True)
        self.body = self.scroll.inner

    def show(self, data: fp.F06Data):
        for w in self.body.winfo_children():
            w.destroy()
        self._banner(data)
        self._file_card(data)
        self._metrics(data)
        self._conclusion(data)
        self._messages(data)
        self._preview(data)
        i18n.translate_widgets(self)

    # -- blocks ------------------------------------------------------------
    def _banner(self, data: fp.F06Data):
        status = i18n.status_text(data)
        if data.status == "fatal":
            bg, fg, icon = RED_BG, RED, "✖"
            text = i18n.L(
                "%s。错误之后的输出可能缺失，请检查消息详情。" % status,
                "%s. Output after the error may be missing; inspect the message details." % status)
        elif data.status == "incomplete":
            bg, fg, icon = AMBER_BG, AMBER, "⚠"
            text = i18n.L(
                "%s。如果求解器异常退出，后续结果将不会写入该文件。" % status,
                "%s. If the solver terminated abnormally, subsequent results are absent." % status)
        elif data.status == "warning":
            bg, fg, icon = AMBER_BG, AMBER, "⚠"
            text = i18n.L(
                "%s。警告不必然影响结果，但建议逐条核查。" % status,
                "%s. Warnings do not necessarily invalidate the results; review them individually." % status)
        else:
            bg, fg, icon = GREEN_BG, GREEN, "✔"
            text = i18n.L("%s，未检测到 FATAL。" % status,
                          "%s; no FATAL message detected." % status)
        f = tk.Frame(self.body, bg=bg, highlightbackground=fg, highlightthickness=1)
        f.pack(fill="x", padx=18, pady=(14, 8))
        tk.Label(f, text=icon, bg=bg, fg=fg, font=("Segoe UI Symbol", 15, "bold")).pack(
            side="left", padx=(12, 8), pady=8)
        # buttons first, otherwise the expanding text label squeezes them out
        if data.fatal_count() or data.warning_count() or data.status == "incomplete":
            ttk.Button(f, text=i18n.L("查看消息", "View messages"),
                       command=self.app.show_messages).pack(side="right", padx=10, pady=6)
            if data.fatal_count():
                ttk.Button(f, text=i18n.L("定位最后一条 FATAL", "Go to last FATAL"),
                           command=self.app.goto_last_fatal).pack(side="right", pady=6)
        tk.Label(f, text=text, bg=bg, fg=fg, font=UI_FONT, anchor="w",
                 justify="left", wraplength=760).pack(side="left", fill="x", expand=True, pady=8)

    def _file_card(self, data: fp.F06Data):
        outer, inner = card(self.body, i18n.L("文件信息", "File information"))
        outer.pack(fill="x", padx=18, pady=(4, 8))
        subtitle = data.subtitle
        if subtitle.strip().upper() in ("", "DEFAULT"):
            subtitle = ""
        display_title = data.title or subtitle or i18n.L(
            "（未设置 TITLE / SUBTITLE）", "(TITLE / SUBTITLE not set)")
        info = [
            (i18n.L("求解序列", "Solution sequence"), i18n.analysis_label(data)),
            (i18n.L("文件", "File"), os.path.basename(data.path)),
            (i18n.L("标题", "Title"), display_title),
            (i18n.L("文件规模", "Size"), i18n.L("%s · %d 行", "%s · %d lines")
             % (human_size(data.size), len(data.lines))),
            (i18n.L("解析耗时", "Parsed in"), "%.2f s · %s" % (data.parse_seconds, data.encoding)),
            (i18n.L("路径", "Path"), data.path),
        ]
        grid = tk.Frame(inner, bg=CARD)
        grid.pack(fill="x")
        for i, (k, v) in enumerate(info):
            r, c = divmod(i, 2)
            tk.Label(grid, text=k, bg=CARD, fg=MUTED, font=UI_FONT_SM,
                     anchor="ne").grid(row=r, column=c * 2, sticky="ne", padx=(0, 8), pady=2)
            tk.Label(grid, text=str(v), bg=CARD, fg=TEXT, font=UI_FONT,
                     anchor="w", justify="left", wraplength=480).grid(
                row=r, column=c * 2 + 1, sticky="w", padx=(0, 26), pady=2)
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

    def _metric_card(self, parent, label: str, value: str, sub: str = "",
                     color: str = TEXT):
        outer = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        tk.Label(outer, text=label, bg=CARD, fg=MUTED, font=UI_FONT_SM,
                 anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(outer, text=value, bg=CARD, fg=color, font=("Microsoft YaHei UI", 16, "bold"),
                 anchor="w").pack(fill="x", padx=14, pady=(2, 0))
        tk.Label(outer, text=sub, bg=CARD, fg=MUTED, font=UI_FONT_SM,
                 anchor="w", justify="left", wraplength=230).pack(
            fill="x", padx=14, pady=(1, 10))
        return outer

    def _metrics(self, data: fp.F06Data):
        box = tk.Frame(self.body, bg=BG)
        box.pack(fill="x", padx=18, pady=(4, 8))
        items: List[Tuple[str, str, str, str]] = []
        mi = data.max_info
        warn_fatal = i18n.L("警告/致命错误", "Warnings / fatal errors")
        wf_value = "%d / %d" % (data.warning_count(), data.fatal_count())
        wf_sub = "FATAL %d · WARNING %d" % (data.fatal_count(), data.warning_count())
        if data.sol == 103 or (data.eigenvalues and data.modes):
            items.append((i18n.L("模态阶数", "Number of modes"),
                          str(mi.get("mode_count", len(data.eigenvalues.rows)
                                     if data.eigenvalues else 0)),
                          i18n.L("刚体/零频模态 %d 阶", "Rigid/zero-frequency modes: %d")
                          % mi.get("rigid_count", 0), TEXT))
            if "f_min" in mi:
                items.append((i18n.L("弹性模态频率范围", "Elastic modal frequency range"),
                              "%.4g – %.4g Hz" % (mi["f_min"], mi["f_max"]),
                              i18n.L("不含零频模态", "Excluding zero-frequency modes"), TEXT))
            if data.modes:
                m0 = data.modes[0]
                items.append((i18n.L("单阶振型节点数", "Grids per mode shape"),
                              i18n.L("%d 个/阶", "%d per mode") % len(m0.rows),
                              i18n.L("第 1 阶最大合成平动位移 %.4g",
                                     "Mode 1 max resultant translation %.4g")
                              % m0.max_translation, TEXT))
            elif data.eigenvalues:
                items.append((i18n.L("振型数据", "Mode-shape data"),
                              i18n.L("未输出", "not printed"),
                              i18n.L("需要 DISPLACEMENT(PRINT)=ALL",
                                     "requires DISPLACEMENT(PRINT)=ALL"), AMBER))
            items.append((warn_fatal, wf_value, wf_sub,
                          RED if data.fatal_count() else TEXT))
        elif data.sol == 144:
            aoa = data.wind.get("aoa")
            if aoa:
                items.append((i18n.L("配平迎角 α", "Trim angle of attack α"),
                              "%.4f°" % aoa[1],
                              i18n.L("由参考系→风轴变换得到",
                                     "From reference-to-wind axes"), TEXT))
            elif "aoa_deg" in mi:
                items.append((i18n.L("配平迎角 α", "Trim angle of attack α"),
                              "%.4f°" % mi["aoa_deg"],
                              i18n.L("由配平变量 ANGLEA 得到",
                                     "From trim variable ANGLEA"), TEXT))
            coeff = mi.get("coeff", {})
            csub = i18n.L("结构监控点平衡值 (BALANCE)",
                          "Structural monitor point, BALANCE")
            if coeff.get("CL") is not None:
                items.append((i18n.L("升力系数 C_L", "Lift coefficient C_L"),
                              fp.fmt_num(coeff.get("CL")), csub, TEXT))
            if coeff.get("CD") is not None:
                items.append((i18n.L("阻力系数 C_D", "Drag coefficient C_D"),
                              fp.fmt_num(coeff.get("CD")), csub, TEXT))
            if coeff.get("CM-PITCH") is not None:
                items.append((i18n.L("俯仰力矩系数 C_my", "Pitch moment coefficient C_my"),
                              fp.fmt_num(coeff.get("CM-PITCH")), csub, TEXT))
            if "max_t3" in mi:
                items.append((i18n.L("最大 T3 平动分量", "Max T3 translation"),
                              fp.fmt_num(abs(mi["max_t3"])),
                              i18n.L("GRID %s（模型单位）", "GRID %s (model units)")
                              % mi.get("max_t3_grid"), TEXT))
            if "max_m1" in mi:
                items.append((i18n.L("最大梁弯矩 |M1|", "Max |M1| bending moment"),
                              fp.fmt_num(abs(mi["max_m1"][0])),
                              i18n.L("单元 %s", "Element %s") % mi["max_m1"][1], TEXT))
            if "max_torque" in mi:
                items.append((i18n.L("最大梁扭矩", "Max beam torque"),
                              fp.fmt_num(abs(mi["max_torque"][0])),
                              i18n.L("单元 %s", "Element %s") % mi["max_torque"][1], TEXT))
            items.append((warn_fatal, wf_value, wf_sub,
                          RED if data.fatal_count() else TEXT))
        elif data.sol == 145:
            items.append((i18n.L("颤振分支数", "Flutter branches"),
                          str(mi.get("flutter_point_count", 0)),
                          "FLUTTER SUMMARY POINT", TEXT))
            if "flutter_v_max" in mi:
                items.append((i18n.L("速度扫描上限", "Velocity sweep upper limit"),
                              "%.0f m/s" % mi["flutter_v_max"],
                              i18n.L("该文件内最大计算速度点",
                                     "Largest computed velocity in this file"), TEXT))
            if "flutter_g_min" in mi:
                items.append((i18n.L("最小模态阻尼 g_min", "Minimum modal damping g_min"),
                              fp.fmt_num(mi["flutter_g_min"]),
                              i18n.L("所有分支中的最小值",
                                     "Minimum over all branches"), TEXT))
            if "flutter_first" in mi:
                p, v, f = mi["flutter_first"]
                items.append((i18n.L("首次出现正阻尼的分支",
                                     "First positive-damping branch"),
                              i18n.L("分支 %d", "Branch %d") % p,
                              i18n.L("V=%.0f m/s，f=%.1f Hz（判据 g>0.001）",
                                     "V=%.0f m/s, f=%.1f Hz (criterion g>0.001)")
                              % (v, f), AMBER))
            else:
                items.append((i18n.L("颤振起始判定", "Flutter onset"),
                              i18n.L("未检出", "Not detected"),
                              i18n.L("未见阻尼 g 由负变正",
                                     "No negative-to-positive g crossing"), GREEN))
            items.append((warn_fatal, wf_value, wf_sub,
                          RED if data.fatal_count() else TEXT))
        else:
            items.append((i18n.L("已识别结果段", "Detected sections"),
                          str(len(data.sections)),
                          i18n.L("可在“全部输出段”中浏览",
                                 "Browse under “All output sections”"), TEXT))
            items.append((i18n.L("消息计数", "Message count"),
                          i18n.L("%d 警告 / %d 错误", "%d warnings / %d fatal")
                          % (data.warning_count(), data.fatal_count()),
                          wf_sub, RED if data.fatal_count() else TEXT))
        # responsive grid based on the real scrollable content width
        content_w = self.scroll.canvas.winfo_width() - 36
        if content_w <= 100:
            content_w = 1080
        cols = 4 if content_w >= 1450 else (3 if content_w >= 1020 else 2)
        for i, (lab, val, sub, color) in enumerate(items[:8]):
            r, c = divmod(i, cols)
            w = self._metric_card(box, lab, val, sub, color)
            w.grid(row=r, column=c, sticky="nsew", padx=(0 if c == 0 else 8, 0),
                   pady=(0 if r == 0 else 8, 0))
        for c in range(cols):
            box.columnconfigure(c, weight=1)

    def _conclusion(self, data: fp.F06Data):
        outer, inner = card(self.body, i18n.L("结果摘要", "Summary of Results"))
        outer.pack(fill="x", padx=18, pady=(4, 8))
        text = self._make_conclusion(data)
        tk.Label(inner, text=text, bg=CARD, fg=TEXT, font=UI_FONT,
                 justify="left", anchor="w", wraplength=980).pack(fill="x")

    def _make_conclusion(self, data: fp.F06Data) -> str:
        mi = data.max_info
        en = i18n.LANG == "en"
        if data.sol == 103:
            if en:
                s = "%d modes extracted" % mi.get("mode_count", 0)
                if "f_min" in mi:
                    s += "; elastic modal frequency range %.4g–%.4g Hz" % (
                        mi["f_min"], mi["f_max"])
                if data.modes:
                    m = data.modes[0]
                    s += "; mode 1 max resultant translation %.4g at GRID %d" % (
                        m.max_translation, m.max_translation_grid)
                    return s + ". See REAL EIGENVECTOR for mode-by-mode data."
                return s + ". This F06 has no REAL EIGENVECTOR table; request DISPLACEMENT(PRINT)=ALL and rerun to view mode shapes."
            s = "共提取 %d 阶模态" % mi.get("mode_count", 0)
            if "f_min" in mi:
                s += "；弹性模态频率范围 %.4g–%.4g Hz" % (mi["f_min"], mi["f_max"])
            if data.modes:
                m = data.modes[0]
                s += "；第 1 阶最大合成平动位移 %.4g（GRID %d）" % (
                    m.max_translation, m.max_translation_grid)
                return s + "。逐阶振型见“模态振型 (REAL EIGENVECTOR)”。"
            return s + "。此 F06 没有 REAL EIGENVECTOR 振型表；需要 DISPLACEMENT(PRINT)=ALL 重新求解才能看振型。"
        if data.sol == 144:
            bits = []
            aoa = data.wind.get("aoa")
            if aoa:
                bits.append(i18n.L("配平迎角 α=%.4f°", "trim angle of attack α=%.4f°") % aoa[1])
            coeff = mi.get("coeff", {})
            if coeff:
                bits.append("C_L=%s, C_D=%s, C_my=%s" % (
                    fp.fmt_num(coeff.get("CL")), fp.fmt_num(coeff.get("CD")),
                    fp.fmt_num(coeff.get("CM-PITCH"))))
            if "max_t3" in mi:
                bits.append(i18n.L("最大 T3=%s @ GRID %s",
                                   "max T3=%s at GRID %s") % (
                    fp.fmt_num(abs(mi["max_t3"])), mi.get("max_t3_grid")))
            if "max_m1" in mi:
                bits.append(i18n.L("最大梁弯矩 |M1|=%s",
                                   "max |M1|=%s") % fp.fmt_num(abs(mi["max_m1"][0])))
            if data.trim:
                tr = [r for r in data.trim.rows if r[1] not in ("INTERCEPT",)]
                if tr:
                    bits.append(i18n.L("%d 个配平变量", "%d trim variables") % len(tr))
            if not bits:
                return i18n.L("已解析 SOL 144，但未找到常规配平/系数表。",
                              "SOL 144 detected, but no standard trim/coefficient tables were found.")
            return i18n.L("；", "; ").join(bits) + "。"
        if data.sol == 145:
            if "flutter_first" in mi:
                p, v, f = mi["flutter_first"]
                if en:
                    return ("Under the criterion g>0.001, branch %d first exhibits positive "
                            "damping at V=%.0f m/s and f=%.1f Hz. Low-order or residual "
                            "branches may be spurious; correlate with the V-g curves and "
                            "branch frequencies." % (p, v, f))
                return ("在 g>0.001 判据下，分支 %d 于 V=%.0f m/s、f=%.1f Hz 首次出现正阻尼。"
                        "低阶或残差分支可能存在伪解，应结合 V-g 曲线与分支频率判别。"
                        % (p, v, f))
            if en:
                return ("No branch with a negative-to-positive damping crossing was detected "
                        "within the swept velocity range. Check the V-g/V-f curves.")
            return ("在已扫描速度范围内，未检测到阻尼 g 由负变正的颤振分支。"
                    "可结合 V-g/V-f 曲线确认各分支趋势。")
        if en:
            return ("SOL %s detected. Dedicated extraction is implemented for SOL 103/106/144/145; "
                    "for other solution sequences messages, model summary, generic sections "
                    "and the raw file remain available." % (data.sol or "?"))
        return ("已识别 SOL %s。当前版本对 SOL 103/106/144/145 提供专用结果提取；"
                "其他求解序列仍可查看消息、模型摘要、通用结果段和完整原文。"
                % (data.sol or "?"))

    def _messages(self, data: fp.F06Data):
        msgs = [m for m in data.messages if m.severity in ("FATAL", "WARNING")]
        if not msgs:
            return
        msgs.sort(key=lambda m: ({"FATAL": 0, "WARNING": 1}.get(m.severity, 9), m.line))
        outer, inner = card(self.body, i18n.L("最近的错误与警告",
                                              "Recent errors / warnings"))
        outer.pack(fill="x", padx=18, pady=(4, 8))
        for m in msgs[:4]:
            row = tk.Frame(inner, bg=CARD)
            row.pack(fill="x", pady=1)
            color = RED if m.severity == "FATAL" else AMBER
            tk.Label(row, text=i18n.L(m.severity, m.severity), bg=CARD, fg=color,
                     font=UI_FONT_B, width=8, anchor="w").pack(side="left")
            tk.Label(row, text=i18n.L("第 %d 行", "Line %d") % m.line_no, bg=CARD,
                     fg=MUTED, font=UI_FONT_SM, width=10, anchor="w").pack(side="left")
            tk.Label(row, text=m.text[:160], bg=CARD, fg=TEXT, font=UI_FONT_SM,
                     anchor="w").pack(side="left", fill="x", expand=True)
            ttk.Button(row, text=i18n.L("定位", "Locate"), width=7,
                       command=lambda mm=m: self.app.open_raw(
                           mm.line, i18n.L("消息", "message"))).pack(side="right")

    def _preview(self, data: fp.F06Data):
        # choose one or two key tables for a quick look
        picks: List[Tuple[str, Optional[fp.Table]]] = []
        if data.sol == 145 and data.flutter_points:
            full = fp.flutter_summary_table(data.flutter_points)
            picks.append((i18n.L("颤振汇总", "FLUTTER SUMMARY"),
                          self._pick_columns(full, [0, 1, 2, 3, 4, 5, 6, 7])))
        if data.eigenvalues:
            picks.append((i18n.L("模态频率（前 10 阶）", "REAL EIGENVALUES (first 10)"),
                          self._pick_columns(self._head_table(data.eigenvalues, 10),
                                             [0, 2, 3, 4, 5, 6])))
        if data.trim:
            picks.append((i18n.L("配平变量", "AEROELASTIC TRIM VARIABLES"),
                          self._pick_columns(data.trim, [0, 1, 2, 3, 4, 5, 6])))
        for title, table in picks:
            if not table or not table.rows:
                continue
            table = i18n.localize_table(table)
            outer, inner = card(self.body, title)
            outer.pack(fill="x", padx=18, pady=(4, 8))
            ncol = len(table.columns)
            width = max(70, min(150, 980 // max(1, ncol)))
            tv = ttk.Treeview(inner, columns=[str(i) for i in range(ncol)],
                              show="headings", height=min(10, len(table.rows)))
            for i, c in enumerate(table.columns):
                anchor=table_column_anchor(table,i)
                tv.heading(str(i), text=str(c), anchor=anchor)
                tv.column(str(i), width=width, anchor=anchor, stretch=False)
            for r in table.rows[:10]:
                tv.insert("", "end", values=[safe_text(v) for v in r])
            tv.pack(fill="x")

    @staticmethod
    def _pick_columns(t: fp.Table, idxs: List[int]) -> fp.Table:
        out = fp.Table(t.key + "_compact", t.title,
                       [t.columns[i] for i in idxs if i < len(t.columns)])
        for r in t.rows:
            out.add([r[i] if i < len(r) else "" for i in idxs], -1)
        return out

    @staticmethod
    def _head_table(t: fp.Table, n: int) -> fp.Table:
        out = fp.Table(t.key + "_head", t.title + "（前 %d 行）" % n, t.columns)
        for r, ln in zip(t.rows[:n], t.lines[:n]):
            out.add(r, ln)
        return out


# ---------------------------------------------------------------------------
# main app
# ---------------------------------------------------------------------------
class F06ReaderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        try:
            base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            self.iconbitmap(default=os.path.join(base, "brand.ico"))
        except Exception:
            pass
        self.title(i18n.L("F06 Reader V1.2 — Nastran 输出阅读器",
                          "F06 Reader V1.2 — Nastran Output Reader"))
        self.geometry("1440x900")
        self.minsize(1360, 720)
        self.configure(bg=BG)
        try:
            self.state("zoomed")
        except Exception:
            pass

        self.data: Optional[fp.F06Data] = None
        self.current_path = ""
        self.nav_actions: Dict[str, Tuple] = {}
        self.raw_view: Optional[RawView] = None
        self.messages_view: Optional[MessagesView] = None
        self.overview_view: Optional[OverviewView] = None
        self.table_view: Optional[TableView] = None
        self.chart_view: Optional[ChartView] = None
        self.search_hits: List[Tuple[int, str]] = []
        self.search_index = 0
        self._load_token = 0
        self._loading = False
        self._suppress_nav = False
        self._nav_after = None
        self.subcase_var = tk.StringVar(value="全部 SUBCASE")

        self._init_style()
        self._build_header()
        self._build_toolbar()
        self._build_body()
        self._build_status()
        self._bind_keys()
        self.show_welcome()
        i18n.translate_widgets(self)

    # -- style -------------------------------------------------------------
    def _init_style(self):
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except Exception:
            pass
        self.style.configure(".", background=BG, foreground=TEXT, font=UI_FONT)
        try:
            import tkinter.font as tkfont
            for name, size in (("TkDefaultFont", 10), ("TkTextFont", 10),
                               ("TkMenuFont", 10), ("TkHeadingFont", 10),
                               ("TkTooltipFont", 9)):
                try:
                    tkfont.nametofont(name).configure(family="Microsoft YaHei UI", size=size)
                except tk.TclError:
                    pass
        except Exception:
            pass
        scale = max(1.0, self.winfo_fpixels("1i") / 96.0)
        self.style.configure("TFrame", background=BG)
        self.style.configure("Content.TFrame", background=BG)
        self.style.configure("TLabel", background=BG, foreground=TEXT)
        self.style.configure("TButton", padding=(9, 5), font=UI_FONT_SM,
                             background="#ffffff", bordercolor=BORDER,
                             lightcolor=BORDER, darkcolor=BORDER)
        self.style.map("TButton",
                       background=[("active", BLUE_BG), ("pressed", "#c7d2fe")])
        self.style.configure("Accent.TButton", background=ACCENT, foreground="white",
                             bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        self.style.map("Accent.TButton",
                       background=[("active", ACCENT_DARK), ("pressed", "#1e40af")])
        self.style.configure("TEntry", fieldbackground="white", bordercolor=BORDER,
                             padding=4)
        self.style.configure("Treeview", background="white", fieldbackground="white",
                             foreground=TEXT, rowheight=max(28, int(round(28 * scale))),
                             font=UI_FONT_SM, bordercolor=BORDER)
        self.style.configure("Treeview.Heading", background="#eef2f7",
                             foreground="#334155", font=UI_FONT_B,
                             relief="flat", padding=(6, 5))
        self.style.map("Treeview.Heading", background=[("active", BLUE_BG)])
        self.style.map("Treeview", background=[("selected", SELECT_BG)],
                       foreground=[("selected", TEXT)])
        self.style.configure("TNotebook", background=BG, borderwidth=0)
        self.style.configure("TNotebook.Tab", font=UI_FONT_SM,
                             padding=(max(9, int(round(10 * scale))),
                                      max(3, int(round(4 * scale)))))
        self.style.configure("TCheckbutton", background=BG, font=UI_FONT_SM)
        self.style.configure("TRadiobutton", background=BG, font=UI_FONT_SM)
        self.style.configure("Vertical.TScrollbar", background="#cbd5e1",
                             troughcolor="#f1f5f9", gripcount=0)
        self.style.configure("Horizontal.TScrollbar", background="#cbd5e1",
                             troughcolor="#f1f5f9", gripcount=0)

    # -- layout ------------------------------------------------------------
    def _build_header(self):
        h = tk.Frame(self, bg=HEADER, height=66)
        h.pack(fill="x", side="top")
        h.pack_propagate(False)
        left = tk.Frame(h, bg=HEADER)
        left.pack(side="left", padx=(18, 0), pady=10)
        tk.Label(left, text="F06", bg=HEADER, fg="white",
                 font=("Consolas", 20, "bold")).pack(side="left")
        tk.Label(left, text="READER", bg=HEADER, fg="#93c5fd",
                 font=("Consolas", 11, "bold")).pack(side="left", padx=(3, 10), pady=(6, 0))
        tk.Label(left, text="Nastran 输出阅读器 · V1.2", bg=HEADER, fg="#cbd5e1",
                 font=UI_FONT_SM).pack(side="left", pady=(7, 0))
        self.header_file = tk.Label(h, text=i18n.L("未打开文件", "No file opened"), bg=HEADER, fg="#e2e8f0",
                                    font=UI_FONT_SM, anchor="e")
        self.header_file.pack(side="right", padx=(0, 16))
        self.btn_open = ttk.Button(h, text="打开 f06", style="Accent.TButton",
                                   command=self.open_dialog)
        self.btn_open.pack(side="right", padx=(0, 12), pady=12)
        self.sol_badge = tk.Label(h, text="", bg=HEADER_2, fg="#bfdbfe",
                                  font=UI_FONT_SM, padx=10, pady=4)
        self.sol_badge.pack(side="right", padx=(0, 8))
        self.subcase_box = ttk.Combobox(h, textvariable=self.subcase_var,
                                        state="disabled", width=32)
        self.subcase_box.pack(side="right", padx=(0, 8), pady=12)
        self.subcase_box.bind("<<ComboboxSelected>>", lambda e: self._subcase_changed())
        self.subcase_label = tk.Label(h, text=i18n.L("工况", "Subcase"),
                                      bg=HEADER, fg="#cbd5e1", font=UI_FONT_SM)
        self.subcase_label.pack(side="right", padx=(0, 4))
        self.lang_btn = ttk.Button(h, text=("EN" if i18n.LANG == "zh" else "中文"),
                                   command=self.toggle_language, width=5)
        self.lang_btn.pack(side="right", padx=(0, 8), pady=12)

    def _build_toolbar(self):
        t = tk.Frame(self, bg="#eaf0f7", height=46)
        t.pack(fill="x", side="top")
        t.pack_propagate(False)
        tk.Label(t, text="搜索全文", bg="#eaf0f7", fg=MUTED,
                 font=UI_FONT_SM).pack(side="left", padx=(18, 6))
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(t, textvariable=self.search_var, width=34)
        self.search_entry.pack(side="left", pady=8)
        self.search_entry.bind("<Return>", lambda e: self.do_search())
        ttk.Button(t, text="搜索", command=self.do_search).pack(side="left", padx=(6, 0))
        self.prev_btn = ttk.Button(t, text=i18n.L("↑ 上一个", "↑ Prev"),
                                   command=lambda: self.step_search(-1))
        self.prev_btn.pack(side="left", padx=(8, 0))
        self.next_btn = ttk.Button(t, text=i18n.L("↓ 下一个", "↓ Next"),
                                   command=lambda: self.step_search(1))
        self.next_btn.pack(side="left", padx=(4, 0))
        self.search_info = tk.Label(t, text="", bg="#eaf0f7", fg=MUTED, font=UI_FONT_SM)
        self.search_info.pack(side="left", padx=(8, 0))
        ttk.Button(t, text="阅读引导", command=self.show_learning).pack(side="right", padx=(0, 6))
        ttk.Button(t, text="FATAL 速查", command=self.show_fatal_lookup).pack(side="right", padx=(0, 6))
        ttk.Button(t, text=i18n.L("消息", "Messages"),
                   command=self.show_messages).pack(side="right", padx=(0, 14))
        ttk.Button(t, text=i18n.L("原始文件", "Raw"),
                   command=lambda: self.open_raw(0)).pack(side="right", padx=(0, 6))
        ttk.Button(t, text=i18n.L("导出结果", "Export"),
                   command=self.export_all).pack(side="right", padx=(0, 6))
        hint_row = tk.Frame(self, bg="#f1f5f9")
        hint_row.pack(fill="x", side="top")
        self.subcase_hint = tk.Label(hint_row, text="", bg="#f1f5f9", fg=MUTED,
                                     font=UI_FONT_SM, anchor="w")
        self.subcase_hint.pack(fill="x", padx=18, pady=2)

    def show_learning(self, topic=None):
        from f06_guide import LearningGuide
        return LearningGuide(self, topic)

    def show_fatal_lookup(self, message=None):
        from f06_fatal_help import FatalLookup
        return FatalLookup(self, message)

    def _build_body(self):
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, side="top")
        # sidebar
        side = tk.Frame(body, bg=CARD, width=(330 if i18n.LANG == "en" else 286),
                        highlightbackground=BORDER, highlightthickness=1)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="导航", bg=CARD, fg=MUTED, font=UI_FONT_B,
                 anchor="w").pack(fill="x", padx=14, pady=(12, 4))
        self.nav = ttk.Treeview(side, show="tree", selectmode="browse")
        nav_vsb = ttk.Scrollbar(side, orient="vertical", command=self.nav.yview)
        self.nav.configure(yscrollcommand=nav_vsb.set)
        self.nav.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=(0, 8))
        nav_vsb.pack(side="right", fill="y", pady=(0, 8))
        self.nav.tag_configure("fatal", foreground=RED)
        self.nav.tag_configure("warn", foreground=AMBER)
        self.nav.tag_configure("key", foreground="#1e3a8a")
        self.nav.tag_configure("muted", foreground=MUTED)
        self.nav.bind("<<TreeviewSelect>>", self._on_nav)

        # content
        self.content = tk.Frame(body, bg=BG)
        self.content.pack(side="left", fill="both", expand=True)
        self.view_holder = tk.Frame(self.content, bg=BG)
        self.view_holder.pack(fill="both", expand=True)
        self.current_view = None

    def _build_status(self):
        s = tk.Frame(self, bg="#e2e8f0", height=26)
        s.pack(fill="x", side="bottom")
        s.pack_propagate(False)
        self.status_var = tk.StringVar(value="就绪")
        self.status_right = tk.StringVar(value="")
        tk.Label(s, textvariable=self.status_var, bg="#e2e8f0", fg="#334155",
                 font=UI_FONT_SM, anchor="w").pack(side="left", padx=12)
        tk.Label(s, textvariable=self.status_right, bg="#e2e8f0", fg=MUTED,
                 font=UI_FONT_SM, anchor="e").pack(side="right", padx=12)

    def _bind_keys(self):
        self.bind("<Control-o>", lambda e: self.open_dialog())
        self.bind("<Control-f>", lambda e: self.focus_search())
        self.bind("<F3>", lambda e: self.step_search(1))
        self.bind("<Shift-F3>", lambda e: self.step_search(-1))

    # -- view management ---------------------------------------------------
    def _set_view(self, view):
        if self.current_view is view:
            return view
        # hide welcome / loading / previous views; some of them are plain
        # tk.Frame instances that are not tracked in current_view
        for child in self.view_holder.winfo_children():
            if child is not view:
                try:
                    child.pack_forget()
                except tk.TclError:
                    pass
        self.current_view = view
        if not view.winfo_manager():
            view.pack(fill="both", expand=True, in_=self.view_holder)
        return view

    def _get_overview(self) -> OverviewView:
        if self.overview_view is None:
            self.overview_view = OverviewView(self.view_holder, self)
        return self.overview_view

    def _get_table(self) -> TableView:
        if self.table_view is None:
            self.table_view = TableView(self.view_holder, self)
        return self.table_view

    def _get_raw(self) -> RawView:
        if self.raw_view is None:
            self.raw_view = RawView(self.view_holder, self)
            if self.data:
                self.raw_view.load(self.data)
        return self.raw_view

    def _get_messages(self) -> MessagesView:
        if self.messages_view is None:
            self.messages_view = MessagesView(self.view_holder, self)
            if self.data:
                self.messages_view.load(self.data)
        return self.messages_view

    def _get_chart(self) -> ChartView:
        if self.chart_view is None:
            self.chart_view = ChartView(self.view_holder, self)
        return self.chart_view

    # -- loading -----------------------------------------------------------
    def show_welcome(self):
        f = tk.Frame(self.view_holder, bg=BG)
        f.pack(fill="both", expand=True)
        self.current_view = f
        box = tk.Frame(f, bg=BG)
        box.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(box, text="F06 Reader", bg=BG, fg=HEADER,
                 font=("Microsoft YaHei UI", 28, "bold")).pack()
        tk.Label(box, text=i18n.L("面向 Nastran 输出结果的可视化阅读器",
                                  "A visual reader for Nastran output results"),
                 bg=BG, fg=MUTED, font=UI_FONT).pack(pady=(4, 18))
        b = tk.Button(box, text="打开一个 .f06 文件", command=self.open_dialog,
                      bg=ACCENT, fg="white", activebackground=ACCENT_DARK,
                      activeforeground="white", relief="flat", bd=0,
                      font=("Microsoft YaHei UI", 12, "bold"),
                      padx=24, pady=10, cursor="hand2")
        b.pack()
        tk.Label(box, text=i18n.L(
            "支持 SOL 103 / 106 / 144 / 145 的常用结果表；其他求解序列也能查看消息与原文。",
            "Key result tables for SOL 103 / 106 / 144 / 145; other SOLs still expose messages and raw text."),
            bg=BG, fg=MUTED, font=UI_FONT_SM).pack(pady=(16, 0))
        tk.Label(box, text=i18n.L(
            "也可以把文件拖到命令行：python f06_reader_app.py your.f06",
            "Alternatively: python f06_reader_app.py your.f06"),
            bg=BG, fg="#94a3b8", font=UI_FONT_SM).pack(pady=(4, 0))

    def focus_search(self):
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")
        return "break"

    def open_dialog(self):
        path = filedialog.askopenfilename(
            title="打开 Nastran f06 文件",
            filetypes=[("Nastran f06", "*.f06 *.F06 *.out *.OUT"),
                       ("Text", "*.txt"), ("All files", "*.*")])
        if path:
            self.load_file(path)

    def load_file(self, path: str):
        if not path or not os.path.isfile(path):
            messagebox.showerror("打开失败", "文件不存在:\n%s" % path)
            return
        if self._loading:
            return
        self._loading = True
        self._load_token += 1
        token = self._load_token
        self.current_path = path
        self.header_file.configure(text=short_path(path, 76))
        self.set_status("正在解析 %s ..." % os.path.basename(path))
        self._show_loading(os.path.basename(path))
        q: "queue.Queue[Tuple[str, Any]]" = queue.Queue()

        def worker():
            try:
                data = fp.parse_f06(path)
                q.put(("ok", data))
            except Exception:
                q.put(("err", traceback.format_exc()))

        threading.Thread(target=worker, daemon=True).start()
        self.after(80, lambda: self._poll_load(q, token))

    def _show_loading(self, name: str):
        f = tk.Frame(self.view_holder, bg=BG)
        f.pack(fill="both", expand=True)
        self.current_view = f
        box = tk.Frame(f, bg=BG)
        box.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(box, text="正在解析", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 16, "bold")).pack()
        tk.Label(box, text=name, bg=BG, fg=MUTED, font=UI_FONT).pack(pady=(4, 12))
        pb = ttk.Progressbar(box, mode="indeterminate", length=260)
        pb.pack()
        pb.start(12)

    def _poll_load(self, q, token):
        if token != self._load_token:
            return
        try:
            kind, payload = q.get_nowait()
        except queue.Empty:
            self.after(80, lambda: self._poll_load(q, token))
            return
        self._loading = False
        if kind == "err":
            self.set_status("解析失败")
            messagebox.showerror("解析失败", payload[-2000:])
            self.show_welcome()
            return
        self.data = payload
        self._after_load()

    def _current_subcase(self) -> Optional[int]:
        text = self.subcase_var.get().strip().upper()
        match = re.match(r"SUBCASE\s+(\d+)", text)
        if match:
            return int(match.group(1))
        return None

    def _view_data(self) -> Optional[fp.F06Data]:
        if self.data is None:
            return None
        return self.data.subset(self._current_subcase())

    def _configure_subcase_selector(self):
        d = self.data
        if d is None:
            self.subcase_box.configure(values=[], state="disabled")
            self.subcase_var.set(i18n.L("全部 SUBCASE", "ALL SUBCASES"))
            return
        ids = list(getattr(d, "subcases", []) or [])
        all_label = i18n.L("全部 SUBCASE", "ALL SUBCASES")
        values = [all_label]
        for sid in ids:
            cond = fp.condition_text(d, sid, compact=True)
            values.append(("SUBCASE %d · %s" % (sid, cond)) if cond else "SUBCASE %d" % sid)
        self.subcase_box.configure(values=values,
                                    state=("readonly" if len(ids) > 1 else "disabled"))
        if len(ids) > 1:
            self.subcase_var.set(all_label)
        elif ids:
            self.subcase_var.set(values[1])
        else:
            self.subcase_var.set(all_label)
        self._subcase_hint()

    def _subcase_hint(self):
        """One-line condition summary for the currently selected subcase."""
        d = self.data
        if d is None:
            return
        sid = self._current_subcase()
        if sid is None:
            ids = list(getattr(d, "subcases", []) or [])
            conds = [fp.condition_text(d, x, compact=True) for x in ids]
            text = i18n.L("共 %d 个 SUBCASE" % len(ids),
                          "%d SUBCASEs" % len(ids)) if ids else ""
            if text and any(conds):
                text += i18n.L("（下拉列表里每个都带 M / q / α）",
                               " (each entry in the list carries M / q / alpha)")
        else:
            text = fp.condition_text(d, sid, compact=False)
            text = (i18n.L("工况 ", "condition ") + text) if text else ""
        label = getattr(self, "subcase_hint", None)
        if label is not None:
            try:
                label.configure(text=text)
            except Exception:
                pass

    def _subcase_changed(self):
        if self.data is None:
            return
        self._current_mode_idx = 0
        old = getattr(self, "_mode_viewer", None)
        if old is not None:
            try:
                if old.winfo_exists():
                    old.close()
            except Exception:
                pass
            self._mode_viewer = None
        self.build_nav()
        self.show_overview()
        self._subcase_hint()
        self.set_status(i18n.L("已切换到 %s", "Subcase: %s") % self.subcase_var.get())

    def _after_load(self):
        assert self.data is not None
        d = self.data
        # reset views bound to old data
        for attr in ("raw_view", "messages_view", "overview_view", "table_view", "chart_view"):
            v = getattr(self, attr)
            if v is not None:
                try:
                    v.destroy()
                except Exception:
                    pass
                setattr(self, attr, None)
        self.raw_view = None
        self.messages_view = None
        self.overview_view = None
        self.table_view = None
        self.chart_view = None
        self.current_view = None
        self._suppress_nav = False

        self.sol_badge.configure(text=i18n.analysis_label(d))
        self.title(i18n.L("F06 Reader — ", "F06 Reader — ") + os.path.basename(d.path))
        self.header_file.configure(text=short_path(d.path, 76))
        self._configure_subcase_selector()
        self.build_nav()
        self.show_overview()
        i18n.translate_nav(self.nav)
        i18n.translate_widgets(self)
        self.set_status(i18n.L("已加载 %s · %d 行 · %.2f s",
                               "Loaded %s · %d lines · %.2f s") %
                        (os.path.basename(d.path), len(d.lines), d.parse_seconds))
        self.status_right.set("FATAL %d · WARNING %d · %s" %
                              (d.fatal_count(), d.warning_count(), i18n.status_text(d)))
        if d.parse_errors:
            self.set_status(i18n.L("已加载，但部分结果表解析失败（详见概览）",
                                   "Loaded; some result tables could not be parsed (see Overview)"))

    # -- nav ---------------------------------------------------------------
    def build_nav(self):
        assert self.data is not None
        d = self._view_data() or self.data
        self.nav.delete(*self.nav.get_children())
        self.nav_actions.clear()

        def add(parent, iid, text, action, tags=()):
            self.nav.insert(parent, "end", iid=iid, text=text, tags=tags,
                            open=(parent == ""))
            self.nav_actions[iid] = action

        add("", "learning", " 阅读引导 / 术语", ("learning",))
        add("", "fatal_lookup", " FATAL 官方条目速查", ("fatal_lookup",))
        add("", "overview", " 概览", ("view", "overview"))
        fatal, warn = d.fatal_count(), d.warning_count()
        etext = " 错误与警告"
        if fatal or warn:
            etext += "  (%d/%d)" % (fatal, warn)
        add("", "errors", etext, ("view", "messages"),
            tags=("fatal",) if fatal else (("warn",) if warn else ()))

        key = self.nav.insert("", "end", iid="key", text=" 关键结果", open=True)
        self.nav_actions["key"] = ("noop",)
        if d.sol == 103:
            if d.eigenvalues:
                add("key", "k_eig", "  模态频率 / 特征值", ("table", "eigenvalues"))
            if d.modes:
                add("key", "k_modes", "  模态振型（%d 阶）" % len(d.modes), ("modes",))
                add("key", "k_modes3d", i18n.L("  三维振型 / 3D mode shape",
                                                "  3D mode shape"), ("modes3d",))
            elif d.eigenvalues:
                add("key", "k_modes_missing", i18n.L("  振型未输出（点此查看原因）",
                                                      "  Mode shapes not printed (why?)"),
                    ("missing_modes",))
            if "max_disp" in d.max_tables:
                add("key", "k_maxdisp", "  最大位移分量", ("table", "max_disp"))
            if "spcforce" in d.resultants:
                add("key", "k_spc", "  支座反力 (SPCFORCE)", ("table", "spcforce"))
        elif d.sol == 106:
            if d.nonlinear:
                add("key", "k_nonlinear", i18n.L(
                    "  非线性载荷步（%d 步）" % len(d.nonlinear.rows),
                    "  Nonlinear load steps (%d)" % len(d.nonlinear.rows)),
                    ("table", "nonlinear"))
            if d.displacement:
                add("key", "k_disp", "  位移 / displacement", ("table", "displacement"))
            if d.beam_force:
                add("key", "k_bf", "  梁单元内力", ("table", "beam_force"))
            if d.beam_stress:
                add("key", "k_bs", "  梁单元应力", ("table", "beam_stress"))
            if "max_disp" in d.max_tables:
                add("key", "k_maxdisp", "  最大位移分量", ("table", "max_disp"))
            if d.sol == 106 and not d.nonlinear:
                add("key", "k_nl_none", i18n.L(
                    "  未发现载荷步/迭代段（可能是线性回退或输出被裁掉）",
                    "  No load-step/iteration block found"), ("view", "raw"))
        elif d.sol == 144:
            if HAS_MPL and (d.trim or d.displacement):
                add("key", "k_static_visual", i18n.L("  静力变形 / 配平曲线", "  Static deformation / trim sweep"), ("static_visual",))
            if HAS_MPL and self.data is not None and self.data.sol == 144:
                try:
                    from f06_static_sweep_plot import has_sweep
                    if has_sweep(self.data):
                        add("key", "k_static_sweep",
                            i18n.L("  静气弹曲线（选点）", "  Static aeroelastic curve (choose GRID)"),
                            ("chart", "static_sweep"))
                except Exception:
                    pass
            if getattr(d, "divergence_requested", False) and HAS_MPL:
                count = len(getattr(d, "divergence", []) or [])
                add("key", "k_diverg",
                    i18n.L("  发散结果（%d 个 Mach）" % count,
                           "  Divergence (%d Mach)" % count),
                    ("chart", "divergence"))
            if d.trim:
                add("key", "k_trim", "  配平变量", ("table", "trim"))
            if d.wind:
                add("key", "k_wind", "  迎角 / 风轴变换", ("wind",))
            if d.derivatives:
                add("key", "k_deriv", "  稳定性与操纵导数", ("table", "derivatives"))
            if d.monitor:
                add("key", "k_mon", "  监控点总体系数与平衡项", ("table", "monitor"))
            if d.integrated:
                add("key", "k_int", "  监控点积分载荷", ("table", "integrated"))
            if "trimmed_oload" in d.resultants:
                add("key", "k_toload", "  配平后 OLOAD 合力与力矩", ("table", "trimmed_oload"))
            if "max_disp" in d.max_tables:
                add("key", "k_maxdisp", "  最大位移分量", ("table", "max_disp"))
        elif d.sol == 145:
            if d.flutter_points:
                add("key", "k_flut", "  颤振汇总（%d 分支）" % len(d.flutter_points),
                    ("table", "flutter_points"))
                if HAS_MPL:
                    add("key", "k_chart", "  V-g / V-f 曲线", ("chart", "flutter"))
                    add("key", "k_locus", "  根轨迹（Re–Im / g–f）",
                        ("chart", "root_locus"))
            if d.modes:
                add("key", "k_modes", "  颤振模态振型（%d 阶）" % len(d.modes), ("modes",))
                add("key", "k_modes3d", i18n.L("  三维颤振振型 / 3D flutter mode",
                                                "  3D flutter mode"), ("modes3d",))
            elif getattr(d, "flutter_modes", None):
                add("key", "k_fmodes", i18n.L("  颤振振型表（%d 张）" % len(d.flutter_modes),
                                              "  Flutter mode tables (%d)" % len(d.flutter_modes)),
                    ("flutter_modes",))
            elif d.flutter_points:
                add("key", "k_modes_missing", i18n.L("  振型未输出（点此查看原因）",
                                                      "  Mode shapes not printed (why?)"),
                    ("missing_modes",))
            if d.eigenvalues:
                add("key", "k_eig", "  特征值 / 模态频率", ("table", "eigenvalues"))
            if d.flutter_roots:
                add("key", "k_roots", "  非临界实根", ("table", "flutter_roots"))
        else:
            if d.eigenvalues:
                add("key", "k_eig", "  特征值 / 模态频率", ("table", "eigenvalues"))
            if "max_disp" in d.max_tables:
                add("key", "k_maxdisp", "  最大位移", ("table", "max_disp"))
        if d.model_summary:
            add("key", "k_model", "  模型摘要", ("model_summary",))

        detail = self.nav.insert("", "end", iid="detail", text=" 详细结果", open=False)
        self.nav_actions["detail"] = ("noop",)
        detail_items = []
        if d.displacement:
            detail_items.append(("d_disp", "  位移向量 (%d)" % len(d.displacement), ("table", "displacement")))
        if d.beam_force:
            detail_items.append(("d_bf", "  梁单元内力（CBEAM）(%d)" % len(d.beam_force), ("table", "beam_force")))
        if d.beam_stress:
            detail_items.append(("d_bs", "  梁单元应力（CBEAM）(%d)" % len(d.beam_stress), ("table", "beam_stress")))
        if "oload" in d.resultants:
            detail_items.append(("d_oload", "  OLOAD 合力与力矩", ("table", "oload")))
        if "spcforce" in d.resultants:
            detail_items.append(("d_spc", "  SPCFORCE 合力与力矩", ("table", "spcforce")))
        for key_name, label in (("max_spc", "  最大 SPCFORCE 分量"), ("max_applied", "  最大外加载荷分量"),
                                ("max_disp", "  最大位移分量"), ("disp", "  位移向量"),
                                ("load", "  载荷向量"), ("spc", "  单点约束力")):
            if key_name in d.max_tables and key_name not in [x[0] for x in detail_items]:
                detail_items.append(("d_" + key_name, label, ("table", key_name)))
        for iid, label, action in detail_items:
            add("detail", iid, label, action)

        secs = self.nav.insert("", "end", iid="secs", text=" 全部结果段", open=False)
        self.nav_actions["secs"] = ("noop",)
        for idx, s in enumerate(d.sections):
            if s.group == "echo":
                continue
            label = "  %s" % s.title
            if len(s.occurrences) > 1:
                label += "  ×%d" % len(s.occurrences)
            add("secs", "s%d" % idx, label + "   [行 %d]" % s.line_no,
                ("section", s.start, s.end, s.title), tags=("muted",))

        add("", "raw", " 原始文件", ("raw", 0))
        if d.parse_errors:
            add("", "perr", " 解析警告 (%d)" % len(d.parse_errors), ("parse_errors",))
        i18n.translate_nav(self.nav)

    def _on_nav(self, _event=None):
        if self._suppress_nav:
            return
        sel = self.nav.selection()
        if not sel:
            return
        action = self.nav_actions.get(sel[0])
        if not action or action[0] in ("noop",):
            return
        self.dispatch(action)

    def dispatch(self, action):
        kind = action[0]
        if kind == "learning":
            self.show_learning()
        elif kind == "fatal_lookup":
            self.show_fatal_lookup()
        elif kind == "view":
            if action[1] == "overview":
                self.show_overview()
            elif action[1] == "messages":
                self.show_messages()
        elif kind == "table":
            self.show_table_key(action[1])
        elif kind == "modes":
            self.show_modes()
        elif kind == "modes3d":
            self.show_mode_3d()
        elif kind == "flutter_modes":
            self.show_flutter_modes()
        elif kind == "static_visual":
            self.show_static_visual()
        elif kind == "missing_modes":
            self.show_missing_modes_help()
        elif kind == "chart":
            self.show_chart(action[1])
        elif kind == "raw":
            self.open_raw(action[1])
        elif kind == "section":
            self.open_raw(action[1], action[3], end=action[2])
        elif kind == "model_summary":
            self.show_model_summary()
        elif kind == "wind":
            self.show_wind()
        elif kind == "parse_errors":
            self.show_parse_errors()

    # -- concrete views ----------------------------------------------------
    def show_overview(self):
        if not self.data:
            return
        v = self._get_overview()
        d = self._view_data() or self.data
        v.show(d)
        self._set_view(v)
        self._select_nav("overview")
        self.set_status(i18n.L("概览", "Overview"))

    def show_messages(self):
        if not self.data:
            return
        v = self._get_messages()
        v.load(self.data)
        self._set_view(v)
        self._select_nav("errors")
        self.set_status(i18n.L("错误与警告：FATAL %d · WARNING %d · INFO %d",
                               "Messages: FATAL %d · WARNING %d · INFO %d") %
                        (self.data.fatal_count(), self.data.warning_count(),
                         self.data.info_count()))

    def goto_last_fatal(self):
        if not self.data:
            return
        fatals = [m for m in self.data.messages if m.severity == "FATAL"]
        if not fatals:
            self.set_status("没有 FATAL 消息")
            return
        self.open_raw(fatals[-1].line, "最后一个 FATAL")

    def show_table_key(self, key: str):
        if not self.data:
            return
        d = self._view_data() or self.data
        table = None
        if key == "eigenvalues":
            table = d.eigenvalues
        elif key in d.max_tables:
            table = d.max_tables[key]
        elif key in d.resultants:
            table = d.resultants[key]
        elif key == "trim":
            table = d.trim
        elif key == "derivatives":
            table = d.derivatives
        elif key == "monitor":
            table = d.monitor
        elif key == "integrated":
            table = d.integrated
        elif key == "flutter_points":
            table = fp.flutter_summary_table(d.flutter_points)
        elif key == "flutter_roots":
            table = d.flutter_roots
        elif key == "displacement":
            table = d.displacement
        elif key == "beam_force":
            table = d.beam_force
        elif key == "beam_stress":
            table = d.beam_stress
        elif key == "oload":
            table = d.resultants.get("oload")
        elif key == "spcforce":
            table = d.resultants.get("spcforce")
        elif key == "trimmed_oload":
            table = d.resultants.get("trimmed_oload")
        elif key == "apres":
            table = d.apres
        elif key == "nonlinear":
            table = d.nonlinear
        if table is None:
            self.set_status("该表未在文件中找到")
            return
        v = self._get_table()
        v.show(table)
        self._set_view(v)
        self._select_nav(self._nav_id_for_table(key))
        self.set_status("%s · %d %s" % (v.table.title, len(v.table.rows),
                                        i18n.L("行", "rows")))

    def _nav_id_for_table(self, key: str) -> str:
        m = {
            "eigenvalues": "k_eig", "trim": "k_trim", "derivatives": "k_deriv",
            "monitor": "k_mon", "integrated": "k_int",
            "trimmed_oload": "k_toload", "flutter_points": "k_flut",
            "flutter_roots": "k_roots", "max_disp": "k_maxdisp",
            "spcforce": "k_spc", "displacement": "d_disp",
            "beam_force": "d_bf", "beam_stress": "d_bs",
            "oload": "d_oload",
        }
        return m.get(key, "")

    def _mode_geometry(self):
        path = getattr(self.data, "path", "") if self.data else ""
        if getattr(self, "_mode_geom_path", None) != path:
            self._mode_geom_path = path
            self._mode_geom = None
            self._mode_geom_bdf = ""
            if path:
                try:
                    import f06_geometry as geomlib
                    bdf = geomlib.find_bdf_for_f06(path)
                    if bdf:
                        from f06_static_view import static_geometry
                        from f06_geometry_check import validate_geometry
                        candidate=static_geometry(bdf)
                        validate_geometry(self.data,candidate)
                        self._mode_geom = candidate
                        self._mode_geom_bdf = bdf
                except Exception:
                    self._mode_geom = None
        return getattr(self, "_mode_geom", None)

    def _choose_mode_bdf(self):
        if not self.data:
            return
        path = filedialog.askopenfilename(
            title=i18n.L("选择生成该 F06 的 BDF", "Select the BDF for this F06"),
            filetypes=[("Nastran BDF", "*.bdf *.dat *.nas"), ("All files", "*.*")])
        if not path:
            return
        try:
            import f06_geometry as geomlib
            from f06_static_view import static_geometry
            from f06_geometry_check import validate_geometry
            g = static_geometry(path)
            validate_geometry(self.data,g)
            if not g.nodes:
                raise ValueError(i18n.L("文件中没有 GRID。", "No GRID found."))
        except Exception as exc:
            messagebox.showerror(i18n.L("BDF 读取失败", "BDF read failed"),
                                 str(exc), parent=self)
            return
        self._mode_geom = g
        self._mode_geom_path = getattr(self.data, "path", "")
        self._mode_geom_bdf = path
        self.show_modes()

    def show_modes(self):
        d = self._view_data() or self.data
        if not d or not d.modes:
            return
        v = self._get_table()
        for w in v.extra.winfo_children():
            w.destroy()
        labels = ["%d  (%.4g Hz)" % (m.mode, m.cycles or 0.0)
                  for m in d.modes]
        tk.Label(v.extra, text=i18n.L("模态:", "Mode:"), bg=BG, fg=MUTED,
                 font=UI_FONT_SM).pack(side="left", padx=(0, 4))
        combo = ttk.Combobox(v.extra, values=labels, state="readonly", width=16)
        combo.pack(side="left")
        combo.current(0)
        btn = ttk.Button(v.extra, text=i18n.L("绘制振型曲线", "Plot mode shape"),
                         command=self.show_modes_chart)
        btn.pack(side="left", padx=(8, 0))
        ttk.Button(v.extra, text=i18n.L("三维振型", "3D mode shape"),
                   command=self.show_mode_3d).pack(side="left", padx=(6, 0))
        geo = self._mode_geometry()
        if geo is None:
            ttk.Button(v.extra, text=i18n.L("加载 BDF 坐标", "Load BDF coords"),
                       command=self._choose_mode_bdf).pack(side="left", padx=(6, 0))

        def show_mode(_event=None):
            idx = combo.current() if combo.current() >= 0 else 0
            m = d.modes[idx]
            cols = ["节点", "X", "Y", "Z", "类型", "T1", "T2", "T3", "R1", "R2", "R3"]
            if getattr(m, "is_complex", False):
                kind = "COMPLEX EIGENVECTOR"
                extra = i18n.L(" · 复模态：表中为实部；三维视图可切换虚部/幅值",
                               " · complex mode: table shows the real part; 3D view switches imaginary/magnitude")
                if getattr(m, "velocity", None) is not None:
                    extra += " · V=%.6g" % m.velocity
            else:
                kind = "REAL EIGENVECTOR"
                extra = ""
            t = fp.Table("mode_%d" % m.mode,
                         "%s %d (%.6g Hz)" % (kind, m.mode, m.cycles or 0.0), cols, scientific=True)
            for r, ln in zip(m.rows, m.lines):
                try:
                    gid = int(r[0])
                except (TypeError, ValueError):
                    gid = None
                pos = geo.nodes.get(gid) if geo is not None and gid is not None else None
                xyz = [fp.fmt_num(v) for v in pos] if pos is not None else ["—", "—", "—"]
                t.add([r[0]] + xyz + list(r[1:]), ln)
            self._current_mode_idx = idx
            geom_note = (i18n.L("坐标来自 ", "coords from ") + os.path.basename(self._mode_geom_bdf)
                         if geo is not None else i18n.L("未加载 BDF，X/Y/Z 不可用",
                                                        "BDF not loaded; X/Y/Z unavailable"))
            note = i18n.L("共 %d 个节点 · T/R 科学计数法", "%d GRIDs · T/R scientific") % len(m.rows)
            note += " · " + geom_note + extra
            v.show(t, note=note, keep_extra=True)
            self.set_status(i18n.L("模态振型 · 第 %d 阶（共 %d 阶）",
                                   "EIGENVECTOR · mode %d of %d") %
                            (m.mode, len(d.modes)))

        combo.bind("<<ComboboxSelected>>", show_mode)
        show_mode()
        self._set_view(v)
        self._select_nav("k_modes")

    def show_modes_chart(self):
        if not HAS_MPL:
            messagebox.showinfo("缺少 matplotlib", "绘制曲线需要 matplotlib。\n\n"
                                "可在命令行执行：pip install matplotlib")
            return
        d = self._view_data() or self.data
        if not d or not d.modes:
            return
        v = self._get_chart()
        v.show_mode_shape(d, getattr(self, "_current_mode_idx", 0))
        self._set_view(v)
        self.set_status(i18n.L("模态振型曲线", "Mode-shape curve"))

    def show_static_visual(self):
        if not self.data or not HAS_MPL:return
        old=getattr(self,'_static_viewer',None)
        if old is not None:
            try:exists=old.winfo_exists()
            except tk.TclError:exists=False
            if exists:
                try:
                    # Re-opening the same F06 only needs to follow the selected
                    # case; rebuilding four matplotlib panels took ~1.5 s.
                    if old.reuse(self.data,self._current_subcase()):
                        old.deiconify();old.lift();old.focus_force()
                        self.set_status(i18n.L("静力变形 / 配平曲线", "Static deformation / trim sweep"))
                        return
                except Exception:
                    pass
                old.close()
        setup_matplotlib()
        from f06_static_view import StaticViewer
        self._static_viewer=StaticViewer(self,self.data,self._current_subcase())

    def show_flutter_modes(self):
        d = self._view_data() or self.data
        if not d or not getattr(d, "flutter_modes", None):
            self.show_missing_modes_help()
            return
        from f06_flutter_modes import FlutterModeBrowser
        self._flutter_mode_browser = FlutterModeBrowser(self, d)
        self.set_status(i18n.L("颤振振型表：筛选后打开三维或动画",
                               "Flutter mode tables: filter, then open 3D or animation"))

    def show_mode_3d(self):
        if not HAS_MPL:
            messagebox.showinfo(i18n.L("缺少 matplotlib", "matplotlib required"),
                                i18n.L("三维振型需要 matplotlib。\n\n可在命令行执行：pip install matplotlib",
                                       "The 3D mode shape needs matplotlib.\n\nInstall with: pip install matplotlib"),
                                parent=self)
            return
        d = self._view_data() or self.data
        if not d or not d.modes:
            self.show_missing_modes_help()
            return
        from f06_modal_view import ModalViewer
        old = getattr(self, "_mode_viewer", None)
        if old is not None:
            try:
                if old.winfo_exists():
                    old.close()
            except Exception:
                pass
        self._mode_viewer = ModalViewer(
            self, d, getattr(self, "_current_mode_idx", 0),
            getattr(d, "path", ""))
        self.set_status(i18n.L("模态振型三维视图", "3D mode-shape view"))

    def show_missing_modes_help(self):
        d = self._view_data() or self.data
        if d is not None and d.sol == 145 and d.flutter_points:
            messagebox.showinfo(
                i18n.L("SOL145 没有振型数据", "No SOL145 flutter modes in this F06"),
                i18n.L(
                    "FLUTTER SUMMARY 只有特征值（速度、阻尼 g、频率），没有节点位移。\n\n"
                    "SOL145 的颤振振型是复特征向量，需要两个条件才会写进 F06：\n"
                    "  1) DISPLACEMENT(PRINT) = ALL（或 DISPLACEMENT(PLOT,PRINT) = ALL）\n"
                    "  2) 对 PK/PKNL/PKS/PKNLS：第三张 FLFACT 里写目标速度的负值，\n"
                    "     例如把速度表写成 20. 22. ... 40. -31.4\n"
                    "     —— 负号表示“在 |V| 处请求振型”，不是倒飞。\n\n"
                    "正速度只做稳定性扫描，不会恢复/打印振型；所以即使写了 PRINT，\n"
                    "全正速度的 F06 里仍然没有复振型。\n\n"
                    "K/KE 的第三张 FLFACT 是减缩频率 k，不走这个负速度开关。\n\n"
                    "改好后重跑、打开新的 F06，左侧会出现“颤振模态振型 / 三维颤振振型”，\n"
                    "可在三维视图里切换实部 / 虚部 / 幅值。",
                    "FLUTTER SUMMARY contains only eigenvalues (velocity, damping g, frequency), "
                    "not nodal displacements.\n\n"
                    "SOL145 flutter shapes are complex eigenvectors and are written only when:\n"
                    "  1) DISPLACEMENT(PRINT) = ALL (or DISPLACEMENT(PLOT,PRINT) = ALL), and\n"
                    "  2) for PK/PKNL/PKS/PKNLS the third FLFACT lists the requested velocity as a "
                    "negative value, e.g. 20. 22. ... 40. -31.4;\n"
                    "     the minus sign requests the eigenvector at |V|, it is not reverse flight.\n\n"
                    "Positive velocities only produce the stability roots, so an all-positive "
                    "velocity list has no flutter eigenvectors even with PRINT.\n\n"
                    "For K/KE the third FLFACT is the reduced frequency k; this negative-velocity "
                    "rule does not apply.\n\n"
                    "Rerun, open the new F06, and the navigation will show the flutter modes with "
                    "real / imaginary / magnitude components in the 3D view."),
                parent=self)
            return
        messagebox.showinfo(
            i18n.L("这个 F06 没有振型数据", "No mode shapes in this F06"),
            i18n.L(
                "这个文件只有 REAL EIGENVALUES（模态频率），没有 REAL EIGENVECTOR（振型）。\n\n"
                "原因通常是 Case Control 只写了：\n"
                "  DISPLACEMENT(PLOT) = ALL\n\n"
                "PLOT 把结果写到 OP2/XDB，不会打印到 F06。\n\n"
                "要在 F06 Reader 里看三维振型，请把该行改成：\n"
                "  DISPLACEMENT(PRINT) = ALL\n\n"
                "如果 OP2 和 F06 振型都要，可用：\n"
                "  DISPLACEMENT(PLOT,PRINT) = ALL\n"
                "（MSC Nastran 2020 已验证这种组合写法。）\n\n"
                "然后重新求解，打开新的 F06，并在三维振型窗口里加载生成它的 BDF。",
                "This file contains REAL EIGENVALUES (frequencies) but no REAL EIGENVECTOR rows.\n\n"
                "The usual cause is that Case Control only has:\n"
                "  DISPLACEMENT(PLOT) = ALL\n\n"
                "PLOT writes OP2/XDB, not the F06 print file.\n\n"
                "To view the 3D mode shape here, change that request to:\n"
                "  DISPLACEMENT(PRINT) = ALL\n\n"
                "If you need both OP2 and the F06 eigenvectors, use:\n"
                "  DISPLACEMENT(PLOT,PRINT) = ALL\n"
                "(verified with MSC Nastran 2020).\n\n"
                "Run the solver again, open the new F06, and load the BDF that produced it."),
            parent=self)

    def show_chart(self, kind: str):
        if not HAS_MPL:
            messagebox.showinfo("缺少 matplotlib", "绘制曲线需要 matplotlib。\n\n"
                                "可在命令行执行：pip install matplotlib")
            return
        if not self.data:
            return
        d = self._view_data() or self.data
        v = self._get_chart()
        if kind == "flutter":
            v.show_flutter(d)
            self._select_nav("k_chart")
            self.set_status(i18n.L("V-g / V-f 曲线", "V-g / V-f curves"))
        elif kind == "root_locus":
            v.show_root_locus(d)
            self._select_nav("k_locus")
            self.set_status(i18n.L("根轨迹（Re–Im / g–f）",
                                   "Root locus (Re–Im / g–f)"))
        elif kind == "static_sweep":
            v.show_static_sweep(self.data)
            self._select_nav("k_static_sweep")
            self.set_status(i18n.L("静气弹曲线；选择 GRID、分量、攻角/速度",
                                   "Static aeroelastic curve; choose GRID, component and cases"))
        elif kind == "divergence":
            v.show_divergence(self.data)
            self._select_nav("k_diverg")
            self.set_status(i18n.L("发散结果：每个 Mach 的发散动压与临界点",
                                   "Divergence: dynamic pressure per Mach and the critical point"))
        elif kind == "eigen":
            v.show_eigen(d)
            self.set_status(i18n.L("模态频率分布", "Modal frequency distribution"))
        self._set_view(v)

    def show_model_summary(self):
        if not self.data or not self.data.model_summary:
            return
        t = fp.Table("model_summary", i18n.L("模型摘要", "MODEL SUMMARY"),
                     [i18n.L("卡片", "ENTRY"), i18n.L("数量", "COUNT")])
        for k, v in self.data.model_summary:
            t.add([k, v], -1)
        self._get_table().show(t, note=i18n.L(
            "来自 MODEL SUMMARY；用于确认模型规模",
            "From MODEL SUMMARY; entry counts for the model"))
        self._set_view(self._get_table())
        self._select_nav("k_model")
        self.set_status(i18n.L("模型摘要", "MODEL SUMMARY"))

    def show_wind(self):
        if not self.data:
            return
        d = self._view_data() or self.data
        rows = []
        if "aoa" in d.wind:
            a = d.wind["aoa"]
            rows.append([i18n.L("迎角 ANGLE OF ATTACK", "ANGLE OF ATTACK"), a[0], a[1], "rad", "deg"])
        if "sideslip" in d.wind:
            a = d.wind["sideslip"]
            rows.append([i18n.L("侧滑角 ANGLE OF SIDESLIP", "ANGLE OF SIDESLIP"), a[0], a[1], "rad", "deg"])
        if d.trim:
            for r in d.trim.rows:
                if r[1] == "ANGLEA":
                    rows.append([i18n.L("配平变量 ANGLEA", "Trim variable ANGLEA"),
                                 r[4], r[6], r[5], "deg"])
        t = fp.Table("wind", i18n.L("迎角 / 风轴变换",
                                    "REFERENCE-TO-WIND AXES / ANGLE OF ATTACK"),
                     [i18n.L("项目", "QUANTITY"), i18n.L("弧度", "RADIANS"),
                      i18n.L("角度", "DEGREES"), i18n.L("原单位", "UNIT"),
                      i18n.L("换算", "CONVERSION")])
        for r in rows:
            t.add(r, d.section("wind_axes").start if d.section("wind_axes") else -1)
        self._get_table().show(t)
        self._set_view(self._get_table())
        self._select_nav("k_wind")
        self.set_status(i18n.L("迎角 / 风轴变换", "REFERENCE-TO-WIND AXES / ANGLE OF ATTACK"))

    def show_parse_errors(self):
        if not self.data:
            return
        t = fp.Table("parse_errors", i18n.L("解析警告", "Parse warnings"),
                     [i18n.L("序号", "NO."), i18n.L("内容", "CONTENT")])
        for i, e in enumerate(self.data.parse_errors):
            t.add([i + 1, e], -1)
        self._get_table().show(t)
        self._set_view(self._get_table())
        self.set_status(i18n.L("部分表解析失败；原始文件仍可完整查看",
                               "Some tables could not be parsed; the raw file is still complete"))

    def open_raw(self, line: int = 0, title: str = "", end: Optional[int] = None):
        if not self.data:
            return
        v = self._get_raw()
        # ensure loaded for current data
        if v.data is not self.data:
            v.load(self.data)
        self._set_view(v)
        v.jump(line, query=self.search_var.get().strip(), title=title)
        if title and end is not None:
            # highlight the section range faintly
            v.text.tag_remove("section_range", "1.0", "end")
            v.text.tag_configure("section_range", background="#f8fafc")
            v.text.tag_add("section_range", "%d.0" % (line + 1), "%d.0" % (min(len(self.data.lines), end + 2)))
            v.text.tag_lower("section_range")
        self._select_nav("raw" if not title else "")

    def _select_nav(self, iid: str):
        if not iid:
            return
        try:
            if self.nav.exists(iid):
                self._suppress_nav = True
                self.nav.selection_set(iid)
                self.nav.see(iid)
                if self._nav_after:
                    try:
                        self.after_cancel(self._nav_after)
                    except Exception:
                        pass
                self._nav_after = self.after(30, self._clear_nav_suppress)
        except Exception:
            self._suppress_nav = False

    def _clear_nav_suppress(self):
        self._nav_after = None
        self._suppress_nav = False

    # -- search ------------------------------------------------------------
    def do_search(self):
        if not self.data:
            return
        q = self.search_var.get().strip()
        if not q:
            self.focus_search()
            return
        hits = []
        ql = q.lower()
        for i, ln in enumerate(self.data.lines):
            if ql in ln.lower():
                hits.append((i, ln))
                if len(hits) >= 5000:
                    break
        self.search_hits = hits
        self.search_index = 0
        if not hits:
            self.search_info.configure(text="0 处匹配")
            self.set_status("未找到: %s" % q)
            return
        self.search_info.configure(text="%d 处匹配" % len(hits))
        t = fp.Table("search", '搜索结果: "%s"  (%d 处)' % (q, len(hits)),
                     ["行号", "内容"])
        for i, ln in hits:
            t.add([i + 1, ln.strip()], i)
        self._get_table().show(t, note="双击结果跳到原文；↑/↓ 按钮逐个跳转")
        self._set_view(self._get_table())
        self.set_status("搜索到 %d 处，双击或按 F3 跳转" % len(hits))

    def step_search(self, delta: int):
        if not self.search_hits:
            self.do_search()
            return
        self.search_index = (self.search_index + delta) % len(self.search_hits)
        line, _ = self.search_hits[self.search_index]
        self.search_info.configure(text="%d/%d" % (self.search_index + 1, len(self.search_hits)))
        self.open_raw(line, '搜索: "%s" (%d/%d)' %
                      (self.search_var.get(), self.search_index + 1, len(self.search_hits)))

    # -- export ------------------------------------------------------------
    def export_all(self):
        if not self.data:
            return
        d = self.data
        outdir = filedialog.askdirectory(title="选择导出目录")
        if not outdir:
            return
        try:
            os.makedirs(outdir, exist_ok=True)
            # summary text
            with open(os.path.join(outdir, "summary.txt"), "w", encoding="utf-8") as fh:
                fh.write("F06 Reader summary\n")
                fh.write("file: %s\n" % d.path)
                fh.write("sol: %s\n" % d.analysis_label)
                fh.write("title: %s\n" % d.title)
                fh.write("subtitle: %s\n" % d.subtitle)
                fh.write("status: %s\n" % d.status_text)
                fh.write("fatal=%d warning=%d info=%d\n" %
                         (d.fatal_count(), d.warning_count(), d.info_count()))
                fh.write("max_info: %s\n" % d.max_info)
            written = []
            for name, table in self._all_tables():
                if not table or not table.rows:
                    continue
                path = os.path.join(outdir, name + ".csv")
                with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                    w = csv.writer(fh)
                    w.writerow(table.columns + ["源行号"])
                    for r, ln in zip(table.rows, table.lines):
                        w.writerow([csv_cell(v) for v in r] +
                                   [ln + 1 if ln >= 0 else ""])
                written.append(path)
            # messages
            with open(os.path.join(outdir, "messages.csv"), "w", newline="",
                      encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(["severity", "source", "code", "module", "line", "text", "body"])
                for m in d.messages:
                    w.writerow([m.severity, m.source, m.code, m.module,
                                m.line_no, m.text, " ".join(m.body)])
            self.set_status("已导出 %d 个 CSV 到 %s" % (len(written) + 1, outdir))
            messagebox.showinfo("导出完成", "已导出到:\n%s\n\n共 %d 个文件" %
                                (outdir, len(written) + 1))
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))

    def _all_tables(self):
        d = self.data
        if not d:
            return []
        out = []
        for name in ("eigenvalues", "trim", "derivatives", "monitor", "integrated",
                     "displacement", "beam_force", "beam_stress", "apres",
                     "flutter_roots"):
            t = getattr(d, name)
            if t:
                out.append((name, t))
        for k, t in d.max_tables.items():
            out.append((k, t))
        for k, t in d.resultants.items():
            out.append((k, t))
        if d.flutter_points:
            out.append(("flutter_points", fp.flutter_summary_table(d.flutter_points)))
        if d.model_summary:
            t = fp.Table("model_summary", "模型摘要", ["卡片", "数量"])
            for k, v in d.model_summary:
                t.add([k, v], -1)
            out.append(("model_summary", t))
        # dedupe by key
        seen = set()
        uniq = []
        for k, t in out:
            if k in seen:
                continue
            seen.add(k)
            uniq.append((k, t))
        return uniq

    # -- status ------------------------------------------------------------
    def set_status(self, text: str):
        self.status_var.set(text)

    def toggle_language(self):
        new_lang = "en" if i18n.LANG == "zh" else "zh"
        args = [sys.executable, os.path.abspath(__file__), "--lang", new_lang]
        if self.current_path:
            args.append(self.current_path)
        try:
            subprocess.Popen(args, cwd=os.path.dirname(os.path.abspath(__file__)))
        except Exception as exc:
            messagebox.showerror("Language switch failed", str(exc))
            return
        self.destroy()

    def destroy(self):
        viewer = getattr(self, "_mode_viewer", None)
        if viewer is not None:
            try:
                if viewer.winfo_exists():
                    viewer.close()
            except Exception:
                pass
            self._mode_viewer = None
        if self._nav_after:
            try:
                self.after_cancel(self._nav_after)
            except Exception:
                pass
            self._nav_after = None
        super().destroy()

    def build_nav_dummy(self):  # pragma: no cover
        pass


def main():
    global i18n
    for idx, arg in enumerate(sys.argv):
        if arg == "--lang" and idx + 1 < len(sys.argv):
            if sys.argv[idx + 1].lower() in ("en", "zh"):
                i18n.LANG = sys.argv[idx + 1].lower()
    args = []
    skip = False
    for arg in sys.argv[1:]:
        if skip:
            skip = False
            continue
        if arg == "--lang":
            skip = True
            continue
        if arg.startswith("--"):
            continue
        args.append(arg)
    if "--selftest" in sys.argv:
        app = F06ReaderApp()
        app.withdraw()
        try:
            for path in args:
                app.data = fp.parse_f06(path)
                app._after_load()
                app.update()
                d = app.data
                print("selftest ok: %s -> %s (fatal=%d warning=%d end_of_job=%s)" %
                      (path, d.status, d.fatal_count(), d.warning_count(),
                       d.end_of_job_line is not None))
        finally:
            app.destroy()
        return

    app = F06ReaderApp()
    if args:
        path = args[0]
        app.after(200, lambda: app.load_file(path))
    app.mainloop()


if __name__ == "__main__":
    main()
