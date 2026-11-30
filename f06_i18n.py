# -*- coding: utf-8 -*-
"""Small translation layer for the F06 Reader UI.

English uses the terminology printed in the f06 where possible, e.g.
FLUTTER SUMMARY, REAL EIGENVALUES, MONITOR POINT TOTAL VEHICLE COEFFICIENTS.
It is intentionally not a word-for-word translation of the Chinese UI.
"""

from __future__ import annotations

import re
from typing import Any

LANG = "zh"


def L(zh: str, en: str) -> str:
    return en if LANG == "en" else zh


EN_MAP = {
    # chrome / generic
    "F06 Reader — Nastran 输出阅读器": "F06 Reader — Nastran Output Reader",
    "Nastran 输出阅读器": "Nastran Output Reader",
    "未打开文件": "No file opened",
    "打开 f06": "Open f06",
    "搜索全文": "Search file",
    "搜索": "Search",
    "↑ 上一个": "↑ Previous",
    "↓ 下一个": "↓ Next",
    "错误/警告": "Messages",
    "原始文件": "Raw File",
    "导出全部结果": "Export all results",
    "导航": "Navigation",
    "就绪": "Ready",
    "筛选:": "Filter:",
    "清空": "Clear",
    "复制": "Copy",
    "导出CSV": "Export CSV",
    "保存图片": "Save figure",
    "跳转行:": "Go to line:",
    "跳转": "Go",
    "跳到首个结果": "First result",
    "文件开头": "File start",
    "查看错误/警告": "View messages",
    "定位": "Locate",
    "定位原文": "Locate in source",
    "消息详情": "Message details",
    "级别": "Severity",
    "编号": "Code",
    "模块": "Module",
    "行号": "Line",
    "消息内容": "Message",
    "错误与警告": "Messages and Errors",
    "错误 + 警告": "Errors + warnings",
    "全部": "All",
    "仅错误": "Errors only",
    "仅警告": "Warnings only",
    "信息": "Information",
    "跳到最后一个错误": "Go to last fatal",
    "跳到最后一个 FATAL": "Go to last FATAL",
    "没有 FATAL 消息": "No FATAL message",
    "该表未在文件中找到": "This table was not found in the file",
    "请输入行号（整数）": "Enter an integer line number",
    "文件信息": "File information",
    "求解序列": "Solution sequence",
    "文件": "File",
    "标题": "Title",
    "规模": "Size",
    "文件规模": "Size",
    "解析": "Parsed in",
    "解析耗时": "Parsed in",
    "路径": "Path",
    "跳转至行:": "Go to line:",
    "定位最后一条 FATAL": "Go to last FATAL",
    "查看消息": "View messages",
    "识别段": "Detected sections",
    "消息": "Messages",
    "最近的错误 / 警告": "Recent errors / warnings",
    "错误与警告：FATAL %d · WARNING %d · INFO %d": "Messages: FATAL %d · WARNING %d · INFO %d",
    "概览": "Overview",
    "关键结果": "Key results",
    "详细输出": "Detailed results",
    "详细结果": "Detailed results",
    "全部输出段": "All output sections",
    "全部结果段": "All output sections",
    "解析警告 (%d)": "Parse warnings (%d)",
    "解析警告": "Parse warnings",
    # welcome / dialogs
    "打开一个 .f06 文件": "Open an .f06 file",
    "支持 SOL 103 / 144 / 145 的常用结果表；其他求解序列也能查看消息与原文。":
        "Extracts key tables for SOL 103 / 144 / 145; other SOLs still show messages, model summary and raw text.",
    "也可以把文件拖到命令行：python f06_reader_app.py your.f06":
        "Alternatively: python f06_reader_app.py your.f06",
    "正在解析": "Parsing",
    "打开失败": "Open failed",
    "解析失败": "Parse failed",
    "导出失败": "Export failed",
    "保存失败": "Save failed",
    "缺少 matplotlib": "matplotlib required",
    "绘制曲线需要 matplotlib。\n\n可在命令行执行：pip install matplotlib":
        "Charts require matplotlib.\n\nInstall with: pip install matplotlib",
    # raw
    "%d 行 · 灰色为页眉，红/黄为消息，蓝色为结果段标题":
        "%d lines · grey = page header, red/yellow = message, blue = section title",
    "原始文件 · ": "Raw file · ",
    "跳到第 %d 行 / %d 行%s": "Line %d of %d%s",
    # overview
    "（未设置 TITLE / SUBTITLE）": "(TITLE / SUBTITLE not set)",
    "模态数": "Number of modes",
    "模态阶数": "Number of modes",
    "频率范围": "Elastic frequency range",
    "振型节点": "Grids per mode shape",
    "警告/错误": "Warnings / fatal errors",
    "迎角": "Trim angle of attack α",
    "来自风轴变换": "From reference-to-wind axes",
    "来自配平变量": "From trim variable",
    "结构监控点 BALANCE": "Structural monitor point, BALANCE",
    "最大 |T3|": "Max |T3| translation",
    "最大 |M1|": "Max |M1| bending moment",
    "最大 |扭矩|": "Max |torque|",
    "分支数": "Number of branches",
    "扫速上限": "Velocity sweep upper limit",
    "最小阻尼": "Minimum modal damping g_min",
    "首个正阻尼": "First positive-damping branch",
    "颤振判定": "Flutter onset",
    "结果摘要": "Summary of Results",
    "不含零频模态": "Zero-frequency modes excluded",
    "该文件内最大速度点": "Largest velocity in this file",
    "所有分支最小值": "Minimum over all branches",
    "未见 g 由负转正": "No negative-to-positive g crossing",
    "左侧“全部输出段”可浏览": "See “All output sections”",
    "已识别 SOL %s。本版本对 103/144/145 做了专门的表提取；其他求解序列仍可查看消息、模型摘要、通用输出段和完整原文。":
        "SOL %s detected. Dedicated extraction is implemented for SOL 103/144/145; for other SOLs messages, model summary, generic sections and the raw file remain available.",
    # charts
    "未解析到 FLUTTER SUMMARY": "No FLUTTER SUMMARY found",
    "未解析到 REAL EIGENVALUES": "No REAL EIGENVALUES found",
    "未解析到 REAL EIGENVECTOR": "No REAL EIGENVECTOR found",
    "包含刚体/零频分支": "Include rigid/zero-frequency branches",
    "速度对数轴": "Logarithmic velocity axis",
    "模态频率分布": "Modal frequency distribution",
    "模态振型": "Mode shape (REAL EIGENVECTOR)",
    "横轴=节点号；T3 与合成平动幅值":
        "x-axis = file order; T3 and resultant translation",
    "频率 Hz": "Frequency (Hz)",
    "速度 V (m/s)": "Velocity V (m/s)",
    "阻尼 g": "Modal damping g",
    "模态号": "Mode number",
    "节点序号（按文件顺序；不是 grid ID）":
        "Grid sequence in file (not GRID ID)",
    "幅值（模型单位）": "Amplitude (model units)",
    "保存图片": "Save figure",
    # messages
    "没有 FATAL / WARNING。\n\n可切换到“全部”或“信息”查看 %d 条 INFORMATION 消息。":
        "No FATAL / WARNING messages.\n\nSwitch to “All” or “Information” to view %d INFORMATION messages.",
    "当前筛选条件下没有消息。": "No messages under the current filter.",
    "最后一个 FATAL": "last FATAL",
    "消息 %s": "message %s",
    # nav / table titles
    "实特征值 / 模态频率": "REAL EIGENVALUES",
    "实特征值与模态频率": "REAL EIGENVALUES",
    "模态振型 (REAL EIGENVECTOR)": "REAL EIGENVECTOR",
    "复模态振型 (COMPLEX EIGENVECTOR)": "COMPLEX EIGENVECTOR",
    "特征值求解摘要": "Eigenvalue analysis summary",
    "稳定性/操纵导数系数": "STABILITY AND CONTROL DERIVATIVES",
    "稳定性导数": "STABILITY AND CONTROL DERIVATIVES",
    "无量纲稳定性与操纵导数系数": "STABILITY AND CONTROL DERIVATIVES",
    "无量纲稳定性与操纵导数": "STABILITY AND CONTROL DERIVATIVES",
    "稳定性与操纵导数": "STABILITY AND CONTROL DERIVATIVES",
    "配平变量 (TRIM VARIABLES)": "AEROELASTIC TRIM VARIABLES",
    "配平变量 (AEROELASTIC TRIM VARIABLES)": "AEROELASTIC TRIM VARIABLES",
    "配平变量": "AEROELASTIC TRIM VARIABLES",
    "风轴变换 / 迎角": "REFERENCE-TO-WIND AXES / ANGLE OF ATTACK",
    "迎角 / 风轴变换": "REFERENCE-TO-WIND AXES / ANGLE OF ATTACK",
    "结构监控点总体系数": "STRUCTURAL MONITOR POINT TOTAL VEHICLE COEFFICIENTS",
    "气动监控点总体系数": "AERODYNAMIC MONITOR POINT TOTAL VEHICLE COEFFICIENTS",
    "监控点总体系数": "MONITOR POINT TOTAL VEHICLE COEFFICIENTS",
    "监控点总体系数与平衡项": "MONITOR POINT TOTAL VEHICLE COEFFICIENTS",
    "结构监控点积分载荷": "STRUCTURAL MONITOR POINT INTEGRATED LOADS",
    "气动监控点积分载荷": "AERODYNAMIC MONITOR POINT INTEGRATED LOADS",
    "监控点积分载荷": "MONITOR POINT INTEGRATED LOADS",
    "配平后 OLOAD 合力": "TRIMMED OLOAD RESULTANT",
    "配平后 OLOAD 合力与力矩": "TRIMMED OLOAD RESULTANT",
    "OLOAD 合力": "OLOAD RESULTANT",
    "OLOAD 合力与力矩": "OLOAD RESULTANT",
    "SPCFORCE 合力": "SPCFORCE RESULTANT",
    "SPCFORCE 合力与力矩": "SPCFORCE RESULTANT",
    "最大 SPCFORCE": "MAXIMUM SPCFORCES",
    "最大 SPCFORCE 分量": "MAXIMUM SPCFORCES",
    "最大位移": "MAXIMUM DISPLACEMENTS",
    "最大位移分量": "MAXIMUM DISPLACEMENTS",
    "最大外加载荷": "MAXIMUM APPLIED LOADS",
    "最大外加载荷分量": "MAXIMUM APPLIED LOADS",
    "稳定性与操纵导数": "STABILITY AND CONTROL DERIVATIVES",
    "配平后 OLOAD 合力与力矩": "TRIMMED OLOAD RESULTANT",
    "OLOAD 合力与力矩": "OLOAD RESULTANT",
    "SPCFORCE 合力与力矩": "SPCFORCE RESULTANT",
    "最大 SPCFORCE 分量": "MAXIMUM SPCFORCES",
    "位移向量": "DISPLACEMENT VECTOR",
    "载荷向量 (OLOAD)": "LOAD VECTOR (OLOAD)",
    "单点约束力 (SPCFORCE)": "FORCES OF SINGLE-POINT CONSTRAINT",
    "梁单元内力": "FORCES IN BEAM ELEMENTS",
    "梁单元内力（CBEAM）": "FORCES IN BEAM ELEMENTS",
    "梁单元应力": "STRESSES IN BEAM ELEMENTS",
    "梁单元应力（CBEAM）": "STRESSES IN BEAM ELEMENTS",
    "气动单元压力": "AERODYNAMIC PRESSURES ON THE AERODYNAMIC ELEMENTS",
    "模型摘要": "MODEL SUMMARY",
    "非临界实根 (LESS CRITICAL REAL ROOTS)": "LESS CRITICAL REAL ROOTS",
    "非临界实根": "LESS CRITICAL REAL ROOTS",
    "颤振汇总 (按 POINT/分支)": "FLUTTER SUMMARY",
    "颤振汇总 (FLUTTER SUMMARY)": "FLUTTER SUMMARY",
    "颤振汇总": "FLUTTER SUMMARY",
    "实际特征值 / 模态频率": "REAL EIGENVALUES",
    "特征值 / 模态频率": "REAL EIGENVALUES",
    "V-g / V-f 曲线": "V-g / V-f curves",
    "根轨迹（Re–Im / g–f）": "Root locus (Re–Im / g–f)",
    "最大 SPCFORCE": "MAXIMUM SPCFORCES",
    "最大外加载荷": "MAXIMUM APPLIED LOADS",
    "载荷向量": "LOAD VECTOR",
    "单点约束力": "SINGLE-POINT CONSTRAINT FORCES",
    # table columns
    "模态": "MODE",
    "模态号": "MODE",
    "提取顺序": "EXTRACT. ORDER",
    "提取序号": "EXTRACT. ORDER",
    "特征值": "EIGENVALUE",
    "圆频率 rad/s": "RAD/s",
    "圆频率 ω (rad/s)": "RAD/s",
    "频率 Hz": "CYCLES (Hz)",
    "频率 f (Hz)": "CYCLES (Hz)",
    "广义质量": "GEN. MASS",
    "广义刚度": "GEN. STIFFNESS",
    "类型": "TYPE",
    "模态类型": "TYPE",
    "配平状态": "TRIM STATUS",
    "节点": "GRID",
    "变量": "VARIABLE",
    "系数": "COEFFICIENT",
    "刚性-未样条": "RIGID UNSPLINED",
    "刚性-样条": "RIGID SPLINED",
    "弹性-约束": "ELASTIC RESTRAINED",
    "弹性-自由": "ELASTIC UNRESTRAINED",
    "惯性-约束": "INERTIAL RESTRAINED",
    "惯性-自由": "INERTIAL UNRESTRAINED",
    "单位": "UNIT",
    "角度 deg": "ANGLE (deg)",
    "表": "TABLE",
    "坐标系": "AXIS",
    "分量": "COMPONENT",
    "刚性气动": "RIGID AIR",
    "约束增量": "RESTRAINED INCR.",
    "弹性约束增量": "ELASTIC REST. INCR.",
    "惯性": "INERTIAL",
    "刚性施加": "RIGID-APPLIED",
    "约束施加增量": "REST. APPLIED INCR.",
    "平衡": "BALANCE",
    "监控点": "MONITOR POINT",
    "坐标系/标签": "AXIS / LABEL",
    "弹性约束": "ELASTIC REST.",
    "约束施加": "REST. APPLIED",
    "单元": "ELEMENT",
    "轴力": "AXIAL",
    "扭矩": "TORQUE",
    "翘曲扭矩": "WARPING TORQUE",
    "密度比": "RHO",
    "马赫数": "MACH",
    "马赫数 / 密度比": "MACH / RHO",
    "M / ρ": "M / ρ",
    "颤振频率": "f(Vf)",
    "方法": "METHOD",
    "频率范围 Hz": "FREQ RANGE",
    "频率范围 (Hz)": "FREQ RANGE",
    "频率范围": "FREQ RANGE",
    "速度范围 m/s": "VEL RANGE",
    "速度范围 (m/s)": "VEL RANGE",
    "速度范围": "VEL RANGE",
    "g>0 最大值": "MAX g>0",
    "最大正阻尼": "MAX g>0",
    "颤振速度 m/s": "Vf",
    "颤振速度 Vf (m/s)": "Vf",
    "颤振速度 Vf": "Vf",
    "对应频率 Hz": "f at Vf (Hz)",
    "颤振频率 f(Vf) (Hz)": "f(Vf)",
    "颤振频率 f(Vf)": "f(Vf)",
    "备注": "NOTE",
    "说明": "NOTE",
    "速度 m/s": "VELOCITY (m/s)",
    "密度": "DENSITY",
    "复特征值实部": "COMPLEX EIG. REAL",
    "复特征值虚部": "COMPLEX EIG. IMAG",
    "卡片": "ENTRY",
    "数量": "COUNT",
    "序号": "NO.",
    "内容": "CONTENT",
    "源行号": "SOURCE LINE",
    "监控点积分载荷": "MONITOR POINT INTEGRATED LOADS",
    # cell values
    "刚体/零频": "RIGID / ZERO",
    "弹性": "ELASTIC",
    "结构": "STRUCTURAL",
    "气动": "AERODYNAMIC",
    "是": "YES",
    "否": "NO",
}

