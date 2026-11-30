"""3D GRID picker for F06 Reader V1.2 static aeroelastic curves."""
import math
import tkinter as tk
from tkinter import ttk

import f06_i18n as i18n
from f06_reader_app import setup_matplotlib


def _L(zh, en):
    return i18n.L(zh, en)


ZOOM_STEP = 1.15          # span multiplier per wheel notch when zooming out
MIN_SPAN_RATIO = 1e-4     # never zoom in past this fraction of the model size
MAX_SPAN_RATIO = 200.0    # never zoom out past this multiple of the model size


def zoom_limits(limits, factor, min_span=0.0, max_span=None):
    """Scale each ``(lo, hi)`` pair about its own center.

    ``factor < 1`` zooms in.  Returns the new limit pairs so the maths can be
    unit-tested without a Tk window.
    """
    out = []
    for lo, hi in limits:
        center = 0.5 * (lo + hi)
        span = (hi - lo) * factor
        if min_span:
            span = max(span, min_span)
        if max_span is not None:
            span = min(span, max_span)
        out.append((center - span / 2.0, center + span / 2.0))
    return out


class NodePicker(tk.Toplevel):
    """Pick a BDF GRID on a rotatable 3D wireframe."""

    def __init__(self, parent, geometry, initial=None, allowed=None, on_pick=None):
        super().__init__(parent)
        self.geometry_data = geometry
        self.allowed = set(allowed) if allowed else set(geometry.nodes)
        self.on_pick = on_pick
        self.selected = None
        self._press_xy = None
        self._highlight = None
        self.title(_L("三维选点 — 静气弹曲线", "3D GRID picker — static aeroelastic curve"))
        self.configure(bg="#f4f6f9")
        self.geometry("1040x760")
        self.minsize(860, 620)
        self.transient(parent)
        self.grab_set()

        head = tk.Frame(self, bg="#f4f6f9")
        head.pack(fill="x", padx=14, pady=(10, 2))
        tk.Label(head, text=_L("三维选点", "3D GRID picker"),
                 bg="#f4f6f9", fg="#111827",
                 font=("Microsoft YaHei UI", 14, "bold")).pack(side="left")
        tk.Label(head, text=_L("左键拖动旋转，右键/中键平移，滚轮缩放；单击节点选择",
                               "Drag to rotate, right/middle-drag to pan, wheel to zoom; click a node"),
                 bg="#f4f6f9", fg="#4b5563",
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(12, 0))

        bar = tk.Frame(self, bg="#f4f6f9")
        bar.pack(fill="x", padx=14, pady=(2, 4))
        self.selected_label = tk.Label(bar, text=_L("尚未选择 GRID", "No GRID selected"),
                                       bg="#f4f6f9", fg="#334155",
                                       font=("Microsoft YaHei UI", 10, "bold"))
        self.selected_label.pack(side="left")
        self.apply_btn = ttk.Button(bar, text=_L("使用此 GRID", "Use this GRID"),
                                    command=self.apply, state="disabled")
        self.apply_btn.pack(side="right")
        ttk.Button(bar, text=_L("取消", "Cancel"), command=self.destroy).pack(
            side="right", padx=(0, 8))
        ttk.Button(bar, text=_L("适应模型", "Fit"), command=self.fit).pack(
            side="right", padx=(0, 8))

        try:
            setup_matplotlib()
        except Exception:
            pass
        import matplotlib
        matplotlib.use("TkAgg")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from matplotlib.figure import Figure
        from mpl_toolkits.mplot3d.art3d import Line3DCollection
        self.fig = Figure(figsize=(10.0, 6.1), dpi=100, facecolor="white")
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.toolbar = NavigationToolbar2Tk(self.canvas, self)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.ax = self.fig.add_subplot(111, projection="3d")
        self.ax.set_facecolor("white")
        segments = [pair for pair in geometry.segments()
                    if pair[0] in geometry.nodes and pair[1] in geometry.nodes]
        if segments:
            lines = [[geometry.nodes[a], geometry.nodes[b]] for a, b in segments]
            self.ax.add_collection3d(Line3DCollection(lines, colors="#94a3b8",
                                                       linewidths=0.7, alpha=0.9))
        xs = [p[0] for p in geometry.nodes.values()]
        ys = [p[1] for p in geometry.nodes.values()]
        zs = [p[2] for p in geometry.nodes.values()]
        self.ax.scatter(xs, ys, zs, c="#64748b", s=5, depthshade=False, alpha=0.65)
        self.ax.set_xlabel("X", fontsize=8)
        self.ax.set_ylabel("Y", fontsize=8)
        self.ax.set_zlabel("Z", fontsize=8)
        try:
            dx = max(xs) - min(xs)
            dy = max(ys) - min(ys)
            dz = max(zs) - min(zs)
            if dz <= 1e-9:
                dz = max(dx, dy, 1.0) * 0.12
            if dx <= 1e-9:
                dx = max(dy, dz, 1.0) * 0.12
            if dy <= 1e-9:
                dy = max(dx, dz, 1.0) * 0.12
            self.ax.set_box_aspect((dx, dy, dz))
        except Exception:
            pass
        self.ax.grid(True, alpha=0.25)
        self.ax.set_title(_L("点击一个 GRID 节点（只允许有位移结果的节点）",
                             "Click a GRID node (only nodes with results)"), fontsize=10)
        self._set_limits()
        self.ax.view_init(elev=22, azim=-58)
        # mplot3d's own middle-button pan translates a 2-D view limit that the
        # 3-D projection never uses, and its right button zooms by dragging.
        # Take both over and pan the real axes limits instead.
        try:
            self.ax.mouse_init(rotate_btn=1, pan_btn=[], zoom_btn=[])
        except Exception:
            pass
        self._pan = None
        self.canvas.mpl_connect("button_press_event", self._press)
        self.canvas.mpl_connect("button_press_event", self._pan_press)
        self.canvas.mpl_connect("motion_notify_event", self._pan_move)
        self.canvas.mpl_connect("button_release_event", self._release)
        self.canvas.mpl_connect("button_release_event", self._pan_release)
        # matplotlib's Tk backend no longer ships wheel zoom, so drive the 3D
        # limits ourselves (the header text promises wheel zoom).
        widget = self.canvas.get_tk_widget()
        widget.bind("<MouseWheel>", self._wheel)
        widget.bind("<Button-4>", lambda event: self._wheel_steps(1))
        widget.bind("<Button-5>", lambda event: self._wheel_steps(-1))
        self.canvas.draw()
        if initial is not None and int(initial) in self.allowed:
            self.select(int(initial))

    def _set_limits(self):
        (x0, y0, z0), (x1, y1, z1) = self.geometry_data.bounds()
        pad = max(x1 - x0, y1 - y0, z1 - z0, 1.0) * 0.06
        self._base_span = max(x1 - x0, y1 - y0, z1 - z0, 1.0)
        self.ax.set_xlim(x0 - pad, x1 + pad)
        self.ax.set_ylim(y0 - pad, y1 + pad)
        self.ax.set_zlim(z0 - pad, z1 + pad)

    def _limits(self):
        return [self.ax.get_xlim(), self.ax.get_ylim(), self.ax.get_zlim()]

    def _apply_limits(self, limits):
        (x0, x1), (y0, y1), (z0, z1) = limits
        self.ax.set_xlim(x0, x1)
        self.ax.set_ylim(y0, y1)
        self.ax.set_zlim(z0, z1)

    def _wheel(self, event):
        delta = getattr(event, "delta", 0) or 0
        if not delta:
            return "break"
        return self._wheel_steps(max(-3.0, min(3.0, float(delta) / 120.0)))

    def _wheel_steps(self, steps):
        """Zoom in for positive ``steps`` (wheel up / Button-4)."""
        if not steps:
            return "break"
        base = getattr(self, "_base_span", 0.0) or 0.0
        limits = zoom_limits(self._limits(), ZOOM_STEP ** (-steps),
                             min_span=base * MIN_SPAN_RATIO,
                             max_span=base * MAX_SPAN_RATIO if base else None)
        self._apply_limits(limits)
        self.canvas.draw_idle()
        return "break"

    def fit(self):
        self._set_limits()
        self.canvas.draw_idle()

    @staticmethod
    def _basis(ax):
        """Screen right/up directions in data space for the current 3-D view."""
        a = math.radians(ax.azim)
        e = math.radians(ax.elev)
        return ((-math.sin(a), math.cos(a), 0.0),
                (-math.sin(e) * math.cos(a), -math.sin(e) * math.sin(a), math.cos(e)))

    def _pan_press(self, event):
        if event.button not in (2, 3) or event.x is None:
            return
        toolbar = getattr(self, "toolbar", None)
        if toolbar is not None and toolbar.mode:
            return
        ax = self.ax
        self._pan = (event.x, event.y, ax.get_xlim(), ax.get_ylim(), ax.get_zlim())

    def _pan_move(self, event):
        if self._pan is None or event.x is None:
            return
        x0, y0, xlim, ylim, zlim = self._pan
        dx, dy = event.x - x0, event.y - y0
        if not dx and not dy:
            return
        sx = dx / max(1, self.ax.bbox.width)
        sy = dy / max(1, self.ax.bbox.height)
        right, up = self._basis(self.ax)
        span = max(xlim[1] - xlim[0], ylim[1] - ylim[0], zlim[1] - zlim[0])
        for setter, bounds, index in ((self.ax.set_xlim, xlim, 0),
                                      (self.ax.set_ylim, ylim, 1),
                                      (self.ax.set_zlim, zlim, 2)):
            shift = span * (sx * right[index] + sy * up[index])
            setter(bounds[0] - shift, bounds[1] - shift)
        self.canvas.draw_idle()

    def _pan_release(self, event):
        self._pan = None

    def _press(self, event):
        if event.button != 1:
            self._press_xy = None
            return
        # Do not pick while the matplotlib pan/zoom toolbar is active.
        if getattr(self, "toolbar", None) is not None and self.toolbar.mode:
            self._press_xy = None
            return
        self._press_xy = (event.x, event.y)

    def _release(self, event):
        if self._press_xy is None or event.button != 1:
            self._press_xy = None
            return
        x0, y0 = self._press_xy
        self._press_xy = None
        if abs(event.x - x0) > 4 or abs(event.y - y0) > 4:
            return  # rotate/pan, not a click
        if event.inaxes is not self.ax:
            return
        gid = self._nearest_node(event.x, event.y)
        if gid is not None:
            self.select(gid)

    def _nearest_node(self, x_pixel, y_pixel):
        import numpy as np
        from mpl_toolkits.mplot3d import proj3d
        ids = [gid for gid in self.geometry_data.nodes if gid in self.allowed]
        if not ids:
            return None
        points = np.array([self.geometry_data.nodes[g] for g in ids], dtype=float)
        x2, y2, _ = proj3d.proj_transform(points[:, 0], points[:, 1], points[:, 2],
                                          self.ax.get_proj())
        screen = self.ax.transData.transform(np.column_stack([x2, y2]))
        distance = ((screen[:, 0] - x_pixel) ** 2 +
                    (screen[:, 1] - y_pixel) ** 2)
        index = int(np.argmin(distance))
        if math.sqrt(float(distance[index])) > 16.0:
            return None
        return ids[index]

    def select(self, gid):
        if gid not in self.geometry_data.nodes:
            return
        self.selected = int(gid)
        x, y, z = self.geometry_data.nodes[self.selected]
        if self._highlight is not None:
            try:
                self._highlight.remove()
            except Exception:
                pass
        self._highlight = self.ax.scatter([x], [y], [z], c="#dc2626", s=55,
                                          depthshade=False, edgecolors="white",
                                          linewidths=0.8, zorder=10)
        self.selected_label.configure(
            text=_L("已选 GRID %d  |  X=%.6g Y=%.6g Z=%.6g" % (self.selected, x, y, z),
                    "GRID %d  |  X=%.6g Y=%.6g Z=%.6g" % (self.selected, x, y, z)))
        self.apply_btn.configure(state="normal")
        self.canvas.draw_idle()

    def apply(self):
        if self.selected is None:
            return
        if self.on_pick is not None:
            self.on_pick(self.selected)
        self.destroy()
