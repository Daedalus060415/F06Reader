# -*- coding: utf-8 -*-
"""Browser for SOL145 complex-eigenvector tables.

A flutter F06 can contain thousands of physical eigenvectors (one per POINT /
velocity / root), each printed across many pages.  Building a widget per table
freezes the reader, so this window keeps only an index and parses the selected
multi-page listing on demand.  The browser is deliberately condition-first:
pick Mach and velocity, then inspect the 26 POINT branches, so the user does
not have to scan 1,430 repeated tables by frequency.
"""
from __future__ import annotations

import copy
import math
import tkinter as tk
from tkinter import messagebox, ttk

import f06_i18n as i18n
import f06_parser as fp

BG = "#f4f6f9"
CARD = "#ffffff"
TEXT = "#0f172a"
MUTED = "#64748b"
BORDER = "#e2e8f0"
UI = ("Microsoft YaHei UI", 10)
UI_SM = ("Microsoft YaHei UI", 9)
MONO = ("Consolas", 9)


def _fnum(text, label):
    text = str(text).strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        raise ValueError(i18n.L("%s 必须是数字或留空。" % label,
                                "%s must be a number or blank." % label))
    if not math.isfinite(value):
        raise ValueError(i18n.L("%s 必须是有限数字。" % label,
                                "%s must be finite." % label))
    return value