REGEX_MAP = [
    (r"^筛选 (\d+) / (\d+) 行$", r"Filtered \1 / \2 rows"),
    (r"^(\d+) 行$", r"\1 rows"),
    (r"^第 (\d+) 行$", r"Line \1"),
    (r"\[行 (\d+)\]", r"[line \1]"),
    (r"^(.+)（前 (\d+) 行）$", r"\1 (first \2 rows)"),
    (r"^(\d+) 行 · ", r"\1 lines · "),
    (r"^错误与警告  \((\d+)/(\d+)\)$", r"Messages  (FATAL/WARNING \1/\2)"),
    (r"^警告/错误$", r"Warnings / fatal errors"),
    (r"^解析警告 \((\d+)\)$", r"Parse warnings (\1)"),
    (r"^解析警告 (\d+)$", r"Parse warnings \1"),
]


def translate_text(text: str) -> str:
    if LANG != "en" or not text:
        return text
    if text in EN_MAP:
        return EN_MAP[text]
    for pat, rep in REGEX_MAP:
        m = re.match(pat, text)
        if m:
            return m.expand(rep)
    return text


def translate_widgets(root: Any) -> None:
    """Translate static tk/ttk widget texts recursively (exact matches only)."""
    if LANG != "en":
        return
    try:
        children = root.winfo_children()
    except Exception:
        return
    for w in children:
        cls = w.__class__.__name__
        if cls in ("Label", "Button", "Checkbutton", "Radiobutton", "TLabel",
                   "TButton", "TCheckbutton", "TRadiobutton"):
            try:
                txt = w.cget("text")
                new = translate_text(txt)
                if new != txt:
                    w.configure(text=new)
            except Exception:
                pass
        translate_widgets(w)


