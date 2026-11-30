# -*- coding: utf-8 -*-
"""SOL 144 DIVERGENCE SUMMARY in engineering units.

For every Mach the F06 prints the lowest NROOT divergence dynamic pressures.
This view converts them to velocities at the user's air density:

    V_div = sqrt(2 * q_div / rho)
    V_f   = M * a                (flight speed at the same Mach)
    q_f   = 0.5 * rho * V_f**2

Root 1 is the lowest divergence pressure (first to occur); the upper chart
follows root 1.  V_div < V_f (q_div < q_f) means the wing diverges before the
flight condition; the crossing point is the critical Mach / speed.
"""
import math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import f06_i18n as i18n

DEFAULT_RHO = 1.0  # Nastran default RHOREF when the deck has no AERO card
DEFAULT_SOUND = 318.505


def _L(zh, en):
    return i18n.L(zh, en)


def default_rho(data):
    """Reference density from the AERO card echoed in the F06 (else Nastran 1.0)."""
    ref = getattr(data, "aero_ref", None) or {}
    try:
        rho = float(ref.get("rhoref"))
    except (TypeError, ValueError):
        return DEFAULT_RHO
    return rho if rho > 0 else DEFAULT_RHO


def flight_q(mach, rho, sound):
    velocity = mach * sound
    return 0.5 * rho * velocity * velocity


def flight_velocity(mach, sound):
    return mach * sound


def divergence_velocity(q_div, rho):
    if q_div is None or rho <= 0 or q_div <= 0:
        return None
    return math.sqrt(2.0 * q_div / rho)


def critical_mach(cases, rho, sound):
    """Mach where q_div crosses the flight dynamic pressure (log interpolation)."""
    points = sorted((case.mach, case.q_div) for case in cases
                    if case.q_div is not None and case.q_div > 0)
    previous = None
    for mach, q_div in points:
        value = math.log(q_div) - math.log(flight_q(mach, rho, sound))
        if previous is not None and value * previous[1] < 0:
            mach0, value0 = previous
            fraction = -value0 / (value - value0)
            return mach0 + fraction * (mach - mach0)
        previous = (mach, value)
    return None


def critical_speed(cases, rho, sound):
    mach = critical_mach(cases, rho, sound)
    return None if mach is None else mach * sound


def min_ratio(cases, rho, sound):
    """(smallest q_div/q_f, its Mach) over the printed cases."""
    best = None
    for case in cases:
        q_div = case.q_div
        if q_div is None or q_div <= 0:
            continue
        ratio = q_div / flight_q(case.mach, rho, sound)
        if best is None or ratio < best[0]:
            best = (ratio, case.mach)
    return best


def verdict(ratio):
    if ratio is None:
        return "", None
    if ratio < 0.98:
        return _L("会发散", "diverges"), "unsafe"
    if ratio < 1.05:
        return _L("接近临界", "near critical"), "near"
    return _L("安全", "safe"), "safe"


def build_rows(cases, rho, sound):
    rows = []
    for case in sorted(cases, key=lambda item: item.mach):
        q_flight = flight_q(case.mach, rho, sound)
        v_flight = flight_velocity(case.mach, sound)
        for root in sorted(case.roots, key=lambda item: item.number):
            ratio = (root.q / q_flight) if root.q and q_flight else None
            rows.append((case.mach, root.number, root.q,
                         divergence_velocity(root.q, rho), v_flight, ratio,
                         verdict(ratio)[0], case.method, root.real, root.imag))
    return rows


def root1(case):
    roots = sorted(case.roots, key=lambda item: item.number)
    return roots[0] if roots else None


def summary_text(cases, rho, sound):
    mach = critical_mach(cases, rho, sound)
    worst = min_ratio(cases, rho, sound)
    count = len([case for case in cases if case.q_div])
    if mach is not None:
        text = _L("临界：M≈%.4f，V≈%.1f m/s（发散速度等于飞行速度）" %
                  (mach, mach * sound),
                  "Critical: M~%.4f, V~%.1f m/s" % (mach, mach * sound))
    elif count <= 1:
        text = _L("只打印了 1 个 Mach，无法插值临界点。",
                  "Only one Mach printed; no critical point can be interpolated.")
    else:
        text = _L("扫描范围内没有临界点（V_div 与 V_f 不相交）。",
                  "No critical point inside the scanned Mach range.")
    if worst is not None:
        separator = _L("；", "; ") if mach is not None else " "
        text += separator + _L("最小 q_div/q_f = %.3f（M=%.4g）" % (worst[0], worst[1]),
                               "min q_div/q_f = %.3f (M=%.4g)" % (worst[0], worst[1]))
    return text


