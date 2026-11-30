"""SOL144 prescribed-angle static aeroelastic V–displacement plot.

The F06 produced by BDF Studio V1.2 contains one SUBCASE per (V, alpha) with
SUBTITLE lines such as "V=35 m/s alpha=2 deg".  This view groups those cases
by alpha or by speed and plots a user-selected GRID/component.
"""
from dataclasses import dataclass
import math
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional

import f06_i18n as i18n


def _L(zh, en):
    return i18n.L(zh, en)


@dataclass
class SweepCase:
    subcase: int
    velocity: Optional[float]
    alpha: Optional[float]
    mach: Optional[float]
    q: Optional[float]
    displacement: dict
    index: int


_CACHE = {}
_HAS_CACHE = {}
_V = re.compile(r"\bV\s*=\s*([\d.+Ee-]+)\s*M\s*/\s*S", re.I)
_A = re.compile(r"\balpha\s*=\s*([\d.+Ee-]+)\s*DEG", re.I)
_M = re.compile(r"\bMACH\s*=\s*([\d.+Ee-]+)", re.I)
_Q = re.compile(r"\bQ\s*=\s*([\d.+Ee-]+)", re.I)
_LABEL = re.compile(r"\bM\s*([\d.]+)\s*_\s*A\s*([\d.-]+)", re.I)


def _speed(case):
    """Independent 'speed' variable: V when printed, else Mach."""
    if case.velocity is not None:
        return case.velocity
    return case.mach


def _cache_key(data):
    return (getattr(data, "path", ""), len(getattr(data, "subcases", []) or []),
            id(getattr(data, "displacement", None)), id(getattr(data, "trim", None)))


def _metadata(data):
    vmap = {}
    amap = {}
    mmap = {}
    qmap = {}
    lines = getattr(data, "lines", []) or []
    for line, sid in getattr(data, "subcase_markers", []) or []:
        if sid is None:
            continue
        start = max(0, line - 40)
        end = min(len(lines), line + 40)
        block = lines[start:end]
        text = " ".join(block)
        if sid not in vmap:
            match = _V.search(text)
            if match:
                try:
                    vmap[sid] = float(match.group(1))
                except ValueError:
                    pass
        if sid not in amap:
            match = _A.search(text)
            if match:
                try:
                    amap[sid] = float(match.group(1))
                except ValueError:
                    pass
        if sid not in mmap:
            match = _M.search(text)
            if match:
                try:
                    mmap[sid] = float(match.group(1))
                except ValueError:
                    pass
        if sid not in qmap:
            match = _Q.search(text)
            if match:
                try:
                    qmap[sid] = float(match.group(1))
                except ValueError:
                    pass
        if sid not in amap or sid not in mmap:
            label = lines[line] if 0 <= line < len(lines) else ""
            match = _LABEL.search(label)
            if match:
                if sid not in mmap:
                    try:
                        mmap[sid] = float(match.group(1))
                    except ValueError:
                        pass
                if sid not in amap:
                    try:
                        amap[sid] = float(match.group(2))
                    except ValueError:
                        pass
    for sid, info in (getattr(data, "wind_by_subcase", {}) or {}).items():
        if sid in amap or not info:
            continue
        aoa = info.get("aoa")
        if aoa:
            try:
                amap[sid] = float(aoa[1])
            except (TypeError, ValueError):
                pass
    trim = getattr(data, "trim", None)
    if trim:
        for row, sid in zip(trim.rows, trim.subcases):
            if sid in amap or len(row) < 7:
                continue
            if str(row[1]).strip().upper() != "ANGLEA":
                continue
            try:
                amap[sid] = float(row[6])  # F06 table already provides degrees
            except (TypeError, ValueError):
                pass
    return vmap, amap, mmap, qmap


def _has_any_sweep(data):
    cases = sweep_cases(data)
    if len(cases) < 2:
        return False
    alphas = {c.alpha for c in cases if c.alpha is not None}
    speeds = {_speed(c) for c in cases if _speed(c) is not None}
    return len(alphas) >= 2 or len(speeds) >= 2


def has_sweep(data):
    if data is None or data.sol != 144:
        return False
    if len(getattr(data, "subcases", []) or []) < 2 or data.displacement is None:
        return False
    key = _cache_key(data)
    value = _HAS_CACHE.get(key)
    if value is None:
        value = _has_any_sweep(data)
        _HAS_CACHE[key] = value
    return value