def translate_nav(tree: Any) -> None:
    if LANG != "en":
        return
    try:
        items = tree.get_children("")
    except Exception:
        return

    def walk(parent):
        for iid in tree.get_children(parent):
            try:
                txt = tree.item(iid, "text")
                lead = txt[:len(txt) - len(txt.lstrip())]
                body = txt.strip()
                body2 = translate_text(body)
                # dynamic nav labels
                m = re.match(r"^颤振汇总（(\d+) 分支）$", body)
                if m:
                    body2 = "FLUTTER SUMMARY (%s)" % m.group(1)
                m = re.match(r"^模态振型（(\d+) 阶）$", body)
                if m:
                    body2 = "REAL EIGENVECTOR (%s)" % m.group(1)
                m = re.match(r"^位移向量 \((\d+)\)$", body)
                if m:
                    body2 = "DISPLACEMENT VECTOR (%s)" % m.group(1)
                m = re.match(r"^梁单元内力(?:（CBEAM）)? ?\((\d+)\)$", body)
                if m:
                    body2 = "FORCES IN BEAM ELEMENTS (%s)" % m.group(1)
                m = re.match(r"^梁单元应力(?:（CBEAM）)? ?\((\d+)\)$", body)
                if m:
                    body2 = "STRESSES IN BEAM ELEMENTS (%s)" % m.group(1)
                m = re.match(r"^支座反力 \(SPCFORCE\)$", body)
                if m:
                    body2 = "SPCFORCE RESULTANT"
                m = re.match(r"^(.+)   \[行 (\d+)\]$", body)
                if m:
                    body2 = translate_text(m.group(1)) + "   [line %s]" % m.group(2)
                if body2 != body:
                    tree.item(iid, text=lead + body2)
            except Exception:
                pass
            walk(iid)

    walk("")