class FlutterModeBrowser(tk.Toplevel):
    def __init__(self, parent, data: fp.F06Data):
        super().__init__(parent)
        self.parent = parent
        self.data = data
        self.entries = sorted(
            data.flutter_modes,
            key=lambda e: (e.mach is None,
                           e.mach if e.mach is not None else 0.0,
                           e.velocity if e.velocity is not None else 0.0,
                           e.point if e.point is not None else 0,
                           e.index))
        self.shown = []
        self.context_available = any(e.mach is not None for e in self.entries)
        self.condition_count = len({(e.mach, e.velocity) for e in self.entries
                                    if e.mach is not None and e.velocity is not None})
        self.points_per_condition = (
            round(len(self.entries) / self.condition_count) if self.condition_count else 0)
        self.all_label = i18n.L("全部", "All")
        self.title(i18n.L("SOL145 颤振复振型：先选工况，再看分支",
                          "SOL145 flutter modes: pick a condition, then a branch"))
        self.geometry("1300x780")
        self.minsize(980, 560)
        self.transient(parent)

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(head, bg=BG, fg=TEXT, font=("Microsoft YaHei UI", 13, "bold"),
                 text=i18n.L("颤振复振型：先选 Mach / 速度，再看 26 条 POINT 分支",
                             "Flutter modes: choose Mach / velocity, then one of 26 POINT branches")).pack(side="left")
        if self.condition_count:
            summary = i18n.L(
                "共 %d 张表 = %d 个 Mach/V 工况 × %d 条 POINT；当前筛选只显示所选工况。"
                % (len(self.entries), self.condition_count, self.points_per_condition),
                "%d tables = %d Mach/V conditions x %d POINT branches; filters show one condition."
                % (len(self.entries), self.condition_count, self.points_per_condition))
        else:
            summary = i18n.L("共 %d 张表；打开时才读取网格行。" % len(self.entries),
                             "%d tables; rows read only when opened." % len(self.entries))
        tk.Label(head, bg=BG, fg=MUTED, font=UI_SM, text=summary).pack(side="right")

        hint = tk.Label(
            self, bg=BG, fg=MUTED, font=UI_SM, anchor="w", justify="left",
            wraplength=850,
            text=i18n.L(
                "POINT 是 FLUTTER SUMMARY 的分支号，不是 GRID，也不保证跨速度是同一物理模态。"
                "同一个 POINT 会在不同 Mach/速度下重复；默认先显示一个工况的 26 条分支，红色行是 g>0（可能失稳）。"
                "先看 g、频率和振型，不要只看序号。",
                "POINT is a FLUTTER SUMMARY branch id, not a GRID. The same POINT repeats across "
                "Mach/velocity cases. The default view shows one condition's 26 branches; red rows have g>0. "
                "Read g, frequency and mode shape, not only the index."))
        hint.pack(fill="x", padx=12, pady=(0, 3))

        context = tk.Frame(self, bg=BG)
        context.pack(fill="x", padx=12, pady=(0, 4))
        self.mach_var = tk.StringVar(value=self.all_label)
        self.vel_var = tk.StringVar(value=self.all_label)
        self.point_var = tk.StringVar(value=self.all_label)
        for label, var, width in ((i18n.L("Mach", "Mach"), self.mach_var, 10),
                                  (i18n.L("V (m/s)", "V (m/s)"), self.vel_var, 12),
                                  (i18n.L("POINT", "POINT"), self.point_var, 12)):
            tk.Label(context, text=label, bg=BG, fg=TEXT, font=UI_SM).pack(side="left", padx=(0, 3))
            box = ttk.Combobox(context, textvariable=var, state="readonly", width=width)
            box.pack(side="left", padx=(0, 10))
            box.bind("<<ComboboxSelected>>", self._context_changed)
            if var is self.mach_var:
                self.mach_box = box
            elif var is self.vel_var:
                self.vel_box = box
            else:
                self.point_box = box
        self.unstable_only = tk.BooleanVar(value=False)
        self.nonzero_only = tk.BooleanVar(value=True)
        ttk.Button(context, text=i18n.L("找失稳", "Find unstable"),
                   command=self.locate_unstable).pack(side="left", padx=(4, 6))
        ttk.Button(context, text=i18n.L("重置", "Reset"), command=self.reset).pack(side="left", padx=(4, 4))
        ttk.Button(context, text=i18n.L("全部V", "All V"), command=self.clear_velocity).pack(side="left", padx=4)

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=12, pady=(0, 6))
        self.fmin = tk.StringVar()
        self.fmax = tk.StringVar()
        self.rmin = tk.StringVar()
        self.rmax = tk.StringVar()
        self.limit = tk.StringVar(value="2000")
        for label, var, width in ((i18n.L("f 最小 Hz", "f min Hz"), self.fmin, 9),
                                  (i18n.L("f 最大 Hz", "f max Hz"), self.fmax, 9),
                                  (i18n.L("Re 最小", "Re min"), self.rmin, 9),
                                  (i18n.L("Re 最大", "Re max"), self.rmax, 9),
                                  (i18n.L("最多显示", "Max rows"), self.limit, 7)):
            tk.Label(bar, text=label, bg=BG, fg=TEXT, font=UI_SM).pack(side="left", padx=(0, 3))
            entry = ttk.Entry(bar, textvariable=var, width=width)
            entry.pack(side="left", padx=(0, 10))
            entry.bind("<Return>", lambda e: self.refresh())
        ttk.Checkbutton(bar, text=i18n.L("g>0", "g>0"),
                        variable=self.unstable_only, command=self.refresh).pack(side="left", padx=(4, 2))
        ttk.Checkbutton(bar, text=i18n.L("f≠0", "f≠0"),
                        variable=self.nonzero_only, command=self.refresh).pack(side="left", padx=(0, 4))
        ttk.Button(bar, text=i18n.L("应用", "Apply"), command=self.refresh).pack(side="left", padx=4)


        body = tk.Frame(self, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        cols = ("index", "mach", "vel", "point", "no", "f", "g", "re", "im", "lines")
        self.tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="browse")
        for key, label, width in (("index", i18n.L("序号", "Index"), 50),
                                  ("mach", "Mach", 55),
                                  ("vel", i18n.L("V m/s", "V m/s"), 60),
                                  ("point", "POINT", 55),
                                  ("no", "NO.", 45),
                                  ("f", i18n.L("频率 Hz", "f Hz"), 80),
                                  ("g", "g", 70),
                                  ("re", "Re(λ)", 80),
                                  ("im", "Im(λ)", 80),
                                  ("lines", i18n.L("原文行", "F06 lines"), 105)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, anchor="w", stretch=False)
        self.tree.tag_configure("unstable", background="#fff1f2", foreground="#9f1239")
        vsb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.open_3d())

        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=12, pady=(0, 10))
        ttk.Button(foot, text=i18n.L("三维振型", "3D mode shape"),
                   command=self.open_3d).pack(side="right")
        ttk.Button(foot, text=i18n.L("动画 / 节点拾取", "Animate / pick"),
                   command=self.open_animated).pack(side="right", padx=(0, 6))
        ttk.Button(foot, text=i18n.L("关闭", "Close"),
                   command=self.destroy).pack(side="right", padx=(0, 6))
        self.status = tk.Label(foot, text="", bg=BG, fg=MUTED, font=UI_SM, anchor="w")
        self.status.pack(side="left")
        self._setup_filters()
        self.refresh()

    def _number_or_none(self, variable):
        text = variable.get().strip()
        return None if text == self.all_label else float(text)

    def _point_or_none(self, variable):
        text = variable.get().strip()
        return None if text == self.all_label else int(text)

    def _machs(self):
        return sorted({e.mach for e in self.entries if e.mach is not None})

    def _velocities(self, mach=None):
        return sorted({e.velocity for e in self.entries
                       if e.velocity is not None and (mach is None or e.mach == mach)})

    def _points(self, mach=None, velocity=None):
        return sorted({e.point for e in self.entries
                       if e.point is not None
                       and (mach is None or e.mach == mach)
                       and (velocity is None or e.velocity == velocity)})

    def _focus_entry(self):
        unstable = [e for e in self.entries
                    if (e.damping or 0.0) > 1e-6
                    and (e.frequency or 0.0) > 1e-6]
        if unstable:
            return max(unstable, key=lambda e: e.damping or 0.0)
        return self.entries[0] if self.entries else None

    def _setup_filters(self):
        if not self.context_available:
            return
        focus = self._focus_entry()
        mach = focus.mach if focus is not None else (self._machs()[0] if self._machs() else None)
        velocities = self._velocities(mach)
        velocity = focus.velocity if focus is not None and focus.velocity in velocities else (
            velocities[-1] if velocities else None)
        self.mach_box.configure(values=[self.all_label] + ["%.6g" % x for x in self._machs()])
        self.vel_box.configure(values=[self.all_label] + ["%.6g" % x for x in velocities])
        self.point_box.configure(values=[self.all_label] +
                                [str(x) for x in self._points(mach, velocity)])
        self.mach_var.set("%.6g" % mach if mach is not None else self.all_label)
        self.vel_var.set("%.6g" % velocity if velocity is not None else self.all_label)
        self.point_var.set(self.all_label)

    def _context_changed(self, _event=None):
        if not self.context_available:
            return
        mach = self._number_or_none(self.mach_var)
        velocities = self._velocities(mach)
        current_velocity = self.vel_var.get()
        self.vel_box.configure(values=[self.all_label] + ["%.6g" % x for x in velocities])
        if current_velocity not in self.vel_box.cget("values"):
            self.vel_var.set(self.all_label)
        velocity = self._number_or_none(self.vel_var)
        self.point_box.configure(values=[self.all_label] +
                                [str(x) for x in self._points(mach, velocity)])
        if self.point_var.get() not in self.point_box.cget("values"):
            self.point_var.set(self.all_label)
        self.refresh()

    def clear_velocity(self):
        self.vel_var.set(self.all_label)
        self._context_changed()

    def locate_unstable(self):
        # "Find unstable" is a global action: clear the condition filters so
        # the table can show the one positive-g branch at each Mach.
        if self.context_available:
            self.mach_var.set(self.all_label)
            self._context_changed()
        self.unstable_only.set(True)
        self.refresh()

    def reset(self):
        for var in (self.fmin, self.fmax, self.rmin, self.rmax):
            var.set("")
        self.limit.set("2000")
        self.unstable_only.set(False)
        self.nonzero_only.set(True)
        self._setup_filters()
        self.refresh()

    def refresh(self):
        try:
            fmin = _fnum(self.fmin.get(), "f min")
            fmax = _fnum(self.fmax.get(), "f max")
            rmin = _fnum(self.rmin.get(), "Re min")
            rmax = _fnum(self.rmax.get(), "Re max")
            limit = int(self.limit.get().strip() or "2000")
            if limit <= 0:
                raise ValueError(i18n.L("最多显示必须是正整数。", "Max rows must be positive."))
            mach = self._number_or_none(self.mach_var) if self.context_available else None
            velocity = self._number_or_none(self.vel_var) if self.context_available else None
            point = self._point_or_none(self.point_var) if self.context_available else None
        except (TypeError, ValueError) as exc:
            messagebox.showerror(i18n.L("筛选条件", "Filter"), str(exc), parent=self)
            return
        selected = []
        for entry in self.entries:
            f = entry.frequency
            r = entry.real
            if mach is not None and entry.mach != mach:
                continue
            if velocity is not None and entry.velocity != velocity:
                continue
            if point is not None and entry.point != point:
                continue
            if self.nonzero_only.get() and (f is None or abs(f) <= 1e-9):
                continue
            if self.unstable_only.get() and (entry.damping is None or entry.damping <= 1e-6):
                continue
            if fmin is not None and (f is None or f < fmin):
                continue
            if fmax is not None and (f is None or f > fmax):
                continue
            if rmin is not None and (r is None or r < rmin):
                continue
            if rmax is not None and (r is None or r > rmax):
                continue
            selected.append(entry)
        selected.sort(key=lambda e: ((e.point or 0), (e.frequency or 0.0), e.index))
        self.shown = selected[:limit]
        self.tree.delete(*self.tree.get_children())
        for entry in self.shown:
            unstable = (entry.damping or 0.0) > 1e-6
            self.tree.insert("", "end", iid=str(entry.index), tags=(("unstable",) if unstable else ()),
                             values=(entry.index,
                                     "" if entry.mach is None else "%.6g" % entry.mach,
                                     "" if entry.velocity is None else "%.6g" % entry.velocity,
                                     "" if entry.point is None else entry.point,
                                     entry.number,
                                     "" if entry.frequency is None else "%.6g" % entry.frequency,
                                     "" if entry.damping is None else "%+.4g" % entry.damping,
                                     "" if entry.real is None else "%.6g" % entry.real,
                                     "" if entry.imag is None else "%.6g" % entry.imag,
                                     "%d–%d" % (entry.start + 1, entry.end + 1)))
        unstable_count = sum(1 for entry in selected if (entry.damping or 0.0) > 1e-6)
        context_text = ""
        if mach is not None:
            context_text = " Mach %.6g" % mach
        if velocity is not None:
            context_text += " / V %.6g m/s" % velocity
        self.status.configure(text=i18n.L(
            "%s：匹配 %d 条，显示 %d 条；g>0 共 %d 条。红色行可能失稳。"
            % (context_text.strip() or "全部工况", len(selected), len(self.shown), unstable_count),
            "%s: %d match, showing %d; %d with g>0."
            % (context_text.strip() or "all conditions", len(selected), len(self.shown), unstable_count)))
        if self.shown:
            first = max((e for e in self.shown if (e.damping or 0.0) > 1e-6),
                        key=lambda e: e.damping or 0.0, default=self.shown[0])
            item = str(first.index)
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.tree.see(item)

    def _selected(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(i18n.L("选择振型", "Select a mode"),
                                i18n.L("先在上表中选择一张振型表。",
                                       "Select a table first."), parent=self)
            return None
        index = int(selection[0])
        return next((e for e in self.data.flutter_modes if e.index == index), None)

    def _mode_data(self, entry):
        mode = fp.parse_mode_block(self.data, entry)
        if not mode.rows:
            messagebox.showerror(i18n.L("振型为空", "Empty mode"),
                                 i18n.L("这张表没有解析到网格行（可能不是节点振型）。",
                                        "No GRID rows were parsed from this table."), parent=self)
            return None
        temp = copy.copy(self.data)
        temp.modes = [mode]
        temp.path = self.data.path
        # Do not make the viewer re-scan a 300 MB F06 for embedded geometry;
        # the viewer only needs the one parsed table and the BDF path.
        temp.lines = []
        temp.sections = []
        temp.pages = []
        temp.page_starts = []
        temp.messages = []
        temp.displacement = None
        return temp

    def open_3d(self):
        entry = self._selected()
        if entry is None:
            return
        temp = self._mode_data(entry)
        if temp is None:
            return
        try:
            from f06_modal_view import ModalViewer
            ModalViewer(self, temp, 0, self.data.path)
        except Exception as exc:
            messagebox.showerror(i18n.L("三维视图失败", "3D view failed"),
                                 str(exc), parent=self)

    def open_animated(self):
        entry = self._selected()
        if entry is None:
            return
        temp = self._mode_data(entry)
        if temp is None:
            return
        try:
            from f06_mode_view import ModeShapeViewer
            ModeShapeViewer(self, temp, 0, self.data.path)
        except Exception as exc:
            messagebox.showerror(i18n.L("动画视图失败", "Animated view failed"),
                                 str(exc), parent=self)