def sweep_cases(data):
    """Return usable (speed, alpha, displacement) cases from one F06."""
    key = _cache_key(data)
    if key in _CACHE:
        return _CACHE[key]
    displacement = getattr(data, "displacement", None)
    if displacement is None or not getattr(data, "subcases", None):
        _CACHE[key] = []
        return []
    vmap, amap, mmap, qmap = _metadata(data)
    grouped = {}
    for row, sid in zip(displacement.rows, displacement.subcases):
        if sid is None or len(row) < 8 or row[1] != "G":
            continue
        try:
            gid = int(row[0])
            values = tuple(float(v) for v in row[2:8])
        except (TypeError, ValueError):
            continue
        if len(values) != 6 or not all(math.isfinite(v) for v in values):
            continue
        grouped.setdefault(sid, {})[gid] = values
    cases = []
    for index, sid in enumerate(data.subcases):
        disp = grouped.get(sid)
        if not disp:
            continue
        cases.append(SweepCase(sid, vmap.get(sid), amap.get(sid), mmap.get(sid),
                               qmap.get(sid), disp, index))
    _CACHE[key] = cases
    return cases


def _component(disp, component):
    t1, t2, t3, r1, r2, r3 = disp
    if component == "T1":
        return t1
    if component == "T2":
        return t2
    if component == "|U|":
        return math.sqrt(t1 * t1 + t2 * t2 + t3 * t3)
    if component == "R1":
        return math.degrees(r1)
    if component == "R2":
        return math.degrees(r2)
    if component == "R3":
        return math.degrees(r3)
    if component == "|R|":
        return math.degrees(math.sqrt(r1 * r1 + r2 * r2 + r3 * r3))
    return t3


def _component_label(component):
    if component in ("R1", "R2", "R3", "|R|"):
        return "%s 转角（度）" % component
    return "%s 位移（模型单位）" % component


def _fmt(value):
    if value is None:
        return "N/A"
    return "%.6g" % value