def localize_table(table: Any) -> Any:
    """Return a display copy of a Table with English title/columns/known cells."""
    if LANG != "en" or table is None:
        return table
    import f06_parser as fp
    title = translate_text(table.title)
    cols = [translate_text(c) for c in table.columns]
    out = fp.Table(table.key, title, cols, note=translate_text(table.note),
                   scientific=table.scientific)
    out.row_flags = list(table.row_flags)
    for i, (row, line) in enumerate(zip(table.rows, table.lines)):
        sc = table.subcases[i] if i < len(getattr(table, "subcases", [])) else None
        out.add([translate_text(v) if isinstance(v, str) else v for v in row], line, sc)
    return out


def status_text(data: Any) -> str:
    if LANG != "en":
        return data.status_text
    if data.status == "fatal":
        s = "%d FATAL" % data.fatal_count()
        if data.end_of_job_line is None:
            s += "; no END OF JOB (output terminated after the error)"
        else:
            s += " (file still contains END OF JOB)"
        return s
    if data.status == "incomplete":
        return "No END OF JOB; file may be truncated"
    if data.status == "warning":
        return "Normal completion, %d warning(s)" % data.warning_count()
    return "Normal completion (END OF JOB)"


def analysis_label(data: Any) -> str:
    if LANG == "en":
        return {
            103: "SOL 103 Normal Modes",
            106: "SOL 106 Nonlinear Static",
            144: "SOL 144 Static Aeroelastic Trim",
            145: "SOL 145 Flutter",
        }.get(data.sol, ("SOL %s" % data.sol) if data.sol else "Unknown solution")
    return data.analysis_label