def show(view, data):
    cases = list(getattr(data, "divergence", None) or [])
    view._clear_plot()
    view._clear_ctrl()
    view.kind = "divergence"
    view.title_lbl.configure(
        text=_L("发散结果：首次发散速度 vs Mach / DIVERGENCE SUMMARY",
                "Divergence: first divergence velocity vs Mach"))
    self = view
    if not cases:
        tk.Label(self.plot_holder,
                 text=_L("这个 F06 没有解析到 DIVERGENCE SUMMARY。\n"
                         "确认 Case Control 里有 DIVERGE = SID，且作业正常结束。",
                         "No DIVERGENCE SUMMARY found.\n"
                         "Check Case Control DIVERG = SID and the job finished."),
                 bg="white", fg="#475569", font=("Microsoft YaHei UI", 10)).pack(
                     fill="both", expand=True)
        return

    rho = tk.StringVar(value="%.6g" % default_rho(data))
    sound = tk.StringVar(value="%.6g" % DEFAULT_SOUND)
    ref = getattr(data, "aero_ref", None) or {}
    if ref.get("rhoref"):
        rho_source = _L("ρ 默认取 F06 中 AERO 卡的 RHOREF=%.6g。" % default_rho(data),
                        "rho defaults to AERO RHOREF=%.6g." % default_rho(data))
    else:
        rho_source = _L("F06 未找到 AERO RHOREF，ρ 用 Nastran 默认值 1.0，请按实际飞行条件修改。",
                        "No AERO RHOREF in the F06; rho defaults to Nastran 1.0.")
    show_flight = tk.BooleanVar(value=True)
    tk.Label(self.ctrl, text=_L("空气密度 ρ (kg/m³)", "rho (kg/m³)"),
             bg=self.ctrl["bg"]).pack(side="left")
    ttk.Entry(self.ctrl, textvariable=rho, width=8).pack(side="left", padx=(2, 8))
    tk.Label(self.ctrl, text=_L("声速 a (m/s)", "sound speed (m/s)"),
             bg=self.ctrl["bg"]).pack(side="left")
    ttk.Entry(self.ctrl, textvariable=sound, width=9).pack(side="left", padx=(2, 8))
    ttk.Checkbutton(self.ctrl, text=_L("显示飞行速度 V_f = M·a", "Show flight V = M·a"),
                    variable=show_flight).pack(side="left")

    extra = tk.Frame(self)
    extra.pack(fill="x", pady=(2, 4), before=self.plot_holder)
    getattr(self, "_extra_widgets", []).append(extra)
    explain = tk.Label(
        extra, text=(_L(
            "读法：q_div 为发散动压，V_div=√(2·q_div/ρ)；V_f=M·a。"
            "V_div<V_f 会在飞行前发散，相等处为临界点。图中画根 1，根 2 以上见表。",
            "V_div = sqrt(2*q_div/rho); V_f = M*a. "
            "V_div < V_f means divergence below flight speed. "
            "The chart follows root 1; other roots are in the table."
        ) + "\n" + rho_source),
        bg="#f8fafc", fg="#334155", justify="left", anchor="w", wraplength=1240,
        font=("Microsoft YaHei UI", 9), padx=8, pady=5, relief="solid", bd=1)
    explain.pack(fill="x", pady=(0, 3))

    summary = tk.Label(extra, text="", bg=self.ctrl["bg"], fg="#111827",
                       justify="left", anchor="w", wraplength=1240,
                       font=("Microsoft YaHei UI", 9, "bold"))
    summary.pack(fill="x")

    row = tk.Frame(self.plot_holder)
    row.pack(fill="both", expand=True)
    top = tk.Frame(row)
    top.pack(fill="x")
    plotbox = tk.Frame(row)
    plotbox.pack(fill="both", expand=True)

    table = ttk.Treeview(top, columns=("mach", "root", "q", "vdiv", "vflight",
                                       "ratio", "verdict"),
                         show="headings", height=6)
    for name, text, width in (
            ("mach", "MACH", 64), ("root", "ROOT", 58),
            ("q", _L("q_div (Pa)", "q_div (Pa)"), 112),
            ("vdiv", _L("V_div (m/s)", "V_div (m/s)"), 108),
            ("vflight", _L("V_f (m/s)", "V_f (m/s)"), 100),
            ("ratio", "q_div/q_f", 96),
            ("verdict", _L("判定", "Verdict"), 86)):
        table.heading(name, text=text)
        table.column(name, width=width, anchor="e" if name != "verdict" else "w",
                     stretch=False)
    table.tag_configure("unsafe", foreground="#b91c1c")
    table.tag_configure("near", foreground="#b45309")
    table.tag_configure("safe", foreground="#166534")
    scroll = ttk.Scrollbar(top, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")

    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    try:
        from f06_reader_app import setup_matplotlib
        setup_matplotlib()
    except Exception:
        pass
    fig = Figure(figsize=(8.6, 3.4), dpi=100, facecolor="white")
    canvas = FigureCanvasTkAgg(fig, master=plotbox)
    canvas.get_tk_widget().pack(anchor="nw")
    self.fig = fig
    self.canvas = canvas

    def redraw(*_args):
        try:
            rho_value = float(rho.get())
            sound_value = float(sound.get())
        except ValueError:
            summary.configure(text=_L("ρ 与声速必须是数字。", "rho / sound speed must be numeric."),
                              fg="#b91c1c")
            return
        if rho_value <= 0 or sound_value <= 0:
            summary.configure(text=_L("ρ 与声速必须为正。", "rho / sound speed must be positive."),
                              fg="#b91c1c")
            return

        rows = build_rows(cases, rho_value, sound_value)
        table.delete(*table.get_children())
        for mach, root, q, v_div, v_flight, ratio, verdict_text, method, real, imag in rows:
            table.insert("", "end", tags=(verdict(ratio)[1],), values=(
                "%.4g" % mach, root,
                "" if q is None else "%.6g" % q,
                "" if v_div is None else "%.1f" % v_div,
                "%.1f" % v_flight,
                "" if ratio is None else "%.3f" % ratio,
                verdict_text))

        fig.clear()
        speed_ax = fig.add_subplot(111)
        ordered = sorted(cases, key=lambda item: item.mach)
        xs, ys = [], []
        for index, case in enumerate(ordered):
            first = root1(case)
            if first is None:
                continue
            v_div = divergence_velocity(first.q, rho_value)
            if v_div is None:
                continue
            xs.append(case.mach)
            ys.append(v_div)
            speed_ax.plot([case.mach], [v_div], "o", markersize=6,
                          color="#1d4ed8", zorder=3)
            last = index == len(ordered) - 1
            speed_ax.annotate("%.0f" % v_div, (case.mach, v_div),
                              textcoords="offset points",
                              xytext=(-12 if last else 0, 8),
                              ha="right" if last else "center",
                              fontsize=7, color="#1e3a8a")
        if xs:
            speed_ax.plot(xs, ys, "-", color="#1d4ed8", linewidth=1.0, zorder=2)
        machs = [case.mach for case in ordered]
        if machs:
            x_lo = machs[0] - 0.03
            x_hi = machs[-1] + 0.03
        else:
            x_lo, x_hi = 0.0, 1.0
        flight_top = flight_velocity(x_hi, sound_value)
        top = max(max(ys, default=0), flight_top) * 1.10
        if show_flight.get() and machs:
            grid = [x_lo + (x_hi - x_lo) * i / 120.0 for i in range(121)]
            speed_ax.plot(grid, [flight_velocity(m, sound_value) for m in grid],
                          "-", color="#f59e0b", linewidth=1.5,
                          label=_L("飞行速度 V_f = M·a", "Flight V = M·a"))
        critical = critical_mach(cases, rho_value, sound_value)
        if critical is not None:
            critical_v = flight_velocity(critical, sound_value)
            speed_ax.plot([critical], [critical_v], "*", markersize=13,
                          color="#dc2626", zorder=5,
                          label=_L("临界点", "Critical point"))
            speed_ax.annotate("M=%.3f\nV=%.1f m/s" % (critical, critical_v),
                              (critical, critical_v), textcoords="offset points",
                              xytext=(10, -30), fontsize=8, color="#b91c1c")
        speed_ax.set_ylim(0, top if top > 0 else 1)
        speed_ax.set_xlabel("MACH", fontsize=9)
        speed_ax.set_ylabel(_L("速度 (m/s)", "Velocity (m/s)"), fontsize=9)
        speed_ax.set_title(_L("根 1 的发散速度 V_div = √(2·q_div/ρ)，橙线为飞行速度 V_f = M·a",
                              "Root-1 divergence velocity; orange = flight speed V_f = M·a"),
                           fontsize=9)
        speed_ax.grid(True, alpha=0.3)
        speed_ax.tick_params(labelsize=8)
        if machs:
            speed_ax.set_xlim(x_lo, x_hi)
            speed_ax.legend(loc="lower right", fontsize=8)

        summary.configure(text=summary_text(cases, rho_value, sound_value), fg="#111827")
        fig.tight_layout()
        canvas.draw_idle()

    ttk.Button(self.ctrl, text=_L("更新", "Update"), command=redraw).pack(
        side="left", padx=(10, 0))
    ttk.Button(self.ctrl, text=_L("导出 CSV", "Export CSV"),
               command=lambda: export(cases, rho, sound)).pack(side="left", padx=4)
    redraw()


def export(cases, rho, sound):
    path = filedialog.asksaveasfilename(defaultextension=".csv",
                                        filetypes=[("CSV", "*.csv")])
    if not path:
        return
    rho_value = float(rho.get())
    sound_value = float(sound.get())
    import csv
    with open(path, "w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("MACH", "ROOT", "Q_DIVERGENCE_Pa", "V_DIVERGENCE_m_per_s",
                         "V_FLIGHT_m_per_s", "Q_RATIO", "VERDICT",
                         "METHOD", "REAL", "IMAGINARY"))
        for mach, root, q, v_div, v_flight, ratio, verdict_text, method, real, imag in \
                build_rows(cases, rho_value, sound_value):
            writer.writerow((mach, root, q, v_div, v_flight, ratio, verdict_text,
                             method, real, imag))
    messagebox.showinfo(_L("已导出", "Exported"), path)
