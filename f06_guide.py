"""Beginner reading routes, linked to the reader's existing result views."""
import tkinter as tk
from tkinter import ttk
import webbrowser

SOURCES=[
 ('MSC 官方：颤振建模 / 分析工况','https://nexus.hexagon.com/documentationcenter/en-US/bundle/MSC_Nastran_2025.2/page/Nastran/Aeroelastic_Analysis_User_Guide/Aeroelastic_Modeling/21_Flutter_Analysis.htm'),
 ('MSC 官方：颤振输出说明','https://nexus.hexagon.com/documentationcenter/en-US/bundle/MSC_Nastran_2024.2/page/Nastran_Combined_Book/aero/aeroflut/TOC.Output16.xhtml'),
 ('MSC 官方：2023.3 错误消息手册','https://help-be.hexagonmi.com/bundle/MSC_Nastran_2023.3_Error_Messages_Guide/raw/resource/enus/MSC_Nastran_2023.3_Error_Messages_Guide.pdf')]

TOPICS=[
 ('从哪里开始 / F06 与 BDF', '''BDF 是模型和求解设置；F06 是本次求解的文本报告。先确认文件名、SOL、SUBCASE、消息和输出段，再阅读数值。存在结果表不保证作业成功：FATAL 之前可能已经输出部分结果。

推荐顺序：①概览确认求解类型 → ②错误与警告 → ③按 SUBCASE 查看关键结果 → ④曲线 / 可视化 → ⑤跳回原文核对行号。

单位由你的模型保持一致。F06 阅读器不能仅凭一个数字判定采用 m、mm、kg 还是其他单位。图中 SI 标签只适用于你使用 SI 一致单位的模型。

三维可视化的几何与结果是两类数据。若 F06 没有足够的模型几何，使用原有“导入 BDF”流程匹配节点 / 单元；匹配失败时先解决错误，不能拿不相符的模型解释变形。'''),
 ('SOL 103 / 模态怎么看', '''先看固有频率，再看对应模态振型。特征向量存在归一化，其幅值不能直接当成实际振幅，更不能与静载位移直接比较。

T1 / T2 / T3 是沿输出坐标系三轴的平移分量；R1 / R2 / R3 是绕对应轴的转动分量。平移和转动量纲不同，不能用数值大小混排，不能仅凭“大分量”给模态贴上弯曲或扭转标签。

|U| 是三个平移分量的合成大小，不包含转动。分量云图显示的是你选择的结果分量；三维显示倍率只改变显示，不改变 F06 数值。

辨认弯曲 / 扭转应结合梁轴、局部坐标、分量分布和振型整体形状。接近零的频率可能是刚体模态，也可能是机构或约束问题，需检查模型，不能仅按固定频率阈值自动删除。'''),
 ('SOL 106 / 非线性静力怎么看', '''先确认是 SOL 106，再看每个增量（LOAD FACTOR）与其后的迭代/收敛表：MSC Nastran 2020 打印 `SUBID … LOOPID … LOAD STEP 分数 … LOAD FACTOR 因子`，LOOPID 就是增量号；F06 只报告求解器实际走过的路径，收敛失败时前面的增量仍可能是有效结果。

非线性结果依赖加载路径：同一载荷、不同增量步数（NLPARM 的 NINC/DT）可能给出不同的最终状态，尤其是接近极限点或屈曲时。比较两个模型前先确认 NINC、DT、KSTEP、收敛准则和是否启用 PARAM,LGDISP。

读位移与应力时先确认它属于哪一个 SUBCASE / 载荷步；默认只输出收敛后的最后一步，中途输出需要 NLPARM 的 INTOUT/NOUT 与工况输出请求配合。

出现“NO CONVERGENCE”“DIVERGED”或迭代次数顶到 MAXITER 时，先减小 DT、增加 NINC，再考虑 NLPCI 弧长法，最后检查约束、材料（MATS1/TABLES1）与网格。不要把不收敛的最后一步当成结果；也不要只看最大位移，配合载荷–位移趋势判断。'''),
 ('SOL 144 / 配平与静力变形', '''先选 SUBCASE，核对配平变量中哪些是指定量、哪些是求解量，再看平移、转动、载荷及平衡输出。FREE / FIXED 的含义应结合该输出表与 TRIM 定义核对。

攻角的弧度与角度不要混淆：角度 = 弧度 × 180 / π。比较论文之前，应同时核对单位、速度 / 动压、密度、质量、重心、边界条件、气动和结构假设。

结构有质量不等于自动施加了重力。质量、加速度 / 重力载荷以及它们是否被当前子工况引用是不同的设置。阅读器只展示本次输出，不能替你证明载荷设置正确。

静力位移使用模型长度单位，转动通常以弧度表达；显示倍率默认值或用户修改值只影响绘图。左右机翼是否对称，要比较节点、坐标、梁方向、属性、约束、气动网格及样条关系，不能只凭图片判断。

发散作业（Case Control 中 DIVERG = SID）不是配平：它按 Mach 输出 DIVERGENCE SUMMARY 的若干最低发散动压，不需要 AESTAT 自由变量，但必须有真实 SPC 约束和 EIGC 复特征值方法。左侧“发散结果”把每个根换算成**发散速度** V_div=√(2·q_div/ρ)，并与同 Mach 的飞行速度 V_f=M·a 比较：V_div<V_f（q_div<q_f）表示还没飞到该速度就会发散，两者相等处即临界点；表格直接给出 V_div、V_f、比值和“会发散/接近临界/安全”判定，上图只画根 1（最低发散动压），临界 Mach 与临界速度标在交点上。ρ 默认取 F06 中 AERO 卡的 RHOREF（没有 AERO 卡时按 Nastran 默认 1.0），a 按实际飞行条件填；点数少时临界点是插值提示，加密 Mach 后才可靠。'''),
 ('SOL 145 / V–g、V–f 与工况组', '''先选一组 SUBCASE、Mach、密度比、方法和配置，再看分支。你的实际文件有多个马赫数组，重复的 POINT 编号不能作为同一条曲线拼接。

V 是该行打印的速度；f 是频率；g 是 Nastran 打印的颤振阻尼参数，不要直接当作通常定义的结构阻尼比 ζ。对于当前常见 PK 输出，正 g 通常提示增长趋势；仍须结合方法、复根及收敛情况核对。

星号仅标出首个打印的 g > 0.001 且非零频的样点。这是阅读器的提示阈值，不是 Nastran 官方的颤振判据，也不是插值求得的精确临界速度。若两个采样速度之间变号，需要更密的速度点和收敛检查。

POINT 是 FLUTTER SUMMARY 的输出分支号，不是 GRID 节点号，也不保证跨速度一直对应同一物理模态。模态接近、交叉时须结合振型等证据核对分支跟踪。

`FLUTTER SUMMARY` 不含节点位移。要在这里看颤振振型，需要 `DISPLACEMENT(PRINT)=ALL`，并且对 PK/PKNL/PKS/PKNLS 在第三张 FLFACT 里写**负速度**（如 `... 40. -31.4`）：负号表示请求 |V| 处的复振型，不是倒飞；正速度只做稳定性扫描。F06 出现 `COMPLEX EIGENVECTOR` 后，左侧“颤振模态振型 / 三维颤振振型”可切换实部、虚部和幅值；图中只列实部，虚部和相位请看三维视图或原始行。

左侧 Ctrl / Shift 多选分支；“总览”看全部，“所选+背景”突出所选，“仅所选”隔离观察。频率上下界留空即不裁剪；关闭“包含零频 / 实根”只排除整条接近零频的分支，不会按 1 Hz 之类的阈值删掉柔性低频分支。'''),
 ('SOL 145 / 复振型太多怎么读：先工况、后分支', '''F06 里的复振型不是“一个振型一行”。常见关系是：若干 Mach 工况 × 每个工况的速度点 × 每个工况的 POINT 分支。以本机示例为例，5 个 Mach × 11 个速度 × 26 个 POINT = 1,430 张复振型表；FLUTTER SUMMARY 只有 5 × 26 = 130 条分支记录。1,430 不是 1,430 个不同的物理模态，同一个 POINT 会在不同 Mach / 速度下重复。

阅读顺序：
1. 先选一个 Mach 和一个速度 V；不要一上来在 1,430 条里按频率找。
2. 看这个工况下的 26 条 POINT 分支，先看 g；g>0 表示可能失稳，零频分支不是颤振。
3. 用频率和 V-g / V-f 连续性确认分支身份。POINT 是输出分支号，不是 GRID，也不保证跨速度一直是同一个物理模态。
4. 打开对应速度的复振型，看左右机翼是同向还是反向：同向上下通常对应对称族，反向通常对应反对称族；再看弯曲/扭转和相位。复振型有任意幅值和相位，不能把显示倍率当成物理振幅。
5. 如果只有一个对称分支 g>0，对称扰动会增长，纯反对称扰动可能仍然衰减；真实扰动通常两者都有，所以实际响应会逐渐由不稳定分支主导。半翼模型只能代表一个对称族，必须用正确的对称/反对称边界条件，不能把根部固支的半翼直接当成整机。

新窗口的“Mach / 速度 / POINT”筛选就是按这个顺序设计的；默认只显示一个工况的 26 条分支，红色行是 g>0，按钮“定位失稳分支”会直接跳到最强的非零频正 g。'''),
 ('SOL 145 / 根轨迹、k 与读图操作', '''复平面横轴 Re(λ)，纵轴 Im(λ)。对 exp(λt) 的时间约定，Re(λ)>0 表示增长；非零虚部代表振荡。若模型时间单位为秒，f = |Im(λ)| / (2π) 的单位为 Hz。实根也有意义，所以默认保留零虚部数据。

图的颜色表示该样点的速度。只连接同一输出 POINT 记录里的样点，保持打印顺序；不自动拼接不同 Mach、密度或子工况。默认不放置满屏文字和箭头，选择少数分支后才出现标签。

缩减频率常用 k = ωb / V，其中 b 是参考半弦长。它衡量振动周期与流动通过参考长度的时间尺度关系；公式中的参考长度必须与 AERO 等定义一致，不能把全弦和半弦混用。

鼠标悬停看 V / g / f / 原文行号；点击样点突出分支，点“跳到 F06 样点”核对原文。底部 Matplotlib 工具栏支持平移、缩放与恢复视图，图像可保存。频率范围是显式过滤，使用后请核对左侧计数。'''),
 ('FATAL / 如何排查', '''先按文件顺序查看最早的 FATAL 和前面的 WARNING，再查最后的结束错误。后一条可能只是前面失败的结果。

速查按编号列出已核对的官方条目摘要，并结合正文关键词提示是否吻合。相同编号可以有多个变体；模块与正文、MSC / NX 产品和版本都要核对。“排查建议”是本软件编写，不是厂商对你模型的诊断。

查不到的错误明确显示“未收录”，不会猜测。点击官方手册按完整编号和正文查询，或保留原始 BDF、F06、LOG 和版本信息进一步定位。

例如动态内存块 checksum 错误不能简单等同于内存容量不足；矩阵奇异性也不能靠跳过检查证明模型正确。速查不会自动改你的 BDF 或许可证设置。''')]