class MultiCaseDialog(tk.Toplevel):
    """Large modal window for multi-selecting alpha and speed."""

    def __init__(self, parent, alphas, speeds, selected_alphas, selected_speeds,
                 speed_title=None):
        super().__init__(parent)
        self.result = None
        self.title(_L("选择攻角 / 速度（可多选）", "Select alpha / speed (multi-select)"))
        self.configure(bg="#f4f6f9")
        self.geometry("760x560")
        self.minsize(680, 480)
        self.transient(parent)
        self.grab_set()
        self.alpha_map = {_fmt(a): a for a in alphas}
        self.speed_map = {_fmt(v): v for v in speeds}
        self.selected_alphas = set(selected_alphas)
        self.selected_speeds = set(selected_speeds)

        outer = tk.Frame(self, bg="#f4f6f9")
        outer.pack(fill="both", expand=True, padx=16, pady=12)
        tk.Label(outer, text=_L("勾选要绘制的工况（Ctrl+点击可多选）",
                                "Select cases to plot (Ctrl+click for multiple)"),
                 bg="#f4f6f9", fg="#111827", font=("Microsoft YaHei UI", 13, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(outer, text=_L("攻角和速度可以分别全选/清空/反选；固定攻角模式使用攻角，固定速度模式使用速度。",
                                "Alpha and speed can be selected independently; fixed-alpha uses alpha, fixed-speed uses speed."),
                 bg="#f4f6f9", fg="#4b5563", font=("Microsoft YaHei UI", 9),
                 anchor="w", justify="left", wraplength=720).pack(fill="x", pady=(2, 8))

        columns = tk.Frame(outer, bg="#f4f6f9")
        columns.pack(fill="both", expand=True)
        self.alpha_list = self._list_column(columns, _L("攻角 α (°)", "alpha (deg)"),
                                            self.alpha_map, self.selected_alphas)
        self.speed_list = self._list_column(columns, speed_title or _L("速度 V (m/s)", "speed V (m/s)"),
                                            self.speed_map, self.selected_speeds)

        note = tk.Label(outer, text=_L(
            "提示：|U| / |R| 是合成幅值（非负）；当 T3/R3 过零时，幅值曲线会回折，"
            "这是幅值的定义，不是数据错误。需要看方向变化时请选 T1/T2/T3 或 R1/R2/R3。",
            "Note: |U| / |R| are non-negative resultant magnitudes; when T3/R3 crosses zero the "
            "magnitude curve folds back. This is the definition, not a data error. Use T1/T2/T3 "
            "or R1/R2/R3 to see signed direction changes."),
            bg="#f4f6f9", fg="#92400e", font=("Microsoft YaHei UI", 8),
            anchor="w", justify="left", wraplength=720)
        note.pack(fill="x", pady=(8, 0))

        buttons = tk.Frame(outer, bg="#f4f6f9")
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text=_L("取消", "Cancel"), command=self.destroy).pack(side="right")
        ttk.Button(buttons, text=_L("应用", "Apply"), command=self._apply).pack(side="right", padx=(0, 8))

    def _list_column(self, parent, title, mapping, selected):
        frame = tk.Frame(parent, bg="#f4f6f9")
        frame.pack(side="left", fill="both", expand=True, padx=(0, 12))
        tk.Label(frame, text=title, bg="#f4f6f9", fg="#111827",
                 font=("Microsoft YaHei UI", 10, "bold"), anchor="w").pack(fill="x")
        body = tk.Frame(frame, bg="#f4f6f9")
        body.pack(fill="both", expand=True)
        listbox = tk.Listbox(body, selectmode="extended", height=14, width=12,
                             exportselection=False, font=("Consolas", 10))
        scroll = ttk.Scrollbar(body, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=scroll.set)
        listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        labels = list(mapping)
        for label in labels:
            listbox.insert("end", label)
        for index, label in enumerate(labels):
            if mapping[label] in selected:
                listbox.selection_set(index)
        row = tk.Frame(frame, bg="#f4f6f9")
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(row, text=_L("全选", "All"), width=5,
                   command=lambda: listbox.selection_set(0, "end")).pack(side="left")
        ttk.Button(row, text=_L("清空", "None"), width=5,
                   command=lambda: listbox.selection_clear(0, "end")).pack(side="left", padx=(4, 0))
        ttk.Button(row, text=_L("反选", "Invert"), width=6,
                   command=lambda: self._invert(listbox)).pack(side="left", padx=(4, 0))
        return listbox

    @staticmethod
    def _invert(listbox):
        selected = set(listbox.curselection())
        listbox.selection_clear(0, "end")
        for index in range(listbox.size()):
            if index not in selected:
                listbox.selection_set(index)

    def _apply(self):
        self.result = (
            {self.alpha_map[self.alpha_list.get(i)] for i in self.alpha_list.curselection()},
            {self.speed_map[self.speed_list.get(i)] for i in self.speed_list.curselection()},
        )
        self.destroy()


def show(host, data):
    host.kind = "static_sweep"
    host._clear_ctrl()
    host._clear_plot()
    cases = sweep_cases(data)
    if not cases:
        host.title_lbl.configure(text=_L("静气弹曲线", "Static aeroelastic curves"))
        host._empty(_L("没有找到带 V/alpha 的 SOL144 位移 SUBCASE。",
                       "No SOL144 displacement SUBCASEs with V/alpha were found."))
        return
    node_sets = [set(c.displacement) for c in cases]
    nodes = sorted(set.intersection(*node_sets)) if node_sets else []
    if not nodes:
        host.title_lbl.configure(text=_L("静气弹曲线", "Static aeroelastic curves"))
        host._empty(_L("各个 SUBCASE 之间没有共同的 GRID 位移。",
                       "The SUBCASEs do not share any GRID displacement."))
        return
    host.title_lbl.configure(text=_L("静气弹曲线（选点）", "Static aeroelastic curves (choose GRID)"))

    alphas = sorted({c.alpha for c in cases if c.alpha is not None})
    speeds = sorted({_speed(c) for c in cases if _speed(c) is not None})
    has_velocity = any(c.velocity is not None for c in cases)
    speed_name = "V" if has_velocity else "M"
    speed_unit = " m/s" if has_velocity else ""
    speed_title = _L("速度 V (m/s)", "speed V (m/s)") if has_velocity else _L("马赫数 M", "Mach M")
    selected_alphas = set(alphas)
    selected_speeds = set(speeds)

    ttk.Label(host.ctrl, text=_L("节点 GRID", "GRID"), background="#f4f6f9",
              foreground="#64748b", font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(0, 4))
    node_var = tk.StringVar(value="")
    node_box = ttk.Combobox(host.ctrl, textvariable=node_var, values=[str(g) for g in nodes],
                            width=10, state="normal")
    node_box.pack(side="left")
    ttk.Button(host.ctrl, text=_L("3D 选点…", "Pick in 3D…"),
               command=lambda: choose_3d()).pack(side="left", padx=(4, 0))

    ttk.Label(host.ctrl, text=_L("分量", "Component"), background="#f4f6f9",
              foreground="#64748b", font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(8, 4))
    component_var = tk.StringVar(value="T3")
    component_box = ttk.Combobox(
        host.ctrl, textvariable=component_var,
        values=("T1", "T2", "T3", "|U|", "R1", "R2", "R3", "|R|"),
        width=5, state="readonly")
    component_box.pack(side="left")

    alpha_mode = _L("固定攻角（%s–位移）" % speed_name, "Fixed alpha (%s–disp)" % speed_name)
    speed_mode = _L("固定%s（α–位移）" % ("速度" if has_velocity else "马赫"),
                    "Fixed %s (alpha–disp)" % speed_name)
    modes = []
    if speeds:
        modes.append(alpha_mode)
    if alphas:
        modes.append(speed_mode)
    mode_var = tk.StringVar(value=modes[0] if modes else alpha_mode)
    mode_box = ttk.Combobox(host.ctrl, textvariable=mode_var,
                            values=tuple(modes), width=19, state="readonly")
    mode_box.pack(side="left", padx=(8, 0))

    selection_text = tk.StringVar(value="")
    ttk.Button(host.ctrl, text=_L("选择攻角/速度…", "Choose cases…"),
               command=lambda: choose_cases()).pack(side="left", padx=(8, 0))
    ttk.Label(host.ctrl, textvariable=selection_text, background="#f4f6f9",
              foreground="#475569", font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(8, 0))

    vertical = tk.BooleanVar(value=True)
    ttk.Checkbutton(host.ctrl, text=_L("自变量纵轴（参考图）", "Independent on Y (reference)"),
                    variable=vertical, command=lambda: draw()).pack(side="left", padx=(8, 0))
    ttk.Button(host.ctrl, text=_L("绘制", "Plot"), command=lambda: draw()).pack(
        side="left", padx=(6, 0))
    ttk.Label(host.ctrl, text=_L("|U|/|R| 为合成幅值（非负）",
                                 "|U|/|R| are non-negative magnitudes"),
              background="#f4f6f9", foreground="#92400e",
              font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(8, 0))

    plotted = []
    annotation = None
    current_gid = None
    hover_cid = None
    leave_cid = None

    def is_alpha_mode():
        return mode_var.get() == alpha_mode and bool(speeds)

    def sync_mode():
        update_selection_text()

    def update_selection_text():
        if is_alpha_mode():
            selection_text.set(_L("攻角 %d/%d 已选" % (len(selected_alphas), len(alphas)),
                                  "alpha %d/%d selected" % (len(selected_alphas), len(alphas))))
        else:
            selection_text.set(_L("%s %d/%d 已选" % (speed_name, len(selected_speeds), len(speeds)),
                                  "%s %d/%d selected" % (speed_name, len(selected_speeds), len(speeds))))

    def choose_cases():
        nonlocal selected_alphas, selected_speeds
        dialog = MultiCaseDialog(host.winfo_toplevel(), alphas, speeds,
                                 selected_alphas, selected_speeds, speed_title)
        host.wait_window(dialog)
        if dialog.result is None:
            return
        selected_alphas, selected_speeds = dialog.result
        update_selection_text()
        draw()

    def choose_3d():
        app = getattr(host, "app", None)
        if app is None or getattr(app, "data", None) is None:
            messagebox.showinfo(_L("3D 选点", "3D picker"),
                                _L("当前没有可用的 F06 数据。", "No F06 data is available."),
                                parent=host)
            return
        try:
            geom = app._mode_geometry()
        except Exception as exc:
            messagebox.showerror(_L("几何不可用", "Geometry unavailable"), str(exc),
                                 parent=host)
            return
        if geom is None:
            path = filedialog.askopenfilename(
                parent=host,
                title=_L("选择生成该 F06 的 BDF", "Select the BDF for this F06"),
                filetypes=[("Nastran BDF", "*.bdf *.dat *.nas")])
            if not path:
                return
            try:
                from f06_static_view import static_geometry
                from f06_geometry_check import validate_geometry
                geom = static_geometry(path)
                validate_geometry(app.data, geom)
                if not geom.nodes:
                    raise ValueError(_L("BDF 中没有 GRID。", "No GRID in the BDF."))
                app._mode_geom = geom
                app._mode_geom_path = getattr(app.data, "path", "")
                app._mode_geom_bdf = path
            except Exception as exc:
                messagebox.showerror(_L("BDF 读取失败", "BDF read failed"), str(exc),
                                     parent=host)
                return
        try:
            initial = int(node_var.get().strip())
        except (TypeError, ValueError):
            initial = None
        if initial not in nodes:
            initial = None
        try:
            from f06_node_picker import NodePicker
            NodePicker(host.winfo_toplevel(), geom, initial=initial, allowed=set(nodes),
                       on_pick=lambda picked: (node_var.set(str(picked)), draw()))
        except Exception as exc:
            messagebox.showerror(_L("3D 选点失败", "3D picker failed"), str(exc),
                                 parent=host)

    def on_hover(event):
        nonlocal annotation
        if annotation is None or not plotted or event.x is None or event.y is None:
            return
        if event.inaxes is None:
            if annotation.get_visible():
                annotation.set_visible(False)
                host.canvas.draw_idle()
            return
        best = None
        best_d = 12.0 ** 2
        for line, points in plotted:
            for x, y, velocity, alpha, value in points:
                px, py = line.axes.transData.transform((x, y))
                distance = (px - event.x) ** 2 + (py - event.y) ** 2
                if distance < best_d:
                    best_d = distance
                    best = (x, y, velocity, alpha, value)
        if best is None:
            if annotation.get_visible():
                annotation.set_visible(False)
                host.canvas.draw_idle()
            return
        x, y, speed, alpha, value = best
        text = "GRID %s\n%s\n" % (current_gid, component_var.get())
        if speed is not None:
            text += ("V = %s m/s\n" % _fmt(speed)) if has_velocity else ("M = %s\n" % _fmt(speed))
        if alpha is not None:
            text += "α = %s°\n" % _fmt(alpha)
        text += "%s = %s" % (component_var.get(), _fmt(value))
        annotation.xy = (x, y)
        annotation.set_text(text)
        annotation.set_visible(True)
        host.canvas.draw_idle()

    def on_leave(_event):
        if annotation is not None and annotation.get_visible():
            annotation.set_visible(False)
            host.canvas.draw_idle()

    def draw(_event=None):
        nonlocal annotation, current_gid, hover_cid, leave_cid
        host._clear_plot()
        annotation = None
        plotted.clear()
        current_gid = None
        text = node_var.get().strip()
        try:
            gid = int(text)
        except (TypeError, ValueError):
            host._empty(_L("请选择 GRID 和分量；未选 GRID 时不画线。",
                           "Choose a GRID and component; no line is drawn until then."))
            return
        if gid not in nodes:
            host._empty(_L("GRID %s 不在所有工况的共同位移节点中。" % gid,
                           "GRID %s is not in the common displacement nodes." % gid))
            return
        current_gid = gid
        component = component_var.get()
        alpha_mode_active = is_alpha_mode()
        if alpha_mode_active:
            selected = sorted(selected_alphas)
            if not selected:
                host._empty(_L("请至少选择一个攻角。", "Select at least one alpha."))
                return
            groups = []
            for alpha in selected:
                group = sorted((c for c in cases
                                if c.alpha == alpha and _speed(c) is not None),
                               key=_speed)
                if group:
                    groups.append(("α=%s°" % _fmt(alpha), [(_speed(c), c) for c in group]))
            independent = _L("空速 V (m/s)", "Speed V (m/s)") if has_velocity \
                else _L("马赫数 M", "Mach M")
            title_mode = _L("%s–位移" % speed_name, "%s–disp" % speed_name)
        else:
            selected = sorted(selected_speeds)
            if not selected:
                host._empty(_L("请至少选择一个%s。" % ("速度" if has_velocity else "马赫数"),
                               "Select at least one %s." % speed_name))
                return
            groups = []
            for speed in selected:
                group = sorted((c for c in cases
                                if _speed(c) == speed and c.alpha is not None),
                               key=lambda c: c.alpha)
                if group:
                    label = ("V=%s m/s" if has_velocity else "M=%s") % _fmt(speed)
                    groups.append((label, [(c.alpha, c) for c in group]))
            independent = _L("攻角 α (°)", "alpha (deg)")
            title_mode = _L("位移–攻角", "displacement–angle")
        if not groups:
            host._empty(_L("选中的工况没有可绘制数据。", "No data for the selected cases."))
            return
        fig = host._new_fig(10.8, 5.8)
        ax = fig.add_subplot(111)
        colors = ("#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed",
                  "#0891b2", "#be123c", "#4d7c0f", "#9333ea", "#b45309",
                  "#0f766e", "#c2410c")
        plotted.clear()
        for index, (label, points) in enumerate(groups):
            values = [_component(c.displacement[gid], component) for _x, c in points]
            indep = [x for x, _c in points]
            line = ax.plot(values, indep, "-o", lw=1.4, ms=3.2,
                           color=colors[index % len(colors)], label=label)[0] \
                if vertical.get() else \
                ax.plot(indep, values, "-o", lw=1.4, ms=3.2,
                        color=colors[index % len(colors)], label=label)[0]
            plotted.append((line, [
                (values[i] if vertical.get() else indep[i],
                 indep[i] if vertical.get() else values[i],
                 _speed(c), c.alpha, values[i])
                for i, (_x, c) in enumerate(points)]))
        if not vertical.get():
            ax.axhline(0.0, color="#475569", lw=0.8)
        comp_label = _component_label(component)
        if vertical.get():
            ax.set_xlabel(comp_label, fontsize=11)
            ax.set_ylabel(independent, fontsize=11)
        else:
            ax.set_xlabel(independent, fontsize=11)
            ax.set_ylabel(comp_label, fontsize=11)
        ax.set_title(_L("静气弹 %s  |  %s @ GRID %d  |  %d 个工况"
                        % (title_mode, component, gid, len(cases)),
                        "Static aeroelastic %s  |  %s @ GRID %d  |  %d cases"
                        % (title_mode, component, gid, len(cases))), fontsize=12)
        host._style_axes(ax)
        ax.legend(fontsize=10, frameon=False, ncol=2, loc="best")
        annotation = ax.annotate("", xy=(0, 0), xytext=(12, 12),
                                  textcoords="offset points",
                                  bbox=dict(boxstyle="round,pad=0.35", fc="white",
                                            ec="#cbd5e1", alpha=0.96),
                                  fontsize=9, color="#0f172a", visible=False)
        if hover_cid is not None:
            try:
                host.canvas.mpl_disconnect(hover_cid)
            except Exception:
                pass
        if leave_cid is not None:
            try:
                host.canvas.mpl_disconnect(leave_cid)
            except Exception:
                pass
        hover_cid = host.canvas.mpl_connect("motion_notify_event", on_hover)
        leave_cid = host.canvas.mpl_connect("figure_leave_event", on_leave)
        fig.subplots_adjust(left=0.08, right=0.98, top=0.90, bottom=0.12)
        host.canvas.draw()

    mode_box.bind("<<ComboboxSelected>>", lambda e: sync_mode())
    node_box.bind("<<ComboboxSelected>>", draw)
    node_box.bind("<Return>", draw)
    component_box.bind("<<ComboboxSelected>>", draw)
    update_selection_text()
    host._static_sweep_draw = draw
    host._static_sweep_node_var = node_var
    host._static_sweep_component_var = component_var
    host._static_sweep_vertical_var = vertical
    host._static_sweep_mode_var = mode_var
    host._static_sweep_sync_mode = sync_mode
    host._static_sweep_choose = choose_cases
    host._static_sweep_choose_3d = choose_3d
    host._static_sweep_hover = on_hover
    host._empty(_L("选择 GRID 和分量；攻角/速度可点“选择攻角/速度…”批量勾选。",
                   "Choose a GRID/component; use Choose cases… for batch selection."))
