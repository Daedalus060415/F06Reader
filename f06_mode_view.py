# -*- coding: utf-8 -*-
"""Interactive 3D/2D mode-shape viewer for F06 Reader.

The F06 file carries the eigenvectors; the neighbouring BDF carries the
geometry.  This window overlays the undeformed wireframe with the scaled mode
shape so a user can distinguish bending and torsion without opening Patran.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import f06_geometry as geomlib
import f06_i18n as i18n
import f06_parser as fp

BG = "#f4f6f9"
CARD = "#ffffff"
TEXT = "#0f172a"
MUTED = "#64748b"
BORDER = "#e2e8f0"
UI_FONT = ("Microsoft YaHei UI", 10)
UI_FONT_SM = ("Microsoft YaHei UI", 9)
UI_FONT_B = ("Microsoft YaHei UI", 10, "bold")
TITLE_FONT = ("Microsoft YaHei UI", 14, "bold")
MONO_FONT = ("Consolas", 9)


def _fmt(v: float) -> str:
    if v == 0.0:
        return "0"
    if 1e-3 <= abs(v) < 1e5:
        return "%.4g" % v
    return "%.3e" % v


class ModeShapeViewer(tk.Toplevel):
    def __init__(self, parent, data: fp.F06Data, mode_index: int = 0,
                 f06_path: str = ""):
        super().__init__(parent)
        self.parent = parent
        self.data = data
        self.f06_path = f06_path or getattr(data, "path", "")
        self.mode_index = max(0, min(mode_index, len(data.modes) - 1))
        self.geometry_data: Optional[geomlib.BdfGeometry] = None
        self.fig = None
        self.canvas = None
        self._cbar = None
        self._anim_job = None
        self._anim_phase = 0.0
        self._scale_job = None
        self._segments: List[Tuple[int, int]] = []
        self._disp: Dict[int, Tuple[float, float, float]] = {}
        self._max_translation = 0.0
        self._auto_scale = 1.0
        self._user_scale = 1.0
        self.view_name = "ISO"
        self._view_angles = {
            "ISO": (24, -58),
            "XY": (90, -90),
            "XZ": (0, -90),
            "YZ": (0, 0),
        }

        self.title(i18n.L("F06 模态振型 — 三维视图", "F06 mode shape — 3D view"))
        self.geometry("1240x820")
        self.minsize(960, 620)
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.mode_var = tk.StringVar()
        self.scale_var = tk.DoubleVar(value=1.0)
        self.anim_var = tk.BooleanVar(value=False)
        self.display_var = tk.StringVar(value="deformed")
        self.component_var = tk.StringVar(value="real")
        self._complex = any(getattr(m, "is_complex", False) for m in data.modes)
        self.fit_active = tk.BooleanVar(value=True)
        self.show_ids = tk.BooleanVar(value=False)
        self._selected_gid: Optional[int] = None
        self._pick_points: Dict[int, Tuple[float, float, float]] = {}
        self._pick_press: Optional[Tuple[float, float]] = None
        self._ax = None
        self._base_notes = ""
        self._active: List[int] = []
        self._anim_ready = False
        self._anim_line = None
        self._anim_scatter = None
        self._anim_base_segments = []

        self._build_ui()
        self._refresh_modes()
        self.after(80, self._initial_bdf)

    # -- UI -----------------------------------------------------------------
    def _build_ui(self) -> None:
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=14, pady=(10, 2))
        tk.Label(head, text=i18n.L("模态振型 — 三维视图", "Mode shape — 3D view"),
                 bg=BG, fg=TEXT, font=TITLE_FONT).pack(side="left")
        ttk.Button(head, text=i18n.L("关闭", "Close"), command=self.close).pack(side="right")
        ttk.Button(head, text=i18n.L("保存图片", "Save figure"), command=self.save_png).pack(
            side="right", padx=(0, 6))

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        self.plot_holder = tk.Frame(body, bg=CARD, highlightbackground=BORDER,
                                    highlightthickness=1)
        self.plot_holder.pack(side="left", fill="both", expand=True,
                              padx=(14, 8), pady=(0, 10))
        side = tk.Frame(body, bg=BG, width=300)
        side.pack(side="right", fill="y", padx=(0, 14), pady=(0, 10))
        side.pack_propagate(False)

        def section(text):
            tk.Label(side, text=text, bg=BG, fg=MUTED, font=UI_FONT_B,
                     anchor="w").pack(fill="x", pady=(8, 2))

        section(i18n.L("模态", "Mode"))
        self.mode_combo = ttk.Combobox(side, textvariable=self.mode_var, state="readonly",
                                       width=28)
        self.mode_combo.pack(fill="x")
        self.mode_combo.bind("<<ComboboxSelected>>", self._mode_changed)
        ttk.Button(side, text=i18n.L("打开 BDF 几何", "Open BDF geometry"),
                   command=self._open_bdf).pack(fill="x", pady=(4, 2))
        self.bdf_lbl = tk.Label(side, text=i18n.L("几何：自动查找中…", "Geometry: searching…"),
                                bg=BG, fg=MUTED, font=UI_FONT_SM, anchor="w",
                                justify="left", wraplength=280)
        self.bdf_lbl.pack(fill="x")

        section(i18n.L("显示", "Show"))
        disp_row = tk.Frame(side, bg=BG)
        disp_row.pack(fill="x")
        ttk.Radiobutton(disp_row, text=i18n.L("变形", "Deformed"), value="deformed",
                        variable=self.display_var, command=self._display_changed).pack(side="left")
        ttk.Radiobutton(disp_row, text=i18n.L("结构", "Structure"), value="structure",
                        variable=self.display_var, command=self._display_changed).pack(
                            side="left", padx=(8, 0))
        ttk.Checkbutton(side, text=i18n.L("显示节点号 / Node IDs", "Show node IDs"),
                        variable=self.show_ids, command=self._render).pack(anchor="w", pady=(3, 0))
        ttk.Checkbutton(side, text=i18n.L("适配振型区域 / Fit mode", "Fit mode region"),
                        variable=self.fit_active, command=self._render).pack(anchor="w")
        ttk.Checkbutton(side, text=i18n.L("动画 / Animate", "Animate"),
                        variable=self.anim_var, command=self._toggle_anim).pack(anchor="w")

        if self._complex:
            section(i18n.L("复模态分量", "Complex component"))
            for text, value in ((i18n.L("实部", "Real part"), "real"),
                                (i18n.L("虚部", "Imaginary part"), "imag"),
                                (i18n.L("幅值", "Magnitude"), "mag")):
                ttk.Radiobutton(side, text=text, value=value,
                                variable=self.component_var,
                                command=self._component_changed).pack(anchor="w")

        section(i18n.L("变形放大", "Deformation scale"))
        scale_row = tk.Frame(side, bg=BG)
        scale_row.pack(fill="x")
        self.scale_lbl = tk.Label(scale_row, text="×1.00", bg=BG, fg=TEXT,
                                  font=UI_FONT_SM, width=7, anchor="w")
        self.scale_lbl.pack(side="left")
        ttk.Button(scale_row, text=i18n.L("自动", "Auto"), command=self._reset_scale).pack(
            side="right")
        self.scale = ttk.Scale(side, from_=0.1, to=4.0, variable=self.scale_var,
                               command=self._scale_changed, length=270)
        self.scale.pack(fill="x", pady=(2, 0))

        section(i18n.L("视角", "View"))
        views = tk.Frame(side, bg=BG)
        views.pack(fill="x")
        for i, (text, view) in enumerate(((i18n.L("等轴测", "ISO"), "ISO"),
                                          (i18n.L("XY 俯视", "XY"), "XY"),
                                          (i18n.L("XZ 前视", "XZ"), "XZ"),
                                          (i18n.L("YZ 侧视", "YZ"), "YZ"))):
            ttk.Button(views, text=text, width=10,
                       command=lambda v=view: self._set_view(v)).grid(
                           row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        views.columnconfigure(0, weight=1)
        views.columnconfigure(1, weight=1)

        self.info_lbl = tk.Label(side, text="", bg=BG, fg=TEXT, font=UI_FONT_SM,
                                 anchor="w", justify="left", wraplength=280)
        self.info_lbl.pack(fill="x", pady=(10, 2))
        self.notes_lbl = tk.Label(side, text="", bg=BG, fg=MUTED, font=UI_FONT_SM,
                                  anchor="w", justify="left", wraplength=280)
        self.notes_lbl.pack(fill="x", pady=(0, 2))
        self.pick_lbl = tk.Label(side, text="", bg="#eff6ff", fg="#1d4ed8", font=UI_FONT_SM,
                                 anchor="w", justify="left", wraplength=280)
        self.pick_lbl.pack(fill="x", pady=(2, 4))
        tk.Label(side, text=i18n.L("左键拖动旋转；右键/中键拖动平移；滚轮缩放；点击节点看编号、坐标和位移。",
                                   "Left-drag orbit; right/middle-drag pan; wheel zoom; click a node for ID, coordinates and displacement."),
                 bg=BG, fg=MUTED, font=UI_FONT_SM, anchor="w", justify="left",
                 wraplength=280).pack(side="bottom", fill="x", pady=(4, 0))

    def _refresh_modes(self) -> None:
        labels = ["%d  (%.6g Hz)" % (m.mode, m.cycles or 0.0) for m in self.data.modes]
        self.mode_combo.configure(values=labels)
        if labels:
            self.mode_index = max(0, min(self.mode_index, len(labels) - 1))
            self.mode_var.set(labels[self.mode_index])
            self.mode_combo.current(self.mode_index)

    def _initial_bdf(self) -> None:
        if self.geometry_data is not None:return
        path = geomlib.find_bdf_for_f06(self.f06_path)
        if path:
            self._load_bdf(path, quiet=True)
        else:
            self._show_empty(i18n.L(
                "没有自动找到同名的 BDF 几何。\n\n"
                "请点“打开 BDF 几何”，选择生成这份 F06 的 BDF 文件。\n"
                "F06 只包含振型数值，不包含节点坐标。",
                "No matching BDF geometry was found next to this F06.\n\n"
                "Use “Open BDF geometry” and select the BDF that produced this F06.\n"
                "The F06 contains eigenvectors, not node coordinates."))

    def _open_bdf(self) -> None:
        path = filedialog.askopenfilename(
            title=i18n.L("选择生成该 F06 的 BDF 几何", "Select the BDF geometry"),
            filetypes=[("Nastran BDF", "*.bdf *.dat *.nas"), ("All files", "*.*")],
            parent=self)
        if not path:
            return
        self._load_bdf(path)

    def _load_bdf(self, path: str, quiet: bool = False) -> None:
        try:
            from f06_static_view import static_geometry
            from f06_geometry_check import validate_geometry
            geometry_data = static_geometry(path)
            validate_geometry(self.data,geometry_data)
        except Exception as exc:
            if not quiet:
                messagebox.showerror(i18n.L("BDF 读取失败", "BDF read failed"),
                                     str(exc), parent=self)
            self.notes_lbl.configure(text=str(exc))
            return
        if not geometry_data.nodes:
            if not quiet:
                messagebox.showerror(i18n.L("BDF 无几何", "No BDF geometry"),
                                     i18n.L("文件中没有可用的 GRID。", "No usable GRID found."),
                                     parent=self)
            return
        self.geometry_data = geometry_data
        self.bdf_lbl.configure(text=i18n.L("几何：", "Geometry: ") + os.path.basename(path))
        notes = []
        if geometry_data.notes:
            notes.extend(geometry_data.notes[:3])
        if not geometry_data.beams and not geometry_data.shells:
            notes.append(i18n.L("没有梁/壳单元，只显示节点。", "No beam/shell elements; nodes only."))
        self._base_notes = "  ".join(notes)
        self.notes_lbl.configure(text=self._base_notes)
        self._prepare_mode()
        self._render()

    # -- mode data ----------------------------------------------------------
    def _current_mode(self):
        if not self.data.modes:
            return None
        return self.data.modes[max(0, min(self.mode_index, len(self.data.modes) - 1))]

    def _prepare_mode(self) -> None:
        mode = self._current_mode()
        self._disp = {}
        self._real = {}
        self._imag = {}
        self._max_translation = 0.0
        if mode is None:
            return
        component = self.component_var.get()
        imag = {int(row[0]): tuple(float(v or 0.0) for v in row[2:8])
                for row in getattr(mode, "imag_rows", [])}
        max_v = 0.0
        for row in mode.rows:
            if len(row) < 8:
                continue
            try:
                gid = int(row[0])
                real = tuple(float(v or 0.0) for v in row[2:8])
            except (TypeError, ValueError):
                continue
            im = imag.get(gid, (0.0,) * 6)
            self._real[gid] = real
            self._imag[gid] = im
            if component == "imag":
                t = im[:3]
            elif component == "mag":
                t = tuple(math.hypot(real[k], im[k]) for k in range(3))
            else:
                t = real[:3]
            self._disp[gid] = t
            max_v = max(max_v, math.sqrt(sum(v * v for v in t)))
        self._max_translation = max_v
        limit = max(max_v * 1e-6, 1e-12)
        self._active = [gid for gid, d in self._disp.items()
                        if math.sqrt(sum(v * v for v in d)) > limit]
        if self.geometry_data is not None:
            self._auto_scale = geomlib.deformation_scale(self.geometry_data, max_v)
            self._segments = self.geometry_data.segments()
        else:
            self._auto_scale = 1.0
            self._segments = []

    def _component_changed(self) -> None:
        self._anim_var_stop()
        self._prepare_mode()
        self._render()

    def _mode_changed(self, _event=None) -> None:
        self.mode_index = self.mode_combo.current() if self.mode_combo.current() >= 0 else 0
        self._anim_var_stop()
        self._prepare_mode()
        self._render()

    def _scale_changed(self, _value=None) -> None:
        self._user_scale = float(self.scale_var.get())
        self.scale_lbl.configure(text="×%.2f" % self._user_scale)
        if self._scale_job is not None:
            self.after_cancel(self._scale_job)
        self._scale_job = self.after(90, self._render_scheduled)

    def _render_scheduled(self) -> None:
        self._scale_job = None
        self._render()

    def _reset_scale(self) -> None:
        self.scale_var.set(1.0)
        self._user_scale = 1.0
        self.scale_lbl.configure(text="×1.00")
        self._render()

    def _set_view(self, view: str) -> None:
        self.view_name = view
        if self.canvas is not None:
            self._render()

    def _display_changed(self) -> None:
        if self.display_var.get() == "structure":
            self.anim_var.set(False)
            self._stop_anim()
        self._render()

    def _anim_var_stop(self) -> None:
        self.anim_var.set(False)
        self._stop_anim()

    def _toggle_anim(self) -> None:
        if self.anim_var.get():
            if self.display_var.get() == "structure":
                self.anim_var.set(False)
                return
            if self.geometry_data is None:
                self.anim_var.set(False)
                return
            if len(self._segments) > 8000:
                self.anim_var.set(False)
                messagebox.showinfo(i18n.L("动画已关闭", "Animation disabled"),
                                    i18n.L("模型单元太多，动画会明显变慢；请用放大滑块查看。",
                                           "This model has too many elements for smooth animation; use the scale slider."),
                                    parent=self)
                return
            self._anim_phase = 0.0
            self._anim_tick()
        else:
            self._stop_anim()

    def _stop_anim(self) -> None:
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None

    def _anim_tick(self) -> None:
        if not self.winfo_exists() or not self.anim_var.get():
            return
        self._anim_phase += 0.22
        self._render(anim_phase=self._anim_phase)
        # The fast path updates existing artists (about 0.02 s/frame on the
        # 746-GRID flutter model), so 20 fps is comfortably within budget.
        self._anim_job = self.after(50, self._anim_tick)

    # -- plotting -----------------------------------------------------------
    def _new_fig(self):
        import matplotlib
        matplotlib.use("TkAgg")
        try:
            import f06_reader_app as appmod
            appmod.setup_matplotlib()
        except Exception:
            pass
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(8.6, 7.4), dpi=100, facecolor=CARD)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.plot_holder)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        return self.fig

    def _show_empty(self, msg: str) -> None:
        if self.fig is None:
            self._new_fig()
        self.fig.clear()
        ax = self.fig.add_axes([0.0, 0.0, 1.0, 1.0])
        ax.set_axis_off()
        ax.text(0.5, 0.5, msg, ha="center", va="center", fontsize=11, color=TEXT,
                transform=ax.transAxes, wrap=True)
        self._ax = None
        self._pick_points = {}
        self.info_lbl.configure(text="")
        self.pick_lbl.configure(text="")
        self._base_notes = ""
        self._cbar = None
        self.canvas.draw_idle()

    def _draw_node_labels(self, ax) -> None:
        if not self.show_ids.get() or self.geometry_data is None:
            return
        ids = sorted(self.geometry_data.nodes)
        if not ids:
            return
        if len(ids) > 60:
            step = int(math.ceil(len(ids) / 60.0))
            chosen = ids[::step]
        else:
            chosen = list(ids)
        mode = self._current_mode()
        extra = []
        if mode is not None and mode.max_translation_grid in self.geometry_data.nodes:
            extra.append(mode.max_translation_grid)
        if self._selected_gid in self.geometry_data.nodes:
            extra.append(self._selected_gid)
        for gid in extra:
            if gid not in chosen:
                chosen.append(gid)
        for gid in chosen:
            p = self._pick_points.get(gid, self.geometry_data.nodes[gid])
            ax.text(p[0], p[1], p[2], " %d" % gid, fontsize=6,
                    color="#334155", clip_on=True)

    def _update_pick_info(self) -> None:
        if self._selected_gid is None or self.geometry_data is None:
            self.pick_lbl.configure(text="")
            return
        gid = self._selected_gid
        pos = self.geometry_data.nodes.get(gid)
        if pos is None:
            self.pick_lbl.configure(text="")
            return
        d = self._disp.get(gid, (0.0, 0.0, 0.0))
        mag = math.sqrt(sum(v * v for v in d))
        self.pick_lbl.configure(text=(
            "GRID %d   X=%s  Y=%s  Z=%s   |   T=(%s, %s, %s)   |   |T|=%s" %
            (gid, _fmt(pos[0]), _fmt(pos[1]), _fmt(pos[2]),
             _fmt(d[0]), _fmt(d[1]), _fmt(d[2]), _fmt(mag))))

    def _on_press(self, event) -> None:
        if event.button == 1:
            self._pick_press = (event.x, event.y)
        else:
            self._pick_press = None

    def _on_release(self, event) -> None:
        if self._pick_press is None or self._ax is None or not self._pick_points:
            self._pick_press = None
            return
        dx = event.x - self._pick_press[0]
        dy = event.y - self._pick_press[1]
        self._pick_press = None
        if abs(dx) > 4 or abs(dy) > 4:
            return  # an orbit/pan drag, not a node pick
        try:
            from mpl_toolkits.mplot3d import proj3d
            best = None
            best_dist = 18.0
            for gid, p in self._pick_points.items():
                x2, y2, _ = proj3d.proj_transform(p[0], p[1], p[2], self._ax.get_proj())
                px, py = self._ax.transData.transform((x2, y2))
                dist = math.hypot(px - event.x, py - event.y)
                if dist < best_dist:
                    best, best_dist = gid, dist
        except Exception:
            return
        if best is not None:
            self._selected_gid = best
            self._update_pick_info()
            self._render()

    def _render(self, anim_phase: float = None) -> None:
        if anim_phase is not None and self._anim_ready:
            if self._animate_frame(anim_phase):
                return
        if self.geometry_data is None:
            return
        self._anim_ready = False
        if self.fig is None:
            self._new_fig()
        import numpy as np
        from matplotlib.colors import Normalize
        from mpl_toolkits.mplot3d.art3d import Line3DCollection

        mode = self._current_mode()
        if mode is None:
            self._show_empty(i18n.L("没有模态振型数据", "No mode-shape data"))
            return
        nodes = self.geometry_data.nodes
        deformed_on = self.display_var.get() != "structure"
        if not deformed_on:
            scale = 0.0
        elif anim_phase is None or self._complex:
            scale = self._auto_scale * self._user_scale
        else:
            scale = self._auto_scale * self._user_scale * (0.5 - 0.5 * math.cos(anim_phase))

        def effective(gid):
            if anim_phase is not None and self._complex:
                real = self._real.get(gid, (0.0, 0.0, 0.0))
                im = self._imag.get(gid, (0.0,) * 6)
                c, s = math.cos(anim_phase), math.sin(anim_phase)
                return tuple(real[k] * c - im[k] * s for k in range(3))
            return self._disp.get(gid, (0.0, 0.0, 0.0))
        self.fig.clear()
        if deformed_on:
            ax = self.fig.add_axes([0.015, 0.02, 0.80, 0.91], projection="3d")
        else:
            ax = self.fig.add_axes([0.015, 0.02, 0.975, 0.91], projection="3d")
        self._ax = ax
        ax.set_facecolor("#fbfdff")
        ax.set_proj_type("ortho")
        ax.set_anchor("W")
        elev, azim = self._view_angles.get(self.view_name, (24, -58))
        ax.view_init(elev=elev, azim=azim)

        base_segments = []
        for ga, gb in self._segments:
            base_segments.append([nodes[ga], nodes[gb]])
        if base_segments:
            base = Line3DCollection(base_segments, colors="#cbd5e1",
                                    linewidths=0.65, alpha=0.75)
            ax.add_collection3d(base)

        deformed = []
        avg_mag = []
        mags = []
        max_mag = 0.0
        self._pick_points = {}
        for gid, pos in nodes.items():
            d = effective(gid)
            q = (pos[0] + scale * d[0], pos[1] + scale * d[1], pos[2] + scale * d[2])
            self._pick_points[gid] = q
            m = math.sqrt(sum(v * v for v in d))
            mags.append(m)
            max_mag = max(max_mag, m)
        for ga, gb in self._segments:
            qa, qb = self._pick_points[ga], self._pick_points[gb]
            deformed.append([qa, qb])
            da = effective(ga)
            db = effective(gb)
            avg_mag.append(0.5 * (math.sqrt(sum(v * v for v in da))
                                  + math.sqrt(sum(v * v for v in db))))

        norm = Normalize(vmin=0.0, vmax=max(max_mag, 1e-30))
        lc = None
        if deformed_on and deformed:
            lc = Line3DCollection(deformed, cmap="turbo", norm=norm,
                                  linewidths=1.8, alpha=0.95)
            lc.set_array(np.asarray(avg_mag))
            ax.add_collection3d(lc)
            cax = self.fig.add_axes([0.835, 0.18, 0.022, 0.64])
            self._cbar = self.fig.colorbar(lc, cax=cax, label="|T| (model units)")
        else:
            self._cbar = None

        scatter = None
        if mags:
            pts = [self._pick_points[gid] for gid in nodes]
            if deformed_on:
                scatter = ax.scatter([p[0] for p in pts], [p[1] for p in pts],
                                     [p[2] for p in pts],
                                     c=mags, cmap="turbo", norm=norm, s=5,
                                     depthshade=False, alpha=0.9)
            else:
                scatter = ax.scatter([p[0] for p in pts], [p[1] for p in pts],
                                     [p[2] for p in pts],
                                     c="#64748b", s=5, depthshade=False, alpha=0.85)
        self._anim_line = lc
        self._anim_scatter = scatter
        self._anim_base_segments = list(self._segments)

        (gx0, gy0, gz0), (gx1, gy1, gz1) = self.geometry_data.bounds()
        geometry_extent = max(gx1 - gx0, gy1 - gy0, gz1 - gz0, 1e-9)
        fitted = False
        if deformed_on and self.fit_active.get() and self._active:
            pts_active = [self._pick_points[g] for g in self._active
                          if g in self._pick_points]
            if pts_active:
                ax0 = min(p[0] for p in pts_active)
                ax1 = max(p[0] for p in pts_active)
                ay0 = min(p[1] for p in pts_active)
                ay1 = max(p[1] for p in pts_active)
                az0 = min(p[2] for p in pts_active)
                az1 = max(p[2] for p in pts_active)
                active_extent = max(ax1 - ax0, ay1 - ay0, az1 - az0,
                                    geometry_extent * 0.02)
                # Count alone is not enough: nearly every node can carry a
                # tiny numeric value while the visible motion is local.
                if (len(self._active) < len(nodes) * 0.85
                        or active_extent < geometry_extent * 0.55):
                    x0, x1, y0, y1, z0, z1 = ax0, ax1, ay0, ay1, az0, az1
                    pad = max(active_extent * 0.35, abs(scale) * max_mag * 1.2,
                              geometry_extent * 0.01)
                    fitted = True
        if not fitted:
            x0, y0, z0 = gx0, gy0, gz0
            x1, y1, z1 = gx1, gy1, gz1
            pad = max(geometry_extent * 0.06, abs(scale) * max_mag * 1.12, 1e-9)
        ax.set_xlim(x0 - pad, x1 + pad)
        ax.set_ylim(y0 - pad, y1 + pad)
        ax.set_zlim(z0 - pad, z1 + pad)
        dx, dy, dz = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9), max(z1 - z0, 1e-9)
        aspect = (dx, dy, max(dz, max(dx, dy) * 0.05))
        try:
            ax.set_box_aspect(aspect, zoom=1.45)
        except TypeError:
            ax.set_box_aspect(aspect)
        ax.set_xlabel("X", fontsize=9)
        ax.set_ylabel("Y", fontsize=9)
        ax.set_zlabel("Z", fontsize=9)
        ax.tick_params(colors="#475569", labelsize=7)
        ax.grid(True, color="#e6ebf2", linewidth=0.6)
        if self._complex:
            comp_text = {"real": i18n.L("实部", "real part"),
                         "imag": i18n.L("虚部", "imaginary part"),
                         "mag": i18n.L("幅值", "magnitude")}.get(
                             self.component_var.get(), i18n.L("实部", "real part"))
            title = "COMPLEX MODE %d   %.6g Hz   [%s]" % (mode.mode, mode.cycles or 0.0, comp_text)
            if getattr(mode, "velocity", None) is not None:
                title += "   V=%.6g" % mode.velocity
        else:
            title = "MODE %d   %.6g Hz" % (mode.mode, mode.cycles or 0.0)
        if not deformed_on:
            title += i18n.L("   [结构 / structure]", "   [structure]")
        if fitted:
            title += i18n.L("   [适配振型区域]", "   [fit mode region]")
        ax.set_title(title, fontsize=11, color=TEXT)

        if self._selected_gid in self._pick_points:
            q = self._pick_points[self._selected_gid]
            ax.scatter([q[0]], [q[1]], [q[2]], s=55, c="#facc15",
                       edgecolors="#111827", linewidths=0.8, depthshade=False)
        self._draw_node_labels(ax)

        matched = sum(1 for gid in self._disp if gid in nodes)
        comp = geomlib.component_summary(mode)
        if deformed_on:
            info = ("Mode %d  ·  %.6g Hz  ·  max |T| %.4g @ GRID %d  ·  scale ×%.3g  ·  "
                    "BDF matched %d GRIDs" %
                    (mode.mode, mode.cycles or 0.0, self._max_translation,
                     mode.max_translation_grid, self._auto_scale * self._user_scale,
                     matched))
            if self._complex:
                info += "   |   " + i18n.L("复模态分量：", "complex component: ") + \
                    {"real": i18n.L("实部", "real"), "imag": i18n.L("虚部", "imag"),
                     "mag": i18n.L("幅值", "magnitude")}.get(self.component_var.get(), "real")
                if getattr(mode, "velocity", None) is not None:
                    info += "   |   V=%.6g" % mode.velocity
            if comp:
                info += "   |   " + i18n.L("主导分量：", "dominant: ") + comp
                info += i18n.L("（T=平动，R=转动）", " (T=translation, R=rotation)")
            info += i18n.L("   |   灰线=未变形，彩色=振型",
                           "   |   gray=undeformed, color=mode")
        else:
            info = ("Mode %d  ·  %.6g Hz  ·  " % (mode.mode, mode.cycles or 0.0)
                    + i18n.L("结构视图（未变形）", "structure view (undeformed)")
                    + "  ·  BDF matched %d GRIDs" % matched)
        self.info_lbl.configure(text=info)
        if matched == 0:
            self.notes_lbl.configure(text=i18n.L(
                "振型节点与当前 BDF 的 GRID 完全不匹配，请确认 BDF 与 F06 来自同一次求解。",
                "No mode-shape GRID matches this BDF; check that the BDF and F06 are from the same run."))
        else:
            self.notes_lbl.configure(text=self._base_notes)
        self._update_pick_info()
        self.canvas.draw_idle()
        self._anim_ready = self._anim_line is not None

    def _animate_frame(self, phase: float) -> bool:
        """Fast animation frame: update existing 3D artists, no fig.clear()."""
        try:
            import numpy as np
            if self.geometry_data is None or not self._anim_base_segments:
                return False
            nodes = self.geometry_data.nodes
            scale = self._auto_scale * self._user_scale
            c, s = math.cos(phase), math.sin(phase)

            def effective(gid):
                if self._complex:
                    real = self._real.get(gid, (0.0, 0.0, 0.0))
                    im = self._imag.get(gid, (0.0,) * 6)
                    return tuple(real[k] * c - im[k] * s for k in range(3))
                f = 0.5 - 0.5 * c
                return tuple(v * f for v in self._disp.get(gid, (0.0, 0.0, 0.0)))

            points = {}
            mags = []
            for gid, pos in nodes.items():
                d = effective(gid)
                points[gid] = (pos[0] + scale * d[0],
                               pos[1] + scale * d[1],
                               pos[2] + scale * d[2])
                mags.append(math.sqrt(sum(v * v for v in d)))
            segments = []
            avg_mag = []
            for ga, gb in self._anim_base_segments:
                segments.append([points[ga], points[gb]])
                da, db = effective(ga), effective(gb)
                avg_mag.append(0.5 * (math.sqrt(sum(v * v for v in da))
                                      + math.sqrt(sum(v * v for v in db))))
            self._anim_line.set_segments(segments)
            self._anim_line.set_array(np.asarray(avg_mag))
            if self._anim_scatter is not None:
                arr = np.array([points[g] for g in nodes])
                try:
                    self._anim_scatter._offsets3d = (arr[:, 0], arr[:, 1], arr[:, 2])
                except Exception:
                    pass
            self._pick_points = points
            self.canvas.draw_idle()
            return True
        except Exception:
            return False

    def save_png(self) -> None:
        if self.fig is None:
            return
        path = filedialog.asksaveasfilename(
            title=i18n.L("保存振型图片", "Save mode-shape figure"),
            defaultextension=".png",
            filetypes=[("PNG", "*.png")], parent=self)
        if not path:
            return
        try:
            self.fig.savefig(path, dpi=180, bbox_inches="tight")
        except Exception as exc:
            messagebox.showerror(i18n.L("保存失败", "Save failed"), str(exc), parent=self)

    def close(self) -> None:
        self._stop_anim()
        if self._scale_job is not None:
            try:
                self.after_cancel(self._scale_job)
            except Exception:
                pass
        if self.canvas is not None:
            idle=getattr(self.canvas, '_idle_draw_id', None)
            if idle:
                try:self.canvas.get_tk_widget().after_cancel(idle)
                except tk.TclError:pass
        try:
            import matplotlib.pyplot as plt
            if self.fig is not None:
                plt.close(self.fig)
        except Exception:
            pass
        self.destroy()