class LearningGuide(tk.Toplevel):
    def __init__(self,app,topic=None):
        super().__init__(app);self.app=app;self.title('F06 Reader — 阅读路线与术语');self.geometry('1080x780');self.minsize(850,580)
        data=getattr(app,'data',None)
        text='尚未打开 F06。可以先浏览下面的路线，再打开文件。'
        if data:
            from f06_flutter_plot import flight_key
            text='当前文件：%s\nSOL %s · FATAL %d · WARNING %d · 颤振记录 %d / 工况组 %d'%(data.path,data.sol,data.fatal_count(),data.warning_count(),len(data.flutter_points),len(set(flight_key(p) for p in data.flutter_points)))
        ttk.Label(self,text=text,wraplength=1000).pack(anchor='w',padx=14,pady=10)
        self.search=tk.StringVar();bar=ttk.Frame(self);bar.pack(fill='x',padx=14)
        ttk.Label(bar,text='搜索主题 / 术语').pack(side='left');ttk.Entry(bar,textvariable=self.search,width=36).pack(side='left',padx=6)
        body=ttk.Panedwindow(self,orient='horizontal');body.pack(fill='both',expand=True,padx=14,pady=8)
        left=ttk.Frame(body,width=260);body.add(left,weight=0);right=ttk.Frame(body);body.add(right,weight=1)
        self.tree=ttk.Treeview(left,show='tree',selectmode='browse');self.tree.pack(fill='both',expand=True)
        self.text=tk.Text(right,wrap='word',font=('Microsoft YaHei UI',11),padx=16,pady=12)
        scroll=ttk.Scrollbar(right,command=self.text.yview);self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y')
        self.tree.bind('<<TreeviewSelect>>',self.select);self.search.trace_add('write',lambda *a:self.rebuild())
        links=ttk.Frame(self);links.pack(fill='x',padx=14,pady=6)
        for title,command in [('概览',app.show_overview),('错误与警告',app.show_messages),('FATAL 速查',app.show_fatal_lookup),('原始 F06',lambda:app.open_raw(0) if app.data else None)]:
            ttk.Button(links,text=title,command=command).pack(side='left',padx=(0,6))
        if data and data.flutter_points:
            for title,key in [('V–g / V–f','flutter'),('根轨迹','root_locus')]:ttk.Button(links,text=title,command=lambda k=key:app.show_chart(k)).pack(side='left',padx=3)
        sources=ttk.Frame(self);sources.pack(fill='x',padx=14,pady=(0,10))
        for title,url in SOURCES:ttk.Button(sources,text=title,command=lambda u=url:webbrowser.open(u)).pack(side='left',padx=(0,6))
        self.rebuild()
        if topic:
            for i,(title,_) in enumerate(TOPICS):
                if topic in title:self.tree.selection_set(str(i));self.select();break

    def rebuild(self):
        self.tree.delete(*self.tree.get_children());needle=self.search.get().lower()
        for i,(title,text) in enumerate(TOPICS):
            if needle in (title+' '+text).lower():self.tree.insert('','end',iid=str(i),text=title)
        children=self.tree.get_children()
        if children:self.tree.selection_set(children[0]);self.select()
        else:self.write('没有匹配主题。可尝试 POINT、攻角、k、FATAL 等关键词。')

    def write(self,text):
        self.text.configure(state='normal');self.text.delete('1.0','end');self.text.insert('1.0',text);self.text.configure(state='disabled')

    def select(self,event=None):
        sel=self.tree.selection()
        if sel:
            title,text=TOPICS[int(sel[0])];self.write(title+'\n\n'+text)
